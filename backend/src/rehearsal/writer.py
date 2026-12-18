"""Uses, kinds and reactions written during play (docs/FREEDOM.md, layers 2 and 3).

When a plan has a step no use does ("new:plant16:water it with the water in hand"), a model writes the missing use
from blocks (catalog.Effect), with any new kind it needs and any reaction it sets off. It's checked like everything
the model hands in (CLAUDE.md, "Reject, don't patch"): wrong answers go back with the reason. What passes is saved
(catalog.save_played) and works for everyone from then on; the planner then plans again with it.

REHEARSAL_WRITER=off turns it off: a step no use does then just doesn't happen (and says so).
"""
import logging
import os
from typing import Literal

from pydantic import BaseModel, ValidationError

from rehearsal import catalog, llm
from rehearsal.catalog import KINDS, REACTION_BLOCKS, Effect, Noise, Reaction, Use, in_category
from rehearsal.state import World

log_ = logging.getLogger("rehearsal")
ON = os.environ.get("REHEARSAL_WRITER", "on") != "off"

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
KIND_VALUES = {"add", "becomes", "make", "take_out"}
USED_UP = {"finish", "becomes", "gone", "remove"}  # blocks that use up or change something that exists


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
    label: str  # in plain words: "wet electronics short out"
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
    existing: list[str]  # uses already there that do a step, as "<kind>: <label>" (then no new use for that step)


SYSTEM = """You extend the physics of a life sim. Someone wants to do something that no use the game has can do.
Everything that changes in the world happens through USES on objects; a use is a list of BLOCKS the engine runs.
You may add uses, kinds and reactions; then the game's planner plans their words again with them.

BLOCKS (each has one value, as a string):
""" + "\n".join(f"- {k}: {v}" for k, v in BLOCKS.items()) + """

A USE belongs to a kind ("orange") or a category ("consumable/drink"): every kind in it gets the use, so write it
where it's true in general, not for one object. The label is a short action, "{the}" stands for the object:
"Peel {the}". A use usually starts with a `go` "here" (walk to it) unless it's done to something in hand. Use
if_holding for what must be in hand (a kind like "lighter", or a category like "consumable/drink"); then "{held}"
in the label names it. A use done to the object you hold has no `go`.
A use changes two objects with `on_held`: a block with on_held true acts on the thing in hand (the one if_holding
names), not the object the use is on. "Pour {held} on {the}" on electronics, if_holding "consumable/drink": go
here; state "wet" (the TV); finish "" with on_held (the drink is used up).
A state is something the game acts on: a use only offered in it, a reaction that fires on it, a sound it makes
("on", "broken", "wet", "lit"). Use one when the thing stays what it is but behaves differently; use `becomes`
when it turns into something else (an orange into a peeled orange). How a thing only looks or is ("half drunk",
"pushed aside", "watered") is not a use at all: the planner writes that as a condition, so answer possible=false
with why_not "a condition: <the words>".
Every kind you name in add / becomes / make / take_out / finish must exist, or be in `kinds`.
Nothing comes from nothing: a use that makes a new object (add, make) also uses up or changes what it's made from
(paper `finish` on_held, then `add` "note"), unless the object already produces that kind (a sink gives water).
If nothing here could make it, the action isn't possible. Something they WILL HOLD BY THEN counts as there: if it
isn't a kind yet, add it to `kinds` (portable) and put the use on it ("Write a note on {the}" on "scrap of paper",
`becomes` "note").

A REACTION is what happens by itself, without anyone choosing it: "wet electronics short out". It belongs to a
category or kind (`on`) and fires either when one of them is in a state (`when_state`), or when one of them is
within `radius` tiles of something of a kind or category (`near`, optionally only in `near_state`). Its blocks
happen to the one that reacts, and may only be: state, becomes, add, remove, gone, noise, finish. Reactions run
after every use, for everyone, forever, so write them general and true. Only write reactions this action really
sets off and that aren't there already.

If a use that does a step is already there (USES THEY HAVE), put it in `existing` as "<kind>: <label>" and
don't write it again.

Answer possible=false (with why_not) when the action changes nothing in the world (waving, juggling), or when it
can't be done with these blocks: then also say in `missing_block` what the engine would need. Don't add a use
whose blocks claim less or more than the words."""


def _category_exists(c: str) -> bool:
    return c in catalog.CATEGORIES or any(in_category(k, c) for k in KINDS)


def _kind_or_category(x: str, new: set[str]) -> bool:
    return x in KINDS or x in new or _category_exists(x)


def _targets(on: str) -> list[str]:
    return [k for k in KINDS if k == on or in_category(k, on)]


def effect(b: BlockDraft) -> tuple[Effect | None, str]:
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


