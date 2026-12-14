"""The catalog: every kind of object the game knows, as data (docs/WORKSHOP.md).

backend/catalog/base.json holds the built-in kinds. Each entry says how the object looks (shapes, see below), how
big it is by default, whether it blocks walking or sight, whether you can sit on it, and other names people use
for it ("couch" is a sofa). Everything else reads it from here: walking, sight, the builder, the map picture and
the map in the browser (GET /api/catalog).

A look is a list of shapes, drawn in order: rect, rrect (rounded), ellipse (centre x, y, width, height), circle
(centre x, y, radius) or line. Each number can be a formula: w and h are the object's size in pixels, fw and fh in
tiles, T is one tile in pixels, i counts a repeat. `when` draws a shape only for some objects: by label
(`label`, `label_ends`, `label_not`) or by shape (`wide`: wider than tall).
"""

import ast
import json
from pathlib import Path

from typing import Literal

from pydantic import BaseModel, model_validator

FILE = Path(__file__).resolve().parents[2] / "catalog" / "base.json"

Num = float | str  # a number, or a formula like "w-4"
NAMES = {"w", "h", "fw", "fh", "T", "i"}
_OPS = (ast.Expression, ast.BinOp, ast.UnaryOp, ast.Add, ast.Sub, ast.Mult, ast.Div, ast.Mod, ast.USub, ast.UAdd,
        ast.Constant, ast.Name, ast.Load, ast.Call)


def check_formula(f: Num) -> None:
    """A formula may use only numbers, the names above, + - * / %, brackets and floor()."""
    if not isinstance(f, str):
        return
    try:
        tree = ast.parse(f, mode="eval")
    except SyntaxError:
        raise ValueError(f"can't read the formula {f!r}")
    for n in ast.walk(tree):
        if not isinstance(n, _OPS):
            raise ValueError(f"formula {f!r}: only numbers, {', '.join(sorted(NAMES))}, + - * / %, brackets and floor()")
        if isinstance(n, ast.Name) and n.id not in NAMES | {"floor"}:
            raise ValueError(f"formula {f!r}: unknown name {n.id!r}")
        if isinstance(n, ast.Call) and not (isinstance(n.func, ast.Name) and n.func.id == "floor" and len(n.args) == 1):
            raise ValueError(f"formula {f!r}: the only function is floor(x)")
        if isinstance(n, ast.Constant) and not isinstance(n.value, (int, float)):
            raise ValueError(f"formula {f!r}: only numbers")


class When(BaseModel):
    label: str | None = None  # the label is exactly this
    label_ends: str | None = None
    label_not: str | None = None
    wide: bool | None = None  # wider than tall (True) or not (False)
    wall: Literal["flat", "upright"] | None = None  # objects in a wall: the wall runs left-right (flat) or up-down


SHAPES = {"rect": 4, "rrect": 4, "ellipse": 4, "circle": 3, "line": 4}


class Shape(BaseModel):
    rect: list[Num] | None = None
    rrect: list[Num] | None = None
    ellipse: list[Num] | None = None
    circle: list[Num] | None = None
    line: list[Num] | None = None
    r: float = 0  # corner radius, for rrect
    fill: str = ""  # hex colour
    stroke: str = ""  # hex colour of the outline (or of the line)
    width: float = 1  # outline width
    alpha: float = 1
    when: When | None = None
    repeat: Num | None = None  # draw this many times, with i = 0, 1, 2...
    colors: list[str] = []  # with repeat: colour i is colors[i % len]

    @model_validator(mode="after")
    def _one_shape(self):
        kinds = [k for k in SHAPES if getattr(self, k) is not None]
        if len(kinds) != 1:
            raise ValueError(f"a shape is exactly one of {', '.join(SHAPES)}")
        nums = getattr(self, kinds[0])
        if len(nums) != SHAPES[kinds[0]]:
            raise ValueError(f"{kinds[0]} takes {SHAPES[kinds[0]]} numbers")
        for n in [*nums, *([self.repeat] if self.repeat is not None else [])]:
            check_formula(n)
        if kinds[0] == "line" and not self.stroke:
            raise ValueError("a line needs a stroke colour")
        if kinds[0] != "line" and not (self.fill or self.stroke or self.colors):  # fill "floor": the floor beside it
            raise ValueError("a shape needs a fill, a stroke or colors")
        return self


class StateRule(BaseModel):
    """How an object behaves in one state. Unset = as the kind says."""
    solid: bool | None = None
    see_through: bool | None = None
    blocks_sound: bool | None = None


class Effect(BaseModel):
    """One building block. Exactly one field is set. (docs/WORKSHOP.md lists the blocks still to come.)"""
    go: Literal["here", "seat", "person"] | None = None  # walk to the object, onto it (a seat), or to the person
    wait: float | None = None  # take this many minutes
    door: Literal["open", "closed"] | None = None  # open or close the object (doors)
    state: str | None = None  # put the object in this state ("on")
    hold: str | None = None  # the person now holds this ("a coffee")
    drop: str | None = None  # they stop holding it; "*" = the thing they hold
    give: str | None = None  # the person the use is for now holds this (with for_each_person)
    add: str | None = None  # put a new object of this kind beside this one
    remove: bool | None = None  # take this object off the map

    @model_validator(mode="after")
    def _one(self):
        if len(self.model_dump(exclude_none=True)) != 1:
            raise ValueError("an effect is exactly one of: " + ", ".join(Effect.model_fields))
        return self


