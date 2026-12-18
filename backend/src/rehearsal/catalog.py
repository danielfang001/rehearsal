"""The catalog: every kind of object the game knows, as data (docs/WORKSHOP.md)."""

import ast
import json
import logging
import math
import os
import re
from pathlib import Path

from typing import Literal

from pydantic import BaseModel, Field, ValidationError, field_validator, model_validator

FILE = Path(__file__).resolve().parents[2] / "catalog" / "base.json"

Num = float | str
NAMES = {"w", "h", "fw", "fh", "T", "i"}
_OPS = (ast.Expression, ast.BinOp, ast.UnaryOp, ast.Add, ast.Sub, ast.Mult, ast.Div, ast.Mod, ast.USub, ast.UAdd,
        ast.Constant, ast.Name, ast.Load, ast.Call)


def check_formula(f: Num) -> None:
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


def eval_formula(f: Num, v: dict[str, float]) -> float:
    if not isinstance(f, str):
        return float(f)

    def ev(n):
        if isinstance(n, ast.Expression):
            return ev(n.body)
        if isinstance(n, ast.Constant):
            return float(n.value)
        if isinstance(n, ast.Name):
            return float(v[n.id])
        if isinstance(n, ast.UnaryOp):
            return -ev(n.operand) if isinstance(n.op, ast.USub) else ev(n.operand)
        if isinstance(n, ast.Call):
            return float(math.floor(ev(n.args[0])))
        a, b = ev(n.left), ev(n.right)
        op = type(n.op)
        if op is ast.Div or op is ast.Mod:
            if b == 0:
                raise ValueError(f"formula {f!r} divides by zero")
            return a / b if op is ast.Div else a % b
        return a + b if op is ast.Add else a - b if op is ast.Sub else a * b
    return ev(ast.parse(f, mode="eval"))


def colour(v: str, floor_ok: bool = False) -> str:
    """#rgb is spelled out (#222 -> #222222) so the browser and Python read it alike."""
    if not v or (floor_ok and v == "floor"):
        return v
    m = re.fullmatch(r"#([0-9a-fA-F]{3}|[0-9a-fA-F]{6})", v.strip())
    if not m:
        raise ValueError(f"{v!r} isn't a colour like #7aa65a" + (' (or "floor")' if floor_ok else ""))
    h = m.group(1)
    return "#" + ("".join(c * 2 for c in h) if len(h) == 3 else h).lower()


class When(BaseModel):
    label: str | None = Field(None, description="the object's label is exactly this")
    label_ends: str | None = None
    label_not: str | None = None
    wide: bool | None = Field(None, description="true: at least as wide as tall; false: taller than wide")
    wall: Literal["flat", "upright"] | None = Field(
        None, description="for objects in a wall: the wall runs left-right (flat) or up-down (upright)")


SHAPES = {"rect": 4, "rrect": 4, "ellipse": 4, "circle": 3, "line": 4}


class Shape(BaseModel):
    """Exactly one of rect, rrect, ellipse, circle, line. Numbers are pixels on the object's tiles, or formulas of
    T (48, one tile), w and h (its size in pixels), fw and fh (its size in tiles): a bowl filling a 1x1 object is
    {"ellipse": ["T/2", "T/2", 30, 20]}, not [9, 14, 30, 20]."""
    rect: list[Num] | None = Field(None, description="[left, top, width, height]")
    rrect: list[Num] | None = Field(None, description="[left, top, width, height], with rounded corners (r)")
    ellipse: list[Num] | None = Field(None, description="[centre x, centre y, width, height]")
    circle: list[Num] | None = Field(None, description="[centre x, centre y, radius]")
    line: list[Num] | None = Field(None, description="[x1, y1, x2, y2]")
    r: float = Field(0, description="corner radius, for rrect")
    fill: str = Field("", description='hex colour, or "floor" for the colour of the floor under it')
    stroke: str = Field("", description="hex colour of the outline (or of the line)")
    width: float = Field(1, description="outline width")
    alpha: float = 1
    when: When | None = None
    repeat: Num | None = Field(None, description="draw this many times, with i = 0, 1, 2... in the formulas")
    colors: list[str] = Field([], description="with repeat: copy i is colors[i % len(colors)], in place of fill")

    @field_validator("fill")
    @classmethod
    def _fill(cls, v: str) -> str:
        return colour(v, floor_ok=True)

    @field_validator("stroke")
    @classmethod
    def _stroke(cls, v: str) -> str:
        return colour(v)

    @field_validator("colors")
    @classmethod
    def _colors(cls, v: list[str]) -> list[str]:
        return [colour(c) for c in v]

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
        if kinds[0] != "line" and not (self.fill or self.stroke or self.colors):
            raise ValueError("a shape needs a fill, a stroke or colors")
        return self


