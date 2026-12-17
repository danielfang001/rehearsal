"""Freedom lab: three ways to make an action nobody planned for really happen (docs/FREEDOM.md).

    arm 1  today: only the uses that exist. The planner finds one or says no.
    arm 2  blocks: when no use fits, the model writes new uses (from blocks) and reactions; the engine checks them,
           adds them to the catalog in memory, and the same planner plans the action again. Reactions run after
           every use, with no model call.
    arm 3  freestyle: no blocks. The model writes how the world ends up, and we apply it.

Nothing here is saved to the catalog: new uses, kinds and reactions live in memory for one run.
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


# ------------------------------------------------------------------ arm 2: new uses, kinds and reactions from blocks

BLOCKS = {  # the blocks the model may use, and what the value means
    "go": 'walk: "here" to the object, "seat" onto it, "person" to the person the use is for',
    "wait": "take this many minutes",
    "door": '"open" or "closed"',
    "state": "the object is now in this state (any word: \"half full\", \"lit\", \"wet\")",
    "take": '"true": the object goes into the person\'s hands',
    "put": '"true": the object in their hands goes onto a surface beside them, or the floor',
    "put_in": "the object goes into the nearest object of this kind or id (they walk there)",
    "hand_to": '"true": the object goes into the hands of the person the use is for (for_each_person)',
    "take_out": "one object of this kind from inside the object, into the person's hands",
    "make": "a new object of this kind into the person's hands",
    "add": "a new object of this kind is put beside the object (a puddle)",
    "becomes": "the object turns into this kind where it is (an orange into a peeled orange)",
    "finish": 'the object is used up; the value is the kind left behind ("empty bottle") or "" for nothing',
    "gone": '"true": the object is taken away (not used up)',
    "remove": '"true": the object is taken off the map',
    "take_along": '"true": the object follows the person (pushed, carried); "false": let go',
    "noise": "a sound people nearby hear (\"glass smashing\")",
}
OBJECT_BLOCKS = {"state", "becomes", "add", "remove", "gone", "noise", "finish"}  # what a reaction may do
KIND_VALUES = {"add", "becomes", "make", "take_out"}


class BlockDraft(BaseModel):
    block: Literal[tuple(BLOCKS)]  # type: ignore[valid-type]
    value: str
    on_held: bool  # the block acts on the thing in hand the use needs (if_holding), not the object the use is on


class UseDraft(BaseModel):
    on: str  # the kind or category it belongs to: every one of them gets it
    label: str  # the menu text: "{the}" is the object ("Peel {the}"), "{name}" the person (for_each_person)
    for_each_person: bool
    if_state: str  # only in this state ("" any)
    if_holding: str  # only while holding this kind or category ("" nothing needed); {held} in the label names it
    blocks: list[BlockDraft]


class KindDraft(BaseModel):
    name: str  # "peeled orange"
    category: str  # an existing category path: "consumable/food/fruit"
    portable: bool  # people can carry it


class ReactionDraft(BaseModel):
    label: str  # in plain words: "water ruins electronics"
    on: str  # the kind or category that reacts: "electronics"
    when_state: str  # it fires when one of them is in this state ("" if it's `near`)
    near: str  # it fires when one of them is within `radius` tiles of this kind or category ("" if when_state)
    near_state: str  # ...and that one is in this state ("" any)
    radius: int
    blocks: list[BlockDraft]  # done to the one that reacts


class Rules(BaseModel):
    possible: bool  # false: nothing physical changes, or no blocks can do it
    why_not: str
    missing_block: str  # if blocks can't do it: the change the engine would need, in a few words ("" otherwise)
    kinds: list[KindDraft]
    uses: list[UseDraft]
    reactions: list[ReactionDraft]


class Reaction(BaseModel):
    label: str
    on: str
    when_state: str = ""
    near: str = ""
    near_state: str = ""
    radius: int = 1
    effects: list[Effect]


REACTIONS: list[Reaction] = []
LEARNED: list[str] = []  # what arm 2 added, in words, for the report
_fired: dict[int, set] = {}

WRITER_SYSTEM = f"""You extend the physics of a life sim. The player asked for something, and no use the game has
can do it. Everything that changes in the world happens through USES on objects; a use is a list of BLOCKS the
engine runs. You may add uses, kinds and reactions, then the game's planner plans the player's words again with
them.