class Use(BaseModel):
    """Something you can do with an object: an item in its right-click menu, and an action people can take."""
    label: str  # the menu text; {the} is the object ("the fridge"), {name} a person (with for_each_person)
    say: str | list[str] = ""  # how a step reads ("make a coffee and bring it to {name}"); a list: one per walk
    for_each_person: bool = False  # one menu item per person here: "Make a coffee for Priya"
    when: When | None = None  # only for objects with this label or shape
    if_state: str = ""  # only when the object is in this state
    if_holding: str = ""  # only when the person holds this; "*" = anything. {held} in the label is the thing
    prefill: str = ""  # instead of effects: put this text in the Do box, for the player to finish
    effects: list[Effect] = []

    @model_validator(mode="after")
    def _does_something(self):
        if not self.effects and not self.prefill:
            raise ValueError(f"use {self.label!r}: needs effects or a prefill")
        if any(e.go == "person" or e.give for e in self.effects) and not self.for_each_person:
            raise ValueError(f"use {self.label!r}: go person and give need for_each_person")
        walks = max(1, sum(1 for e in self.effects if e.go))
        if isinstance(self.say, list) and len(self.say) != walks:
            raise ValueError(f"use {self.label!r}: `say` has {len(self.say)} parts but the use has {walks} walks")
        if any(e.drop == "*" for e in self.effects) and not self.if_holding:
            raise ValueError(f"use {self.label!r}: drop * needs if_holding")
        return self


class Kind(BaseModel):
    aliases: list[str] = []  # other names for it: "couch" for a sofa
    size: tuple[int, int] = (1, 1)  # default size in tiles
    letter: str = ""  # on the builder's text map
    solid: bool = False  # people can't walk through it
    seat: bool = False  # people can end a walk on it and sit
    see_through: bool = False  # it doesn't block sight
    color: str = "#8a6a4a"  # one colour for it: the builder's picture and the palette chip
    default_state: str = ""  # the state of one with no state set (doors: "open")
    states: list[str] = []  # the states it can be in
    state_rules: dict[str, StateRule] = {}  # how a state changes its behaviour: a closed door is solid
    blocks_sound: bool = False
    in_wall: bool = False  # it stands in a wall, in place of wall tiles: doors, gates. Every tile is a doorway.
    look: list[Shape] | dict[str, list[Shape]] = []  # one look, or one per state
    uses: list[Use] = []

    @model_validator(mode="after")
    def _states_known(self):
        named = set(self.state_rules) | (set(self.look) if isinstance(self.look, dict) else set())
        named |= {u.if_state for u in self.uses if u.if_state} | {e.state for u in self.uses for e in u.effects if e.state}
        if self.states and not named <= set(self.states):
            raise ValueError(f"unknown states {sorted(named - set(self.states))}; this kind has {self.states}")
        return self


def _check_adds(kinds: dict) -> None:
    for name, k in kinds.items():
        for u in k.uses:
            for e in u.effects:
                if e.add and e.add not in kinds:
                    raise ValueError(f"{name}: use {u.label!r} adds {e.add!r}, which isn't a kind")


class PaletteItem(BaseModel):
    kind: str
    name: str = ""  # shown in the builder; "" = the kind
    size: tuple[int, int] | None = None  # "" = the kind's size
    swatch: str = ""  # "" = the kind's colour


class Catalog(BaseModel):
    objects: dict[str, Kind]
    palette: list[PaletteItem] = []

    @model_validator(mode="after")
    def _known(self):
        _check_adds(self.objects)
        for p in self.palette:
            if p.kind not in self.objects:
                raise ValueError(f"palette: no kind {p.kind!r}")
        return self


def load(path: Path = FILE) -> Catalog:
    return Catalog.model_validate(json.loads(path.read_text()))


CATALOG = load()
KINDS = CATALOG.objects

# derived lists, for code that asks "can I walk through this kind?"
BLOCKING = {k for k, v in KINDS.items() if v.solid}
SEATS = {k for k, v in KINDS.items() if v.seat}
SEE_THROUGH = {k for k, v in KINDS.items() if v.see_through}
ALIASES = {a: k for k, v in KINDS.items() for a in v.aliases}
DEFAULT_SIZE = {k: v.size for k, v in KINDS.items()}
LETTERS = {k: v.letter for k, v in KINDS.items() if v.letter}


# ---------------------------------------------------------------- objects on a map
# (f is a state.Furniture; not imported here, so the catalog loads before everything else)

def tiles(f) -> set[tuple[int, int]]:
    return {(f.x + dx, f.y + dy) for dx in range(f.w) for dy in range(f.h)}


def in_wall(f) -> bool:
    """A door, gate or anything else that stands in a wall: its tiles are doorways."""
    k = KINDS.get(f.kind)
    return bool(k and k.in_wall)


def state(f) -> str:
    k = KINDS.get(f.kind)
    return f.state or (k.default_state if k else "")


def rule(f, what: str) -> bool:
    """solid, see_through or blocks_sound, for this object in its current state."""
    k = KINDS.get(f.kind)
    if not k:
        return False
    r = k.state_rules.get(state(f))
    v = getattr(r, what) if r else None
    return getattr(k, what) if v is None else v


def doorways(room) -> set[tuple[int, int]]:
    """Every tile of every object that stands in a wall."""
    return {t for f in room.furniture if in_wall(f) for t in tiles(f)}


def kind_of(name: str) -> str:
    """The kind for a name someone used: 'couch' -> 'sofa'. Unknown names stay as they are."""
    n = name.lower().strip()
    return ALIASES.get(n, n)


def for_browser() -> dict:
    """What the map in the browser needs: every kind's look, and the builder's palette."""
    pal = [{"kind": p.kind, "name": p.name or p.kind, "size": list(p.size or KINDS[p.kind].size),
            "swatch": p.swatch or KINDS[p.kind].color} for p in CATALOG.palette]
    return {"objects": {k: v.model_dump(exclude_none=True) for k, v in KINDS.items()}, "palette": pal}
