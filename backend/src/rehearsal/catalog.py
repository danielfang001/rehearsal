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
import logging
import math
import os
import re
from pathlib import Path

from typing import Literal

from pydantic import BaseModel, Field, ValidationError, field_validator, model_validator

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


def eval_formula(f: Num, v: dict[str, float]) -> float:
    """Work out a formula (already checked) with these values for w, h, fw, fh, T, i."""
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
    """A colour as #rrggbb. #rgb is spelled out (#222 -> #222222), so the browser and Python read it alike."""
    if not v or (floor_ok and v == "floor"):
        return v
    m = re.fullmatch(r"#([0-9a-fA-F]{3}|[0-9a-fA-F]{6})", v.strip())
    if not m:
        raise ValueError(f"{v!r} isn't a colour like #7aa65a" + (' (or "floor")' if floor_ok else ""))
    h = m.group(1)
    return "#" + ("".join(c * 2 for c in h) if len(h) == 3 else h).lower()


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
        if kinds[0] != "line" and not (self.fill or self.stroke or self.colors):  # fill "floor": the floor beside it
            raise ValueError("a shape needs a fill, a stroke or colors")
        return self


class After(BaseModel):
    """A state that ends by itself: a running dishwasher is clean an hour later."""
    minutes: float = Field(gt=0)
    to: str  # the state it moves to
    say: str = ""  # what people near it notice then: "The dishwasher beeps: it's done."


class StateRule(BaseModel):
    """How an object behaves in one state. Unset = as the kind says."""
    solid: bool | None = None
    see_through: bool | None = None
    blocks_sound: bool | None = None
    noise: str = ""  # a sound it makes all the time in this state ("the TV playing"): heard nearby, covers quiet talk
    reach: int = 8  # how many tiles away the noise is heard
    after: After | None = None  # it moves to another state by itself after some minutes


class TileChange(BaseModel):
    """Change the floor under the person: mowing turns grass into cut grass."""
    to: str  # a tile kind
    only: str = ""  # only if the floor is this kind now ("" = any floor)


class Cover(BaseModel):
    """Walk over every free tile of the floor you're on, within `radius` of where you start, row by row (each
    row the other way, like mowing), doing `each_tile` on each one."""
    radius: int = 3
    minutes_per_tile: float = 0.1
    each_tile: list["Effect"] = []


class Noise(BaseModel):
    """A sound the use makes, heard by everyone within `reach` tiles (about half as far through walls)."""
    sound: str  # "a lawn mower roaring"
    reach: int = 10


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
    tile: TileChange | None = None  # change the floor under the person
    take_along: bool | None = None  # true: the object follows the person from now on (pushed, carried); false: let go
    cover: Cover | None = None  # walk over a patch of floor, doing something on every tile
    noise: Noise | None = None  # make a sound people nearby hear
    # objects in hands and containers (docs/OBJECTS.md); "the object" is the one the use belongs to
    take: bool | None = None  # the object goes into the person's hands
    put: bool | None = None  # the object (in their hands) goes onto a surface beside them, or the floor
    put_in: str | None = None  # the object goes into the nearest object of this kind or id (they walk there): "bin"
    hand_to: bool | None = None  # the object goes into the hands of the person the use is for (with for_each_person)
    gone: bool | None = None  # the object is taken away (not finished: see finish)
    # this use finishes the object, and what's left: "empty bottle", or "" for nothing. The kind's author decides
    # which uses finish it (Drink, Eat; not "Roll it on the floor") and what each leaves. Consumables only
    # (docs/CATEGORIES.md). `true` is the old form: it reads the kind's old `leaves`.
    finish: str | bool | None = None
    becomes: str | None = None  # the object turns into this kind where it is: an apple into an apple core
    make: str | None = None  # a new object of this kind (or named thing) into the person's hands: a coffee
    take_out: str | None = None  # one object of this kind from inside the object, into the person's hands
    # not a block: the block acts on the thing in hand the use needs (if_holding), not the object the use is on.
    # "Pour {held} on {the}" on a TV: the TV gets `state: wet`, the drink in hand `finish: ""` with on_held
    on_held: bool | None = None

    @model_validator(mode="after")
    def _one(self):
        if len(self.model_dump(exclude_none=True, exclude={"on_held"})) != 1:
            raise ValueError("an effect is exactly one of: " + ", ".join(f for f in Effect.model_fields if f != "on_held"))
        return self


