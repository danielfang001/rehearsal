"""claude -p started ahead of time (llm.py, docs/SPEED.md), with a stand-in for claude."""

import stat
import sys
from pathlib import Path

import pytest
from pydantic import BaseModel

from rehearsal import llm

class Word(BaseModel):
    word: str

@pytest.fixture
def fake(tmp_path, monkeypatch):
    exe = tmp_path / "claude"
    exe.write_text(f"#!/bin/sh\nexec {sys.executable} {Path(__file__).parent / 'fake_claude.py'}\n")
    exe.chmod(exe.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setattr(llm, "CLAUDE", str(exe))
    yield
    llm.close_all()

def test_the_next_claude_is_started_ahead_of_time(fake):
    first = llm.ask_json("cli", "sys", "hi", Word).word
    waiting = [p for ps in llm._warm.values() for _, p in ps]
    assert first.startswith("hi:") and len(waiting) == 1 and waiting[0].poll() is None  # ready for the next call
    second = llm.ask_json("cli", "sys", "again", Word).word
    assert second == f"again:{waiting[0].pid}"  # the waiting one answered
    other = llm.ask_json("cli", "another system prompt", "x", Word).word  # another key: its own
    assert len(llm._warm) == 2
    procs = [p for ps in llm._warm.values() for _, p in ps]
    llm.close_all()
    assert not llm._warm and all(p.poll() is not None for p in procs)  # nothing left running

def test_old_waiting_claudes_are_closed(fake, monkeypatch):
    monkeypatch.setattr(llm, "WARM_MAX", 2)
    for s in ("a", "b", "c"):
        llm.ask_json("cli", s, "x", Word)
    assert sum(len(ps) for ps in llm._warm.values()) == 2  # the oldest was closed for the newest
    key = next(iter(llm._warm))
    p = llm._warm[key][0][1]
    llm._expire(key, p)  # its 10 minutes are up
    assert p.poll() is not None and not llm._warm[key]

def test_only_the_cli_backend_starts_claudes(fake):
    with pytest.raises(ValueError):
        llm.ask_json("mock", "sys", "hi", Word)
    assert not llm._warm


def test_the_first_turns_claudes_start_with_the_server(fake):
    """The server starts claude for the scene (both kinds), the planner and the thing check, so the first turn
    uses them; the mock and api backends start none."""
    from rehearsal import scenes
    from rehearsal.actions import PLAN_SYSTEM, ActionPlan
    scenes.LLMDirector("api").warm_up()
    assert not llm._warm
    scenes.LLMDirector("cli").warm_up()
    assert len(llm._warm) == 4
    waiting = llm._warm[tuple(llm._command(PLAN_SYSTEM, ActionPlan, "low"))][0][1]
    assert waiting.poll() is None
