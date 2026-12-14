"""Uses: what people can do with objects, from the catalog (docs/WORKSHOP.md).

A use is named "<object id>:<use label>" in action steps and scene beats ("tv12:Turn the TV on"). A use done for
someone adds "@<person id>" ("counter3:Make a coffee for {name}@priya"). Here: which uses an object has right
now, what one means as a walk, a door and minutes (`plan`), and the rest of its effects (`run`).
"""

import logging
from dataclasses import dataclass

from rehearsal.catalog import KINDS, Use, When, tile_kind, tiles
from rehearsal.catalog import state as catalog_state
from rehearsal.state import Character, Furniture, World

log_ = logging.getLogger("rehearsal")


def the(f: Furniture) -> str:
    """How to name an object in a sentence: "the fridge", "Sam's desk"."""
    label = f.label or f"the {f.kind}"
    return label if label.startswith(("the ", "a ", "an ", "your ")) or "'s " in label else f"the {label.lower()}"


def state_of(f: Furniture) -> str:
    return catalog_state(f)


def _applies(w: When | None, f: Furniture) -> bool:
    if not w:
        return True
    if w.label is not None and f.label != w.label:
        return False
    if w.label_ends is not None and not f.label.endswith(w.label_ends):
        return False
    if w.label_not is not None and f.label == w.label_not:
        return False
    if w.wide is not None and (f.w >= f.h) != w.wide:
        return False
    return True


def held(u: Use, who: Character | None) -> str:
    """What the person holds that this use needs ("" if it needs nothing, or they don't hold it)."""
    if not u.if_holding or not who:
        return ""
    if u.if_holding == "*":
        return who.holding[0] if who.holding else ""
    return u.if_holding if u.if_holding in who.holding else ""


def uses_of(f: Furniture, who: Character | None = None) -> list[Use]:
    """The uses this object has right now (by its label, shape and state). With `who`, only those they can do
    (uses that need something in hand need them to hold it); without, every use whatever anyone holds."""
    k = KINDS.get(f.kind)
    if not k:
        return []
    st = state_of(f)
    return [u for u in k.uses if _applies(u.when, f) and (not u.if_state or u.if_state == st)
            and (who is None or not u.if_holding or held(u, who))
            and (who is None or u.if_carried is None or (f.carried_by == who.id) == u.if_carried)]


def fill(text: str, f: Furniture, name: str = "", item: str = "") -> str:
    return text.replace("{the}", the(f)).replace("{name}", name).replace("{held}", item or "what you're holding")


@dataclass
class Plan:
    """One part of a use as one action step, in today's building blocks."""
    text: str  # no subject: "make a coffee"
    move_to: str
    door: str  # "<door id>:open" or ""
    minutes: float


def parts(u: Use) -> list[list]:
    """A use's effects cut at each walk: "go to the counter, wait, go to Priya, give" is two parts, one step each."""
    out: list[list] = [[]]
    for e in u.effects:
        if e.go and any(x.go for x in out[-1]):
            out.append([])
        out[-1].append(e)
    return out


def plans(f: Furniture, u: Use, here: str = "", person: tuple[str, str] | None = None, item: str = "") -> list[Plan]:
    """What doing this use means, one Plan per part. `here`: where to stand for "go here" (default: at the
    object). `person`: (id, name), for uses done for someone. `item`: what they hold, for {held}."""
    name = person[1] if person else ""
    out = []
    ps = parts(u)
    for n, part in enumerate(ps):
        move_to, door, minutes = "", "", 0.0
        for e in part:
            if e.go == "here":
                move_to = here or f"at:{f.id}"
            elif e.go == "seat":
                move_to = f"at:{f.id}"
            elif e.go == "person" and person:
                move_to = f"near:{person[0]}"
            if e.wait is not None:
                minutes += e.wait
            if e.door:
                door = f"{f.id}:{e.door}"
        say = u.say[n] if isinstance(u.say, list) else u.say
        text = say or u.label[:1].lower() + u.label[1:]
        out.append(Plan(text=fill(text, f, name, item).rstrip("…"), move_to=move_to, door=door, minutes=minutes or 0.05))
    return out


def plan(f: Furniture, u: Use, here: str = "", person: tuple[str, str] | None = None, item: str = "") -> Plan:
    """The whole use as one step: ends where the last part ends."""
    ps = plans(f, u, here, person, item)
    return Plan(text=fill(u.say if isinstance(u.say, str) and u.say else u.label[:1].lower() + u.label[1:],
                          f, person[1] if person else "", item).rstrip("…"),
                move_to=ps[-1].move_to, door=next((p.door for p in ps if p.door), ""), minutes=sum(p.minutes for p in ps))


def ref(f: Furniture, u: Use, person: str = "", part: int | None = None) -> str:
    """"tv12:Turn the TV on"; done for someone, "...@priya"; one part of a use with several walks, "...#2"."""
    return f"{f.id}:{u.label}" + (f"@{person}" if person else "") + (f"#{part}" if part else "")


def part_of(r: str) -> int | None:
    """Which part a reference names (1, 2...), or None for the whole use."""
    head, _, n = r.rpartition("#")
    return int(n) if head and n.isdigit() else None