class After(BaseModel):
    """A state that ends by itself: a running dishwasher is clean an hour later."""
    minutes: float = Field(gt=0)
    to: str = Field(description="the state it moves to")
    say: str = Field("", description="what people near it notice then: \"The dishwasher beeps: it's done.\"")


class StateRule(BaseModel):
    """How an object behaves in one state. Unset = as the kind says."""
    solid: bool | None = None
    see_through: bool | None = None
    blocks_sound: bool | None = None
    noise: str = Field("", description='a sound it makes all the time in this state ("the TV playing"): heard '
                                       "nearby, covers quiet talk")
    reach: int = Field(8, description="how many tiles away the noise is heard")
    after: After | None = Field(None, description="it moves to another state by itself after some minutes")


class TileChange(BaseModel):
    """Change the floor under the person: mowing turns grass into cut grass."""
    to: str = Field(description="a tile kind")
    only: str = Field("", description='only if the floor is this tile kind now ("" = any floor)')


class Cover(BaseModel):
    """Walk over every free tile of the floor you're on, within `radius` of where you start, row by row (each
    row the other way, like mowing), doing `each_tile` on each one."""
    radius: int = 3
    minutes_per_tile: float = 0.1
    each_tile: list["Effect"] = []


class Noise(BaseModel):
    """A sound the use makes, heard by everyone within `reach` tiles (about half as far through walls)."""
    sound: str = Field(description='what it sounds like: "a lawn mower roaring"')
    reach: int = 10


class Effect(BaseModel):
    """One building block. Exactly one field is set. (docs/WORKSHOP.md lists the blocks still to come.)"""
    go: Literal["here", "seat", "person"] | None = Field(
        None, description="walk to the object (here), onto it (seat), or to the person the use is for (person)")
    wait: float | None = Field(None, description="take this many minutes")
    door: Literal["open", "closed"] | None = Field(None, description="open or close the object (doors)")
    state: str | None = Field(None, description='put the object in this state ("on")')
    hold: str | None = Field(None, description='the person now holds a new one of this ("a coffee"); same as make')
    drop: str | None = Field(None, description="the person puts down the thing they hold with this name, on the "
                                               'object if it is a surface, else into it; "*" = the thing named by '
                                               "if_holding")
    give: str | None = Field(None, description="the person the use is for now holds a new one of this "
                                               "(needs for_each_person)")
    add: str | None = Field(None, description="put a new object of this kind beside this one")
    remove: bool | None = Field(None, description="take this object off the map")
    tile: TileChange | None = Field(None, description="change the floor under the person")
    take_along: bool | None = Field(None, description="true: the object follows the person from now on (pushed, "
                                                      "carried); false: let it go")
    cover: Cover | None = Field(None, description="walk over a patch of floor, doing something on every tile")
    noise: Noise | None = Field(None, description="make a sound people nearby hear")
    # docs/OBJECTS.md
    take: bool | None = Field(None, description="the object goes into the person's hands")
    put: bool | None = Field(None, description="the object, in their hands, goes onto a surface beside them, or "
                                               "the floor")
    put_in: str | None = Field(None, description="the object goes into the nearest object of this kind or id "
                                                 '(they walk there): "bin"')
    hand_to: bool | None = Field(None, description="the object goes into the hands of the person the use is for "
                                                   "(needs for_each_person)")
    gone: bool | None = Field(None, description="the object is taken away without being finished (when it is used "
                                                "up, use finish instead)")
    # docs/CATEGORIES.md (Finishing)
    finish: str | bool | None = Field(
        None, description='this use finishes the object, and this is what\'s left: "empty bottle" (a kind: make it '
                          'first), or "" for nothing. Different uses can leave different things (Eat leaves an apple '
                          "core, Eat it whole leaves nothing). Only on consumable kinds, and only on the uses that use "
                          'it up (Drink, Eat; not "Roll it on the floor").')
    becomes: str | None = Field(None, description="the object turns into this kind where it is: an apple into an "
                                                  "apple core")
    make: str | None = Field(None, description="a new object of this kind (or a named thing) goes into the "
                                               "person's hands: a coffee")
    take_out: str | None = Field(None, description="one object of this kind comes out of the object, into the "
                                                   "person's hands")
    on_held: bool | None = Field(None, description="Not a block: set with one block in the same effect so that "
                                 "block acts on the thing in hand the use needs (if_holding), not on this object. "
                                 '"Pour {held} on {the}" on a TV: {"state": "wet"} for the TV, {"finish": "", '
                                 '"on_held": true} for the drink.')

    @model_validator(mode="after")
    def _one(self):
        if len(self.model_dump(exclude_none=True, exclude={"on_held"})) != 1:
            raise ValueError("an effect is exactly one of: " + ", ".join(f for f in Effect.model_fields if f != "on_held"))
        return self


