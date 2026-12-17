"""Freedom lab: three ways to make an action nobody planned for really happen (docs/FREEDOM.md).

    arm 1  the game with the writer off (REHEARSAL_WRITER=off): only the uses that exist.
    arm 2  the game as it is: when no use fits, the writer (backend/src/rehearsal/writer.py) writes uses, kinds and
           reactions from blocks, and the planner plans again. Reactions run after every use.
    arm 3  freestyle: no blocks. The model writes how the world ends up, and we apply it (only here, not in the game).

What the writer makes is kept in the run's folder (REHEARSAL_PLAYED), not your catalog.
"""
import json
import threading
import time
from typing import Literal

from pydantic import BaseModel, ValidationError

from rehearsal import catalog, llm, things, uses
from rehearsal.actions import place_description
from rehearsal.catalog import KINDS, Effect, Kind, Noise, Use, in_category
from rehearsal.engine import log
from rehearsal.state import Furniture, World
from rehearsal.world_map import area_of

# ------------------------------------------------------------------ counting model calls

_here = threading.local()


def calls() -> dict[str, int]:
    if not hasattr(_here, "calls"):
        _here.calls = {}
    return _here.calls


def _counted(fn):
    def wrap(backend, system, prompt, schema, *a, **k):
        c = calls()
        c[schema.__name__] = c.get(schema.__name__, 0) + 1
        return fn(backend, system, prompt, schema, *a, **k)
    return wrap


llm.ask_checked = _counted(llm.ask_checked)
llm.ask_json = _counted(llm.ask_json)

# ------------------------------------------------------------------ what the world looks like (all arms, the judge)

SKIP = ("wall", "glass", "tree")


def _where(w: World, f: Furniture) -> str:
    if f.held_by:
        return f"held by {f.held_by}"
    if f.inside:
        return f"inside {f.inside}"
    return f"at {f.x},{f.y} ({area_of(w.room, (f.x, f.y))})"


def snap(w: World) -> dict[str, dict]:
    out = {}
    for f in w.room.furniture + w.things:
        if f.kind in SKIP:
            continue
        out[f.id] = {"kind": f.label or f.kind, "state": uses.state_of(f) or "", "where": _where(w, f)}
    return out


def diff(a: dict, b: dict) -> list[str]:
    out = []
    for i in a:
        if i not in b:
            out.append(f"gone: {i} ({a[i]['kind']})")
    for i in b:
        if i not in a:
            x = b[i]
            out.append(f"new: {i} ({x['kind']}{', ' + x['state'] if x['state'] else ''}), {x['where']}")
    for i in a:
        if i in b:
            for k in ("kind", "state", "where"):
                if a[i][k] != b[i][k]:
                    out.append(f"{i}: {k} {a[i][k] or '(none)'} -> {b[i][k] or '(none)'}")
    return out


def world_text(w: World) -> str:
    people = [f"{c.id} ({c.name}{', the player' if c.is_player else ''}), in the {area_of(w.room, tuple(c.pos))}"
              for c in w.characters if c.status == "present"]
    objs = []
    for f in w.room.furniture + w.things:
        if f.kind in SKIP:
            continue
        k = KINDS.get(f.kind)
        st = uses.state_of(f)
        objs.append(f"{f.id} ({f.label or f.kind}; {k.category if k else 'other'}{'; ' + st if st else ''}; {_where(w, f)})")
    return "PEOPLE: " + "; ".join(people) + "\nOBJECTS: " + "; ".join(objs)


# ------------------------------------------------------------------ arm 3: freestyle

class Change(BaseModel):
    id: str  # an object id, or "new" for something that appears
    new_kind: str  # for "new": what it is ("puddle of beer"); "" otherwise
    state: str  # its new state ("" unchanged)
    held_by: str  # a person id now holding it; "nobody" if it's put down; "" unchanged
    inside: str  # the container it's now in; "out" if it comes out; "" unchanged
    near: str  # where it ends up if it's put down or new and not held: an object id; "" unchanged
    removed: bool  # it's used up or gone from the world


class Outcome(BaseModel):
    happens: bool
    why_not: str
    log: str  # one line for the game's log: what the player does
    changes: list[Change]


FREE_SYSTEM = """You are the physics of a life sim. The player typed what they do. Decide what really happens in
this world and write every change to the objects in it: states, who holds what, what's inside what, what
appears, what's used up. Include what follows on its own (water on electronics breaks them), and nothing the
action wouldn't touch. If it can't be done here, or changes nothing, say happens=false or give no changes. Use
only the ids listed, or "new" for something that appears."""


