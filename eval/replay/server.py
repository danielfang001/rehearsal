"""The replay page's API: what each case's run made, and a button to run it.

    cd backend && uv run uvicorn server:app --app-dir ../eval/replay --port 8200

The page is web/replay.html, served at /replay; vite sends /replay-api here (web/vite.config.ts).
"""

import json
import subprocess
import sys
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel

sys.path.insert(0, str(Path(__file__).resolve().parent))

from run import CASES, ORDER  # noqa: E402
import stages  # noqa: E402
from stages import DATA, HERE, ROOT, Moment, read, slug  # noqa: E402

app = FastAPI()
running: dict[str, subprocess.Popen] = {}


def _get(p: Path):
    return read(p) if p.exists() else None


def _cases() -> list[dict]:
    return json.loads(CASES.read_text())


def _status(cid: str) -> dict:
    st = _get(DATA / cid / "status.json") or {"running": False, "stage": "", "error": ""}
    proc = running.get(cid)
    st["running"] = bool(proc and proc.poll() is None) or (st.get("running") and proc is None and _log_fresh(cid))
    return st


def _log_fresh(cid: str) -> bool:
    import time
    log = DATA / cid / "log.txt"
    return log.exists() and time.time() - log.stat().st_mtime < 600


def _map(scenario: dict, chars: Path) -> dict | None:
    """Enough of the built map for the page to draw it (same shape as the game's start screen previews)."""
    from rehearsal import library
    from rehearsal.layout import resolve_scenario
    from rehearsal.looks import Looks, fill
    from rehearsal.state import Room

    library.DIR = chars
    try:
        d, problems = resolve_scenario(json.loads(json.dumps(scenario)))
    except Exception as e:
        return {"error": str(e)}
    r = Room.model_validate(d["room"])
    return {"width": r.width, "height": r.height, "building": r.building.model_dump() if r.building else None,
            "tiles": r.tiles, "key": {k: c.model_dump() for k, c in r.key.items()},
            "areas": [{"name": a.name, "x": a.x, "y": a.y, "w": a.w, "h": a.h, "floor": a.floor} for a in r.areas],
            "furniture": [{"x": f.x, "y": f.y, "w": f.w, "h": f.h, "kind": f.kind, "state": f.state, "label": f.label}
                          for f in r.furniture],
            "problems": problems,
            "cast": [{"name": c["name"], "role": c.get("role", ""), "color": c.get("color", "#888"), "pos": c.get("pos"),
                      "player": bool(c.get("is_player")),
                      "looks": fill(Looks.model_validate(c["looks"]) if c.get("looks") else None, c["id"]).model_dump()}
                     for c in d["characters"]]}


@app.get("/replay-api/cases")
def cases():
    out = []
    for c in _cases():
        f = DATA / c["id"]
        ex = _get(f / "extract.json")
        moments = []
        for m in (ex or {}).get("moments", []):
            rep = _get(f / m["id"] / "report.json")
            moments.append({"id": m["id"], "title": m["title"], "usable": m["usable"], "ok": rep["ok"] if rep and "summary" in rep else None})
        out.append({**c, "status": _status(c["id"]), "episode_title": (ex or {}).get("episode_title", ""), "moments": moments})
    return out