class Use(BaseModel):
    """Something you can do with an object: an item in its right-click menu, and an action people can take."""
    label: str = Field(description='the menu text; {the} is the object ("the fridge"), {name} a person (with '
                                   "for_each_person), {held} the thing named by if_holding")
    say: str | list[str] = Field("", description='how a step reads after "you" or a name, lower case: "make a '
                                                 'coffee and bring it to {name}", not "Making a coffee."; a list: '
                                                 "one per walk")
    for_each_person: bool = Field(False, description='one menu item per person here: "Make a coffee for Priya"')
    when: When | None = Field(None, description="only for objects with this label or shape")
    if_state: str = Field("", description="only when the object is in this state")
    if_carried: bool | None = Field(None, description="only while this person pushes or carries it (true, as for "
                                                      "'Let go'), or while they don't (false, as for 'Push')")
    if_holding: str = Field("", description='only when the person holds this; "*" = anything')
    prefill: str = Field("", description="instead of effects: put this text in the Do box, for the player to "
                                         "finish")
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
        if any(e.on_held for e in self.effects) and not self.if_holding:
            raise ValueError(f"use {self.label!r}: on_held needs if_holding (what's in hand)")
        return self


class Category(BaseModel):
    """A category exists first to give its kinds shared attributes, and second to sort them for browsing
    (docs/CATEGORIES.md). A path of any depth: "consumable", "consumable/drink", "consumable/drink/alcohol".
    Each level passes its defaults and requirements down."""
    label: str
    desc: str = ""
    defaults: dict = {}
    requires: list[str] = []


REACTION_BLOCKS = {"state", "becomes", "add", "remove", "gone", "noise", "finish"}


class Reaction(BaseModel):
    """What happens by itself after any use, with nobody choosing it (docs/FREEDOM.md, layer 3): "water near
    electronics breaks them"."""
    label: str
    on: str = Field(description="the kind or category that reacts; its effects happen to that one")
    when_state: str = Field("", description="it fires when one of them is in this state (or use near)")
    near: str = Field("", description="it fires when one of them is within radius tiles of an object of this kind or "
                                      "category (or use when_state)")
    near_state: str = Field("", description="with near: only when that object is in this state")
    radius: int = Field(1, description="with near: how many tiles between them still counts (0: on the same tile)")
    effects: list[Effect] = Field(description="once per object (and once per thing it's near); only state, becomes, "
                                              "add, remove, gone, noise, finish")

    @model_validator(mode="after")
    def _ok(self):
        if bool(self.when_state) == bool(self.near):
            raise ValueError(f"reaction {self.label!r}: give exactly one of when_state and near")
        bad = [f for e in self.effects for f in e.model_dump(exclude_none=True) if f not in REACTION_BLOCKS]
        if bad or not self.effects:
            raise ValueError(f"reaction {self.label!r}: effects may only be {sorted(REACTION_BLOCKS)}")
        return self


