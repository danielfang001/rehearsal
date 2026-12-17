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
    """The server starts claude for the scene (both kinds), the planner and the picker (Haiku), so the first
    turn uses them; the mock and api backends start none."""
    from rehearsal import scenes
    from rehearsal.actions import PLAN_SYSTEM, Plans
    scenes.LLMDirector("api").warm_up()
    assert not llm._warm
    scenes.LLMDirector("cli").warm_up()
    assert len(llm._warm) == 4
    waiting = llm._warm[tuple(llm._command(PLAN_SYSTEM, Plans, "low"))][0][1]
    assert waiting.poll() is None


def test_a_key_used_by_several_calls_at_once_keeps_as_many_waiting(fake, monkeypatch):
    """Three things picked at the same time: afterwards three claudes wait for that key, not one. Short on memory,
    only the first. One left unused for its 10 minutes lowers the count again."""
    from concurrent.futures import ThreadPoolExecutor
    monkeypatch.setattr(llm, "_free_mb", lambda: 10_000)
    with ThreadPoolExecutor(3) as ex:
        list(ex.map(lambda i: llm.ask_json("cli", "pick", f"x{i}", Word, model="haiku"), range(3)))
    key = tuple(llm._command("pick", Word, "low", "haiku"))
    assert llm._want[key] == 3 and len(llm._warm[key]) == 3
    assert llm._busy[key] == 0  # none left counted as running
    llm._expire(key, llm._warm[key][0][1])
    assert llm._want[key] == 2
    llm.close_all()
    monkeypatch.setattr(llm, "_free_mb", lambda: 200)  # less than a reserve and one claude
    llm._prestart(key, list(key))
    assert len(llm._warm[key]) == 1  # the first always starts, the second doesn't fit


def test_registered_calls_start_with_the_server(fake):
    llm.register("a registered prompt", Word)
    llm.warm_up()
    assert tuple(llm._command("a registered prompt", Word, "low")) in llm._warm
    del llm._setups[("a registered prompt", "Word", "low", "opus")]