class Use(BaseModel):
    """Something you can do with an object: an item in its right-click menu, and an action people can take."""
    label: str  # the menu text; {the} is the object ("the fridge"), {name} a person (with for_each_person)
    say: str | list[str] = ""  # how a step reads ("make a coffee and bring it to {name}"); a list: one per walk
    for_each_person: bool = False  # one menu item per person here: "Make a coffee for Priya"
    when: When | None = None  # only for objects with this label or shape
    if_state: str = ""  # only when the object is in this state
    if_carried: bool | None = None  # only while this person pushes or carries it (true), or while they don't (false)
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
        if any(e.on_held for e in self.effects) and not self.if_holding:
            raise ValueError(f"use {self.label!r}: on_held needs if_holding (what's in hand)")
        return self


class Category(BaseModel):
    """A category exists first to give its kinds shared attributes, and second to sort them for browsing
    (docs/CATEGORIES.md). A path of any depth: "consumable", "consumable/drink", "consumable/drink/alcohol".
    Each level passes its defaults and requirements down."""
    label: str
    desc: str = ""
    # what every kind in it is unless the kind says otherwise: food is carried and has Eat
    defaults: dict = {}
    # what every kind in it must write itself (no default can stand in): a consumable needs a use that finishes
    # it ("finish")
    requires: list[str] = []


REACTION_BLOCKS = {"state", "becomes", "add", "remove", "gone", "noise", "finish"}  # what a reaction may do to its object


class Reaction(BaseModel):
    """What happens by itself, with nobody choosing it (docs/FREEDOM.md, layer 3): "water near electronics breaks
    them". It belongs to a kind or category (`on`) and fires when one of them is in a state (`when_state`), or within
    `radius` tiles of a kind or category (`near`, in `near_state` if set). Its effects happen to the one that reacts,
    once per object (and per thing it's near). Run after every use (reactions.react)."""
    label: str
    on: str
    when_state: str = ""
    near: str = ""
    near_state: str = ""
    radius: int = 1
    effects: list[Effect]

    @model_validator(mode="after")
    def _ok(self):
        if bool(self.when_state) == bool(self.near):
            raise ValueError(f"reaction {self.label!r}: give exactly one of when_state and near")
        bad = [f for e in self.effects for f in e.model_dump(exclude_none=True) if f not in REACTION_BLOCKS]
        if bad or not self.effects:
            raise ValueError(f"reaction {self.label!r}: effects may only be {sorted(REACTION_BLOCKS)}")
        return self


class Kind(BaseModel):
    # its home category: where it sits in the tree, and the first place its shared attributes come from
    category: str = "other"
    # more categories it takes attributes from: a candle's home is "lighting", and it's also "consumable"
    also: list[str] = []
    consumable: bool = False  # it can be finished (given by the "consumable" category), by its finishing uses
    leaves: str | None = None  # old: what's left, before uses said it. Read into its finishing uses on load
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
    surface: bool = False  # things with on_top can stand on it: tables, desks, counters, shelves
    on_top: bool = False  # small: it can stand on a surface, sharing its tile (a mug, a fruit bowl); never solid
    portable: bool = False  # people can pick it up and carry it in their hands (an apple, a mug, a lighter)
    contains: dict[str, int] = {}  # what's in a new one, by kind and count: a fruit bowl {"apple": 3, "banana": 2}
    in_wall: bool = False  # it stands in a wall, in place of wall tiles: doors, gates. Every tile is a doorway.
    look: list[Shape] | dict[str, list[Shape]] = []  # one look, or one per state
    uses: list[Use] = []
    made_in_play: bool = False  # drawn by the game when someone brought one out mid-scene; worth a look in the builder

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
        for u in self.uses:  # the old form, finish true with `leaves` on the kind: the leftover moves onto the use
            for e in u.effects:
                if e.finish is True:
                    e.finish = self.leaves or ""
                elif e.finish is False:
                    e.finish = None
        return self


def finishing(k: Kind) -> list:
    """The uses its author marked as finishing it ("Drink {the}")."""
    return [u for u in k.uses if leftover(u) is not None]