class Kind(BaseModel):
    category: str = Field("other", description="its home category: where it sits in the tree, and the first "
                                               "place its shared attributes come from")
    also: list[str] = Field([], description="more categories it takes attributes from: a candle's home is "
                                            '"lighting", and it\'s also "consumable"')
    consumable: bool = Field(False, description="it can be finished, by its finishing uses (the \"consumable\" "
                                                "category sets this)")
    leaves: str | None = Field(None, description="don't use: say what's left in the finishing use's finish")
    aliases: list[str] = Field([], description='other names for it: "couch" for a sofa')
    size: tuple[int, int] = Field((1, 1), description="default size in tiles")
    letter: str = Field("", description="its letter on the builder's text map")
    solid: bool = Field(False, description="people can't walk through it")
    seat: bool = Field(False, description="people can end a walk on it and sit")
    see_through: bool = Field(False, description="it doesn't block sight")
    color: str = Field("#8a6a4a", description="one colour for it: the builder's picture and the palette chip")
    default_state: str = Field("", description='the state of one with no state set (doors: "open")')
    states: list[str] = Field([], description="the states it can be in. How a thing is (half-eaten, gone cold) is "
                                              "its condition, which the scenes write themselves: not a state.")
    state_rules: dict[str, StateRule] = Field({}, description="how a state changes its behaviour: a closed door is "
                                                              'solid. A state can end by itself: {"running": {"after": '
                                                              '{"minutes": 60, "to": "clean", "say": "The dishwasher '
                                                              "beeps: it's done.\"}}}")
    blocks_sound: bool = False
    surface: bool = Field(False, description="things with on_top can stand on it: tables, desks, counters, shelves")
    on_top: bool = Field(False, description="small: it can stand on a surface, sharing its tile (a mug, a fruit "
                                            "bowl, a laptop), and place_furniture can put it on a surface's tile; "
                                            "never solid")
    portable: bool = Field(False, description="people can pick it up and carry it in their hands (an apple, a mug, "
                                              "a lighter). It gets Take, Put down, Give and Throw away without "
                                              "writing them: write only what's special (Eat, Drink).")
    contains: dict[str, int] = Field({}, description='what\'s in a new one, by kind and count: a fruit bowl '
                                                     '{"apple": 3, "banana": 2}. Make those kinds first, each '
                                                     "portable.")
    in_wall: bool = Field(False, description="it stands in a wall, in place of wall tiles: doors, gates. Every tile "
                                             "is a doorway.")
    look: list[Shape] | dict[str, list[Shape]] = Field([], description="every kind needs one: one look (a list of "
                                                                        "shapes), or one per state ({state: shapes})")
    uses: list[Use] = []
    made_in_play: bool = Field(False, description="set by the game on kinds drawn when someone brought one out "
                                                  "mid-scene; leave it false")

    @field_validator("color")
    @classmethod
    def _color(cls, v: str) -> str:
        return colour(v)

    @model_validator(mode="after")
    def _states_known(self):
        if self.on_top and self.solid:
            raise ValueError("something that stands on a table (on_top) can't be solid; the table under it is")
        named = set(self.state_rules) | (set(self.look) if isinstance(self.look, dict) else set())
        named |= {u.if_state for u in self.uses if u.if_state} | {e.state for u in self.uses for e in u.effects if e.state and not e.on_held}
        named |= {r.after.to for r in self.state_rules.values() if r.after}
        if self.states and not named <= set(self.states):
            raise ValueError(f"unknown states {sorted(named - set(self.states))}; this kind has {self.states}")
        for u in self.uses:  # old entries: finish true, with `leaves` on the kind (docs/CATEGORIES.md)
            for e in u.effects:
                if e.finish is True:
                    e.finish = self.leaves or ""
                elif e.finish is False:
                    e.finish = None
        return self


def finishing(k: Kind) -> list:
    return [u for u in k.uses if leftover(u) is not None]


def leftover(u) -> str | None:
    return next((e.finish for e in u.effects if isinstance(e.finish, str) and not e.on_held), None)


def _check_adds(kinds: dict) -> None:
    for name, k in kinds.items():
        for u in k.uses:
            for e in u.effects:
                if e.add and e.add not in kinds:
                    raise ValueError(f"{name}: use {u.label!r} adds {e.add!r}, which isn't a kind")


class PaletteItem(BaseModel):
    kind: str
    name: str = ""
    size: tuple[int, int] | None = None
    swatch: str = ""


Cover.model_rebuild()


class TileKind(BaseModel):
    """A kind of floor. Maps store a tile's floor as this name, or (older maps) as its colour."""
    color: str
    stripe: str = Field("", description="every other row in this colour: mowing stripes")
    aliases: list[str] = []

    @field_validator("color", "stripe")
    @classmethod
    def _hex(cls, v: str) -> str:
        return colour(v)


class Catalog(BaseModel):
    categories: dict[str, Category] = {}
    requires: list[str] = []
    moved: dict[str, str] = {}
    objects: dict[str, Kind]
    tiles: dict[str, TileKind] = {}
    palette: list[PaletteItem] = []

    @model_validator(mode="after")
    def _known(self):
        _check_adds(self.objects)
        for c in self.categories:
            up = next((a for a in ancestors(c)[:-1] if a not in self.categories), None)
            if up:
                raise ValueError(f"category {c}: no {up} above it")
        for name, k in self.objects.items():
            for c in [k.category, *k.also] if self.categories else []:
                if c not in self.categories:
                    raise ValueError(f"{name}: no category {c!r}")
            if self.categories:
                gaps = _missing(k, self.categories, self.requires)
                if gaps:
                    raise ValueError(f"{name}: needs {', '.join(gaps)}")
            for u in finishing(k):
                if leftover(u) and leftover(u) not in self.objects:
                    raise ValueError(f"{name}: {u.label!r} leaves {leftover(u)!r}, which isn't a kind")
            for u in k.uses:
                for e in u.effects + [x for e in u.effects if e.cover for x in e.cover.each_tile]:
                    for t in ([e.tile.to] + ([e.tile.only] if e.tile.only else []) if e.tile else []):
                        if t not in self.tiles:
                            raise ValueError(f"{name}: use {u.label!r} changes tiles to or from {t!r}, which isn't a tile kind")
        for p in self.palette:
            if p.kind not in self.objects:
                raise ValueError(f"palette: no kind {p.kind!r}")
        return self


