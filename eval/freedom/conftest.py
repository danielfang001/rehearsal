"""Freedom tests run the real engine with the real model, so they cost money and differ run to run.

    cd backend && uv run pytest ../eval/freedom -q                 # every test once
    cd backend && FREEDOM_RUNS=3 uv run pytest ../eval/freedom -q  # each test 3 times
    cd backend && uv run pytest ../eval/freedom -q -k beer         # only some

They are skipped when REHEARSAL_BACKEND=mock, so the offline checks never run them. What each test did (the
plan, every line, who holds what at the end) is written to eval/freedom/runs/<time>/<test>.md.
"""
import os
import sys
import time
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
OUT = HERE / "runs" / time.strftime("%Y-%m-%d_%H%M%S")
# uses, kinds and reactions written during these runs are kept with the run, not in your catalog (writer.py)
os.environ.setdefault("REHEARSAL_PLAYED", str(OUT / "played.json"))

from game import Game  # noqa: E402  (sets REHEARSAL_CATALOG_MINE before rehearsal loads)
from rehearsal import llm  # noqa: E402

RUNS = int(os.environ.get("FREEDOM_RUNS", "1"))


def pytest_collection_modifyitems(config, items):
    if llm.choose_backend() == "mock":
        skip = pytest.mark.skip(reason="freedom tests need the real model (REHEARSAL_BACKEND isn't mock)")
        for it in items:
            it.add_marker(skip)


@pytest.fixture(params=range(RUNS), ids=lambda r: f"run{r}")
def run(request):
    return request.param


@pytest.fixture
def play(request, run):
    """play("thanksgiving") -> a Game; its record is saved when the test ends, pass or fail."""
    games: list[Game] = []

    def start(scenario: str) -> Game:
        g = Game(scenario, seed=run)
        games.append(g)
        return g

    yield start
    OUT.mkdir(parents=True, exist_ok=True)
    name = request.node.name.replace("/", "_")
    (OUT / f"{name}.md").write_text("\n".join(g.report() for g in games))