def use(d: UseDraft) -> tuple[Use | None, list[str]]:
    effects, out = [], []
    for b in d.blocks:
        e, x = effect(b)
        out += [x] if x else []
        effects += [e] if e else []
    if out:
        return None, out
    try:
        return Use(label=d.label, for_each_person=d.for_each_person, if_state=d.if_state, if_holding=d.if_holding,
                   effects=effects), []
    except ValidationError as e:
        return None, [f"use {d.label!r}: {e.errors()[0]['msg']}"]


def makers(kind: str) -> set[str]:
    """What this kind already produces in the catalog (a sink: water): any of its uses with `make`."""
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


IDLE = {"go", "wait", "noise"}  # blocks that change nothing that lasts


def read_states(on: str, r: Rules | None = None) -> set[str]:
    """States of these kinds that something reads: a use offered only in it, a state rule or look for it, a reaction
    that fires on it, or a state the kind had before play. Uses and reactions in `r` (being written) count."""
    out: set[str] = set()
    for t in _targets(on) or [on]:
        k = KINDS.get(t)
        if k:
            raw = catalog.RAW.get(t)
            out |= set(catalog.resolve(raw).states if raw else [])
            out |= set(k.state_rules) | (set(k.look) if isinstance(k.look, dict) else set())
            out |= {u.if_state for u in k.uses if u.if_state}
        reactions = [(x.on, x.when_state, x.near, x.near_state) for x in catalog.REACTIONS] + [
            (x.on, x.when_state, x.near, x.near_state) for x in (r.reactions if r else [])]
        for r_on, when, near, near_state in reactions:
            if t == r_on or in_category(t, r_on):
                out.add(when)
            if near and (t == near or in_category(t, near)):
                out.add(near_state)
    out |= {d.if_state for d in (r.uses if r else []) if d.if_state}
    return out - {""}


def does_nothing(d: UseDraft, r: Rules) -> str:
    """Why this use changes nothing the game acts on, or "" if it does. Only going, waiting, noise, and states
    nothing reads: that's a condition (the planner's), not a use."""
    if any(b.block not in IDLE and not (b.block == "state" and not b.on_held) for b in d.blocks):
        return ""
    states = [b.value.strip() for b in d.blocks if b.block == "state"]
    if not states:
        return "only " + ", ".join(sorted({b.block for b in d.blocks}))
    read = read_states(d.on, r)
    return "" if any(x in read for x in states) else "a state nothing reads: " + ", ".join(repr(x) for x in states)


def _lasting(effects: list[Effect]) -> list[str]:
    """What a use's effects change, as comparable text: going, waiting and noise left out."""
    return sorted(e.model_dump_json(exclude_none=True, exclude={"go", "wait", "noise"}) for e in effects
                  if e.model_dump(exclude_none=True, exclude={"go", "wait", "noise"}))


def same_as(d: UseDraft) -> str:
    """A use the kind already has that changes the same things (whatever state it's offered in): "Drink the rest of
    {the}" (finish, empty bottle) is beer's "Drink {the}" again. Its label, or ""."""
    u = use(d)[0]
    mine = _lasting(u.effects) if u else []
    if not mine:
        return ""
    for t in _targets(d.on):
        for x in KINDS[t].uses:
            if x.label != d.label and x.if_holding == d.if_holding and _lasting(x.effects) == mine:
                return f"{t}: {x.label}"
    return ""


def problems(r: Rules) -> list[str]:
    """What's wrong with the writer's answer, for it to fix."""
    if not r.possible:
        return []
    out = []
    new = {k.name for k in r.kinds}
    if not r.uses and not r.reactions and not r.existing:
        out.append("possible is true but there are no uses, reactions or existing uses.")
    for x in r.existing:
        kind, _, label = x.partition(":")
        k = KINDS.get(kind.strip())
        if not k or all(u.label != label.strip() for u in k.uses):
            out.append(f"existing {x!r}: write it as \"<kind>: <label>\", copying a use listed under USES THEY HAVE.")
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
        out += use(d)[1]
        out += from_nothing(d.blocks, d.on, f"use {d.label!r}")
        again = same_as(d)
        if again:
            out.append(f"use {d.label!r} changes the same things as {again!r}, which there is already: use that one, "
                       "and don't write this use.")
        idle = does_nothing(d, r)
        if idle:
            out.append(f"use {d.label!r} changes nothing the game acts on ({idle}). If that's all it does, it's a "
                       "condition, not a use: answer possible=false with why_not \"a condition: <the words>\". "
                       "Or make the state one that a use or reaction here reads.")
        for b in d.blocks:
            if (b.block in KIND_VALUES or (b.block == "finish" and b.value.strip())) and b.value.strip() not in {*KINDS, *new}:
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
            if b.block not in REACTION_BLOCKS:
                out.append(f"reaction {x.label!r}: {b.block} isn't allowed in a reaction (only {sorted(REACTION_BLOCKS)}).")
            err = effect(b)[1]
            out += [err] if err else []
            if b.block in KIND_VALUES and b.value.strip() not in {*KINDS, *new}:
                out.append(f"reaction {x.label!r}: {b.block} names {b.value!r}, which isn't a kind: add it to kinds.")
    return out