BLOCKS (each has one value, as a string):
""" + "\n".join(f"- {k}: {v}" for k, v in BLOCKS.items()) + """

A USE belongs to a kind ("orange") or a category ("consumable/drink"): every kind in it gets the use, so write it
where it's true in general, not for one object. The label is a short action, "{the}" stands for the object:
"Peel {the}". A use usually starts with a `go` "here" (walk to it) unless it's done to something in hand. Use
if_holding for what must be in hand ("lighter", or a category like "consumable/drink"); then "{held}" in the
label names it: "Pour {held} on {the}" on electronics. A use done to the object you hold has no `go`.
A use changes two objects with `on_held`: a block with on_held true acts on the thing in hand (the one
if_holding names), not the object the use is on. "Pour {held} on {the}" on electronics, if_holding
"consumable/drink": go here; state "wet" (the TV); finish "" with on_held (the drink is used up). "Throw {held} at
{the}": the thing thrown ends up by the target (put, on_held). if_holding may be a kind or a category.
Every kind you name in add / becomes / make / take_out / finish must exist, or be in `kinds`.
Nothing comes from nothing: a use that makes a new object (add, make) also uses up or changes what it's made from
(paper `finish` on_held, then `add` "note"), unless the object already produces that kind (a coffee machine makes
coffee). If nothing here could make it, the action isn't possible.

A REACTION is what happens by itself, without anyone choosing it: "water near electronics breaks them". It
belongs to a category or kind (`on`) and fires either when one of them is in a state (`when_state`), or when one
of them is within `radius` tiles of something of a kind or category (`near`, optionally only in `near_state`).
Its blocks happen to the one that reacts, and may only be: state, becomes, add, remove, gone, noise, finish.
Reactions run after every use, for everyone, forever, so write them general and true. Only write reactions this
action really sets off and that aren't there already.

Answer possible=false (with why_not) when the action changes nothing in the world (waving, juggling and putting
things back), or when it can't be done with these blocks: then also say in `missing_block` what the engine would
need. Don't add a use whose blocks claim less or more than the words."""


def _category_exists(c: str) -> bool:
    return c in catalog.load().categories or any(in_category(k, c) for k in KINDS)


def _kind_or_category(x: str, new: set[str]) -> bool:
    return x in KINDS or x in new or _category_exists(x)


def _effect(b: BlockDraft) -> tuple[Effect | None, str]:
    v = b.value.strip()
    held = {"on_held": True} if b.on_held else {}
    try:
        if b.block == "wait":
            return Effect(wait=float(v), **held), ""
        if b.block == "noise":
            return Effect(noise=Noise(sound=v), **held), ""
        if b.block in ("take", "put", "hand_to", "gone", "remove", "take_along"):
            if v not in ("true", "false"):
                return None, f'block {b.block} takes "true" or "false", not {v!r}'
            return Effect(**{b.block: v == "true"}, **held), ""
        return Effect(**{b.block: v}, **held), ""
    except ValidationError as e:
        return None, f"block {b.block}={v!r}: {e.errors()[0]['msg']}"
    except ValueError as e:
        return None, f"block {b.block}={v!r}: {e}"


def _use(d: UseDraft) -> tuple[Use | None, list[str]]:
    effects, out = [], []
    for b in d.blocks:
        e, x = _effect(b)
        out += [x] if x else []
        effects += [e] if e else []
    if out:
        return None, out
    try:
        return Use(label=d.label, for_each_person=d.for_each_person, if_state=d.if_state, if_holding=d.if_holding,
                   effects=effects), []
    except ValidationError as e:
        return None, [f"use {d.label!r}: {e.errors()[0]['msg']}"]


def _targets(d: str) -> list[str]:
    return [k for k in KINDS if k == d or in_category(k, d)]


USED_UP = {"finish", "becomes", "gone", "remove"}  # blocks that use up or change something that exists


def makers(kind: str) -> set[str]:
    """What this kind already produces in the catalog (a coffee machine: coffee): any of its uses with `make`."""
    k = KINDS.get(kind)
    return {e.make for u in (k.uses if k else []) for e in u.effects if e.make}