def leftover(u) -> str | None:
    """What this use leaves when it finishes the thing ("empty bottle", "" nothing); None if it doesn't finish it.
    A finish on the thing in hand (`on_held`) finishes that, not this."""
    return next((e.finish for e in u.effects if isinstance(e.finish, str) and not e.on_held), None)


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


Cover.model_rebuild()


class TileKind(BaseModel):
    """A kind of floor. Maps store a tile's floor as this name, or (older maps) as its colour."""
    color: str
    stripe: str = ""  # every other row in this colour: mowing stripes
    aliases: list[str] = []

    @field_validator("color", "stripe")
    @classmethod
    def _hex(cls, v: str) -> str:
        return colour(v)


class Catalog(BaseModel):
    categories: dict[str, Category] = {}
    requires: list[str] = []  # fields every kind must give itself: "category", "look"
    moved: dict[str, str] = {}  # old category path -> new ("food" -> "consumable/food"), applied to paths under it too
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
    """A category and every one above it, top first: "consumable/drink/alcohol" -> consumable, consumable/drink,
    consumable/drink/alcohol."""
    parts = category.split("/")
    return ["/".join(parts[: i + 1]) for i in range(len(parts))]


def chain(category: str, also: list[str] = ()) -> list[str]:
    """Every category a kind takes attributes from, weakest first: its extra categories (the first listed
    strongest), then its home category from the top down. The kind's own fields beat all of them."""
    order = [c for extra in reversed(list(also)) for c in ancestors(extra)] + ancestors(category)
    return list(reversed(dict.fromkeys(reversed(order))))  # a category reached twice counts where it's strongest


def _missing(k: "Kind", categories: dict, root: list[str]) -> list[str]:
    """Required fields this kind doesn't give itself: the catalog's own (`requires`), then each category's."""
    own = k.model_dump(exclude_unset=True)
    need = list(root) + [f for c in chain(k.category, k.also) if c in categories for f in categories[c].requires]
    # "finish": one of its own uses finishes it (a default use doesn't count: what's left is the author's to say)
    return [f for f in dict.fromkeys(need) if (not finishing(k) if f == "finish" else own.get(f) in (None, "", [], {}))]


def load(path: Path = FILE) -> Catalog:
    return Catalog.model_validate(json.loads(path.read_text()))


# Entries you made in the workshop: one file each, git-ignored like your scenarios. Loaded after the built-in ones.
MINE = Path(os.environ.get("REHEARSAL_CATALOG_MINE") or FILE.parent / "mine")
# Uses, kinds and reactions written during play (writer.py): kept, so a rule written once works from then on.
PLAYED = Path(os.environ.get("REHEARSAL_PLAYED") or MINE / "_played.json")
PLAYED_USES: list[tuple[str, "Use"]] = []  # (kind or category, use)
REACTIONS: list["Reaction"] = []

CATALOG = load()
CATEGORIES = CATALOG.categories
MOVED = CATALOG.moved
REQUIRES = CATALOG.requires
BASE = set(CATALOG.objects) | set(CATALOG.tiles)  # built-in names: the workshop can't replace these
RAW: dict[str, Kind] = {}  # each kind as written, which is what gets saved
KINDS: dict[str, Kind] = {}  # each kind with its category's defaults filled in: what the game reads
TILES: dict[str, TileKind] = {}
# derived lists, for code that asks "can I walk through this kind?"
BLOCKING: set[str] = set()
SEATS: set[str] = set()
SEE_THROUGH: set[str] = set()
ALIASES: dict[str, str] = {}
DEFAULT_SIZE: dict[str, tuple[int, int]] = {}
LETTERS: dict[str, str] = {}
VERSION = [0]  # goes up whenever the catalog changes, so the browser knows to fetch it again


def current(category: str) -> str:
    """A category path after renames (MOVED): "food/fruit" is "consumable/food/fruit" now."""
    for old, new in MOVED.items():
        if category == old or category.startswith(old + "/"):
            return new + category[len(old):]
    return category


def missing(k: Kind) -> list[str]:
    """Required fields this kind doesn't give itself (the catalog's and its categories' `requires`)."""
    return _missing(k, CATEGORIES, REQUIRES)