def save(r: Rules) -> list[str]:
    """Add an answer that passed to the catalog, kept for later games. Returns what was added, in words."""
    objects = {k.name: {"category": k.category, "portable": k.portable, "on_top": k.portable, "made_in_play": True}
               for k in r.kinds}
    uses_ = [(d.on, use(d)[0]) for d in r.uses]
    reactions = [Reaction(label=x.label, on=x.on, when_state=x.when_state, near=x.near, near_state=x.near_state,
                          radius=max(0, x.radius), effects=[effect(b)[0] for b in x.blocks]) for x in r.reactions]
    catalog.save_played(objects, uses_, reactions)
    return ([f"kind {n} ({k['category']})" for n, k in objects.items()] + [f"use on {on}: {u.label}" for on, u in uses_]
            + [f"reaction on {x.on}: {x.label}" for x in reactions])


def newly_read(r: Rules) -> list[tuple[str, str]]:
    """(kind or category, state) pairs this answer gives a reader: a use offered only in that state, a reaction that
    fires on it."""
    out = [(d.on, d.if_state) for d in r.uses if d.if_state]
    out += [(x.on, x.when_state) for x in r.reactions if x.when_state]
    out += [(x.near, x.near_state) for x in r.reactions if x.near and x.near_state]
    return out


def move_conditions(backend: str, w: World, pairs: list[tuple[str, str]]) -> list[str]:
    """A rule now reads a state ("Reheat {the}" only when "cold"): objects whose condition means that state
    ("gone cold", "lukewarm now") get the state, and their condition is cleared. A small model decides by meaning
    (pick.pick), never by comparing words. Returns what moved, in words."""
    from rehearsal import pick, things
    from rehearsal.uses import state_of
    moved = []
    for f in [*w.room.furniture, *w.things]:
        if not f.condition or f.condition == "gone":
            continue
        options = {st: "" for on, st in pairs if (f.kind == on or in_category(f.kind, on)) and st != state_of(f)}
        if not options:
            continue
        what = f.label or f.kind
        st = pick.pick(f"A {what} is described in these words. Which of its states is it in, if any? Answer none "
                       "unless the words clearly mean that state.", f.condition, options, backend)
        if st:
            moved.append(f"{f.id} ({f.condition}) is now {st}")
            f.state, f.condition = st, ""
    if moved:
        things.refresh(w)
        log_.warning("conditions moved into states: %s", "; ".join(moved))
    return moved


def _uses_of_named(asked: list[str]) -> str:
    """The uses the kinds a step names already have (the paper someone will take out): so the writer can point to
    one instead of writing it again."""
    from rehearsal.things import bare
    names = {bare(a.partition(":")[0]) for a in asked}
    return "; ".join(f"{k}: {u.label}" for k, v in KINDS.items() if bare(k) in names for u in v.uses)


def write(backend: str, w: World, words: list[str], asked: list[str], holding: list[str] = ()) -> tuple[list[str], str]:
    """Ask for the uses (and kinds, reactions) these steps need. `words`: what each person wanted, `asked`: the
    planner's "<object or kind>: <what>" requests. Saves what passes. Returns what was added, and why not if the
    model said it can't be a use ("a condition: half drunk"), for the planner to hear."""
    from rehearsal.actions import place_description
    if not ON or backend == "mock" or not asked:
        return [], ""
    kinds = "; ".join(f"{k} ({v.category})" for k, v in sorted(KINDS.items()))
    prompt = (place_description(w) + f"\n\nKINDS: {kinds}\nCATEGORIES: {', '.join(sorted(catalog.CATEGORIES))}"
              f"\nREACTIONS THERE ALREADY: {'; '.join(x.label for x in catalog.REACTIONS) or '(none)'}"
              "\n\nWHAT THEY WANTED:\n" + "\n".join(f"- {x}" for x in words)
              + "\nTHE STEPS NO USE DOES YET (object or kind: what the step does):\n" + "\n".join(f"- {a}" for a in asked)
              + ("\nTHEY WILL HOLD BY THEN (taken out in an earlier step, so not on the map yet; checked as plausible):\n"
                 + "\n".join(f"- {h}" for h in holding) if holding else "")
              + (f"\nUSES THEY HAVE: {_uses_of_named(asked)}" if _uses_of_named(asked) else ""))
    r, left = llm.ask_checked(backend, SYSTEM, prompt, Rules, problems, effort="medium")
    if left:
        log_.warning("writer gave up: %s", "; ".join(left))
        return [], ""
    if not r.possible:
        log_.info("writer: not possible: %s %s", r.why_not, f"(needs a block: {r.missing_block})" if r.missing_block else "")
        return [], r.why_not or "not possible"
    added = save(r) + [f"existing: {x}" for x in r.existing]
    added += move_conditions(backend, w, newly_read(r))
    log_.warning("writer added: %s", "; ".join(added))
    return added, ""
