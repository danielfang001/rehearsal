"""Replica, part 1: can people do things on a map the builder made?

    uv run python ../eval/replica/run.py                  build every place in places.json, then check each
    uv run python ../eval/replica/run.py --only bar,cafe  just these
    uv run python ../eval/replica/run.py --check runs/<time>   check maps already built (no building)

(run from backend/). Each place: the builder makes a map from a player's description, in a private copy of the
backend, with its questions answered from the place's "know" text. Then, with no playing:
  text     Claude lists every object the setting, areas, activities and routines name, and which object on the
           map is it; code checks it's there and in the state the text says ("Dad is watching the TV": on)
  starts   someone the text has sitting or lying starts on a seat
  plans    the game's planner (actions.plan_all) on each person's activity, each routine step, and the things a
           player would try there ("tries"). A plan that's refused, has a step problem, or does only go/say/wait/
           act (a stand-in: nothing used) is a miss
  map      the map check (layout problems) and at least one landmark
Results: runs/<time>/<place>/report.md and runs/<time>/summary.md. See DESIGN.md.
"""
import argparse
import json
import os
import subprocess
import sys
import time
import urllib.error
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from pydantic import BaseModel

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "replay"))
from stages import _free_port, _http, _wait_builder, say, write  # noqa: E402
from ask_claude import ask  # noqa: E402

ROOT = HERE.parent.parent
PLACES = {p["id"]: p for p in json.loads((HERE / "places.json").read_text())}


# ================================================================ build

class Backend:
    """A private copy of the game's backend: its scenarios, characters, made kinds, gap log and saves live in `out`,
    so nothing from the user's own catalog or library leaks in, and nothing the builder makes leaks out."""

    def __init__(self, out: Path):
        self.out = out
        for sub in ("sessions", "mine", "characters", "catalog", "gaps", "leaks"):
            (out / sub).mkdir(parents=True, exist_ok=True)

    def __enter__(self) -> str:
        port = _free_port()
        o = self.out
        env = dict(os.environ, REHEARSAL_BACKEND=os.environ.get("REHEARSAL_BACKEND", "cli"), REHEARSAL_PORT=str(port),
                   REHEARSAL_SESSIONS=str(o / "sessions"), REHEARSAL_MINE=str(o / "mine"),
                   REHEARSAL_CHARACTERS=str(o / "characters"), REHEARSAL_CATALOG_MINE=str(o / "catalog"),
                   REHEARSAL_GAPS=str(o / "gaps"), REHEARSAL_LEAKS=str(o / "leaks"))
        self.log = open(o / "backend.log", "w")
        self.proc = subprocess.Popen([sys.executable, "-m", "uvicorn", "rehearsal.server:app", "--port", str(port),
                                      "--log-level", "warning"], cwd=ROOT / "backend", env=env,
                                     stdout=self.log, stderr=subprocess.STDOUT)
        api = f"http://127.0.0.1:{port}/api"
        for _ in range(120):
            try:
                _http(api + "/scenarios")
                return api
            except Exception:
                time.sleep(0.5)
        raise RuntimeError("the private backend didn't start")

    def __exit__(self, *exc) -> None:
        self.proc.terminate()
        self.proc.wait(timeout=10)
        self.log.close()


