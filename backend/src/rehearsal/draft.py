"""A scenario being built: edit operations, a record of every edit, and undo.

The builder agent and the editor screen use the same operations, so what the agent does shows up on the
map exactly as if you'd done it, and any step can be undone. Every operation checks its input and says
what it did (or why it couldn't) in plain words, which is what the agent reads back.

The draft is a scenario file: story fields, a "room" (the tile map, see state.Room), characters with "start"
places, and events. An old draft or scenario with a "layout" is turned into tiles when it's loaded.
"""

import copy
import json
import os
from datetime import datetime
from pathlib import Path
from typing import Callable, Literal

from pydantic import BaseModel, ValidationError

from rehearsal import library, llm
from rehearsal.catalog import KINDS, Kind, TileKind, category_list, doorways, in_wall, kind_of
from rehearsal.catalog import tiles as tiles_of
from rehearsal.builder import Event, Person, Story, _apply_people, _slug
from rehearsal.looks import Looks
from rehearsal.layout import (DEFAULT_SIZE, KIND_ALIASES, FurnSpec, Layout, LayoutError, _floor, _free_beside, _place, ascii_map,
                              build, resolve_scenario)
from rehearsal.state import Need, Room, Routine, Situation, World, Condition, STATS

EMPTY = {"scenario_id": "", "title": "", "premise": "", "setting": "", "player_goal": "", "start_time": "14:00",
         "room": None, "characters": [], "events": []}


class Step(BaseModel):
    """One entry in the record: who did what, and what came of it."""

    n: int
    who: str  # "agent" or "you"
    tool: str
    args: dict
    result: str
    ok: bool


class Draft:
    def __init__(self, data: dict | None = None):
        self.data: dict = copy.deepcopy(data) if data else copy.deepcopy(EMPTY)
        if self.data.get("layout") and not self.data.get("room"):
            room, _ = build(Layout.model_validate(self.data["layout"]))
            self.data["room"] = room.model_dump()
        self.data.pop("layout", None)
        self.steps: list[Step] = []
        self.undo_stack: list[dict] = []
        self.version = 0
        self.backend = llm.choose_backend()  # for what needs the model: planning routines, trying the scenario
        self.tried: tuple[int, list[str]] | None = None  # the last try_scenario: (draft version, its problems)

    # ------------------------------------------------------------ running operations

    def run(self, tool: str, args: dict, who: str = "agent") -> tuple[str, bool]:
        """Do one operation. Changes are kept only if the operation succeeds."""
        op = TOOLS.get(tool)
        if op is None:
            return f"no tool called {tool}", False
        before = copy.deepcopy(self.data)
        try:
            result = op.fn(self, **op.parse(args))
            ok = True
        except (ValueError, KeyError, TypeError, ValidationError, LayoutError) as e:
            self.data = before
            result, ok = f"couldn't do that: {_plain(e)}", False
            if who == "agent":  # the builder hit a wall: log it, whether or not it reports a gap itself
                log_gap(self, {"kind": "tool error", "tool": tool, "args": json.dumps(args)[:2000], "error": _plain(e)})
        changed = ok and self.data != before
        if changed:
            self.undo_stack.append(before)
            self.version += 1
        self.steps.append(Step(n=len(self.steps) + 1, who=who, tool=tool, args=args, result=result, ok=ok))
        return result, ok

    def undo(self) -> str:
        if not self.undo_stack:
            return "nothing to undo"
        self.data = self.undo_stack.pop()
        self.version += 1
        self.steps.append(Step(n=len(self.steps) + 1, who="you", tool="undo", args={}, result="undid the last change", ok=True))
        return "undid the last change"

    # ------------------------------------------------------------ views

    def room(self) -> Room:
        if not self.data.get("room"):
            raise ValueError("there's no place yet; start with set_layout (a quick sketch) or resize_map and draw_room")
        return Room.model_validate(self.data["room"])

    def save_room(self, room: Room) -> list[str]:
        """Store the map, after moving each landmark to the free spot beside its furniture."""
        from rehearsal.world_map import blocked
        walls = blocked(room)
        named = {f.landmark: f for f in room.furniture if f.landmark}
        for name, f in named.items():
            t = room.spots.get(name)
            beside = t is not None and tuple(t) not in walls and f.x - 1 <= t[0] <= f.x + f.w and f.y - 1 <= t[1] <= f.y + f.h
            if not beside:
                spot = _free_beside(room, f)
                if spot:
                    room.spots[name] = spot
                else:
                    room.spots.pop(name, None)
        room.spots = {k: v for k, v in room.spots.items() if k in named or tuple(v) not in walls}
        self.data["room"] = room.model_dump()
        return []

    def rooms(self) -> list[dict]:
        """Where each area is on the map, for the hand editor."""
        if not self.data.get("room"):
            return []
        return [{"name": a.name, "x": a.x, "y": a.y, "w": a.w, "h": a.h, "floor": a.floor, "outside": a.outside}
                for a in self.room().areas if a.name != "lawn"]

    def world(self) -> tuple[World | None, list[str]]:
        """The draft as a playable world, and everything wrong with it."""
        if not self.data.get("room"):
            return None, ["no place yet"]
        d, problems = resolve_scenario({**self.data, "scenario_id": self.data.get("scenario_id") or "draft"})
        from rehearsal import catalog
        for f in (d.get("room") or {}).get("furniture", []):
            if f.get("kind") not in catalog.KINDS:
                problems.append(f"{f.get('id')} is a {f.get('kind')!r}, which isn't in the catalog (shown as ?): "
                                "make it with make_object, or change or remove it")
        if not any(c.get("is_player") for c in d["characters"]):
            problems.append("there's no player yet (set_story adds them)")
        try:
            w = World.model_validate(d)
        except ValidationError as e:
            return None, problems + [_plain(e)]
        from rehearsal.errands import routine_problems
        problems += [f"{c.name}'s routine \"{r.what}\" can't run: {why}; set it again with set_routines"
                     for c, r, why in routine_problems(w)]
        return w, problems


class Tool:
    def __init__(self, fn: Callable, model: type[BaseModel] | None, desc: str):
        self.fn, self.model, self.desc, self.name = fn, model, desc, fn.__name__

    def parse(self, args: dict) -> dict:
        if self.model is None:
            return {}
        return {"a": self.model.model_validate(args)}

    def schema(self) -> dict:
        if self.model is None:
            return {"type": "object", "properties": {}}
        return self.model.model_json_schema()


TOOLS: dict[str, Tool] = {}


def tool(model: type[BaseModel] | None, desc: str):
    def wrap(fn):
        TOOLS[fn.__name__] = Tool(fn, model, desc)
        return fn
    return wrap


def _plain(e: Exception) -> str:
    if isinstance(e, ValidationError):
        return "; ".join(f"{'.'.join(str(p) for p in err['loc'])}: {err['msg']}" for err in e.errors()[:4])
    return str(e).strip("'\"")


def _summary(d: Draft) -> str:
    w, problems = d.world()
    return ("Map problems: " + "; ".join(problems)) if problems else "Map OK."


# ---------------------------------------------------------------- looking

