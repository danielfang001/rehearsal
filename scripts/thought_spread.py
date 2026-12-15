"""How much do the model's thought numbers change when the same moment is played again?

Plays each moment below N times from the same start (same seed, so only the model differs) and reports, per
person: their total mood change, their opinion change of you, and every thought and opinion change written.

    cd backend && uv run python ../scripts/thought_spread.py --runs 10 --out /tmp/spread.json

Each run is one turn of the game (one or more scene calls), so 3 moments x 10 runs is about 30-60 calls.
Background: docs/RIMWORLD.md, section 13.
"""

import argparse
import json
import statistics
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend" / "src"))

from rehearsal import engine, llm  # noqa: E402
from rehearsal.actions import PlayerAction  # noqa: E402
from rehearsal.layout import resolve_scenario  # noqa: E402
from rehearsal.scenes import LLMDirector  # noqa: E402
from rehearsal.state import LogLine, World  # noqa: E402

MOMENTS = [
    {"id": "resign", "scenario": "resignation", "near": "priya",
     "say": "Priya, do you have a second? I've accepted an offer at another company. My last day would be two weeks from Friday."},
    {"id": "moving_out", "scenario": "roommates", "near": "sam",
     "say": "Sam, I'm moving in with my partner at the end of next month. I'm not going to renew the lease."},
    {"id": "small_jab", "scenario": "resignation", "near": "marcus",
     "say": "Honestly Marcus, your code review yesterday was kind of sloppy."},
]


def start_world(m: dict) -> World:
    d, problems = resolve_scenario(json.loads((ROOT / "backend" / "scenarios" / f"{m['scenario']}.json").read_text()))
    w = World.model_validate(d)
    w.log.append(LogLine(turn=0, kind="system", text=w.premise))
    engine.walk(w, w.player(), f"near:{m['near']}")  # stand next to them, so they hear clearly
    w.player().path = []
    return w


def play(m: dict, w0: World, director, run: int) -> dict:
    w = engine.take_turn(w0, director, PlayerAction(say=m["say"]))
    names = {c.id: c.name for c in w.characters}
    effects = [{"who": names.get(e.character, e.character), "kind": e.kind, "label": e.label, "delta": e.delta,
                "minutes": e.minutes, "about": names.get(e.about, e.about)}
               for c in w.clips if c.turn == w.turn and not c.id.endswith(".you") for e in c.effects]
    before = {c.id: c for c in w0.npcs()}
    people = {c.name: {"mood": c.mood() - before[c.id].mood(),
                       "opinion_of_you": c.opinion(w.player().id) - before[c.id].opinion(w.player().id)}
              for c in w.npcs()}
    lines = [f"{names.get(l.speaker or '', '')}: {l.text}" for l in w.log[len(w0.log):] if l.kind in ("speech", "action")]
    return {"run": run, "people": people, "effects": effects, "lines": lines}


def spread(xs: list[float]) -> str:
    if not xs:
        return "-"
    sd = statistics.pstdev(xs)
    return f"mean {statistics.mean(xs):+.1f}  range {min(xs):+.0f}..{max(xs):+.0f}  sd {sd:.1f}"


def report(results: dict) -> None:
    for mid, runs in results.items():
        print(f"\n=== {mid} ({len(runs)} runs)")
        for name in runs[0]["people"]:
            moods = [r["people"][name]["mood"] for r in runs]
            ops = [r["people"][name]["opinion_of_you"] for r in runs]
            if not any(moods) and not any(ops):
                continue
            print(f"  {name}: mood change {spread(moods)}")
            print(f"  {' ' * len(name)}  opinion of you {spread(ops)}")
            mins = [e["minutes"] for r in runs for e in r["effects"] if e["who"] == name and e["kind"] == "thought"]
            print(f"  {' ' * len(name)}  minutes per thought {spread(mins)}")
            for r in runs:
                es = [f"{e['delta']:+d} {e['label']} ({e['minutes']:.0f}m)" if e["kind"] == "thought"
                      else f"opinion of {e['about']} {e['delta']:+d} ({e['label']})" for e in r["effects"] if e["who"] == name]
                print(f"    run {r['run'] + 1}: " + "; ".join(es))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", type=int, default=10)
    ap.add_argument("--only", default="")
    ap.add_argument("--out", default="")
    ap.add_argument("--report", default="", help="only print the report of a saved --out file")
    a = ap.parse_args()
    if a.report:
        report(json.loads(Path(a.report).read_text()))
        return
    backend = llm.choose_backend()
    if backend == "mock":
        sys.exit("needs a model: unset REHEARSAL_BACKEND=mock")
    director = LLMDirector(backend)
    moments = [m for m in MOMENTS if not a.only or m["id"] == a.only]
    jobs = [(m, start_world(m), i) for m in moments for i in range(a.runs)]
    with ThreadPoolExecutor(max_workers=10) as pool:
        done = list(pool.map(lambda j: (j[0]["id"], play(j[0], j[1], director, j[2])), jobs))
    results: dict[str, list] = {}
    for mid, r in done:
        results.setdefault(mid, []).append(r)
    if a.out:
        Path(a.out).write_text(json.dumps(results, indent=1))
    report(results)


if __name__ == "__main__":
    main()