def build(place: dict, out: Path) -> None:
    t0 = time.time()
    with Backend(out) as api:
        _http(api + "/build/new", {"scenario": ""})
        _http(api + "/build/say", {"text": place["request"]})
        chat: list = []
        st = _wait_builder(api, place["request"] + "\n\n" + place["know"], place["player"], chat)
        if st["problems"]:  # what a player would do on seeing the map's problems listed
            _http(api + "/build/say", {"text": "Fix these map problems: " + "; ".join(st["problems"])})
            st = _wait_builder(api, place["request"] + "\n\n" + place["know"], place["player"], chat)
        write(out / "builder.json", {"request": place["request"], "chat": st["chat"], "steps": st["steps"],
                                     "problems": st["problems"], "minutes": round((time.time() - t0) / 60, 1)})
        import base64
        try:
            (out / "map.png").write_bytes(base64.b64decode(_http(api + "/build/picture")["png"]))
            _http(api + "/build/save", {})
        except urllib.error.HTTPError as e:
            raise RuntimeError(f"the builder's scenario didn't save: {e.read().decode()[:300]}")
    saved = sorted((out / "mine").glob("*.json"), key=lambda p: p.stat().st_mtime)
    (out / "scenario.json").write_bytes(saved[-1].read_bytes())
    say(f"{place['id']}: built in {(time.time() - t0) / 60:.0f} min")


# ================================================================ check (one place per process: kinds and
# characters are loaded into the game's modules, and each place has its own)

class Named(BaseModel):
    source: str  # "setting", "area kitchen", "activity mom", "routine mom: baste the turkey"
    words: str  # the words that name it: "watching football on the TV"
    thing: str  # what it is, in a few words: "the TV"
    object_id: str  # the object on the map that is it, or "" if none is
    state: str  # the state the words need it in ("on", "open"), from that object's STATES, or ""


class Seated(BaseModel):
    who: str  # person id
    words: str  # the words that say they're sitting or lying


class TextCheck(BaseModel):
    named: list[Named]
    seated: list[Seated]


TEXT_SYSTEM = """You check a scenario for a life simulator against its map. You get the scenario's text (setting,
areas, each person's activity, what they hold, their routines) and the list of objects on the map.

`named`: every physical object the text names or clearly needs for what it says is happening or will happen: "Mom
is basting the turkey" needs a turkey and an oven; "watching football" needs a TV, on; "waiting with two drinks"
needs two drinks. One entry per object per source. Not people, rooms, walls or floors. For each, the object on
the map that is it (object_id; a different kind that plainly serves, like a counter labelled "Stove" for a stove,
counts; a thing inside a container counts as that container's id), or "" when nothing on the map is. `state`: the state the text needs it in, only if the object has
STATES and the text says ("the TV is on", "the door is shut"); else "".

`seated`: each person the text has sitting or lying (on the sofa, at a table, in bed) at the start.

Don't invent: list only what the text says or needs."""


