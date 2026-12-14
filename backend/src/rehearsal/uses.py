"""Uses: what people can do with objects, from the catalog (docs/WORKSHOP.md).

A use is named "<object id>:<use label>" in action steps and scene beats ("tv12:Turn the TV on"). A use done for
someone adds "@<person id>" ("counter3:Make a coffee for {name}@priya"). Here: which uses an object has right
now, what one means as a walk, a door and minutes (`plan`), and the rest of its effects (`run`).
"""

import logging
from dataclasses import dataclass

from rehearsal.catalog import KINDS, Use, When, tiles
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
            and (who is None or not u.if_holding or held(u, who))]


def fill(text: str, f: Furniture, name: str = "", item: str = "") -> str:
    return text.replace("{the}", the(f)).replace("{name}", name).replace("{held}", item or "what you're holding")


@dataclass
class Plan:
    """A use as one action step, in today's building blocks."""
    text: str  # no subject: "make yourself a coffee"
    move_to: str
    door: str  # "<door id>:open" or ""
    minutes: float


def plan(f: Furniture, u: Use, here: str = "", person: tuple[str, str] | None = None, item: str = "") -> Plan:
    """What doing this use means. `here`: where to stand for "go here" (default: at the object).
    `person`: (id, name), for uses done for someone. `item`: what they hold, for {held}."""
    name = person[1] if person else ""
    move_to, door, minutes = "", "", 0.0
    for e in u.effects:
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
    text = u.say or u.label[:1].lower() + u.label[1:]
    return Plan(text=fill(text, f, name, item).rstrip("…"), move_to=move_to, door=door, minutes=minutes or 0.05)


def ref(f: Furniture, u: Use, person: str = "") -> str:
    return f"{f.id}:{u.label}" + (f"@{person}" if person else "")


def find(w: World, r: str) -> tuple[Furniture, Use, str] | None:
    """The object, use and person (or "") that a use reference names, if the use exists now."""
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
    found = find(w, r)
    if not found:
        return None
    f, u, pid = found
    p = next((c for c in w.characters if c.id == pid), None)
    return plan(f, u, person=(p.id, p.name) if p else None, item=held(u, who))


def run(w: World, who: Character, r: str) -> str:
    found = find(w, r)
    if not found:
        log_.warning("unknown use %r", r)
        return ""
    return apply(w, who, found, r)


def apply(w: World, who: Character, found: tuple[Furniture, Use, str], r: str = "") -> str:
    """Do a use's effects beyond walking and doors: states, holding, giving, adding and removing objects.
    `found` is from find(), looked up before the walk and any door changed. Returns what changed, or ""."""
    f, u, pid = found
    item = held(u, who)
    if u.if_holding and not item:
        log_.warning("%s can't %r: not holding %s", who.id, r, u.if_holding)
        return ""
    other = next((c for c in w.characters if c.id == pid and c.status == "present"), None)
    done = []
    for e in u.effects:
        if e.state:
            f.state = e.state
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
        if e.remove and f in w.room.furniture:
            w.room.furniture.remove(f)
            done.append(f"{the(f)} is gone")
    return "; ".join(done)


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
                 + (f" (if holding {'something' if u.if_holding == '*' else u.if_holding})" if u.if_holding else "") for u in us]
        out.append(f"{f.id} ({the(f)}{', ' + st if st else ''}): " + " | ".join(names))
    return "; ".join(out)