def check_outcome(w: World, o: Outcome) -> list[str]:
    ids = {f.id for f in w.room.furniture + w.things}
    people = {c.id for c in w.characters}
    out = []
    for c in o.changes:
        if c.id != "new" and c.id not in ids:
            out.append(f"{c.id!r} isn't an object id.")
        if c.id == "new" and not c.new_kind:
            out.append("a new object needs new_kind.")
        if c.held_by not in ("", "nobody") and c.held_by not in people:
            out.append(f"held_by {c.held_by!r} isn't a person id.")
        if c.inside not in ("", "out") and c.inside not in ids:
            out.append(f"inside {c.inside!r} isn't an object id.")
        if c.near and c.near not in ids:
            out.append(f"near {c.near!r} isn't an object id.")
    return out


def freestyle(backend: str, w: World, words: str) -> Outcome:
    me = w.player()
    o, problems = llm.ask_checked(backend, FREE_SYSTEM, world_text(w) + f'\n\nTHE PLAYER ({me.id}) DOES: "{words}"',
                                  Outcome, lambda o: check_outcome(w, o), effort="medium")
    if problems or not o.happens:
        return o
    byid = {f.id: f for f in w.room.furniture + w.things}
    for c in o.changes:
        if c.id == "new":
            kind, label = (c.new_kind, "") if c.new_kind in KINDS else ("thing", c.new_kind)
            f = Furniture(id=things._new_id(w, label or kind), kind=kind, label=label, x=me.pos[0], y=me.pos[1])
            w.things.append(f)
        else:
            f = byid[c.id]
        if c.removed:
            for lst in (w.room.furniture, w.things):
                if f in lst:
                    lst.remove(f)
            continue
        if c.state:
            f.state = c.state
        if c.held_by and c.held_by != "nobody":
            if f in w.room.furniture:
                w.room.furniture.remove(f)
                w.things.append(f)
            f.held_by, f.inside = c.held_by, ""
        if c.inside == "out":
            f.inside = ""
            if not f.held_by:
                f.x, f.y = me.pos[0], me.pos[1]
        elif c.inside:
            f.inside, f.held_by = c.inside, ""
        if c.held_by == "nobody" or (c.near and not f.held_by and not f.inside):
            where = byid.get(c.near)
            f.held_by = ""
            f.x, f.y = (where.x, where.y) if where else (me.pos[0], me.pos[1])
    things.refresh(w)  # who holds what, in words, as the engine keeps it
    log(w, "action", f"{me.name}: {o.log}")
    return o


# ------------------------------------------------------------------ the judge (doesn't know the arm)

class Verdict(BaseModel):
    outcome: Literal["done", "partly", "refused", "not_done"]
    world_right: bool
    missing: list[str]
    wrong: list[str]
    log_honest: bool
    note: str


JUDGE_SYSTEM = """You check a life-sim engine. A player typed an action. You get the world before, what the game
told the player, and exactly which objects changed. Judge the changes, not the words.
- outcome: done (the changes show what they asked), partly, refused (the game said honestly it can't, and
  nothing changed), not_done (it said or implied it happened, but the changes don't show it).
- world_right: false if any change is wrong or impossible, or a change any person would expect is missing
  (pour water on a laptop: the water is gone and the laptop is wet or broken). A refusal with no changes is right.
- missing / wrong: each in a few words.
- log_honest: false if what the game told the player claims something the changes don't show.
People's positions aren't listed; ignore walking."""


def judge(backend: str, words: str, before_text: str, told: str, changes: list[str]) -> Verdict:
    prompt = (f"WORLD BEFORE:\n{before_text}\n\nTHE PLAYER TYPED: \"{words}\"\n\nTHE GAME TOLD THE PLAYER:\n{told}"
              f"\n\nOBJECT CHANGES:\n" + ("\n".join(changes) or "(none)"))
    return llm.ask_json(backend, JUDGE_SYSTEM, prompt, Verdict, effort="medium")


def judge_in_game(backend: str, words: str, before_text: str, told: str, changes: list[str], earlier: list[str]) -> Verdict:
    if earlier:
        before_text = "EARLIER IN THIS GAME (judge only the newest action, but the world must agree with these):\n" + "\n".join(earlier) + "\n\n" + before_text
    return judge(backend, words, before_text, told, changes)


def dump(x) -> str:
    return json.dumps(x, indent=1, default=str)


def now() -> float:
    return time.monotonic()


def learned() -> list[str]:
    """What the writer has added so far in this run."""
    return ([f"use on {on}: {u.label}" for on, u in catalog.PLAYED_USES]
            + [f"reaction on {r.on}: {r.label}" for r in catalog.REACTIONS])