def ancestors(category: str) -> list[str]:
    parts = category.split("/")
    return ["/".join(parts[: i + 1]) for i in range(len(parts))]


def chain(category: str, also: list[str] = ()) -> list[str]:
    """Weakest first; see docs/CATEGORIES.md."""
    order = [c for extra in reversed(list(also)) for c in ancestors(extra)] + ancestors(category)
    return list(reversed(dict.fromkeys(reversed(order))))  # a category reached twice counts where it's strongest


def _missing(k: "Kind", categories: dict, root: list[str]) -> list[str]:
    own = k.model_dump(exclude_unset=True)
    need = list(root) + [f for c in chain(k.category, k.also) if c in categories for f in categories[c].requires]
    # "finish" needs a use of its own: a category's default use can't say what's left
    return [f for f in dict.fromkeys(need) if (not finishing(k) if f == "finish" else own.get(f) in (None, "", [], {}))]


def load(path: Path = FILE) -> Catalog:
    return Catalog.model_validate(json.loads(path.read_text()))


MINE = Path(os.environ.get("REHEARSAL_CATALOG_MINE") or FILE.parent / "mine")
# What writer.py wrote during play: docs/FREEDOM.md
PLAYED = Path(os.environ.get("REHEARSAL_PLAYED") or MINE / "_played.json")
PLAYED_USES: list[tuple[str, "Use"]] = []
REACTIONS: list["Reaction"] = []

CATALOG = load()
CATEGORIES = CATALOG.categories
MOVED = CATALOG.moved
REQUIRES = CATALOG.requires
BASE = set(CATALOG.objects) | set(CATALOG.tiles)
RAW: dict[str, Kind] = {}
KINDS: dict[str, Kind] = {}
TILES: dict[str, TileKind] = {}
BLOCKING: set[str] = set()
SEATS: set[str] = set()
SEE_THROUGH: set[str] = set()
ALIASES: dict[str, str] = {}
DEFAULT_SIZE: dict[str, tuple[int, int]] = {}
LETTERS: dict[str, str] = {}
VERSION = [0]  # so the browser knows to fetch the catalog again


def current(category: str) -> str:
    for old, new in MOVED.items():
        if category == old or category.startswith(old + "/"):
            return new + category[len(old):]
    return category


def missing(k: Kind) -> list[str]:
    return _missing(k, CATEGORIES, REQUIRES)


def resolve(k: Kind) -> Kind:
    if not CATEGORIES:
        return k
    base: dict = {}
    for c in chain(k.category, k.also):
        base.update(CATEGORIES[c].defaults if c in CATEGORIES else {})
    if not base:
        return k
    own = k.model_dump(exclude_unset=True)
    if "uses" in base and own.get("uses"):
        base = {x: v for x, v in base.items() if x != "uses"}
    return Kind.model_validate({**base, **own})


def _put(name: str, raw: Kind) -> None:
    RAW[name] = raw
    KINDS[name] = k = resolve(raw)
    cats = set(chain(k.category, k.also))
    extra = [u for on, u in PLAYED_USES if (on == name or on in cats or any(c.rsplit("/", 1)[-1] == on for c in cats))
             and all(x.label != u.label for x in k.uses)]
    if extra:  # a new list, since categories share theirs
        states = {e.state for u in extra for e in u.effects if e.state and not e.on_held} | {u.if_state for u in extra if u.if_state}
        KINDS[name] = k.model_copy(update={"uses": [*k.uses, *extra],
                                           "states": [*k.states, *sorted(states - set(k.states))] if k.states else []})


def _read_played() -> dict:
    try:
        return json.loads(PLAYED.read_text()) if PLAYED.exists() else {}
    except ValueError as e:
        logging.getLogger("rehearsal").warning("%s skipped: %s", PLAYED, e)
        return {}


def save_played(objects: dict[str, dict], uses: list[tuple[str, "Use"]], reactions: list["Reaction"]) -> None:
    d = _read_played()
    d.setdefault("objects", {}).update(objects)
    d.setdefault("uses", []).extend({"on": on, "use": u.model_dump(exclude_none=True, exclude_defaults=True)} for on, u in uses)
    d.setdefault("reactions", []).extend(r.model_dump(exclude_defaults=True) for r in reactions)
    PLAYED.parent.mkdir(parents=True, exist_ok=True)
    PLAYED.write_text(json.dumps(d, indent=1) + "\n")
    PLAYED_USES.extend(uses)
    REACTIONS.extend(reactions)
    add_entries(objects)
    for name in list(RAW):
        _put(name, RAW[name])
    _derive()