@app.get("/replay-api/cases/{cid}")
def case(cid: str):
    c = next((c for c in _cases() if c["id"] == cid), None)
    if c is None:
        raise HTTPException(404, f"no case {cid}")
    f = DATA / cid
    ex = _get(f / "extract.json")
    log = (f / "log.txt").read_text().splitlines()[-60:] if (f / "log.txt").exists() else []
    places = []
    for p in (ex or {}).get("places", []):
        pdir = f / "photos" / slug(p["name"])
        pics = _get(pdir / "photos.json")
        if pics is None:
            continue
        notes = {n["file"]: n for n in (_get(pdir / "notes.json") or [])}
        chosen = stages.chosen_files(pdir)
        used_by = [m["title"] for m in ex["moments"] if m["place"] == p["name"]]
        places.append({**p, "dir": f"photos/{slug(p['name'])}", "used_by": used_by, "description": _get(pdir / "place.json"),
                       "chosen": chosen,
                       "photos": [{**ph, "chosen": ph["file"] in chosen, "seen": notes.get(ph["file"], {}).get("shows", "")}
                                  for ph in pics]})
    moments = []
    for m in (ex or {}).get("moments", []):
        d = f / m["id"]
        if not d.exists():
            moments.append({"moment": m})
            continue
        mo = Moment.model_validate(m)
        base = _get(d / "built" / "scenario.json")
        sets = [{k: v for k, v in s.items() if k != "dir"} | {"built": (s["dir"] / "scenario.json").exists(),
                                                            "builder": _get(s["dir"] / "builder.json")}
                for s in stages.setups(f, mo)]
        moments.append({"moment": m, "setups": sets,
                        "map": _map(base, d / "built" / "characters") if base else None,
                        "people": stages.people(d / "built") if base else {},
                        "branches": _get(d / "branches.json"), "identity": _get(d / "identity.json"),
                        "map_review": _get(d / "map_review.json"), "coverage": _get(d / "coverage.json"),
                        "runs": _get(d / "runs.json"), "report": _get(d / "report.json"), "insights": _get(d / "insights.json"), "validate": _get(d / "validate.json")})
    return {"case": c, "status": _status(cid), "log": log, "source": _get(f / "source.json"), "extract": ex,
            "places": places, "moments": moments, "stages": ORDER}


@app.get("/replay-api/transcript/{cid}")
def transcript(cid: str):
    p = DATA / cid / "transcript.txt"
    if not p.exists():
        raise HTTPException(404, "no transcript yet")
    return {"lines": p.read_text().splitlines()}


@app.get("/replay-api/file/{cid}/{path:path}")
def file(cid: str, path: str):
    base = (DATA / cid).resolve()
    p = (base / path).resolve()
    if not p.is_relative_to(base) or not p.is_file():
        raise HTTPException(404, "no such file")
    return FileResponse(p)


class ChosenIn(BaseModel):
    dir: str  # photos/<place>
    file: str
    chosen: bool


@app.post("/replay-api/cases/{cid}/chosen")
def choose(cid: str, body: ChosenIn):
    """Put a picture in a place's chosen folder or take it out. The place's description was written from the
    old set, so it's dropped: redo from "describe" to rewrite it (and rebuild from it)."""
    base = (DATA / cid).resolve()
    pdir = (base / body.dir).resolve()
    if not pdir.is_relative_to(base) or not (pdir / body.file).is_file():
        raise HTTPException(404, "no such picture")
    files = [f for f in stages.chosen_files(pdir) if f != body.file] + ([body.file] if body.chosen else [])
    stages.set_chosen(pdir, sorted(files))
    (pdir / "place.json").unlink(missing_ok=True)
    return {"chosen": stages.chosen_files(pdir)}


class RunIn(BaseModel):
    start: str = ""  # redo from this stage on
    only: str = ""
    runs: int = 3
    moment: str = ""  # only this moment (default: every usable one)


@app.post("/replay-api/cases/{cid}/run")
def run(cid: str, body: RunIn):
    if _status(cid)["running"]:
        raise HTTPException(409, "already running")
    args = [sys.executable, str(HERE / "run.py"), cid, "--runs", str(body.runs)]
    if body.start in ORDER:
        args += ["--from", body.start]
    if body.moment:
        args += ["--moment", body.moment]
    if body.only in ORDER:
        args += ["--only", body.only]
    (DATA / cid).mkdir(parents=True, exist_ok=True)
    log = open(DATA / cid / "log.txt", "a")
    running[cid] = subprocess.Popen(args, cwd=ROOT, stdout=log, stderr=subprocess.STDOUT)
    return {"started": True}