def from_nothing(blocks: list[BlockDraft], on: str, label: str) -> list[str]:
    """A new object (`add`, `make`) must come from something: in the same use, a block uses up or changes the object
    or the thing in hand, or the object is one that produces that kind. Nothing appears from nothing."""
    if any(b.block in USED_UP for b in blocks):
        return []
    out = []
    for b in blocks:
        made = b.value.strip()
        if b.block == "add" or (b.block == "make" and not all(made in makers(t) for t in _targets(on) or [on])):
            out.append(f"{label}: {b.block} {made!r} comes from nothing. Say what it's made from: a block that uses up "
                       "or changes the object or the thing in hand (finish, becomes, gone, remove; on_held for what's "
                       "in hand). If nothing here could make it, answer possible=false.")
    return out


def check_rules(r: Rules) -> list[str]:
    """What's wrong with the writer's answer, for it to fix (CLAUDE.md, "Reject, don't patch")."""
    if not r.possible:
        return []
    out = []
    new = {k.name for k in r.kinds}
    if not r.uses and not r.reactions:
        out.append("possible is true but there are no uses or reactions.")
    for k in r.kinds:
        if k.name in KINDS:
            out.append(f"kind {k.name!r} already exists: use it, don't list it in kinds.")
        if not _category_exists(k.category):
            out.append(f"kind {k.name!r}: category {k.category!r} doesn't exist.")
    for d in r.uses:
        if not _kind_or_category(d.on, new):
            out.append(f"use {d.label!r}: {d.on!r} isn't a kind or category.")
        if d.if_holding and not _kind_or_category(d.if_holding, new):
            out.append(f"use {d.label!r}: if_holding {d.if_holding!r} isn't a kind or category.")
        u, xs = _use(d)
        out += xs
        out += from_nothing(d.blocks, d.on, f"use {d.label!r}")
        for b in d.blocks:
            if b.block in KIND_VALUES or (b.block == "finish" and b.value.strip()):
                if b.value.strip() not in KINDS and b.value.strip() not in new:
                    out.append(f"use {d.label!r}: {b.block} names {b.value!r}, which isn't a kind: add it to kinds.")
        for t in _targets(d.on):
            if any(x.label == d.label for x in KINDS[t].uses):
                out.append(f"use {d.label!r}: {t} already has a use with that label.")
                break
    for x in r.reactions:
        if not _kind_or_category(x.on, new):
            out.append(f"reaction {x.label!r}: {x.on!r} isn't a kind or category.")
        if bool(x.when_state) == bool(x.near):
            out.append(f"reaction {x.label!r}: give exactly one of when_state and near.")
        if x.near and not _kind_or_category(x.near, new):
            out.append(f"reaction {x.label!r}: near {x.near!r} isn't a kind or category.")
        if not x.blocks:
            out.append(f"reaction {x.label!r} has no blocks.")
        out += from_nothing(x.blocks, x.on, f"reaction {x.label!r}")
        for b in x.blocks:
            if b.on_held:
                out.append(f"reaction {x.label!r}: on_held isn't allowed in a reaction.")
            if b.block not in OBJECT_BLOCKS:
                out.append(f"reaction {x.label!r}: {b.block} isn't allowed in a reaction (only {sorted(OBJECT_BLOCKS)}).")
            e, err = _effect(b)
            out += [err] if err else []
            if b.block in KIND_VALUES and b.value.strip() not in KINDS and b.value.strip() not in new:
                out.append(f"reaction {x.label!r}: {b.block} names {b.value!r}, which isn't a kind: add it to kinds.")
    return out