def check(out: Path) -> dict:
    os.environ["REHEARSAL_CHARACTERS"] = str(out / "characters")
    os.environ["REHEARSAL_CATALOG_MINE"] = str(out / "catalog")
    os.environ["REHEARSAL_GAPS"] = str(out / "gaps")
    from rehearsal import actions, catalog, llm, things, uses
    from rehearsal.actions import Ask
    from rehearsal.layout import resolve_scenario
    from rehearsal.state import World
    from rehearsal.world_map import seat_at

    place = PLACES[out.name]
    raw = json.loads((out / "scenario.json").read_text())
    d, map_problems = resolve_scenario(raw)
    w = World.model_validate(d)
    things.fill(w)
    backend = llm.choose_backend()
    r: dict = {"place": out.name, "map": map_problems + ([] if w.room.spots else ["the map has no landmarks"])}

    # ---- text: what the words name, found on the map
    others = [c for c in w.characters if not c.is_player]
    text = [f"SETTING: {w.setting}", f"PREMISE: {w.premise}"]
    text += [f"AREA {a.name}: {a.desc}" for a in w.room.areas if a.desc]
    for c in w.characters:
        text.append(f"PERSON {c.id} ({c.name}{', the player' if c.is_player else ''}): activity: {c.activity}; "
                    f"holding: {', '.join(t.label or t.kind for t in w.things if t.held_by == c.id) or 'nothing'}")
        for rt in c.routines:
            text.append(f"ROUTINE {c.id}: {rt.what}: " + " / ".join(s.text for s in rt.steps))
    def states(f):
        k = catalog.KINDS.get(f.kind)
        return "/".join(k.states) if k and k.states else ""
    objs = [f"{f.id}: {f.label or f.kind} (kind {f.kind}{', STATES ' + states(f) if states(f) else ''}"
            f"{', now ' + uses.state_of(f) if states(f) else ''}"
            f"{', holds ' + ', '.join(t.label or t.kind for t in w.things if t.inside == f.id) if any(t.inside == f.id for t in w.things) else ''})"
            for f in w.room.furniture if f.kind not in ("wall", "glass", "tree")]
    objs += [f"{t.id}: {t.label or t.kind} (held by {t.held_by})" for t in w.things if t.held_by]
    tc = ask(TEXT_SYSTEM, "THE TEXT:\n" + "\n".join(text) + "\n\nOBJECTS ON THE MAP:\n" + "\n".join(objs), TextCheck)
    ids = {f.id: f for f in w.room.furniture} | {t.id: t for t in w.things}
    r["text"] = []
    for n in tc.named:
        o = ids.get(n.object_id)
        now = uses.state_of(o) if o is not None and n.object_id in {f.id for f in w.room.furniture} else ""
        ok = o is not None and (not n.state or now == n.state)
        why = "" if ok else (f"no {n.thing} on the map" if o is None else f"{n.object_id} is {now or 'in no state'}, the text needs {n.state}")
        r["text"].append({**n.model_dump(), "ok": ok, "why": why})
    r["starts"] = []
    for s in tc.seated:
        c = next((c for c in w.characters if c.id == s.who), None)
        seat = c and seat_at(w.room, tuple(c.pos))
        r["starts"].append({"who": s.who, "words": s.words, "ok": bool(seat),
                            "why": "" if seat else f"{s.who} starts standing ({c.pos if c else 'no such person'})"})

    # ---- plans: activities and routine steps (each person), and what a player would try
    asks = [Ask(item=f"activity {c.id}", who=c.id, words=c.activity) for c in others if c.activity.strip()]
    for c in others:
        for i, rt in enumerate(c.routines):
            asks += [Ask(item=f"routine {c.id} {i + 1}.{j + 1}", who=c.id, words=s.text) for j, s in enumerate(rt.steps)]
    player = w.player()
    tries = [Ask(item=f"try {i + 1}", who=player.id, words=t) for i, t in enumerate(place["tries"])]
    r["plans"] = []
    for batch in (asks, tries):
        if not batch:
            continue
        got = actions.plan_all(backend, w, batch)
        for a in batch:
            p = got[a.item]
            probs = [s.problem for s in p.steps if s.problem]
            used = [s.use.strip() for s in p.steps]
            # nothing used, only acted or waited ("fuss over the turkey" [act]): fine for "watch the game", a
            # stand-in for "baste the turkey"; counted apart, and the text check says which objects are missing
            bare = p.feasible and bool(used) and all(u in uses.OWN for u in used) and any(u in ("act", "wait") for u in used)
            ok = p.feasible and bool(p.steps) and not probs
            why = ("refused: " + p.why_not) if not p.feasible else "; ".join(probs) if probs else ""
            r["plans"].append({"item": a.item, "who": a.who, "words": a.words, "ok": ok, "why": why, "bare": bare,
                               "steps": [f"{s.text} [{s.use}]" for s in p.steps]})
    write(out / "report.json", r)
    (out / "report.md").write_text(report_md(r))
    return r


def score(r: dict) -> dict:
    out = {}
    for k in ("text", "starts", "plans"):
        out[k] = (sum(x["ok"] for x in r[k]), len(r[k]))
    tries = [x for x in r["plans"] if x["item"].startswith("try")]
    out["tries"] = (sum(x["ok"] for x in tries), len(tries))
    out["bare"] = sum(x["bare"] for x in r["plans"])
    out["map"] = len(r["map"])
    return out