def defaults_of(category: str, also: list[str] = ()) -> dict:
    out: dict = {}
    for c in chain(category, also):
        out.update(CATEGORIES[c].defaults if c in CATEGORIES else {})
    return out


def finish_problems(name: str, k: Kind) -> list[str]:
    if k.consumable:
        return []
    return [f"{name}: use {u.label!r} finishes it, but it isn't consumable (put it in a consumable category, or "
            f"add \"consumable\" to `also`)" for u in finishing(k)]


def in_category(kind: str, want: str) -> bool:
    k = KINDS.get(kind)
    if not k:
        return False
    cats = chain(k.category, k.also)
    return want in cats or any(c.rsplit("/", 1)[-1] == want for c in cats)


def is_category(want: str) -> bool:
    return want in CATEGORIES or any(c.rsplit("/", 1)[-1] == want for c in CATEGORIES)


def _derive() -> None:
    """Changed in place, so modules that imported these sets keep seeing the current ones."""
    for d in (BLOCKING, SEATS, SEE_THROUGH, ALIASES, DEFAULT_SIZE, LETTERS):
        d.clear()
    BLOCKING.update(k for k, v in KINDS.items() if v.solid)
    SEATS.update(k for k, v in KINDS.items() if v.seat)
    SEE_THROUGH.update(k for k, v in KINDS.items() if v.see_through)
    ALIASES.update({a: k for k, v in KINDS.items() for a in v.aliases if a not in KINDS})  # a kind is never hidden by another's alias
    DEFAULT_SIZE.update({k: v.size for k, v in KINDS.items()})
    LETTERS.update({k: v.letter for k, v in KINDS.items() if v.letter})
    for k in sorted(KINDS):
        if k not in LETTERS:
            used = set(LETTERS.values())
            c = next((c for c in k + k.upper() if c.isalpha() and c not in used), "")
            if c:
                LETTERS[k] = c
    VERSION[0] += 1


def add_entries(objects: dict | None = None, tiles: dict | None = None) -> None:
    tiles = {n: TileKind.model_validate(t) for n, t in (tiles or {}).items() if n not in TILES}
    TILES.update(tiles)
    objs = {n: Kind.model_validate(k) for n, k in (objects or {}).items() if n not in KINDS}
    for n, k in objs.items():
        k.category, k.also = current(k.category), [current(c) for c in k.also if current(c) in CATEGORIES]
        if k.category not in CATEGORIES:
            logging.getLogger("rehearsal").warning("catalog: %s has no category %r; put in other", n, k.category)
            k.category = "other"
        if resolve(k).consumable and k.uses and not finishing(k):
            # old entries used `gone` for finishing (docs/CATEGORIES.md)
            k.uses = [u.model_copy(update={"effects": [x.model_copy(update={"gone": None, "finish": k.leaves or ""})
                                                       if x.gone else x for x in u.effects]}) for u in k.uses]
        gaps = [f for f in missing(k) if f != "category"]
        if gaps:  # made before the requirement: kept, and listed in the objects tab
            logging.getLogger("rehearsal").warning("catalog: %s needs %s", n, ", ".join(gaps))
    for n, k in objs.items():
        _put(n, k)
    if objs or tiles:
        _derive()


def reload() -> None:
    KINDS.clear()
    RAW.clear()
    TILES.clear()
    played = _read_played()
    try:
        PLAYED_USES[:] = [(x["on"], Use.model_validate(x["use"])) for x in played.get("uses", [])]
        REACTIONS[:] = [Reaction.model_validate(x) for x in played.get("reactions", [])]
    except (ValueError, ValidationError, KeyError) as e:
        logging.getLogger("rehearsal").warning("%s skipped: %s", PLAYED, e)
        PLAYED_USES.clear()
        REACTIONS.clear()
    for n, k in CATALOG.objects.items():
        _put(n, k)
        bad = finish_problems(n, KINDS[n])
        if bad:
            raise ValueError("; ".join(bad))
    TILES.update(CATALOG.tiles)
    for p in sorted(MINE.glob("*.json")) if MINE.exists() else []:
        try:
            d = json.loads(p.read_text())
            for n in sorted(set(d.get("objects") or {}) & BASE):
                logging.getLogger("rehearsal").warning("catalog/mine/%s: %s is built in, so this one is skipped", p.name, n)
            add_entries(d.get("objects"), d.get("tiles"))
            for kind, cat in (d.get("sorted") or {}).items():
                cat = current(cat)
                if kind in RAW and cat in CATEGORIES:
                    _put(kind, RAW[kind].model_copy(update={"category": cat}))
            for other, kind in (d.get("aliases") or {}).items():
                if kind in RAW and other not in KINDS and other not in RAW[kind].aliases:
                    _put(kind, RAW[kind].model_copy(update={"aliases": [*RAW[kind].aliases, other]}))
        except (ValueError, ValidationError) as e:
            logging.getLogger("rehearsal").warning("catalog/mine/%s skipped: %s", p.name, e)
    if PLAYED.parent != MINE:  # kept somewhere else (tests): its new kinds aren't in the loop above
        add_entries(played.get("objects"))
    _derive()


