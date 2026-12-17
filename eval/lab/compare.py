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
from rehearsal import actions, uses  # noqa: E402
from rehearsal.actions import PlayerAction  # noqa: E402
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
# the second action depends on what the first did: the world must stay consistent
FOLLOW_UPS = [
    ["take a water from the fridge and pour it over the TV", "turn the TV off and on again"],
    ["take a beer from the cooler and drink half of it", "drink the rest of the beer"],
    ["take the lighter and set the bin on fire", "take a water from the fridge and put out the fire in the bin"],
    ["peel an orange from the fruit bowl", "eat the orange"],
    ["fill the pot with water at the sink, put it on the stove and turn the stove on", "turn the stove off"],
]
CASES = [[a] for a in ACTIONS] + FOLLOW_UPS


def fresh() -> Game:
    g = Game("thanksgiving")
    g.director = MockDirector()  # nobody else acts: only the player's action changes the world
    for c in g.w.characters:
        c.routines = []
        c.errand = None
    return g


def asked(p) -> list[str]:
    """The uses the planner asked for ("new:<object or kind>:<what>")."""
    return [s.use[len(uses.NEW):].replace(":", ": ", 1) for s in p.steps if s.use.startswith(uses.NEW)]


def play(g: Game, p) -> None:
    g.plans.append(p)
    if p.feasible and p.steps:
        g._turn(PlayerAction(plan=p), False)
        for _ in range(3):
            if not g.w.pending_plan:
                break
            g._turn(PlayerAction(continue_plan=True), False)


def act(arm: int, g: Game, words: str) -> tuple[list[str], dict | None]:
    """Do one action in this arm. Returns what the game told the player, and what arm 2's writer answered."""
    told, rules = [], None
    if arm == 3:
        o = lab.freestyle(g.backend, g.w, words)
        return [o.log if o.happens else f"(can't: {o.why_not})"], None
    p = actions.plan(g.backend, g.w, words)
    if arm == 2 and (not p.feasible or asked(p)):
        r, problems = lab.write_rules(g.backend, g.w, words, "" if p.feasible else p.why_not, asked(p))
        rules = {"asked": asked(p), "answer": r.model_dump(), "problems": problems}
        if r.possible and not problems:
            lab.install(r)
            p = actions.plan(g.backend, g.w, words)
    play(g, p)
    told.append(f"plan: {p.summary}" if p.feasible else f"(can't: {p.why_not})")
    told += [f"step: {s.text} [{s.use}]" + (f" (won't happen: {s.problem})" if s.problem else "") for s in p.steps]
    return told, rules


def one(arm: int, case: list[str]) -> list[dict]:
    g = fresh()
    rows, earlier = [], []
    for words in case:
        lab.calls().clear()
        before, before_text = lab.snap(g.w), lab.world_text(g.w)
        n, start = len(g.w.log), time.monotonic()
        told, rules = act(arm, g, words)
        told += [f"{l.kind}: {l.text}" for l in g.w.log[n:] if l.kind in ("action", "event", "system")]
        secs, made = time.monotonic() - start, dict(lab.calls())
        changes = lab.diff(before, lab.snap(g.w))
        v = lab.judge_in_game(g.backend, words, before_text, "\n".join(told), changes, earlier)
        earlier.append(f'"{words}": ' + ("; ".join(changes) or "no changes"))
        rows.append({"case": case, "words": words, "secs": round(secs, 1), "calls": made, "told": told,
                     "changes": changes, "rules": rules, "verdict": v.model_dump()})
    return rows


def main() -> None:
    arm = int(sys.argv[1])
    out = HERE / "runs" / os.environ.get("LAB_RUN", time.strftime("%Y-%m-%d_%H%M"))
    out.mkdir(parents=True, exist_ok=True)
    if arm == 2:
        lab.reactions_on()
    result = {"arm": arm, "passes": []}
    for n in (1, 2):
        with ThreadPoolExecutor(int(os.environ.get("LAB_WORKERS", "3"))) as ex:
            rows = [r for rs in ex.map(lambda c: one(arm, c), CASES) for r in rs]
        result["passes"].append(rows)
        result[f"learned_after_pass{n}"] = list(lab.LEARNED)
        (out / f"arm{arm}.json").write_text(lab.dump(result))
        print(f"arm {arm} pass {n}: " + ", ".join(r["verdict"]["outcome"] + ("" if r["verdict"]["world_right"] else "!") for r in rows), flush=True)


if __name__ == "__main__":
    main()