def find(w: World, r: str) -> tuple[Furniture, Use, str] | None:
    """The object, use and person (or "") that a use reference names, if the use exists now."""
    if part_of(r):
        r = r.rpartition("#")[0]
    r, _, person = r.partition("@")
    fid, _, label = r.partition(":")
    f = next((x for x in w.room.furniture if x.id == fid), None)
    if not f:
        return None
    p = next((c for c in w.characters if c.id == person), None)
    names = {"", p.name} if p else {""}  # "Make a coffee for {name}" or, filled in, "Make a coffee for Marcus"
    u = next((u for u in uses_of(f) if u.label == label or any(fill(u.label, f, n) == label for n in names)), None)
    return (f, u, person) if u else None


def plan_of(w: World, r: str, who: Character | None = None) -> Plan | None:
    """The plan of the part a reference names; for the whole use, its first part (the rest: see rest_of)."""
    found = find(w, r)
    if not found:
        return None
    f, u, pid = found
    p = next((c for c in w.characters if c.id == pid), None)
    ps = plans(f, u, person=(p.id, p.name) if p else None, item=held(u, who))
    return ps[min(part_of(r) or 1, len(ps)) - 1]


def later_parts(w: World, r: str) -> list[tuple[Plan, str]]:
    """For a reference to a whole use with several walks: each later part's plan and its own reference."""
    found = find(w, r)
    if not found or part_of(r):
        return []
    f, u, pid = found
    p = next((c for c in w.characters if c.id == pid), None)
    ps = plans(f, u, person=(p.id, p.name) if p else None)
    return [(ps[n], f"{r}#{n + 1}") for n in range(1, len(ps))]


def run(w: World, who: Character, r: str) -> str:
    found = find(w, r)
    if not found:
        log_.warning("unknown use %r", r)
        return ""
    return apply(w, who, found, r)


def apply(w: World, who: Character, found: tuple[Furniture, Use, str], r: str = "", clock: bool = False) -> str:
    """Do a use's effects beyond walking and doors: states, holding, giving, objects, floors, covering a patch.
    `found` is from find(), looked up before the walk and any door changed. A reference to one part ("#2")
    does that part's effects; to a whole use with several walks, its first part. `clock`: move the game clock
    by the time a `cover` takes (your own actions; a scene's beats have their own times). Returns what changed."""
    f, u, pid = found
    ps = parts(u)
    effects = ps[min(part_of(r) or 1, len(ps)) - 1]
    item = held(u, who)
    if u.if_holding and not item:
        log_.warning("%s can't %r: not holding %s", who.id, r, u.if_holding)
        return ""
    other = next((c for c in w.characters if c.id == pid and c.status == "present"), None)
    done: list[str] = []
    for e in effects:
        if e.cover:
            n, secs = _cover(w, who, f, e.cover, item, other)
            if clock:
                w.clock += secs
            if n:
                done.append(f"{who.name} went over {n} tiles")
        else:
            _effect(w, who, f, e, item, other, done)
    return "; ".join(done)


def _effect(w: World, who: Character, f: Furniture, e, item: str, other: Character | None, done: list[str]) -> None:
    """One effect (not go, wait, door or cover: those are walks and time, done elsewhere)."""
    if e.state:
        f.state = e.state
        f.since = [e.state, w.clock]  # a state that ends by itself counts from now
        done.append(f"{the(f)} is {e.state}")
    if e.hold:
        who.holding.append(e.hold)
        done.append(f"{who.name} holds {e.hold}")
    if e.drop:
        thing = item if e.drop == "*" else e.drop
        if thing in who.holding:
            who.holding.remove(thing)
            done.append(f"{who.name} put down {thing}")
    if e.give and other:
        other.holding.append(e.give)
        done.append(f"{other.name} holds {e.give}")
    if e.add:
        spot = _beside(w, f)
        if spot:
            k = KINDS[e.add]
            n = sum(1 for x in w.room.furniture if x.kind == e.add)
            w.room.furniture.append(Furniture(id=f"{e.add.replace(' ', '_')}_{n + 1}", kind=e.add, x=spot[0], y=spot[1],
                                              w=k.size[0], h=k.size[1]))
            done.append(f"a new {e.add} by {the(f)}")
    if e.tile:
        t = (who.pos[0], who.pos[1])
        if not e.tile.only or tile_kind(w.room.cell(t).floor) == e.tile.only:
            if w.room.paint([t], floor=e.tile.to):
                done.append(f"the {e.tile.to} under {who.name}")
    if e.take_along is True:
        f.carried_by = who.id
        done.append(f"{who.name} takes {the(f)} along")
    elif e.take_along is False and f.carried_by:
        f.carried_by = ""
        done.append(f"{who.name} leaves {the(f)}")
    if e.noise:
        from rehearsal.engine import log
        from rehearsal.world_map import area_of, carries
        at = (f.x, f.y)
        line = log(w, "event", f"Sound: {e.noise.sound} (from the {area_of(w.room, at)})")
        line.witnesses = {c.id: "clear" for c in w.characters if c.status == "present"
                          and (c.id == who.id or carries(w, at, (c.pos[0], c.pos[1]), e.noise.reach))}
        done.append(f"{e.noise.sound}, heard by {len(line.witnesses)}")
    if e.remove and f in w.room.furniture:
        w.room.furniture.remove(f)
        done.append(f"{the(f)} is gone")