reload()


def check_entry(name: str, kind: dict | None = None, tile: dict | None = None, new_category: str = "") -> Kind | TileKind:
    name = name.lower().strip()
    if not name:
        raise ValueError("give it a name")
    if name in BASE:
        raise ValueError(f"the name {name} is built in; pick another name (or use the built-in one)")
    if tile is not None:
        return TileKind.model_validate(tile)
    if not (kind or {}).get("category"):
        raise ValueError(f"give it a home category, the most specific that fits (categories give their kinds "
                         f"shared attributes): {category_list()}")
    k = Kind.model_validate({**(kind or {}), "category": current(kind["category"]),
                             "also": [current(c) for c in (kind or {}).get("also", [])]})
    for c in [k.category, *k.also]:
        if c not in CATEGORIES:
            raise ValueError(f"no category {c!r}; pick from: {category_list()}")
    gaps = missing(k)
    if gaps:
        why = {"finish": "it's consumable: give it a use that finishes it, with what that leaves, {\"finish\": "
                         "\"empty bottle\"} in its effects, or {\"finish\": \"\"} for nothing",
               "look": "write its shapes in `look`"}
        raise ValueError(f"{name} needs " + "; ".join(f"{f} ({why[f]})" if f in why else f for f in gaps))
    bad = finish_problems(name, resolve(k))
    if bad:
        raise ValueError("; ".join(bad))
    for u in finishing(k):
        if leftover(u) and leftover(u) not in KINDS:
            raise ValueError(f"{u.label!r} leaves {leftover(u)!r}, which isn't a kind yet: make that first, or "
                             f"finish with \"\"")
    if k.category == "other" and not new_category.strip():
        raise ValueError("it's in \"other\": say in new_category what category it would need (\"musical "
                         "instruments\"), or pick one that fits")
    _check_adds({**KINDS, name: k})
    for u in k.uses:
        for e in u.effects + [x for e in u.effects if e.cover for x in e.cover.each_tile]:
            for t in ([e.tile.to] + ([e.tile.only] if e.tile.only else []) if e.tile else []):
                if t not in TILES:
                    raise ValueError(f"use {u.label!r} changes tiles to or from {t!r}, which isn't a tile kind; "
                                     f"make it first with make_tile")
    return k


def save_entry(name: str, entry: Kind | TileKind, new_category: str = "") -> Path:
    name = name.lower().strip()
    MINE.mkdir(parents=True, exist_ok=True)
    section = "tiles" if isinstance(entry, TileKind) else "objects"
    path = MINE / (re.sub(r"[^a-z0-9]+", "_", name).strip("_") + ".json")
    data = entry.model_dump(exclude_none=True, exclude_defaults=True)
    if section == "objects":
        data = {"category": entry.category, **data}  # written even when "other" (the default), so it's easy to find
        if entry.category == "other":
            _unsorted(name, new_category)
    path.write_text(json.dumps({section: {name: data}}, indent=2) + "\n")
    if section == "tiles":
        TILES[name] = entry
    else:
        _put(name, entry)
    _derive()
    return path


def category_list() -> str:
    def gives(c: str) -> str:
        d, out = CATEGORIES[c].defaults, ""
        if d:
            parts = [x for x in d if x != "uses"] + [u["label"] for u in d.get("uses", [])]
            out += " [gives " + ", ".join(parts) + "]"
        if CATEGORIES[c].requires:
            out += " [requires " + ", ".join(CATEGORIES[c].requires) + "]"
        return out
    return "; ".join(c + (f" ({CATEGORIES[c].desc})" if CATEGORIES[c].desc else "") + gives(c) for c in CATEGORIES)


def _unsorted(name: str, idea: str = "") -> None:
    from datetime import datetime
    from rehearsal.draft import GAPS_DIR
    try:
        GAPS_DIR.mkdir(parents=True, exist_ok=True)
        with open(GAPS_DIR / "gaps.jsonl", "a") as f:
            f.write(json.dumps({"at": datetime.now().isoformat(timespec="seconds"), "kind": "uncategorized",
                                "severity": "worth a look", "asked": f"a category for {name}",
                                "blocked_by": "it fits none of the catalog's categories",
                                "wanted": idea.strip() or "(not said)", "did_instead": "put in other"}) + "\n")
    except OSError:
        pass


