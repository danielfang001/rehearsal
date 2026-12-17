"""Objects in people's hands and inside other objects (docs/OBJECTS.md).

An apple in Grandma's hand is a real object, like the fruit bowl it came from: a kind in the catalog, uses,
a state, and a condition (free words: "half-eaten"). Objects on the map are in World.room.furniture; objects in
someone's hands (`held_by`) or inside another object (`inside`) are in World.things, so nothing that draws or walks
the map has to skip them. Every change to what someone holds goes through this module, which keeps
Character.holding (the words: "an apple (half-eaten)") up to date.
"""

import logging
import re

from rehearsal.state import Character, Furniture, World

HANDS = 2  # things one person can hold; taking a third puts the oldest down first
GONE = {"gone", "finished", "used up", "eaten", "drunk"}


def bare(s: str) -> str:
    return re.sub(r"^(a|an|the|some|my|your|her|his|their)\s+", "", s.strip().lower())


def name(t: Furniture) -> str:
    """"an apple", "a coffee", "Sam's lighter"."""
    n = t.label or t.kind
    if n[:1].isupper() or "'s " in n or re.match(r"(a|an|the|some)\s", n):
        return n
    return ("an " if n[:1].lower() in "aeiou" else "a ") + n


def describe(t: Furniture) -> str:
    return name(t) + (f" ({t.condition})" if t.condition else "")


def held(w: World, c: Character) -> list[Furniture]:
    return [t for t in w.things if t.held_by == c.id]


def refresh(w: World) -> None:
    """What each person holds, in words, with its state and condition: "a beer (half full)". It's what they and
    anyone who sees them know about it (perception.perceive)."""
    from rehearsal.uses import state_of
    for c in w.characters:
        c.holding = [name(t) + (f" ({', '.join(x for x in (state_of(t), t.condition) if x)})" if state_of(t) or t.condition else "")
                     for t in held(w, c)]


def find(w: World, fid: str) -> Furniture | None:
    return next((f for f in [*w.room.furniture, *w.things] if f.id == fid), None)


def find_held(w: World, c: Character, thing: str) -> Furniture | None:
    """What they hold that's this thing: by id, or loosely by name ("the fruit" finds "an apple" only if it's
    the one thing they hold)."""
    hs = held(w, c)
    t = bare(thing)
    for h in hs:
        if h.id == thing.strip() or bare(name(h)) == t or bare(h.kind) == t:
            return h
    for h in hs:
        if t and (t in bare(name(h)) or bare(name(h)) in t):
            return h
    return hs[0] if len(hs) == 1 and t else None


def _new_id(w: World, base: str) -> str:
    base = re.sub(r"[^a-z0-9]+", "_", bare(base)).strip("_") or "thing"
    used = {f.id for f in [*w.room.furniture, *w.things]}
    n = 1
    while f"{base}_{n}" in used:
        n += 1
    return f"{base}_{n}"


def kind_for(what: str) -> tuple[str, str]:
    """The catalog kind for a thing named in words, and a label if the kind doesn't say it all:
    "a coffee" -> ("coffee", "") if the catalog has coffee, else ("thing", "coffee")."""
    from rehearsal import catalog
    b = bare(what)
    for k, v in catalog.KINDS.items():
        if bare(k) == b or b in (bare(a) for a in v.aliases):
            return k, ""
    label = re.sub(r"^(a|an|some)\s+", "", what.strip())
    # otherwise a small model says which carried kind it is, by meaning ("Dad's lighter" is a lighter, "a pint" a
    # beer, "a coffee machine" none of them), keeping the words as its label. Nothing fits: a plain "thing" the
    # drawer can make a kind for (drawer.py)
    from rehearsal.pick import pick
    carried = {k: v.category for k, v in catalog.KINDS.items() if v.portable and k != "thing"}
    k = pick("A person is holding this. Which kind of carried thing is it? The kind is what the thing itself is, "
             "not what it holds or is used with.", what, carried)
    return (k, label) if k else ("thing", label)


def _free_hand(w: World, c: Character) -> None:
    hs = held(w, c)
    while len(hs) >= HANDS:
        put_down(w, c, hs.pop(0))


def make(w: World, c: Character, what: str) -> Furniture:
    """A new object in their hands: what a coffee machine makes, or text from an old save."""
    _free_hand(w, c)
    kind, label = kind_for(what)
    t = Furniture(id=_new_id(w, label or kind), kind=kind, label=label, x=c.pos[0], y=c.pos[1], held_by=c.id)
    w.things.append(t)
    refresh(w)
    return t


def take(w: World, c: Character, f: Furniture) -> None:
    """Pick it up: off the map (or out of its container) into their hands."""
    if f.held_by == c.id:
        return
    _free_hand(w, c)
    if f in w.room.furniture:
        w.room.furniture.remove(f)
        w.things.append(f)
    f.held_by, f.inside, f.carried_by = c.id, "", ""
    refresh(w)


def put_down(w: World, c: Character, t: Furniture, on: Furniture | None = None) -> None:
    """Out of their hands: onto `on` (a surface they're at), or the nearest free surface beside them, or the
    floor where they stand."""
    from rehearsal import catalog
    spot = None
    surfaces = [on] if on is not None else [f for f in w.room.furniture if catalog.KINDS.get(f.kind) and catalog.KINDS[f.kind].surface]
    taken = {(f.x, f.y) for f in w.room.furniture if catalog.KINDS.get(f.kind) and catalog.KINDS[f.kind].on_top}
    near = sorted((max(abs(x - c.pos[0]), abs(y - c.pos[1])), (x, y)) for s in surfaces for x, y in catalog.tiles(s)
                  if (x, y) not in taken)
    if near and (on is not None or near[0][0] <= 1):
        spot = near[0][1]
    t.x, t.y = spot or tuple(c.pos)
    t.held_by = t.inside = ""
    if t in w.things:
        w.things.remove(t)
    w.room.furniture.append(t)
    refresh(w)