def patch(w: World, who: Character, f: Furniture, radius: int) -> list[tuple[int, int]]:
    """The tiles a `cover` walks: free tiles with the same area and floor kind as where the person stands,
    within `radius` of them, in rows that go back and forth (like mowing)."""
    from rehearsal.world_map import blocked
    start = (who.pos[0], who.pos[1])
    c0 = w.room.cell(start)
    kind = tile_kind(c0.floor)
    taken = blocked(w.room) | {t for g in w.room.furniture if g is not f and not g.carried_by for t in tiles(g)}
    out = []
    for n, y in enumerate(range(start[1] - radius, start[1] + radius + 1)):
        xs = range(start[0] - radius, start[0] + radius + 1)
        for x in (xs if n % 2 == 0 else reversed(xs)):
            c = w.room.cell((x, y))
            if (0 <= x < w.room.width and 0 <= y < w.room.height and (x, y) not in taken and c.area == c0.area
                    and not c.wall and tile_kind(c.floor) == kind):
                out.append((x, y))
    return out


def _cover(w: World, who: Character, f: Furniture, cover, item: str, other: Character | None) -> tuple[int, int]:
    """Walk over the patch, doing each_tile on every tile. Returns (tiles covered, seconds taken)."""
    from rehearsal.engine import walk
    secs, n = 0, 0
    for t in patch(w, who, f, cover.radius):
        if t != (who.pos[0], who.pos[1]):
            took = walk(w, who, f"tile:{t[0]},{t[1]}", keep_path=True)
            if (who.pos[0], who.pos[1]) != t:
                continue  # couldn't get there
            secs += took
        for e in cover.each_tile:
            _effect(w, who, f, e, item, other, [])
        secs += int(cover.minutes_per_tile * 60)
        n += 1
    return n, secs


def _beside(w: World, f: Furniture) -> tuple[int, int] | None:
    from rehearsal.world_map import blocked
    taken = blocked(w.room) | {t for g in w.room.furniture for t in tiles(g)} | {tuple(c.pos) for c in w.characters}
    for x, y in sorted(tiles(f)):
        for t in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
            if 0 <= t[0] < w.room.width and 0 <= t[1] < w.room.height and t not in taken:
                return t
    return None


def listing(w: World, things: list[Furniture]) -> str:
    """Objects, their state and what can be done with them, for a prompt:
    'tv12 (the TV, off): Turn the TV on'; uses for a person end in @<person id>."""
    out = []
    for f in things:
        us = [u for u in uses_of(f) if u.effects]
        if not us:
            continue
        st = state_of(f)
        names = [u.label + ("@<person id>" if u.for_each_person else "")
                 + (f" (if holding {'something' if u.if_holding == '*' else u.if_holding})" if u.if_holding else "")
                 + (" (if pushing or carrying it)" if u.if_carried else " (if not pushing or carrying it)" if u.if_carried is False else "")
                 for u in us]
        out.append(f"{f.id} ({the(f)}{', ' + st if st else ''}): " + " | ".join(names))
    return "; ".join(out)


def _match_held(c: Character, thing: str) -> str | None:
    """What they hold that's this thing, matched loosely ("the apple" finds "an apple"); holding one thing,
    that's the one."""
    import re
    bare = lambda s: re.sub(r"^(a|an|the|some|my|your|her|his|their)\s+", "", s.strip().lower())
    held = next((h for h in c.holding if bare(h) == bare(thing) or bare(thing) in bare(h) or bare(h) in bare(thing)), None)
    if held is None and len(c.holding) == 1:
        held = c.holding[0]
    return held


def let_go(c: Character, thing: str) -> str:
    """Something leaves their hands: eaten, drunk, put down, thrown away. Returns what, or "" if they held
    nothing like it."""
    held = _match_held(c, thing) if thing.strip() else None
    if held:
        c.holding.remove(held)
    return held or ""


def hand_over(w: World, giver: Character, spec: str) -> str:
    """Give something the giver holds to someone near them: spec "<thing>@<person id>" ("the apple@grandma").
    The thing is matched loosely ("the apple" finds "an apple"); holding one thing, that's the one. Returns what happened, or "" if it couldn't."""
    thing, _, to = spec.rpartition("@")
    other = next((c for c in w.characters if c.id == to.strip() and c.status == "present" and c.id != giver.id), None)
    held = _match_held(giver, thing)  # "the fruit" while holding only "an apple": the apple
    if not other or not held:
        return ""
    if max(abs(giver.pos[0] - other.pos[0]), abs(giver.pos[1] - other.pos[1])) > 2:
        return ""  # too far to hand it over
    giver.holding.remove(held)
    other.holding.append(held)
    return f"{other.name} holds {held}"