def _ruled(text: str) -> str:
    """The text map with x along the top and y down the side, so tiles can be named exactly."""
    lines = text.split("\n")
    rows = [l for l in lines if l and not l[0].isdigit() or (l and "=" not in l)]
    grid, legend = lines[:len(rows)], lines[len(rows):]
    w = max((len(r) for r in grid), default=0)
    head = ["    " + "".join(str(x // 10) if x % 10 == 0 else " " for x in range(w)),
            "    " + "".join(str(x % 10) for x in range(w))]
    return "\n".join(head + [f"{y:3d} {row}" for y, row in enumerate(grid)] + legend)


@tool(None, "See the draft: a text map (# wall, + door, letters furniture, digits people), the rooms, furniture "
            "ids, landmarks, people and where they start, the story fields, and any problems. Use it after changes.")
def look(d: Draft) -> str:
    out = []
    s = d.data
    out.append(f"TITLE: {s.get('title') or '(none)'}\nPREMISE (player only): {s.get('premise') or '(none)'}\n"
               f"SETTING (everyone): {s.get('setting') or '(none)'}\nGOAL: {s.get('player_goal') or '(none)'}\n"
               f"START: {s.get('start_time')}")
    w, problems = d.world()
    if w is not None:
        from rehearsal import things
        people = {c.id: tuple(c.pos) for c in w.characters}
        out.append(_ruled(ascii_map(w.room, people)))
        r = w.room
        out.append(f"MAP: {r.width} wide x {r.height} tall. Tiles are [x, y]; x grows east, y grows south.")
        out.append("AREAS: " + "; ".join(
            f"{a.name} ({'outside' if a.outside else 'inside'}, around [{a.x}, {a.y}] to [{a.x + a.w - 1}, {a.y + a.h - 1}]"
            f"{', ' + a.desc if a.desc else ''})" for a in r.areas if a.name != "lawn"))
        out.append("DOORS: " + ("; ".join(f"{f.id} at [{f.x}, {f.y}] ({f.state or 'open'}{', ' + f.label if f.label else ''})"
                                         for f in r.furniture if in_wall(f)) or "none"))
        out.append("FURNITURE (id: kind at [x, y] w x h): " + "; ".join(
            f"{f.id}: {f.kind} at [{f.x}, {f.y}] {f.w}x{f.h}{' \"' + f.label + '\"' if f.label else ''}"
            f"{' landmark ' + f.landmark if f.landmark else ''}"
            f"{' holding ' + things.contents(w, f) if things.contents(w, f) else ''}" for f in r.furniture if not in_wall(f)))
        out.append("LANDMARKS: " + (", ".join(w.room.spots) or "none"))
        if w.room.floors:
            stairs = [f for f in w.room.furniture if f.link]
            out.append("FLOORS (each drawn as its own block beside the ground floor; '.' in a block is open air): " + "; ".join(
                f"{f.name} (level {f.level}) is the block [{f.x}, {f.y}] to [{f.x + f.w - 1}, {f.y + f.h - 1}]; its tile "
                f"[{f.x}, {f.y}] is over ground tile [{f.over[0]}, {f.over[1]}]" for f in w.room.floors)
                + ". STAIRS: " + (", ".join(f"{f.id} at [{f.x}, {f.y}] goes to {f.link}" for f in stairs) or "none"))
    for c in s.get("characters", []):
        who = "PLAYER" if c.get("is_player") else c.get("role", "")
        linked = f" [library: {c['profile']}]" if c.get("profile") else ""
        out.append(f"PERSON {c['id']} ({c['name']}, {who}){linked}: starts at {c.get('start') or c.get('pos')}; "
                   f"traits {c.get('traits', [])}; activity: {c.get('activity', '')}; private: {c.get('private', '')}"
                   + (f"; holding {', '.join(c['holding'])}" if c.get("holding") else ""))
        prof = library.get(c["profile"]) if c.get("profile") else None
        if prof and prof.habits:
            out.append(f"  habits (library): {'; '.join(prof.habits)}")
        upset = (prof.when_upset if prof else "") or c.get("when_upset", "")
        if not c.get("is_player"):
            out.append(f"  when upset: {upset or '(unknown)'}")
        for n in c.get("needs", []):
            need = Need(**n)
            fed = [r["what"] for r in c.get("routines", []) if r.get("need") == need.name]
            out.append(f"  need {need.name}: starts {need.level:.0f}, -{need.per_hour:g}/h, low below {need.low:g}"
                       f" ({need.feeling or 'no feeling'}); filled by uses with {need.filled_by or 'nothing'}"
                       + (f" and routine {', '.join(fed)}" if fed else ""))
        for b in c.get("bothers", []):
            when = ", ".join(f"{k} {v}" for k, v in b.items() if k not in ("label", "mood") and v)
            out.append(f"  mood while {when}: {b['label']} ({b['mood']:+d})")
        for r in c.get("routines", []):
            when = ", ".join(x for x in (f"every {r['every']:g} min" if r.get("every") else "",
                                         f"from {r['start']}" if r.get("start") else "", f"until {r['end']}" if r.get("end") else "",
                                         f"set-up at {r['at']}" if r.get("at") else "") if x) or "once"
            out.append(f"  routine: {r['what']} ({when}): " + " / ".join(st["text"] for st in r["steps"])
                       + (f"; needs {', '.join(r['needs'])}" if r.get("needs") else ""))
    for e in s.get("events", []):
        out.append(f"EVENT {e['id']} (after {e['earliest_minute']} min): {e['text']}")
    lib = library.all_profiles()
    out.append("LIBRARY (saved characters; use one with set_person profile=<id>): " + ("; ".join(
        f"{p.id}: {p.name}" + (f" ({p.about[:80]})" if p.about else "") for p in lib) or "empty"))
    problems = problems_left(d)
    out.append("PROBLEMS: " + ("; ".join(problems) if problems else "none"))
    return "\n".join(out)


def problems_left(d: Draft) -> list[str]:
    """Everything still wrong with the draft, as look lists it: the map's and the world's problems, people with no
    'when upset', and what the last try_scenario found (or that it hasn't been tried since the last change, when
    there's a model to try it with). The builder can't finish while any is left (agent.BuildSession)."""
    w, problems = d.world()
    s = d.data
    missing = []
    for c in s.get("characters", []):
        prof = library.get(c["profile"]) if c.get("profile") else None
        upset = (prof.when_upset if prof else "") or c.get("when_upset", "")
        if not c.get("is_player") and not upset and (c.get("looks") or {}).get("species", "") in ("", "person"):
            missing.append(c["name"])
    if missing:
        problems = [*problems, "nobody knows what " + ", ".join(missing) + " do(es) when upset: ask the user, or "
                    "write your best guess with change_person when_upset (or save_to_library) and say it's a guess"]
    if w is not None and s.get("characters") and d.backend != "mock":
        if d.tried is None or d.tried[0] != d.version:
            problems = [*problems, "not tried since the last change: call try_scenario (with things a player would "
                        "try here) and fix what it finds"]
        else:
            problems = [*problems, *d.tried[1]]
    return problems


class ViewFrom(BaseModel):
    person: str  # character id


@tool(ViewFrom, "What one person would perceive from where they start: where they are, who they can see and "
                "hear, what's near them. Use it to check privacy and sight lines (can the manager see the player's screen?).")
def view_from(d: Draft, a: ViewFrom) -> str:
    from rehearsal.perception import perceive
    from rehearsal.world_map import hearing

    w, _ = d.world()
    if w is None:
        raise ValueError("there's no place yet")
    c = next((c for c in w.characters if c.id == a.person), None)
    if c is None:
        raise ValueError(f"no person {a.person!r}")
    from rehearsal.state import sense
    hear = [f"{o.name}: {hearing(w, tuple(o.pos), tuple(c.pos), sense(c, 'hearing'))}" for o in w.characters if o.id != c.id]
    return perceive(w, c) + "\nWould hear each person talking normally: " + ", ".join(hear)


# ---------------------------------------------------------------- the place
#
# The map is a grid of tiles (see state.Room). set_layout sketches a whole place quickly from rooms in rows;
# every other tool changes tiles, areas, doors and furniture directly, so any shape can be made.

def _rect(r: list[int]) -> list[tuple[int, int]]:
    if len(r) != 4 or r[2] < 1 or r[3] < 1:
        raise ValueError("a rectangle is [x, y, width, height] with width and height at least 1")
    x, y, w, h = r
    return [(xx, yy) for yy in range(y, y + h) for xx in range(x, x + w)]


def _tiles(rect: list[int], tiles: list[list[int]]) -> list[tuple[int, int]]:
    out = (_rect(rect) if rect else []) + [(t[0], t[1]) for t in tiles if len(t) == 2]
    if not out:
        raise ValueError("give `rect` [x, y, width, height] or `tiles` [[x, y], ...]")
    return out


def _in_map(room: Room, ts) -> None:
    bad = [t for t in ts if not (0 <= t[0] < room.width and 0 <= t[1] < room.height)]
    if bad:
        raise ValueError(f"{list(bad[0])} is off the map ({room.width}x{room.height}); grow it with resize_map")


def _check_state(kind: str, state: str) -> None:
    """A state given for an object must be one its kind has: anything else matches no use and no mood rule."""
    k = KINDS.get(kind)
    if state and k is not None and state not in k.states:
        raise ValueError(f"a {kind} has no state {state!r}" + (f" (its states: {', '.join(k.states)})" if k.states else
                                                                " (it has no states)"))


def _unique_id(room: Room, base: str) -> str:
    base = _slug(base) or "thing"
    ids = {f.id for f in room.furniture}
    out, n = base, 1
    while out in ids:
        n += 1
        out = f"{base}{n}"
    return out


def _furn(room: Room, fid: str):
    f = next((f for f in room.furniture if f.id == fid), None)
    if f is None:
        raise ValueError(f"no furniture or door {fid!r}")
    return f


def _on(room: Room, f) -> list:
    """The things standing on f (on_top kinds on its tiles), if f is a surface."""
    from rehearsal import catalog
    if not (catalog.KINDS.get(f.kind) and catalog.KINDS[f.kind].surface):
        return []
    tiles = {(f.x + dx, f.y + dy) for dx in range(f.w) for dy in range(f.h)}
    return [g for g in room.furniture if g.id != f.id and catalog.KINDS.get(g.kind) and catalog.KINDS[g.kind].on_top
            and (g.x, g.y) in tiles]


def _fits_at(room: Room, f, ignore: str | set = "") -> str:
    """Why a piece can't stand where it is ('' if it can)."""
    from rehearsal.world_map import BLOCKING
    tiles = [(f.x + dx, f.y + dy) for dx in range(f.w) for dy in range(f.h)]
    if any(not (0 <= t[0] < room.width and 0 <= t[1] < room.height) for t in tiles):
        return "it would be off the map"
    walls = room.wall_tiles()
    if any(t in walls for t in tiles):
        return "it would be inside a wall"
    from rehearsal import catalog
    kind = catalog.KINDS.get(f.kind)
    skip = {f.id} | ({ignore} if isinstance(ignore, str) else set(ignore))
    others = [g for g in room.furniture if g.id not in skip and not in_wall(g)]
    taken = {(g.x + dx, g.y + dy): g for g in others for dx in range(g.w) for dy in range(g.h)}
    under = [taken[t] for t in tiles if t in taken]
    if under:
        if not (kind and kind.on_top):
            return "something else is already there" + ("" if kind is None else
                   " (only things with on_top can share a tile, standing on a surface like a table)")
        top = [g for g in under if catalog.KINDS.get(g.kind) and catalog.KINDS[g.kind].on_top]
        if top:
            return f"{top[0].label or top[0].kind} is already standing there"
        if len(under) < len(tiles) or not all(catalog.KINDS.get(g.kind) and catalog.KINDS[g.kind].surface for g in under):
            return "it can only stand on the floor or wholly on a surface (a table, desk, counter or shelf)"
    doors = list(doorways(room))
    if f.kind in BLOCKING and any(abs(t[0] - d[0]) + abs(t[1] - d[1]) <= 1 for t in tiles for d in doors):
        return "it would block a doorway"
    return ""


@tool(Layout, "Sketch the whole place at once (the first draft): rows of rooms north to south, doors, "
              "open_between, outside strips, furniture. It replaces the map. After that, change things with the "
              "tile tools (draw_room, paint, add_door, place_furniture...). One tile is about a meter.")
def set_layout(d: Draft, a: Layout) -> str:
    for f in a.furniture:
        if not f.id:
            ids = {g.id for g in a.furniture}
            base, n = _slug(f.label.removeprefix("the ")) or _slug(f.kind), 1
            f.id = base
            while f.id in ids - {f.id} or sum(g.id == f.id for g in a.furniture) > 1:
                n += 1
                f.id = f"{base}{n}"
    room, warnings = build(a)
    d.save_room(room)
    return "Place set. " + (" ".join(warnings) + " " if warnings else "") + _summary(d)


class DrawRoom(BaseModel):
    name: str  # lowercase: "kitchen", "back yard"
    rect: list[int]  # the floor: [x, y, width, height] in map tiles; walls go around it
    floor: str = "wood"  # wood, carpet, tile, concrete, stone, linoleum, marble, dark wood, rug, grass, or "#rrggbb"
    desc: str = ""
    outside: bool = False  # a yard, patio or street: no walls, not under the roof


@tool(DrawRoom, "Draw a room: a rectangle of floor with walls around it (walls it shares with a room next door are "
                "kept). Draw it again with the same name to make an L-shape or bigger room. `outside` areas get "
                "no walls. Add doors afterwards. Furniture now under a new wall is removed.")
def draw_room(d: Draft, a: DrawRoom) -> str:
    room = d.room()
    inner = _rect(a.rect)
    _in_map(room, inner)
    name = a.name.strip().lower()
    if not name or name == "lawn":
        raise ValueError("give the room a name")
    cur = room.area(name)
    if cur is None:
        from rehearsal.state import Area
        room.areas.append(Area(name=name))
        cur = room.area(name)
    cur.desc = a.desc or cur.desc
    cur.floor = _floor(a.floor)
    cur.outside = a.outside
    room.paint(inner, floor=cur.floor, area=name, wall=False)
    lost = []
    if not a.outside:
        x, y, w, h = a.rect
        ring = {(xx, yy) for xx in range(x - 1, x + w + 1) for yy in (y - 1, y + h)} | \
               {(xx, yy) for yy in range(y, y + h) for xx in (x - 1, x + w)}
        doors = doorways(room)
        own = set(room.area_tiles(name))
        ring = {t for t in ring if 0 <= t[0] < room.width and 0 <= t[1] < room.height and t not in doors and t not in own}
        room.paint(ring, wall=True)
        for f in list(room.furniture):
            if not in_wall(f) and any((f.x + dx, f.y + dy) in ring for dx in range(f.w) for dy in range(f.h)):
                room.furniture.remove(f)
                lost.append(f.id)
    warnings = d.save_room(room)
    return (f"Drew the {name}." + (f" Removed {', '.join(lost)} (under the new wall)." if lost else "")
            + " " + " ".join(warnings) + " " + _summary(d))


class Paint(BaseModel):
    rect: list[int] = []  # [x, y, width, height]
    tiles: list[list[int]] = []  # or single tiles [[x, y], ...]
    floor: str = ""  # a floor name or "#rrggbb"; "" = keep
    area: str | None = None  # which area these tiles belong to; "" = none (open ground); None = keep
    wall: bool | None = None  # true = wall, false = no wall; None = keep
    ground: bool = False  # true = plain grass, no area, no wall (an eraser)


@tool(Paint, "Change tiles directly: floor, which area they belong to, wall or not, or erase back to grass "
             "(ground). Only the parts given change. Use it for anything draw_room can't do: knock out a wall, "
             "add a wall, a path, a pond, a patch of carpet.")
def paint(d: Draft, a: Paint) -> str:
    room = d.room()
    ts = _tiles(a.rect, a.tiles)
    _in_map(room, ts)
    if a.ground:
        n = room.paint(ts, floor="", area="", wall=False)
    else:
        if a.area and not room.area(a.area):
            from rehearsal.state import Area
            room.areas.append(Area(name=a.area, floor=_floor(a.floor) if a.floor else ""))
        n = room.paint(ts, floor=_floor(a.floor) if a.floor else None, area=a.area, wall=a.wall)
    if a.wall:  # a wall can't stand on furniture, and a door stays a door
        room.furniture = [f for f in room.furniture if in_wall(f)
                          or not any((f.x + dx, f.y + dy) in set(ts) for dx in range(f.w) for dy in range(f.h))]
    if a.wall is False or a.ground:
        room.furniture = [f for f in room.furniture if not (in_wall(f) and tiles_of(f) & set(ts))]
    warnings = d.save_room(room)
    return f"Painted {n} tiles. " + " ".join(warnings) + " " + _summary(d)


class AreaChange(BaseModel):
    name: str
    new_name: str = ""
    desc: str = ""
    floor: str = ""  # repaint all its tiles with this floor
    outside: bool | None = None
    remove: bool = False  # its tiles become plain ground (walls stay)


@tool(AreaChange, "Rename an area, describe it, give it a new floor, mark it outside or inside, or remove it.")
def change_area(d: Draft, a: AreaChange) -> str:
    room = d.room()
    ar = room.area(a.name)
    if ar is None:
        raise ValueError(f"no area called {a.name}")
    tiles = room.area_tiles(a.name)
    if a.remove:
        room.paint(tiles, floor="", area="", wall=False)
        room.areas = [x for x in room.areas if x.name != a.name]
        room.furniture = [f for f in room.furniture if in_wall(f) or (f.x, f.y) not in set(tiles)]
    else:
        if a.new_name:
            new = a.new_name.strip().lower()
            if room.area(new):
                raise ValueError(f"there's already an area called {new}")
            room.paint(tiles, area=new, sync=False)
            ar.name = new
            _rename_starts(d, a.name, new)
        if a.floor:
            ar.floor = _floor(a.floor)
            room.paint(tiles, floor=ar.floor, sync=False)
        ar.desc = a.desc or ar.desc
        if a.outside is not None:
            ar.outside = a.outside
        room.sync()
    d.save_room(room)
    return f"{'Removed' if a.remove else 'Changed'} the {a.name}. " + _summary(d)


def _rename_starts(d: Draft, old: str, new: str) -> None:
    for c in d.data.get("characters", []):
        if c.get("start") == old:
            c["start"] = new


class AddDoor(BaseModel):
    tile: list[int] = []  # a wall tile [x, y] with floor on both sides
    between: list[str] = []  # or: two areas; the door goes in the middle of the wall they share
    id: str = ""
    label: str = ""  # "the front door"
    state: str = "closed"  # open / closed
    kind: str = "door"  # anything that goes in a wall: "door", "double door"


@tool(AddDoor, "Put a door in a wall: at a wall tile, or in the middle of the wall two areas share.")
def add_door(d: Draft, a: AddDoor) -> str:
    from rehearsal.state import Furniture
    room = d.room()
    kind = kind_of(a.kind or "door")
    k = KINDS.get(kind)
    if not k or not k.in_wall:
        raise ValueError(f"{a.kind} isn't something that goes in a wall; those are: "
                         + ", ".join(n for n, v in KINDS.items() if v.in_wall))
    n = max(k.size)  # a wide door runs along the wall
    walls = room.wall_tiles()
    taken = doorways(room)
    side = lambda t: ([(t[0] - 1, t[1]), (t[0] + 1, t[1])], [(t[0], t[1] - 1), (t[0], t[1] + 1)])  # noqa: E731

    def run(t):
        """The tiles a door starting at t would take, along the wall: left-right if the wall runs that way."""
        flat = not room.cell((t[0], t[1] - 1)).wall and not room.cell((t[0], t[1] + 1)).wall
        return [(t[0] + i, t[1]) if flat else (t[0], t[1] + i) for i in range(n)]

    def ok_tile(t, pair=None):
        if t not in walls or t in taken:
            return False
        for p, q in side(t):
            ap, aq = room.cell(p), room.cell(q)
            if not ap.wall and not aq.wall:
                if pair is None:
                    return True
                if {ap.area or "lawn", aq.area or "lawn"} == set(pair):
                    return True
        return False

    def ok(t, pair=None):
        return all(ok_tile(u, pair) for u in run(t))
    if a.tile:
        t = (a.tile[0], a.tile[1])
        if not ok(t):
            raise ValueError(f"{a.tile} isn't a wall with floor on both sides" + (f" for all {n} tiles" if n > 1 else ""))
    elif len(a.between) == 2:
        pair = [b.strip().lower() for b in a.between]
        for p in pair:
            if p != "lawn" and not room.area(p):
                raise ValueError(f"no area called {p}")
        cand = sorted(t for t in walls if ok(t, pair))
        if not cand:
            raise ValueError(f"the {pair[0]} and the {pair[1]} don't share a wall" + (f" {n} tiles long" if n > 1 else ""))
        t = cand[len(cand) // 2]
    else:
        raise ValueError("give `tile` or two areas in `between`")
    tl = run(t)
    w, h = (tl[-1][0] - t[0] + 1, tl[-1][1] - t[1] + 1)
    beside = [room.cell(u) for pair in side(t) for u in pair if not room.cell(u).wall]  # the floor on each side
    fid = _unique_id(room, a.id or f"door {next((c.area for c in beside if c.area), 'outside')}")
    room.furniture.append(Furniture(id=fid, kind=kind, x=t[0], y=t[1], w=w, h=h, label=a.label,
                                    state=a.state or ("closed" if "closed" in k.states else k.default_state)))
    d.save_room(room)
    return f"Added {kind} {fid} at {list(t)}. " + _summary(d)


class DoorChange(BaseModel):
    id: str
    state: str = ""  # open / closed; "" = keep
    label: str = ""
    remove: bool = False  # the wall stays


@tool(DoorChange, "Open, close, relabel or remove a door (removing it leaves plain wall).")
def change_door(d: Draft, a: DoorChange) -> str:
    room = d.room()
    f = _furn(room, a.id)
    if not in_wall(f):
        raise ValueError(f"{a.id} isn't a door")
    _check_state(f.kind, a.state)
    if a.remove:
        room.furniture.remove(f)
    else:
        f.state = a.state or f.state
        f.label = a.label or f.label
    d.save_room(room)
    return f"{'Removed' if a.remove else 'Changed'} {a.id}. " + _summary(d)


class PlaceFurniture(BaseModel):
    kind: str  # desk, table, chair, counter, sofa, bed, pet bed, shelf, tv, board, plant, bench, bin, window, glass, car, tree
    tile: list[int] = []  # its north-west corner on the map [x, y]
    room: str = ""  # or: an area, with `place`
    place: str = "center"  # north/south/east/west wall, center, corner, rows
    count: int = 1  # with room/place
    size: list[int] = []  # [width, height] in tiles; [] = the usual size
    label: str = ""  # "Priya's desk"; "" for plain pieces
    id: str = ""
    chairs: int = 0  # chairs beside each piece (desks, tables)
    landmark: str = ""  # name for the spot beside it that people can walk to ("coffee_machine")
    state: str = ""


@tool(PlaceFurniture, "Put furniture on the map: at an exact `tile`, or roughly with `room` + `place` (and `count`). "
                      "Kinds with on_top (a mug, a bowl) can go on a tile of a desk, counter, shelf or bench; moving "
                      "or removing that surface takes them with it.")
def place_furniture(d: Draft, a: PlaceFurniture) -> str:
    from rehearsal.state import Furniture, Rect
    room = d.room()
    kind = KIND_ALIASES.get(a.kind.lower().strip(), a.kind.lower().strip())
    from rehearsal import catalog
    if kind not in catalog.KINDS:
        raise ValueError(f"there's no kind of object called {a.kind}: make it first with make_object, or use one of "
                         + ", ".join(sorted(catalog.KINDS)))
    _check_state(kind, a.state)
    size = tuple(a.size[:2]) if len(a.size) >= 2 else DEFAULT_SIZE.get(kind, (1, 1))
    if a.tile:
        f = Furniture(id=_unique_id(room, a.id or a.label.removeprefix("the ") or kind), kind=kind, x=a.tile[0], y=a.tile[1],
                      w=size[0], h=size[1], label=a.label, state=a.state, landmark=a.landmark)
        why = _fits_at(room, f)
        if why:
            raise ValueError(f"{kind} can't go at {a.tile}: {why}")
        room.furniture.append(f)
        placed = [f]
        for _ in range(a.chairs):
            spot = _free_beside(room, f)
            if spot:
                room.furniture.append(Furniture(id=_unique_id(room, "chair"), kind="chair", x=spot[0], y=spot[1]))
        warnings: list[str] = []
    else:
        ar = room.area(a.room)
        if ar is None:
            raise ValueError(f"no area called {a.room!r}; give `tile` or an existing area")
        spec = FurnSpec(kind=kind, room=a.room, place=a.place, count=a.count, size=list(size), label=a.label,
                        id=a.id, chairs=a.chairs, landmark=a.landmark, state=a.state)
        warnings = []
        placed = _place(room, Rect(x=ar.x, y=ar.y, w=ar.w, h=ar.h), kind, size, spec,
                        lambda base: _unique_id(room, base), warnings)
        if not placed:
            raise ValueError(" ".join(warnings) or f"no room for a {kind} there")
        if a.landmark:
            placed[0].landmark = a.landmark
    d.save_room(room)
    return f"Placed {', '.join(f.id for f in placed)}. " + " ".join(warnings) + " " + _summary(d)


class FurnChange(BaseModel):
    id: str
    tile: list[int] = []  # move it: its new north-west corner [x, y]
    turn: bool = False  # turn it 90 degrees
    size: list[int] = []  # [width, height]
    label: str = ""
    landmark: str = ""
    state: str = ""
    contains: dict[str, int] | None = None  # a container's starting contents, by kind: {} empty; leave out to keep
    remove: bool = False


@tool(FurnChange, "Move, turn, resize, relabel or remove a piece of furniture by id. Empty keeps the current value. "
      "`contains` sets what a container (a fruit bowl, a cooler) starts with, by kind: {\"apple\": 1} for one last "
      "apple, {} for empty. Without it, it starts with what its kind holds.")
def change_furniture(d: Draft, a: FurnChange) -> str:
    room = d.room()
    f = _furn(room, a.id)
    _check_state(f.kind, a.state)
    riders = _on(room, f)  # things standing on it go where it goes
    if a.remove:
        for g in [f, *riders]:
            room.furniture.remove(g)
            room.spots.pop(g.landmark, None) if g.landmark else None
        d.save_room(room)
        return f"Removed {a.id}" + (f" and what stood on it ({', '.join(g.id for g in riders)})" if riders else "") + ". " + _summary(d)
    if a.tile:
        for g in riders:
            g.x, g.y = g.x + a.tile[0] - f.x, g.y + a.tile[1] - f.y
        f.x, f.y = a.tile[0], a.tile[1]
    if a.turn:
        f.w, f.h = f.h, f.w
    if len(a.size) >= 2:
        f.w, f.h = a.size[0], a.size[1]
    f.label = a.label or f.label
    f.state = a.state or f.state
    if a.contains is not None:
        k = KINDS.get(f.kind)
        from rehearsal.catalog import in_category
        if not k or not (k.contains or in_category(f.kind, "containers")):
            raise ValueError(f"{a.id} isn't a container")
        bad = [kd for kd in a.contains if kd not in KINDS]
        if bad:
            raise ValueError(f"no kind {', '.join(bad)} in the catalog")
        f.contains = {kd: max(0, min(n, 50)) for kd, n in a.contains.items()}
    if a.landmark:
        room.spots.pop(f.landmark, None) if f.landmark else None
        f.landmark = a.landmark
    if not in_wall(f):
        why = _fits_at(room, f, {g.id for g in riders})
        if why:
            raise ValueError(f"{a.id} can't go there: {why}")
        off = [g.id for g in riders if _fits_at(room, g)]  # turned or made smaller: some no longer fit on it
        if off:
            raise ValueError(f"{', '.join(off)} would no longer fit on {a.id}; move or remove them first")
    d.save_room(room)
    starts = "" if f.contains is None else f" It starts with {', '.join(f'{n} {kd}' for kd, n in f.contains.items()) or 'nothing'} in it."
    return f"Changed {a.id}.{starts} " + _summary(d)


class AddFloor(BaseModel):
    name: str  # "upstairs", "second floor", "basement"
    level: int = 1  # 1 is above the ground floor, 2 above that, -1 a basement
    over: list[int] = []  # [x, y, width, height] of the ground floor it covers; [] = the whole building


@tool(AddFloor, "Add a floor above (or below) the ground floor: a house with an upstairs, an office on the third "
                "floor, a basement. The map grows east and the new floor gets its own empty block there (open air), "
                "the same size as the part of the ground floor it covers. Draw its rooms in that block with draw_room "
                "and paint, add furniture as usual, then join the floors with add_stairs. Only the shown floor is "
                "drawn in the game; nobody sees through a floor, and talk through one is muffled.")
def add_floor(d: Draft, a: AddFloor) -> str:
    from rehearsal.state import Floor
    room = d.room()
    if any(f.name == a.name for f in room.floors):
        raise ValueError(f"there's already a floor called {a.name}")
    if a.level == 0:
        raise ValueError("level 0 is the ground floor; use 1 for upstairs or -1 for a basement")
    b = room.building
    ox, oy, w, h = a.over if len(a.over) == 4 else ((b.x, b.y, b.w, b.h) if b else (0, 0, room.width, room.height))
    x = room.width + 1  # one tile of ground between blocks
    room.resize(east=w + 1)
    room.floors.append(Floor(name=a.name, level=a.level, x=x, y=oy, w=w, h=h, over=(ox, oy)))
    d.save_room(room)
    return (f"Added {a.name}: its block is [{x}, {oy}] to [{x + w - 1}, {oy + h - 1}], over ground [{ox}, {oy}] to "
            f"[{ox + w - 1}, {oy + h - 1}] (a tile [x, y] there is over ground [x - {x - ox}, y]). Draw its rooms "
            f"inside the block, then add_stairs. " + _summary(d))


class AddStairs(BaseModel):
    at: list[int]  # [x, y]: where the stairs start, on the lower floor (they're 1 wide, 2 long, going south)
    to: str  # the floor they lead to: a floor's name, or "ground"
    label: str = "the stairs"


@tool(AddStairs, "Put stairs between two floors: at a tile of one floor, and at the same spot of the floor they lead "
                 "to (worked out for you), joined so people can walk up and down. Both spots need 1x2 of free floor.")
def add_stairs(d: Draft, a: AddStairs) -> str:
    from rehearsal.state import Furniture
    from rehearsal.world_map import walkable
    room = d.room()
    start = (a.at[0], a.at[1])
    target = None if a.to in ("ground", "ground floor", "") else next((f for f in room.floors if f.name == a.to), None)
    if a.to not in ("ground", "ground floor", "") and target is None:
        raise ValueError(f"no floor called {a.to}; floors: {', '.join(f.name for f in room.floors) or 'none'}")
    if room.floor_at(start) is target:
        raise ValueError("the stairs must lead to another floor")
    px, py = room.on_plan(start)
    end = (px - target.over[0] + target.x, py - target.over[1] + target.y) if target else (px, py)
    for t in (start, end):
        if not all(walkable(room, (t[0], t[1] + i)) for i in range(2)):
            raise ValueError(f"[{t[0]}, {t[1]}] and the tile south of it must be free floor (draw the room there first)")
    n = sum(1 for f in room.furniture if f.kind == "stairs")
    lower, upper = f"stairs_{n + 1}", f"stairs_{n + 2}"
    room.furniture += [Furniture(id=lower, kind="stairs", x=start[0], y=start[1], h=2, label=a.label, link=upper),
                       Furniture(id=upper, kind="stairs", x=end[0], y=end[1], h=2, label=a.label, link=lower)]
    d.save_room(room)
    return f"Stairs {lower} at [{start[0]}, {start[1]}] and {upper} at [{end[0]}, {end[1]}], joined. " + _summary(d)


class Resize(BaseModel):
    west: int = 0  # tiles to add on the west edge (negative removes)
    east: int = 0
    north: int = 0
    south: int = 0


@tool(Resize, "Grow the map (or shrink it, with negative numbers) at any edge. Everything keeps its place on the "
              "ground; coordinates shift when the west or north edge changes.")
def resize_map(d: Draft, a: Resize) -> str:
    room = d.room()
    room.resize(a.west, a.east, a.north, a.south)
    for c in d.data.get("characters", []):
        if c.get("pos"):
            c["pos"] = [c["pos"][0] + a.west, c["pos"][1] + a.north]
        st = c.get("start", "")
        if st.startswith("tile:"):
            x, y = (int(v) for v in st[5:].split(","))
            c["start"] = f"tile:{x + a.west},{y + a.north}"
    d.save_room(room)
    return f"The map is now {room.width}x{room.height}. " + _summary(d)


# ---------------------------------------------------------------- the story and people

@tool(Story, "Set the title, premise (the player's own situation and plan, never shown to the characters), "
             "setting (what anyone there could know), goal, start time, the player's role and where they start.")
def set_story(d: Draft, a: Story) -> str:
    d.data = _apply_people(d.data, a, [], [], None)
    if not d.data.get("scenario_id"):
        d.data["scenario_id"] = _slug(a.title)
    return "Story set. " + _summary(d)


@tool(Person, "Add a person, or replace one with the same id (give every field). `private` is written to them as "
              "'you': what they know, want and their history with the player; never the player's plan. "
              "`start` is a room name, landmark or furniture id.")
def set_person(d: Draft, a: Person) -> str:
    d.data = _apply_people(d.data, None, [a], [], None)
    return f"{a.name} is set. " + _summary(d)


class PersonChange(BaseModel):
    id: str
    name: str = ""
    role: str = ""
    traits: list[str] = []
    private: str = ""
    base_mood: int = 0
    activity: str = ""
    start: str = ""
    looks: Looks | None = None  # only the parts given change: {"hair": "bun"}, {"glasses": true}
    profile: str = ""  # link this person to a character in the library
    holding: list[str] = []  # what they have in their hands at the start, each a kind: ["a phone"] (a set-up can leave
    # something they need elsewhere on the map instead: the lighter on the counter, so they go back for it)
    when_upset: str = ""  # for someone with no character file: what they do when upset, a little and a lot
    unsaid: str = ""  # ...and what they never say out loud
    # what changes how they hear or see: [{"label": "hard of hearing", "effects": {"hearing": 0.5}}]; the label is
    # free, the effects are stats from STATS (state.py), each a multiplier (1 ordinary). Replaces theirs.
    conditions: list[Condition] = []
    clear: list[Literal["role", "private", "activity", "traits", "holding", "when_upset", "unsaid", "conditions"]] = []  # fields to empty (an empty value above keeps)
    remove: bool = False


@tool(PersonChange, "Change some of a person's fields (empty or 0 keeps the current value), or remove them.")
def change_person(d: Draft, a: PersonChange) -> str:
    chars = d.data.get("characters", [])
    c = next((c for c in chars if c["id"] == a.id), None)
    if c is None:
        raise ValueError(f"no person {a.id}")
    if a.remove:
        if c.get("is_player"):
            raise ValueError("the player can't be removed")
        d.data["characters"] = [x for x in chars if x["id"] != a.id]
        return f"Removed {c['name']}. " + _summary(d)
    for k in ("name", "role", "private", "activity", "start", "profile", "when_upset", "unsaid"):
        if getattr(a, k):
            c[k] = getattr(a, k)
    if a.traits:
        c["traits"] = a.traits
    if a.holding:
        from rehearsal.things import kind_for
        unknown = [h for h in a.holding if kind_for(h)[0] == "thing"]
        if unknown:
            raise ValueError(f"nothing in the catalog is {', '.join(repr(h) for h in unknown)}: hold a kind the catalog "
                             "has (\"a phone\", \"Dad's lighter\", \"a beer\"), one at a time per hand, or make it with "
                             "make_object first")
        c["holding"] = a.holding
    if a.conditions:
        bad = sorted({s for x in a.conditions for s in x.effects if s not in STATS})
        if bad:
            raise ValueError(f"no stat {', '.join(bad)}: conditions can change {', '.join(STATS)}")
        c["conditions"] = [{"label": x.label, "effects": {s: max(0.0, min(3.0, v)) for s, v in x.effects.items()}} for x in a.conditions]
    for k in a.clear:
        c[k] = [] if k in ("traits", "holding", "conditions") else ""
    if a.base_mood:
        c["base_mood"] = max(0, min(100, a.base_mood))
    if a.looks:
        c["looks"] = {**c.get("looks", {}), **a.looks.model_dump(exclude_unset=True)}
    # name and looks belong to the character file when there is one, so they change there too
    p = library.get(c["profile"]) if c.get("profile") else None
    if p and (a.name or a.looks):
        p.name = a.name or p.name
        if a.looks:
            p.looks = {**(p.looks or {}), **a.looks.model_dump(exclude_unset=True)}
        library.save(p)
    c.pop("pos", None) if a.start else None
    return f"Changed {c['name']}. " + _summary(d)


class RoutineWords(BaseModel):
    """A routine as the builder writes it: what they do, in words, and when. The planner makes the steps."""
    what: str  # the errand, as they'd do it here: "goes out to the back step for a smoke"
    needs: list[str] = []
    every: float = 0
    start: str = ""
    end: str = ""
    at: str = ""
    mood: Literal["", "low", "high"] = ""
    need: str = ""


class RoutinesSet(BaseModel):
    person: str  # the person's id
    routines: list[RoutineWords]  # replaces all of theirs; [] removes them


@tool(RoutinesSet, "Set what a person does on their own now and then on this map, as routines (this replaces all "
      "of theirs). Each routine: `what`, the errand in plain words as they'd do it on this map (\"goes out to the "
      "back step for a smoke\", \"takes a beer from the cooler and drinks it on the sofa\"). The game's planner turns "
      "it into steps right away, using the objects and their uses on the map, the same planner everyone acts "
      "through; if it can't (no such object, no use that does it), nothing is set and you get the reason: place "
      "or make what it needs, or rewrite it. `needs` (things they must hold for it, \"a lighter\"), "
      "`every` (minutes between goes, 0 for once), `start`/`end` (clock times \"19:30\" it can happen between) and "
      "`at` (a set-up: start at exactly this time, for a moment the user wants to rehearse) and `mood` (\"low\": only "
      "when they're upset, from their library 'when upset', e.g. goes quiet and cleans; \"high\": only in a good "
      "mood) and `need` (only when that need of theirs is low, see set_needs; finishing it fills the need). Before a "
      "step that takes time, the game checks they hold what `needs` says; if not, they go back for it when it's on "
      "the map (an object whose label or kind is that thing), or give up annoyed. The game carries routines out by "
      "itself when the person has nothing else going on.")
def set_routines(d: Draft, a: RoutinesSet) -> str:
    from rehearsal.actions import Ask, errand_steps, plan_all, refusal
    import re as _re
    c = next((c for c in d.data.get("characters", []) if c["id"] == a.person), None)
    if c is None:
        raise ValueError(f"no person {a.person}")
    if c.get("is_player"):
        raise ValueError("the player does what they choose; routines are for the other people")
    problems = []
    for r in a.routines:
        for t in (r.start, r.end, r.at):
            if t and not _re.fullmatch(r"([01]?\d|2[0-3]):[0-5]\d", t):
                problems.append(f"{r.what}: {t!r} isn't a clock time like 19:30")
        if not r.what.strip():
            problems.append("a routine has no `what`")
    if problems:
        raise ValueError("; ".join(problems))
    routines = []
    if a.routines:
        w, _ = d.world()
        if w is None:
            raise ValueError("there's no place yet to plan routines on")
        if d.backend == "mock":
            raise ValueError("routines are planned by the model, and there's none offline")
        plans = plan_all(d.backend, w, [Ask(item=f"errand {i + 1}", who=a.person, words=r.what)
                                        for i, r in enumerate(a.routines)])
        for i, r in enumerate(a.routines):
            p = plans[f"errand {i + 1}"]
            why = refusal(p)
            if why:
                problems.append(f"{r.what!r} can't be done here: {why}")
                continue
            routines.append(Routine(**r.model_dump(), steps=errand_steps(p)))
    if problems:
        raise ValueError("; ".join(problems) + ". Nothing was set.")
    c["routines"] = [r.model_dump(exclude={"last"}, exclude_defaults=True) for r in routines]
    return f"{c['name']} now has {len(routines)} routine(s): " + "; ".join(
        f"{r.what} ({' / '.join(s.text for s in r.steps)})" for r in routines)


class TryScenario(BaseModel):
    tries: list[str] = []  # 3-6 things a player would do in this kind of place, in their words: "get a soda from
    # the fridge", "sit next to Alex on the sofa", "close the office door", "wash my hands"


@tool(TryScenario, "Try the scenario before anyone plays it, without changing it: the game's planner on each "
      "person's activity and on `tries` (3-6 things a player would do in this kind of place: \"get a soda from the "
      "fridge\", \"sit next to Alex\", \"close the door\"), and a check that every object the setting, areas, "
      "activities and what people hold name is on the map in the state the words say, and that whoever the text "
      "has sitting starts on a seat. Returns PROBLEMS (fix each: place the object, make_object the kind, set its "
      "state, move a start, or rewrite the words to what's really there) and what worked. Call it when the people "
      "are set and after you fix things; look shows its problems until the next change.")
def try_scenario(d: Draft, a: TryScenario) -> str:
    from rehearsal import trial
    w, problems = d.world()
    if w is None:
        raise ValueError("there's no place yet: " + "; ".join(problems))
    if d.backend == "mock":
        raise ValueError("trying the scenario needs the model, and there's none offline")
    r = trial.run(d.backend, w, a.tries)
    d.tried = (d.version, r.problems)
    return r.text() + (f"\nMAP PROBLEMS: {'; '.join(problems)}" if problems else "")


class BothersSet(BaseModel):
    person: str
    bothers: list[Situation]  # replaces all of theirs; [] removes them


@tool(BothersSet, "Set what around a person changes their mood while it's true (this replaces all of theirs). "
      "Each: `label` (the thought, as they'd feel it: \"TV blaring during dinner\"), `mood` (-10..10; small things "
      "-2 to -4 or +2 to +4), and one or more conditions that must all hold: `near` (an object id or kind within 5 "
      "tiles or in their area) with optional `state` (\"on\"), `person` (a person id who is around, sees or hears "
      "them), `area` (they're in it), `crowd` (at least this many others in their area), `alone` (nobody around). "
      "The game checks them as time passes, with no model call: the thought is there while it's true and goes "
      "when it isn't. Write 1-3 per person who matters, from who they are and this place (Mom hates the TV on "
      "at dinner; Dad relaxes in the garden; Sam tenses up when Jordan is around if they're fighting).")
def set_bothers(d: Draft, a: BothersSet) -> str:
    c = next((c for c in d.data.get("characters", []) if c["id"] == a.person), None)
    if c is None:
        raise ValueError(f"no person {a.person}")
    if c.get("is_player"):
        raise ValueError("the player's mood isn't simulated")
    w, _ = d.world()
    ids = {x["id"] for x in d.data.get("characters", [])}
    areas = {x.name for x in w.room.areas}
    things_ = {f.id for f in w.room.furniture} | {f.kind for f in w.room.furniture}
    problems = []
    for b in a.bothers:
        if not (b.near or b.person or b.area or b.crowd or b.alone):
            problems.append(f"{b.label}: give at least one condition")
        if b.near and b.near not in things_:
            problems.append(f"{b.label}: no object or kind {b.near!r} on the map")
        if b.person and (b.person not in ids or b.person == a.person):
            problems.append(f"{b.label}: no other person {b.person!r}")
        if b.area and b.area not in areas:
            problems.append(f"{b.label}: no area {b.area!r} (areas: {', '.join(sorted(areas))})")
        if b.state and not b.near:
            problems.append(f"{b.label}: `state` needs `near`")
        elif b.state:
            kinds = {f.kind for f in w.room.furniture if b.near in (f.id, f.kind)}
            if kinds and not any(b.state in KINDS[k].states for k in kinds if k in KINDS):
                problems.append(f"{b.label}: {b.near} has no state {b.state!r} (its states: "
                                + ", ".join(dict.fromkeys(x for k in kinds if k in KINDS for x in KINDS[k].states)) + ")")
    if problems:
        raise ValueError("; ".join(problems))
    c["bothers"] = [b.model_dump(exclude_defaults=True) | {"label": b.label, "mood": max(-10, min(10, b.mood))}
                    for b in a.bothers]
    return f"{c['name']}'s mood now changes with: " + ("; ".join(f"{b.label} ({b.mood:+d})" for b in a.bothers) or "nothing")

class NeedsSet(BaseModel):
    person: str
    needs: list[Need]  # replaces all of theirs; [] removes them


@tool(NeedsSet, "Set what runs down for a person and gets filled (this replaces all of theirs): hunger, tiredness, "
      "a smoke, some quiet. Each: `name` (\"hunger\"), `level` at the start (100 full, 0 empty; skipped lunch: "
      "30), `per_hour` (how much it drops each game hour: hunger ~8, a smoker's smoke ~15), `low` (below this they "
      "feel it, default 30), `feeling` (the thought while low: \"Starving\"), `mood` (-2 to -8) and `filled_by` "
      "(words of uses that fill it: [\"Eat\"], [\"Drink\"]). A routine with `need` set starts when it's low and "
      "fills it when done (set_routines). Give 1-2 per person who matters, from their habits and their day; most "
      "people need none.")
def set_needs(d: Draft, a: NeedsSet) -> str:
    c = next((c for c in d.data.get("characters", []) if c["id"] == a.person), None)
    if c is None:
        raise ValueError(f"no person {a.person}")
    if c.get("is_player"):
        raise ValueError("the player's needs aren't simulated")
    names = [n.name for n in a.needs]
    if len(set(names)) < len(names):
        raise ValueError("two needs with the same name")
    c["needs"] = [n.model_copy(update={"level": max(0, min(100, n.level)), "low": max(1, min(99, n.low))})
                  .model_dump(exclude_defaults=True) | {"name": n.name} for n in a.needs]
    return f"{c['name']} now has needs: " + (", ".join(f"{n.name} (starts {n.level:.0f}, -{n.per_hour:g}/h)" for n in a.needs) or "none")


class LibrarySave(BaseModel):
    person: str  # the person's id in this draft
    about: str = ""  # who they are, beyond this scene: personality, background, what matters to them
    voice: str = ""  # how they talk
    traits: list[str] = []  # lasting traits (scene-only moods stay on the person)
    sayings: list[str] = []  # things they really say, word for word (the user's exact quotes)
    when_upset: str = ""  # what they usually do when upset: "goes quiet and starts cleaning"
    unsaid: str = ""  # what they never say out loud
    lets_go: str = ""  # "in minutes", "in a few days" or "holds on for years"
    habits: list[str] = []  # what they do on their own: "smokes on the back step after dinner"
    relationships: list[library.Relationship] = []  # replaces the list when given; `who` is "you" or a library id


@tool(LibrarySave, "Save a person to the character library, or update their file if they're already linked. Put "
                   "there what stays true beyond this scene (who they are, how they talk, lasting traits, "
                   "relationships), so other scenarios can use them. Empty fields keep what the file has.")
def save_to_library(d: Draft, a: LibrarySave) -> str:
    c = next((c for c in d.data.get("characters", []) if c["id"] == a.person), None)
    if c is None:
        raise ValueError(f"no person {a.person}")
    if c.get("is_player"):
        raise ValueError("the player isn't saved to the library")
    p = library.get(c["profile"]) if c.get("profile") else None
    if p is None:
        p = library.from_person(c, library.free_id(c["id"]))
    p.about = a.about or p.about
    p.voice = a.voice or p.voice
    p.traits = a.traits or p.traits
    p.sayings = a.sayings or p.sayings
    p.when_upset = a.when_upset or p.when_upset
    p.unsaid = a.unsaid or p.unsaid
    p.lets_go = a.lets_go if a.lets_go in library.LETS_GO[1:] else p.lets_go
    p.habits = a.habits or p.habits
    p.relationships = a.relationships or p.relationships
    library.save(p)
    c["profile"] = p.id
    return f"{p.name} is saved in the library as {p.id}."


class Opinion(BaseModel):
    person: str
    of: str
    value: int


@tool(Opinion, "Set what one person thinks of another (or of the player, 'you'), -100 to 100.")
def set_opinion(d: Draft, a: Opinion) -> str:
    c = next((c for c in d.data.get("characters", []) if c["id"] == a.person), None)
    if c is None:
        raise ValueError(f"no person {a.person}")
    c.setdefault("opinion_base", {})[a.of] = max(-100, min(100, a.value))
    return f"{c['name']}'s opinion of {a.of} is {a.value}."


@tool(Event, "Add an event that might happen during the scene, or replace one with the same id. Ordinary things "
             "(a phone call, someone dropping by), not big drama.")
def set_event(d: Draft, a: Event) -> str:
    from rehearsal.storyteller import place
    from rehearsal.world_map import resolve
    w, _ = d.world()
    ids = {c["id"] for c in d.data.get("characters", [])}
    problems = [f"no person {x.character!r}" for x in [*a.thoughts, *a.moves] if x.character not in ids]
    if w is not None:
        if a.at and place(w, a.at) is None:
            problems.append(f"`at` {a.at!r} isn't an object, landmark or area on the map")
        problems += [f"{m.character} can't go to {m.place!r}: not a place on the map" for m in a.moves
                     if m.character in ids and resolve(w, m.place, m.character) is None]
    if problems:
        raise ValueError("; ".join(problems))
    events = [e for e in d.data.get("events", []) if e["id"] != _slug(a.id)]
    d.data = _apply_people({**d.data, "events": []}, None, [], [], [a])
    d.data["events"] = events + d.data["events"]
    return f"Event {a.id} is set."


class Name(BaseModel):
    name: str


@tool(Name, "Remove an event by id (in `name`).")
def remove_event(d: Draft, a: Name) -> str:
    before = len(d.data.get("events", []))
    d.data["events"] = [e for e in d.data.get("events", []) if e["id"] != a.name]
    if len(d.data["events"]) == before:
        raise ValueError(f"no event {a.name}")
    return f"Removed event {a.name}."


def tool_list() -> list[dict]:
    """Tools in the form an MCP client wants."""
    return [{"name": t.name, "description": t.desc, "inputSchema": t.schema()} for t in TOOLS.values()]



# ---------------------------------------------------------------- gaps

# What the builder couldn't do, or what got in its way: one JSON line each. The to-do list for new building blocks
# and tool fixes (docs/WORKSHOP.md). Git ignores it: it quotes the user's requests.
GAPS_DIR = Path(os.environ.get("REHEARSAL_GAPS") or Path(__file__).resolve().parents[2] / "gaps")


def log_gap(d: Draft, entry: dict) -> None:
    """Append one line to the gap log: a gap the builder reported, or a tool call of its that failed."""
    entry = {"at": datetime.now().isoformat(timespec="seconds"),
             "scenario": d.data.get("scenario_id") or d.data.get("title", ""), **entry}
    GAPS_DIR.mkdir(parents=True, exist_ok=True)
    with open(GAPS_DIR / "gaps.jsonl", "a") as f:
        f.write(json.dumps(entry) + "\n")


class Gap(BaseModel):
    asked: str  # what the user wanted, in their words
    blocked_by: str  # what the game or a tool couldn't do, or what got in the way, concretely
    did_instead: str  # what you did instead ("" if nothing)
    severity: Literal["blocked", "worked around"]
    fix: str = ""  # optional: a GENERAL fix (a building block or tool change for many requests), never a one-off
    other_uses: list[str] = []  # required with a fix: at least two other cases it would help, besides this one


@tool(Gap, "Report something the game or your tools couldn't do, or that got in your way (a missing ability, a tool "
           "that falls short, something awkward), then carry on with what you can do. `severity` is exactly "
           "\"blocked\" (you couldn't do it) or \"worked around\" (you got it done another way). A proposed `fix` must be "
           "general, a building block or tool change that serves many requests, with at least two `other_uses` "
           "besides this one. Bad: 'add a mow_lawn effect'. Good: 'a cover effect that walks every tile of an area "
           "and runs effects on each' (other uses: vacuuming a room, raking leaves). No general fix? Leave fix empty.")
def report_gap(d: Draft, a: Gap) -> str:
    if a.fix.strip() and len([u for u in a.other_uses if u.strip()]) < 2:
        raise ValueError("a fix needs at least two other cases it would help, besides this one; "
                         "if you can't name two, it's a one-off: report the gap with fix empty")
    log_gap(d, {"kind": "reported", **a.model_dump()})
    return "Reported. Tell the user in your reply what you couldn't do, and carry on with what you can."


# ---------------------------------------------------------------- the workshop: new kinds of objects and floors

class MakeObject(BaseModel):
    name: str  # what it's called, lower case: "lawn mower"
    # its home category, the most specific that fits: "tools/yard"; "other" only if none does. Categories give
    # their kinds shared attributes first, and sort them second. More categories go in the entry's `also`.
    category: str
    entry: Kind  # how it looks, behaves and what people can do with it (docs/WORKSHOP.md); its own category is ignored
    new_category: str = ""  # only with "other": the category it would need ("musical instruments"); it's logged


@tool(MakeObject, "Make a new kind of object for the catalog (it's saved, and can be used in any map), or change one "
                  "you made before. Categories exist to give their kinds shared attributes first, and to sort them "
                  "second. `category` is its home, the most specific one that fits (\"consumable/food/fruit\", not "
                  "\"consumable\"); \"other\" only if none does, and then `new_category` says what category it would "
                  "need (it goes in the gap log, so the list can grow). In the entry, `also` lists more categories it "
                  "takes attributes from (a candle: home \"lighting\", also [\"consumable\"]). Each category, and every "
                  "level above it, gives its kinds what's in [gives ...]: don't write those again, only what's "
                  "different (an orange's own \"Peel and eat\" replaces food's Eat; any uses of its own replace the "
                  "categories'). What's in [requires ...] the kind must write itself. `finish`: a consumable needs at "
                  "least one use of its own that finishes it, and which ones is yours to say (Drink, Eat, Smoke; not "
                  "Roll it on the floor). Put {\"finish\": \"<what's left>\"} in that use's effects: \"empty bottle\" "
                  "(make that kind first), or \"\" for nothing. Different uses can leave different things (Eat leaves "
                  "an apple core, Eat it whole leaves nothing). Only a consumable can have a finishing use. `gone` takes "
                  "a thing away without finishing it. Every kind needs a `look`. Categories: "
                  + category_list() + ". `look` is shapes in pixels on its tiles (T = 48 per tile; w, h = its size in "
                  "pixels). What a shape's numbers mean: rect and rrect [left, top, width, height]; ellipse [centre x, "
                  "centre y, width, height]; circle [centre x, centre y, radius]; line [x1, y1, x2, y2]. So a bowl "
                  "filling a 1x1 object is {\"ellipse\": [\"T/2\", \"T/2\", 30, 20]}, not [9, 14, 30, 20]. `uses` are what people can do with it, each a list of effects, the game's building "
                  "blocks: go (here / seat / person), wait (minutes), door, state, make (a new thing of that kind into their "
                  "hands: a coffee machine makes a coffee), take, take_out (one of a kind from inside it), put (down), "
                  "put_in (a kind: \"bin\"), hand_to (the person the use is for), gone (used up), becomes (turns into "
                  "a kind: an apple into an apple core), add, remove, "
                  "tile (change the floor under the person), take_along (it follows them; false lets go), cover "
                  "(walk every free tile of the floor nearby, with each_tile effects), noise. Conditions on a use: if_state, "
                  "if_holding, if_carried (true: only while this person pushes or carries it, as for 'Let go'; false: "
                  "only while they don't, as for 'Push'). A state can end by itself: state_rules {\"running\": {\"after\": "
                  "{\"minutes\": 60, \"to\": \"clean\", \"say\": \"The dishwasher beeps: it's done.\"}}}. Something "
                  "small that stands on a table, desk, counter or shelf (a mug, a fruit bowl, a laptop) gets on_top: true "
                  "(never solid); then place_furniture can put it on a tile of a surface (surface: true). Things people pick up "
                  "and carry (an apple, a mug, a lighter) get portable: true; they get Take, Put down, Give and Throw away "
                  "without writing them, so only write what's special (Eat, Drink). A container gets `contains`, the kinds "
                  "and counts in a new one: a fruit bowl {\"apple\": 3, \"banana\": 2}; make those kinds first. How a "
                  "thing is (half-eaten, gone cold) is its condition, which the scenes write themselves; don't make states "
                  "for that. Only these: if what "
                  "the user wants needs something else, call report_gap and tell them. Then look at it with "
                  "see_object and place it with place_furniture. A use's `say` is how the action reads after \"you\" or a "
                  "name, lower case: \"mow the lawn\", not \"Mowing the lawn.\"")
def make_object(d: Draft, a: MakeObject) -> str:
    from rehearsal import catalog
    from rehearsal.picture import object_png
    k = catalog.check_entry(a.name, kind={**a.entry.model_dump(exclude_unset=True), "category": a.category.strip()},  # only what it wrote: unwritten fields come from its categories
                            new_category=a.new_category)
    name = a.name.lower().strip()
    missing = [x for x in k.contains if x not in catalog.KINDS]
    if missing:
        raise ValueError(f"make what goes in it first ({', '.join(missing)}), each portable, then this")
    before = catalog.KINDS.get(name)
    catalog.KINDS[name] = k  # try drawing it before saving anything
    try:
        object_png(name)
    except ValueError as e:
        if before:
            catalog.KINDS[name] = before
        else:
            del catalog.KINDS[name]
        raise ValueError(f"its look can't be drawn: {e}")
    catalog.save_entry(name, k, a.new_category)
    uses = "; ".join(u.label for u in k.uses) or "none"
    return (f"Saved {a.name.lower().strip()} to the catalog (uses: {uses}). Look at it with see_object, and place "
            f"it with place_furniture (kind {a.name.lower().strip()!r}).")


class MakeTile(BaseModel):
    name: str  # "long grass"
    entry: TileKind  # colour, and stripe for every other row


@tool(MakeTile, "Make a new kind of floor (\"long grass\", \"wet sand\"), saved to the catalog. Paint it with "
                "paint_tiles, or let a use change floors into it with the tile effect.")
def make_tile(d: Draft, a: MakeTile) -> str:
    from rehearsal import catalog
    t = catalog.check_entry(a.name, tile=a.entry.model_dump())
    catalog.save_entry(a.name, t)
    return f"Saved the floor {a.name.lower().strip()!r} to the catalog."


class ShowEntry(BaseModel):
    name: str  # a kind of object or floor: "lawn cart", "sofa", "cut grass"


@tool(ShowEntry, "Read a catalog entry exactly as saved (an object or a floor, built in or made with make_object), "
                 "to change it with make_object without losing what it had.")
def show_entry(d: Draft, a: ShowEntry) -> str:
    from rehearsal import catalog
    n = catalog.kind_of(a.name)
    if n in catalog.KINDS:  # as written: what its category adds isn't part of the entry (catalog.resolve)
        return json.dumps(catalog.RAW.get(n, catalog.KINDS[n]).model_dump(exclude_none=True, exclude_defaults=True))
    if a.name.lower().strip() in catalog.TILES:
        return json.dumps(catalog.TILES[a.name.lower().strip()].model_dump(exclude_defaults=True))
    return (f"There's no object or floor called {a.name} yet (so make it with make_object). " + "Yours: "
                     + (", ".join(sorted((set(catalog.KINDS) | set(catalog.TILES)) - catalog.BASE)) or "none yet"))
