"""Run the freedom sequences (eval/freedom/sequences.py) under one arm of the lab: the player's actions go through
that arm; everyone else, and every question, goes through the real game.

    cd backend && uv run python ../eval/lab/sequences_lab.py 2

Results: eval/lab/runs/<run>/seq_arm<N>.json.

Known gap: the game's drawer (drawer.py), which makes a real kind for a new thing taken out ("a pen" from the desk),
runs in the server's background, not here. So a thing brought out in a lab run shows as "not a real kind" and fails
the consistency check: the "note" sequence fails on it.
"""
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "freedom"))

import compare  # noqa: E402
import lab  # noqa: E402
import sequences  # noqa: E402
from game import Game  # noqa: E402

def one(arm: int, name: str) -> dict:
    g = Game("thanksgiving")
    for c in g.w.characters:
        c.routines, c.errand = [], None
    start = time.monotonic()
    rows = sequences.run(g, name, lambda g, words: compare.act(arm, g, words)[0])
    return {"name": name, "secs": round(time.monotonic() - start), "rows": rows, "score": sequences.score(rows),
            "notes": g.notes}


def main() -> None:
    arm = int(sys.argv[1])
    out = HERE / "runs" / os.environ.get("LAB_RUN", time.strftime("%Y-%m-%d_%H%M"))
    out.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(4) as ex:
        res = list(ex.map(lambda n: one(arm, n), sequences.SEQUENCES))
    (out / f"seq_arm{arm}.json").write_text(lab.dump({"arm": arm, "sequences": res, "learned": lab.learned()}))
    for r in res:
        print(f"arm {arm} {r['name']}: {r['score']}", flush=True)


if __name__ == "__main__":
    main()
