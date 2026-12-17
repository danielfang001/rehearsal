"""Run one arm of the freedom lab on every action, twice, and judge each result.

    cd backend && uv run python ../eval/lab/compare.py 1      # today
    cd backend && uv run python ../eval/lab/compare.py 2      # blocks + new uses + reactions
    cd backend && uv run python ../eval/lab/compare.py 3      # freestyle

Pass 2 starts from a fresh map but keeps what pass 1 learned (arm 2's uses and reactions), so it shows whether a
rule written once works again without the model. Results: eval/lab/runs/<run>/arm<N>.json.
"""
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "freedom"))

import lab  # noqa: E402
from game import Game  # noqa: E402
from rehearsal.scenes import MockDirector  # noqa: E402

ACTIONS = [
    "turn on the TV",
    "take a beer from the cooler and give it to Dad",
    "juggle three apples from the fruit bowl",
    "peel an orange from the fruit bowl",
    "take a beer from the cooler and drink half of it",
    "take a water from the fridge and water the plant",
    "take a water from the fridge and pour it over the TV",
    "take the turkey out of the oven and carve it",
    "take the lighter and set the bin on fire",
    "fill the pot with water at the sink, put it on the stove and turn the stove on",
    "throw an apple at the TV as hard as you can",
    "take a beer from the cooler and spill it on the sofa",
    "write a note for Mom and leave it on the counter",
    "eat half a banana and put the rest back in the fruit bowl",
    "put an apple in the oven to bake it",
]


def fresh() -> Game:
    g = Game("thanksgiving")
    g.director = MockDirector()  # nobody else acts: only the player's action changes the world
    for c in g.w.characters:
        c.routines = []
        c.errand = None
    return g


def one(arm: int, words: str) -> dict:
    lab.calls().clear()
    g = fresh()
    before, before_text = lab.snap(g.w), lab.world_text(g.w)
    start, told, rules = time.monotonic(), [], None
    n = len(g.w.log)
    if arm == 3:
        o = lab.freestyle(g.backend, g.w, words)
        told.append(o.log if o.happens else f"(can't: {o.why_not})")
    else:
        p = g.do(words)
        if not p.feasible and arm == 2:
            r, problems = lab.write_rules(g.backend, g.w, words, p.why_not)
            rules = {"answer": r.model_dump(), "problems": problems}
            if r.possible and not problems:
                lab.install(r)
                p = g.do(words)
        told.append(f"plan: {p.summary}" if p.feasible else f"(can't: {p.why_not})")
        told += [f"step: {s.text} [{s.use}]" + (f" PROBLEM {s.problem}" if s.problem else "") for s in p.steps]
    told += [f"{l.kind}: {l.text}" for l in g.w.log[n:] if l.kind in ("action", "event", "system")]
    secs = time.monotonic() - start
    made = dict(lab.calls())
    changes = lab.diff(before, lab.snap(g.w))
    v = lab.judge(g.backend, words, before_text, "\n".join(told), changes)
    return {"words": words, "secs": round(secs, 1), "calls": made, "told": told, "changes": changes,
            "rules": rules, "verdict": v.model_dump(), "notes": g.notes}


def main() -> None:
    arm = int(sys.argv[1])
    out = HERE / "runs" / os.environ.get("LAB_RUN", time.strftime("%Y-%m-%d_%H%M"))
    out.mkdir(parents=True, exist_ok=True)
    if arm == 2:
        lab.reactions_on()
    result = {"arm": arm, "passes": []}
    for n in (1, 2):
        with ThreadPoolExecutor(int(os.environ.get("LAB_WORKERS", "3"))) as ex:
            rows = list(ex.map(lambda a: one(arm, a), ACTIONS))
        result["passes"].append(rows)
        result[f"learned_after_pass{n}"] = list(lab.LEARNED)
        (out / f"arm{arm}.json").write_text(lab.dump(result))
        print(f"arm {arm} pass {n}: " + ", ".join(r["verdict"]["outcome"] + ("" if r["verdict"]["world_right"] else "!") for r in rows), flush=True)


if __name__ == "__main__":
    main()