def put_in(w: World, t: Furniture, container: Furniture) -> None:
    """Into a container (a bin, the dishwasher): off the map, inside it."""
    if t in w.room.furniture:
        w.room.furniture.remove(t)
    if t not in w.things:
        w.things.append(t)
    t.held_by, t.inside = "", container.id
    refresh(w)


def hand(w: World, giver: Character, t: Furniture, to: Character) -> bool:
    """Into someone else's hands, if they're within 2 tiles."""
    if max(abs(giver.pos[0] - to.pos[0]), abs(giver.pos[1] - to.pos[1])) > 2:
        return False
    _free_hand(w, to)
    t.held_by = to.id
    refresh(w)
    return True


def set_condition(w: World, t: Furniture, words: str) -> None:
    """The model's words for how it is now ("a few sips taken", "gone cold"). "gone" (eaten, drunk, used up) is
    only allowed when its kind's author gave it a finishing use: then it's finished as the first one would, leaving
    what that use leaves. Otherwise nothing changes (a sofa isn't "gone" because a scene says so)."""
    if bare(words).rstrip(".") in GONE:
        from rehearsal import catalog
        k = catalog.KINDS.get(t.kind)
        if t.kind == "thing" and t.label:
            finish(w, t, "")
        elif k and catalog.finishing(k):
            finish(w, t, catalog.leftover(catalog.finishing(k)[0]))
        else:
            logging.getLogger("rehearsal").warning("%s (%s) can't be finished: its kind has no use that finishes it", t.id, t.kind)
        return
    t.condition = words.strip()
    refresh(w)


def gone(w: World, t: Furniture) -> None:
    for lst in (w.things, w.room.furniture):
        if t in lst:
            lst.remove(t)
    for inner in [x for x in w.things if x.inside == t.id]:  # what was in it goes too
        gone(w, inner)
    refresh(w)


def finish(w: World, t: Furniture, leaves: str) -> bool:
    """The one way anything is finished, by one of its finishing uses (a scene's "gone" picks the first): a
    consumable becomes what that use `leaves` ("empty bottle"), or is gone if it leaves nothing (""). Something
    that isn't consumable can't be finished (a sofa): refused, so the log doesn't say it happened. Removing a thing
    for other reasons is gone()."""
    from rehearsal import catalog
    k = catalog.KINDS.get(t.kind)
    if t.kind == "thing" and t.label:  # a stand-in not drawn yet (drawer.py): its kind is unknown, so it just goes
        gone(w, t)
        return True
    if not k or not k.consumable:
        logging.getLogger("rehearsal").warning("can't finish %s (%s): not consumable", t.id, t.kind)
        return False
    if leaves and leaves in catalog.KINDS:
        become(w, t, leaves)
    else:
        gone(w, t)
    return True


def become(w: World, t: Furniture, kind: str) -> None:
    """It turns into another kind where it is: an apple into an apple core."""
    k, label = kind_for(kind)
    t.kind, t.label, t.condition, t.state = k, label, "", ""
    refresh(w)


def inside(w: World, box: Furniture) -> list[Furniture]:
    return [t for t in w.things if t.inside == box.id]


def contents(w: World, box: Furniture) -> str:
    """"3 apples, 2 bananas" ("" if empty)."""
    counts: dict[str, int] = {}
    for t in inside(w, box):
        n = t.label or t.kind
        counts[n] = counts.get(n, 0) + 1
    return ", ".join(f"{n} {k}{'s' if n > 1 and not k.endswith('s') else ''}" for k, n in counts.items())


def fill(w: World) -> None:
    """New containers get what's in a new one, once: the object's own `contains` if the scenario gives one (an
    empty bowl, one last apple), otherwise its kind's (a fruit bowl's fruit)."""
    from rehearsal import catalog
    for f in w.room.furniture:
        k = catalog.KINDS.get(f.kind)
        start = f.contains if f.contains is not None else (k.contains if k else None)
        if k and start and not f.filled:  # the kind's contents, or this one's (an oven with the turkey in it)
            for kind, n in (start or {}).items():
                for _ in range(max(0, min(n, 50))):
                    w.things.append(Furniture(id=_new_id(w, kind), kind=kind, x=f.x, y=f.y, inside=f.id))
            f.filled = True


def take_out(w: World, c: Character, box: Furniture, kind: str) -> Furniture | None:
    t = next((t for t in inside(w, box) if t.kind == kind or bare(t.label) == bare(kind)), None)
    if t:
        take(w, c, t)
    return t


def set_up(w: World) -> None:
    """Run on every world as it loads: containers get their contents (the cooler's beers), and people who hold
    words but no objects (a scenario's or the builder's `holding`: "a beer"; old saves) get real objects."""
    fill(w)
    for c in w.characters:
        if c.holding and not held(w, c):
            words, c.holding = list(c.holding), []
            for what in words[:HANDS]:
                make(w, c, what)


_gap_lock = __import__("threading").Lock()  # scenes run in parallel


def log_gap(w: World, entry: dict) -> None:
    """One line in the gap log (backend/gaps/gaps.jsonl), for problems the game finds by itself."""
    import json
    from datetime import datetime
    from rehearsal.draft import GAPS_DIR
    entry = {"at": datetime.now().isoformat(timespec="seconds"), "scenario": w.scenario_id, **entry}
    try:
        GAPS_DIR.mkdir(parents=True, exist_ok=True)
        with _gap_lock, open(GAPS_DIR / "gaps.jsonl", "a") as f:
            f.write(json.dumps(entry) + "\n")
    except OSError:
        pass
