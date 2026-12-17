"""Sequences on today's game (sequences.py): each change must be real for the rest of the game. The world checks
and the answers to questions must agree with the engine. What didn't happen (`happened`) is recorded, not failed:
an honest "no use does this yet" is today's game working as built; doing it is docs/FREEDOM.md layer 2.

    cd backend && uv run pytest ../eval/freedom/test_sequences.py -q
"""
import json

import pytest

import sequences


def today(g, words: str) -> list[str]:
    p = g.do(words)
    return ([f"plan: {p.summary}"] if p.feasible else [f"(can't: {p.why_not})"]) + [
        f"step: {s.text} [{s.use}]" + (f" (won't happen: {s.problem})" if s.problem else "") for s in p.steps]


@pytest.mark.parametrize("name", list(sequences.SEQUENCES))
def test_sequence(play, name):
    g = play("thanksgiving")
    for c in g.w.characters:  # only what the sequence does changes the world
        c.routines, c.errand = [], None
    rows = sequences.run(g, name, today)
    s = sequences.score(rows)
    g.notes.append("## sequence\n" + json.dumps(rows, indent=1) + "\n## score\n" + json.dumps(s, indent=1))
    assert not s["consistent_failures"], s
    assert not s["answers_against_perception"], [r["probe"] for r in rows if r["probe"] and r["probe"]["verdict"]["contradicts"]]