def install(r: Rules) -> None:
    for k in r.kinds:
        KINDS[k.name] = catalog.resolve(Kind(category=k.category, portable=k.portable, on_top=k.portable, made_in_play=True))
        LEARNED.append(f"kind {k.name} ({k.category})")
    for d in r.uses:
        u, _ = _use(d)
        for t in _targets(d.on):
            k = KINDS[t]
            states = {e.state for e in u.effects if e.state} | ({u.if_state} if u.if_state else set())
            if k.states:
                k.states += [s for s in states if s not in k.states]
            k.uses.append(u)
        LEARNED.append(f"use on {d.on}: {d.label} = {[e.model_dump(exclude_none=True) for e in u.effects]}"
                       + (f" if_holding {d.if_holding}" if d.if_holding else "") + (f" if_state {d.if_state}" if d.if_state else ""))
    for x in r.reactions:
        REACTIONS.append(Reaction(label=x.label, on=x.on, when_state=x.when_state, near=x.near, near_state=x.near_state,
                                  radius=max(0, x.radius), effects=[_effect(b)[0] for b in x.blocks]))
        LEARNED.append(f"reaction on {x.on}: {x.label} ({'when ' + x.when_state if x.when_state else 'near ' + x.near + (' ' + x.near_state if x.near_state else '') + f' within {x.radius}'}) = "
                       f"{[b.block + ':' + b.value for b in x.blocks]}")


def write_rules(backend: str, w: World, words: str, why_not: str, asked: list[str]) -> tuple[Rules, list[str]]:
    kinds = "; ".join(f"{k} ({v.category})" for k, v in sorted(KINDS.items()))
    cats = ", ".join(sorted(catalog.load().categories))
    reacts = "; ".join(r.label for r in REACTIONS) or "(none)"
    prompt = (place_description(w) + f"\n\nKINDS: {kinds}\nCATEGORIES: {cats}\nREACTIONS THERE ALREADY: {reacts}"
              + f'\n\nTHE PLAYER ASKED: "{words}"'
              + (f"\nTHE PLANNER SAID IT CAN'T: {why_not}" if why_not else "")
              + ("\nTHE PLANNER ASKED FOR USES NOBODY HAS WRITTEN (object or kind: what the step does):\n"
                 + "\n".join(f"- {a}" for a in asked) if asked else ""))
    return llm.ask_checked(backend, WRITER_SYSTEM, prompt, Rules, check_rules, effort="medium")


def _pos(w: World, f: Furniture) -> tuple[int, int, int, int]:
    if f.held_by:
        c = w.char(f.held_by)
        return c.pos[0], c.pos[1], 1, 1
    if f.inside:
        box = next((x for x in w.room.furniture + w.things if x.id == f.inside), None)
        return _pos(w, box) if box else (f.x, f.y, 1, 1)
    return f.x, f.y, max(1, f.w), max(1, f.h)


def _gap(a, b) -> int:
    dx = max(b[0] - (a[0] + a[2] - 1), a[0] - (b[0] + b[2] - 1), 0)
    dy = max(b[1] - (a[1] + a[3] - 1), a[1] - (b[1] + b[3] - 1), 0)
    return max(dx, dy)


def _is(f: Furniture, what: str) -> bool:
    return f.kind == what or in_category(f.kind, what)


def react(w: World, who) -> str:
    """Run every reaction that now applies, once each, until nothing more happens (a chain stops at 4 rounds)."""
    fired = _fired.setdefault(id(w), set())
    done: list[str] = []
    for _ in range(4):
        new = False
        objs = [f for f in w.room.furniture + w.things if f.kind not in SKIP]
        for r in REACTIONS:
            for f in [o for o in objs if _is(o, r.on)]:
                if f not in w.room.furniture and f not in w.things:
                    continue  # gone in this round
                if r.when_state:
                    key = (r.label, f.id)
                    hit = uses.state_of(f) == r.when_state
                else:
                    g = next((o for o in objs if o is not f and _is(o, r.near) and (not r.near_state or uses.state_of(o) == r.near_state)
                              and (o in w.room.furniture or o in w.things) and _gap(_pos(w, f), _pos(w, o)) <= r.radius), None)
                    key, hit = (r.label, f.id, g.id if g else ""), g is not None
                if not hit or key in fired:
                    continue
                fired.add(key)
                before = len(done)
                for e in r.effects:
                    uses._effect(w, who, f, e, "", None, done)
                if len(done) > before:
                    new = True
                    log(w, "event", f"{r.label}: " + "; ".join(done[before:]))
        if not new:
            break
    return "; ".join(done)


_apply = uses.apply


def _apply_then_react(w, who, found, r="", clock=False):
    out = _apply(w, who, found, r, clock)
    more = react(w, who) if REACTIONS else ""
    return "; ".join(x for x in (out, more) if x)


def reactions_on() -> None:
    uses.apply = _apply_then_react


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
