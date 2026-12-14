"""Uses: what people can do with objects, from the catalog (docs/WORKSHOP.md).

A use is named "<object id>:<use label>" in action steps and scene beats ("fridge:Get something from {the}").
Here: which uses an object has right now, and what one means in today's building blocks (where to go, a door to
open or close, how many minutes).
"""

from dataclasses import dataclass

from rehearsal.catalog import KINDS, Use, When
from rehearsal.catalog import state as catalog_state
from rehearsal.state import Furniture, World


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


def uses_of(f: Furniture) -> list[Use]:
    """The uses this object has right now (by its label, shape and state)."""
    k = KINDS.get(f.kind)
    if not k:
        return []
    st = state_of(f)
    return [u for u in k.uses if _applies(u.when, f) and (not u.if_state or u.if_state == st)]


def fill(text: str, f: Furniture, name: str = "") -> str:
    return text.replace("{the}", the(f)).replace("{name}", name)


@dataclass
class Plan:
    """A use as one action step, in today's building blocks."""
    text: str  # no subject: "make yourself a coffee"
    move_to: str
    door: str  # "<door id>:open" or ""
    minutes: float


def plan(f: Furniture, u: Use, here: str = "", person: tuple[str, str] | None = None) -> Plan:
    """What doing this use means. `here`: where to stand for "go here" (default: at the object).
    `person`: (id, name), for uses done for someone."""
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
    return Plan(text=fill(text, f, name).rstrip("…"), move_to=move_to, door=door, minutes=minutes or 0.05)


def find(w: World, ref: str) -> tuple[Furniture, Use] | None:
    """The object and use a "<object id>:<use label>" names, if it exists and can be used now."""
    fid, _, label = ref.partition(":")
    f = next((x for x in w.room.furniture if x.id == fid), None)
    if not f:
        return None
    u = next((u for u in uses_of(f) if u.label == label or fill(u.label, f) == label), None)
    return (f, u) if u else None


def listing(w: World, things: list[Furniture]) -> str:
    """Objects and what can be done with them, for a prompt: 'fridge (the fridge): Get something from {the}'."""
    out = []
    for f in things:
        us = [u for u in uses_of(f) if u.effects and not u.for_each_person]
        if us:
            out.append(f"{f.id} ({the(f)}): " + " | ".join(u.label for u in us))
    return "; ".join(out)