def report_md(r: dict) -> str:
    s = score(r)
    lines = [f"# {r['place']}", "", f"text {s['text'][0]}/{s['text'][1]}, starts {s['starts'][0]}/{s['starts'][1]}, "
             f"plans {s['plans'][0]}/{s['plans'][1]} (player tries {s['tries'][0]}/{s['tries'][1]}; {s['bare']} only act or wait), "
             f"map problems {s['map']}", ""]
    lines += ["## Map"] + ([f"- {p}" for p in r["map"]] or ["- fine"]) + ["", "## Text named, not on the map"]
    lines += [f"- {x['source']}: \"{x['words']}\": {x['why']}" for x in r["text"] if not x["ok"]] or ["- none"]
    lines += ["", "## Starts"] + ([f"- {x['why']} (\"{x['words']}\")" for x in r["starts"] if not x["ok"]] or ["- fine"])
    lines += ["", "## Plans that failed"]
    lines += [f"- {x['item']} ({x['who']}): \"{x['words']}\": {x['why']}" + (f"  \n  steps: {'; '.join(x['steps'])}" if x["steps"] else "")
              for x in r["plans"] if not x["ok"]] or ["- none"]
    lines += ["", "## Plans that only act or wait (fine for watching or waiting; a stand-in if the words handle something)"]
    lines += [f"- {x['item']}: \"{x['words']}\": {'; '.join(x['steps'])}" for x in r["plans"] if x["ok"] and x["bare"]] or ["- none"]
    lines += ["", "## Plans that worked"] + [f"- {x['item']}: \"{x['words']}\": {'; '.join(x['steps'])}" for x in r["plans"] if x["ok"] and not x["bare"]]
    return "\n".join(lines) + "\n"


def summary(run: Path) -> str:
    rows = ["| Place | Text on map | Seated starts | Plans | Player tries | Only act/wait | Map problems |", "|---|---|---|---|---|---|---|"]
    for f in sorted(run.glob("*/report.json")):
        s = score(json.loads(f.read_text()))
        rows.append(f"| {f.parent.name} | {s['text'][0]}/{s['text'][1]} | {s['starts'][0]}/{s['starts'][1]} | "
                    f"{s['plans'][0]}/{s['plans'][1]} | {s['tries'][0]}/{s['tries'][1]} | {s['bare']} | {s['map']} |")
    for f in sorted(run.glob("*/error.txt")):
        rows.append(f"| {f.parent.name} | failed: {f.read_text().strip()[:120]} | | | | | |")
    return "\n".join(rows) + "\n"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", default="")
    ap.add_argument("--check", default="", help="a runs/<time> folder: check the maps there, don't build")
    ap.add_argument("--one", default="", help=argparse.SUPPRESS)  # internal: check one built place, in this process
    ap.add_argument("--parallel", type=int, default=3)
    a = ap.parse_args()
    if a.one:
        check(Path(a.one))
        return
    ids = [i for i in (a.only.split(",") if a.only else PLACES)]
    run = Path(a.check) if a.check else HERE / "runs" / time.strftime("%Y-%m-%d_%H%M%S")

    def one(pid: str) -> None:
        out = run / pid
        try:
            if not a.check:
                build(PLACES[pid], out)
            p = subprocess.run([sys.executable, __file__, "--one", str(out)], capture_output=True, text=True)
            if p.returncode:
                raise RuntimeError(p.stderr.strip().splitlines()[-1] if p.stderr.strip() else "check failed")
            say(f"{pid}: checked")
        except Exception as e:
            (out / "error.txt").parent.mkdir(parents=True, exist_ok=True)
            (out / "error.txt").write_text(str(e))
            say(f"{pid}: FAILED {e}")

    with ThreadPoolExecutor(a.parallel) as ex:
        list(ex.map(one, ids))
    (run / "summary.md").write_text(summary(run))
    print(f"\n{run}/summary.md\n" + summary(run))


if __name__ == "__main__":
    main()