def resolve(k: Kind) -> Kind:
    """A kind with its categories' defaults filled in (`chain`: extra categories, then home from the top down),
    then its own fields. A kind with uses of its own keeps only those; one with none gets its categories'."""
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
    if extra:  # uses written during play go on top of its own and its categories' (a new list: categories share theirs)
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
    """Keep what the writer made during play (writer.py) and add it now: new kinds, uses on kinds or categories,
    reactions."""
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
    """The defaults a kind in these categories gets (for the objects tab and the builder)."""
    out: dict = {}
    for c in chain(category, also):
        out.update(CATEGORIES[c].defaults if c in CATEGORIES else {})
    return out


def finish_problems(name: str, k: Kind) -> list[str]:
    """A use marked `finish` on something that isn't consumable can't work (a sofa can't be finished)."""
    if k.consumable:
        return []
    return [f"{name}: use {u.label!r} finishes it, but it isn't consumable (put it in a consumable category, or "
            f"add \"consumable\" to `also`)" for u in finishing(k)]


def in_category(kind: str, want: str) -> bool:
    """Is this kind in that category, at any level, home or extra? `want` is a path ("consumable/drink") or
    its last part ("drink")."""
    k = KINDS.get(kind)
    if not k:
        return False
    cats = chain(k.category, k.also)
    return want in cats or any(c.rsplit("/", 1)[-1] == want for c in cats)


def is_category(want: str) -> bool:
    return want in CATEGORIES or any(c.rsplit("/", 1)[-1] == want for c in CATEGORIES)


def _derive() -> None:
    """Fill the lists other modules imported. Changed in place, so their references stay good."""
    for d in (BLOCKING, SEATS, SEE_THROUGH, ALIASES, DEFAULT_SIZE, LETTERS):
        d.clear()
    BLOCKING.update(k for k, v in KINDS.items() if v.solid)
    SEATS.update(k for k, v in KINDS.items() if v.seat)
    SEE_THROUGH.update(k for k, v in KINDS.items() if v.see_through)
    ALIASES.update({a: k for k, v in KINDS.items() for a in v.aliases if a not in KINDS})  # a kind is never hidden by another's alias
    DEFAULT_SIZE.update({k: v.size for k, v in KINDS.items()})
    LETTERS.update({k: v.letter for k, v in KINDS.items() if v.letter})
    for k in sorted(KINDS):  # no letter of its own: one from its name that nothing else uses
        if k not in LETTERS:
            used = set(LETTERS.values())
            c = next((c for c in k + k.upper() if c.isalpha() and c not in used), "")
            if c:
                LETTERS[k] = c
    VERSION[0] += 1


def add_entries(objects: dict | None = None, tiles: dict | None = None) -> None:
    """Add entries (already checked or not) for this run. Existing names are kept: a scenario's saved copy of an
    entry never replaces the catalog's."""
    tiles = {n: TileKind.model_validate(t) for n, t in (tiles or {}).items() if n not in TILES}
    TILES.update(tiles)
    objs = {n: Kind.model_validate(k) for n, k in (objects or {}).items() if n not in KINDS}
    for n, k in objs.items():
        k.category, k.also = current(k.category), [current(c) for c in k.also if current(c) in CATEGORIES]
        if k.category not in CATEGORIES:  # a category since removed: unsorted until someone sorts it
            logging.getLogger("rehearsal").warning("catalog: %s has no category %r; put in other", n, k.category)
            k.category = "other"
        if resolve(k).consumable and k.uses and not finishing(k):
            # written when `gone` meant "used up": read it as finishing, its meaning then (the file stays as it is)
            k.uses = [u.model_copy(update={"effects": [x.model_copy(update={"gone": None, "finish": k.leaves or ""})
                                                       if x.gone else x for x in u.effects]}) for u in k.uses]
        gaps = [f for f in missing(k) if f != "category"]
        if gaps:  # made before the requirement: kept, and listed in the objects tab until someone fills it in
            logging.getLogger("rehearsal").warning("catalog: %s needs %s", n, ", ".join(gaps))
    for n, k in objs.items():
        _put(n, k)
    if objs or tiles:
        _derive()