def sort(kind: str, category: str) -> None:
    if kind not in KINDS:
        raise ValueError(f"no kind of object called {kind}")
    category = current(category)
    if category not in CATEGORIES:
        raise ValueError(f"no category {category!r}")
    path = MINE / "_sorted.json"
    d = json.loads(path.read_text()) if path.exists() else {"sorted": {}}
    d["sorted"][kind] = category
    MINE.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(d, indent=2) + "\n")
    _put(kind, RAW[kind].model_copy(update={"category": category}))
    _derive()


def listing() -> list[dict]:
    out = []
    for name, k in sorted(KINDS.items()):
        out.append({"name": name, "category": k.category, "also": k.also,
                    "needs": [f for f in missing(RAW.get(name, k)) if f != "category"],
                    "aliases": k.aliases, "size": list(k.size),
                    "source": "made during play" if k.made_in_play else "built in" if name in BASE else "yours",
                    "traits": [t for t, on in (("carried", k.portable), ("stands on tables", k.on_top),
                                               ("solid", k.solid), ("a seat", k.seat), ("a surface", k.surface),
                                               ("in a wall", k.in_wall), ("blocks sound", k.blocks_sound),
                                               ("consumable", k.consumable)) if on],
                    "states": k.states, "uses": [u.label for u in k.uses], "contains": k.contains,
                    "finishes": {u.label: leftover(u) for u in finishing(k)},
                    "from_category": sorted(x for x in defaults_of(k.category, k.also)
                                            if x not in RAW.get(name, k).model_dump(exclude_unset=True)
                                            and not (x == "uses" and RAW.get(name, k).uses))})
    return out


def save_alias(other: str, kind: str) -> None:
    other, kind = other.lower().strip(), kind.lower().strip()
    path = MINE / "_aliases.json"
    d = json.loads(path.read_text()) if path.exists() else {"aliases": {}}
    d["aliases"][other] = kind
    MINE.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(d, indent=2) + "\n")
    _put(kind, RAW[kind].model_copy(update={"aliases": [*RAW[kind].aliases, other]}))
    _derive()


def entries_used(room) -> dict:
    from rehearsal.state import Room  # noqa: F401 (room is a Room)
    objs = {f.kind for f in room.furniture if f.kind in KINDS and f.kind not in BASE}
    tls = {tile_kind(c.floor) for c in room.key.values()} - BASE - {""}
    for k in objs:
        for u in KINDS[k].uses:
            for e in u.effects + [x for e in u.effects if e.cover for x in e.cover.each_tile]:
                if e.tile:
                    tls |= {e.tile.to, e.tile.only} - BASE - {""}
    out = {}
    if objs:
        out["objects"] = {k: RAW.get(k, KINDS[k]).model_dump(exclude_none=True, exclude_defaults=True) for k in sorted(objs)}
    if tls & set(TILES):
        out["tiles"] = {t: TILES[t].model_dump(exclude_defaults=True) for t in sorted(tls & set(TILES))}
    return out


def tile_kind(floor: str) -> str:
    if not floor:
        return "grass"
    if floor in TILES:
        return floor
    return next((n for n, t in TILES.items() if t.color.lower() == floor.lower()), "")


# f below is a state.Furniture, not imported so the catalog loads before everything else

def tiles(f) -> set[tuple[int, int]]:
    return {(f.x + dx, f.y + dy) for dx in range(f.w) for dy in range(f.h)}


def in_wall(f) -> bool:
    k = KINDS.get(f.kind)
    return bool(k and k.in_wall)


def state(f) -> str:
    k = KINDS.get(f.kind)
    return f.state or (k.default_state if k else "")


def rule(f, what: str) -> bool:
    k = KINDS.get(f.kind)
    if not k:
        return False
    r = k.state_rules.get(state(f))
    v = getattr(r, what) if r else None
    return getattr(k, what) if v is None else v


def doorways(room) -> set[tuple[int, int]]:
    return {t for f in room.furniture if in_wall(f) for t in tiles(f)}


def kind_of(name: str) -> str:
    n = name.lower().strip()
    return ALIASES.get(n, n)


def for_browser() -> dict:
    pal = [{"kind": p.kind, "name": p.name or p.kind, "size": list(p.size or KINDS[p.kind].size),
            "swatch": p.swatch or KINDS[p.kind].color} for p in CATALOG.palette]
    return {"categories": {k: v.model_dump() for k, v in CATEGORIES.items()},
            "objects": {k: v.model_dump(exclude_none=True) for k, v in KINDS.items()},
            "tiles": {k: v.model_dump() for k, v in TILES.items()}, "palette": pal, "version": VERSION[0]}