def reload() -> None:
    """Built-in entries, then yours (catalog/mine/*.json). A broken file of yours is skipped, with a warning."""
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
            add_entries(d.get("objects"), d.get("tiles"))
            for kind, cat in (d.get("sorted") or {}).items():  # sorted in the objects tab (sort())
                cat = current(cat)
                if kind in RAW and cat in CATEGORIES:
                    _put(kind, RAW[kind].model_copy(update={"category": cat}))
            for other, kind in (d.get("aliases") or {}).items():  # "cold beer" is drawn as the beer (drawer.py)
                if kind in RAW and other not in KINDS and other not in RAW[kind].aliases:
                    _put(kind, RAW[kind].model_copy(update={"aliases": [*RAW[kind].aliases, other]}))
        except (ValueError, ValidationError) as e:
            logging.getLogger("rehearsal").warning("catalog/mine/%s skipped: %s", p.name, e)
    if PLAYED.parent != MINE:  # kept somewhere else (tests): its new kinds aren't in the loop above
        add_entries(played.get("objects"))
    _derive()


reload()


def check_entry(name: str, kind: dict | None = None, tile: dict | None = None, new_category: str = "") -> Kind | TileKind:
    """Check a new entry against the catalog as it is. Raises ValueError saying what's wrong. An object must name
    its category; "other" only with `new_category`, the category it would need (docs/CATEGORIES.md)."""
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
    """Save one of yours to catalog/mine/<name>.json and add it now (replacing your earlier version)."""
    name = name.lower().strip()
    MINE.mkdir(parents=True, exist_ok=True)
    section = "tiles" if isinstance(entry, TileKind) else "objects"
    path = MINE / (re.sub(r"[^a-z0-9]+", "_", name).strip("_") + ".json")
    data = entry.model_dump(exclude_none=True, exclude_defaults=True)
    if section == "objects":
        data = {"category": entry.category, **data}  # always written, "other" too, so it's easy to find and sort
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
    """The categories for prompts, one per path, with what each gives its kinds and requires of them:
    "consumable [gives consumable] [requires finish]; consumable/drink (...) [gives portable, Drink {the}]; ..."."""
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
    """Something saved as "other": a line in the gap log with the category it would need, so the list can grow
    (docs/CATEGORIES.md)."""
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
    """Move a kind to another category (the objects tab). Kept in catalog/mine/_sorted.json, so it works for
    built-in kinds too, and loaded after every entry."""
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
    """Every kind, for the objects tab: what it is, where it's sorted, and where it came from."""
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
                    "finishes": {u.label: leftover(u) for u in finishing(k)},  # use -> what it leaves
                    "from_category": sorted(x for x in defaults_of(k.category, k.also)
                                            if x not in RAW.get(name, k).model_dump(exclude_unset=True)
                                            and not (x == "uses" and RAW.get(name, k).uses))})
    return out


def save_alias(other: str, kind: str) -> None:
    """Another name for a kind, kept in catalog/mine/_aliases.json (a built-in entry can't be replaced)."""
    other, kind = other.lower().strip(), kind.lower().strip()
    path = MINE / "_aliases.json"
    d = json.loads(path.read_text()) if path.exists() else {"aliases": {}}
    d["aliases"][other] = kind
    MINE.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(d, indent=2) + "\n")
    _put(kind, RAW[kind].model_copy(update={"aliases": [*RAW[kind].aliases, other]}))
    _derive()


def entries_used(room) -> dict:
    """The entries a map uses that aren't built in, to save inside a scenario: it then loads anywhere."""
    from rehearsal.state import Room  # noqa: F401 (room is a Room)
    objs = {f.kind for f in room.furniture if f.kind in KINDS and f.kind not in BASE}
    tls = {tile_kind(c.floor) for c in room.key.values()} - BASE - {""}
    for k in objs:  # tiles its uses change to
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
    """The tile kind of a tile's floor: its name, or for older maps the kind with that colour. "" is grass."""
    if not floor:
        return "grass"
    if floor in TILES:
        return floor
    return next((n for n, t in TILES.items() if t.color.lower() == floor.lower()), "")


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
    return {"categories": {k: v.model_dump() for k, v in CATEGORIES.items()},
            "objects": {k: v.model_dump(exclude_none=True) for k, v in KINDS.items()},
            "tiles": {k: v.model_dump() for k, v in TILES.items()}, "palette": pal, "version": VERSION[0]}
