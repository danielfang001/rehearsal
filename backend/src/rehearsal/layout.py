"""Layouts: a map described in plain terms, turned into tiles by code.

Models are bad at tile coordinates, so a generated scenario describes its place like a floor plan:

    {
      "rows": [                                    # the building, from top (north) to bottom
        {"height": 8, "rooms": [{"name": "open office", "width": 16, "desc": "...", "floor": "carpet"},
                                {"name": "meeting room", "width": 7, "desc": "...", "floor": "carpet"}]},
        {"height": 5, "rooms": [{"name": "kitchen", "width": 10, ...}, {"name": "hallway", "width": 13, ...}]}
      ],
      "doors": [{"between": ["open office", "meeting room"], "id": "meeting_door", "state": "closed"},
                {"between": ["hallway", "sidewalk"], "id": "front_door", "label": "the front door"}],
      "open_between": [["open office", "hallway"]],             # no wall at all between these two
      "outside": [{"side": "south", "name": "sidewalk", "depth": 3, "kind": "sidewalk", "desc": "..."},
                  {"side": "south", "name": "street", "depth": 4, "kind": "street", "desc": "..."}],
      "furniture": [{"kind": "desk", "room": "open office", "place": "rows", "count": 6, "chairs": 1},
                    {"kind": "counter", "room": "kitchen", "place": "north wall", "size": [6, 1],
                     "label": "the coffee counter", "landmark": "coffee_machine"}]
    }

One tile is about a meter. Rooms in a row sit side by side with a one-tile wall between them; the last
room in each row stretches so every row is as wide as the widest. `build()` returns a Room for state.py,
and `check_map()` lists anything wrong with a map (blocked doors, places you can't reach). Scenario files
can hold a "layout" instead of a "room"; characters can then say where they start with
"start": "<room name, landmark or furniture id>" instead of "pos".
"""

from collections import deque
from typing import Literal

from pydantic import BaseModel

from rehearsal.state import Area, Furniture, Rect, Room

Tile = tuple[int, int]
Side = Literal["north", "south", "east", "west"]

# kinds, their other names and default sizes come from the catalog (backend/catalog/base.json)
from rehearsal.catalog import ALIASES as KIND_ALIASES, BLOCKING, DEFAULT_SIZE, LETTERS, SEATS, doorways, in_wall  # noqa: E402
from rehearsal.catalog import tiles as tiles_of  # noqa: E402
from rehearsal.catalog import TILES  # noqa: E402

FLOORS = {n: t.color for n, t in TILES.items() if not t.stripe}  # floors a new map can be built with, as colours
OUTSIDE_FLOOR = {"street": "asphalt", "road": "asphalt", "parking": "asphalt", "sidewalk": "sidewalk",
                 "patio": "stone", "yard": "grass", "lawn": "grass", "garden": "grass", "terrace": "stone"}


class RoomSpec(BaseModel):
    name: str
    width: int
    desc: str = ""
    floor: str = "wood"  # a name from FLOORS or a hex colour
    keep_width: bool = False  # last in its row: keep this width, and the space left over is wall (else it stretches)
    gap_before: int = 0  # tiles of empty ground west of this room, so a room can sit in the middle of its row


class Row(BaseModel):
    height: int
    rooms: list[RoomSpec]


class DoorSpec(BaseModel):
    between: list[str]  # two room names, or a room and an outside strip
    id: str = ""
    label: str = ""
    state: Literal["open", "closed"] = "open"


class OutsideSpec(BaseModel):
    side: Side
    name: str
    depth: int = 3
    kind: str = "yard"  # street, sidewalk, patio, yard, parking...
    desc: str = ""


class FurnSpec(BaseModel):
    kind: str
    room: str
    place: str = "center"  # "north wall" / "south wall" / "east wall" / "west wall" / "center" / "corner" / "rows"
    count: int = 1
    size: list[int] = []  # [length along the wall, depth]; default by kind
    label: str = ""
    id: str = ""
    state: str = ""
    chairs: int = 0  # chairs to put beside each piece (for desks and tables)
    landmark: str = ""  # name for the spot next to it, usable as a place ("coffee_machine")
    at: list[int] = []  # exact spot [x, y] counted from the room's north-west corner; overrides `place`


class Layout(BaseModel):
    rows: list[Row]
    doors: list[DoorSpec] = []
    open_between: list[list[str]] = []
    outside: list[OutsideSpec] = []
    furniture: list[FurnSpec] = []


class LayoutError(ValueError):
    pass


# ---------------------------------------------------------------- building

def build(layout: Layout) -> tuple[Room, list[str]]:
    """Turn a layout into a Room. Returns the room and warnings (things it had to skip)."""
    warnings: list[str] = []
    if not layout.rows or any(not r.rooms for r in layout.rows):
        raise LayoutError("a layout needs at least one row with at least one room")

    # lot margins: outside strips stacked outward on each side, plus 2 tiles of lawn around everything
    depth = {s: 2 + sum(o.depth for o in layout.outside if o.side == s) for s in ("north", "south", "east", "west")}
    inner_w = max(sum(r.width + r.gap_before for r in row.rooms) + len(row.rooms) - 1 for row in layout.rows)
    inner_h = sum(row.height for row in layout.rows) + len(layout.rows) - 1
    bx, by = depth["west"], depth["north"]
    building = Rect(x=bx, y=by, w=inner_w + 2, h=inner_h + 2)
    width, height = bx + building.w + depth["east"], by + building.h + depth["south"]

    # rooms: rectangles of floor inside the building
    rects: dict[str, Rect] = {}
    walls: set[Tile] = set()  # interior walls
    gaps: set[Tile] = set()  # space in the building's rectangle that no room uses: it becomes outside
    y = by + 1
    for i, row in enumerate(layout.rows):
        x = bx + 1
        for j, r in enumerate(row.rooms):
            if r.gap_before > 0:
                gaps |= {(xx, yy) for xx in range(x, x + r.gap_before) for yy in range(y, y + row.height)}
                x += r.gap_before
            last = j == len(row.rooms) - 1
            w = r.width if not last else (bx + 1 + inner_w) - x  # last room stretches...
            if last and r.keep_width and r.width < w:  # ...unless it keeps its width: the rest is empty ground
                gaps |= {(xx, yy) for xx in range(x + r.width, x + w) for yy in range(y, y + row.height)}
                w = r.width
            if r.name in rects:
                raise LayoutError(f"two rooms are called {r.name!r}")
            rects[r.name] = Rect(x=x, y=y, w=w, h=row.height)
            x += w
            if j < len(row.rooms) - 1:
                walls |= {(x, yy) for yy in range(y, y + row.height)}
                x += 1
        y += row.height
        if i < len(layout.rows) - 1:
            walls |= {(xx, y) for xx in range(bx + 1, bx + 1 + inner_w)}
            y += 1

    # the outline hugs the rooms: unused space, and any wall with no floor next to it, is outside ground
    floor = {(xx, yy) for r in rects.values() for xx in range(r.x, r.x + r.w) for yy in range(r.y, r.y + r.h)}
    near_floor = lambda t: any((t[0] + dx, t[1] + dy) in floor for dx in (-1, 0, 1) for dy in (-1, 0, 1))  # noqa: E731
    outdoor_tiles = {t for t in gaps | walls | _edge(building) if not near_floor(t)}
    walls -= outdoor_tiles
    # inner walls left between a room and the unused space become outer walls
    walls |= {t for t in gaps if near_floor(t)}
    outdoors = [Rect(**s) for s in _segments(outdoor_tiles)]

    # outside strips, stacked outward from the building
    out_rects: dict[str, tuple[Rect, OutsideSpec]] = {}
    offset = {s: 0 for s in depth}
    for o in layout.outside:
        k = offset[o.side]
        if o.side == "south":
            r = Rect(x=0, y=building.y + building.h + k, w=width, h=o.depth)
        elif o.side == "north":
            r = Rect(x=0, y=building.y - k - o.depth, w=width, h=o.depth)
        elif o.side == "east":
            r = Rect(x=building.x + building.w + k, y=0, w=o.depth, h=height)
        else:
            r = Rect(x=building.x - k - o.depth, y=0, w=o.depth, h=height)
        offset[o.side] += o.depth
        out_rects[o.name] = (r, o)

    def room_of(name: str) -> Rect:
        if name in rects:
            return rects[name]
        if name in out_rects:
            return out_rects[name][0]
        raise LayoutError(f"no room or outside area called {name!r}")

    edge = _edge(building) - outdoor_tiles

    def shared(a: str, b: str) -> list[Tile]:
        """Wall tiles with a's floor on one side and b's on the other."""
        ra, rb = room_of(a), room_of(b)
        out = []
        for t in walls | edge:
            x, y = t
            for (dx, dy) in ((1, 0), (0, 1)):
                p, q = (x - dx, y - dy), (x + dx, y + dy)
                if (_in(ra, p) and _in(rb, q)) or (_in(rb, p) and _in(ra, q)):
                    out.append(t)
        return sorted(set(out))

    # openings: no wall at all between two rooms. The gap's tiles count as part of the first room.
    openings: list[tuple[str, list[Tile]]] = []
    for a, b in (pair for pair in layout.open_between if len(pair) == 2):
        tiles = [t for t in shared(a, b) if t in walls]
        if not tiles:
            warnings.append(f"{a} and {b} don't share a wall, so there's no opening between them")
            continue
        walls -= set(tiles)
        openings.append((a, tiles))

    furniture: list[Furniture] = []
    ids: set[str] = set()

    def new_id(base: str) -> str:
        base = "".join(ch if ch.isalnum() else "_" for ch in base.lower()).strip("_") or "thing"
        n, out = 1, base
        while out in ids:
            n += 1
            out = f"{base}{n}"
        ids.add(out)
        return out

    # doors: in the middle of the shared wall
    door_of: dict[str, list[str]] = {}
    for d in layout.doors:
        if len(d.between) != 2:
            warnings.append(f"door {d.id or d.label!r} needs exactly two places in 'between'")
            continue
        tiles = [t for t in shared(*d.between) if t in walls or t in edge]
        tiles = [t for t in tiles if not _corner(t, building)]
        if not tiles:
            warnings.append(f"{d.between[0]} and {d.between[1]} don't share a wall, so the door between them was skipped")
            continue
        t = tiles[len(tiles) // 2]
        walls.discard(t)
        did = new_id(d.id or f"door_{d.between[0]}")
        furniture.append(Furniture(id=did, kind="door", x=t[0], y=t[1], label=d.label or f"the {d.between[0]} door",
                                   state=d.state, spec=d.id or did))
        for name in d.between:
            door_of.setdefault(name, []).append(did)

    for seg in _segments(walls):
        furniture.append(Furniture(id=new_id("wall"), kind="wall", **seg))

    # areas: rooms first (small before big), then outside strips, then the lawn under everything
    areas = []
    for spec in (r for row in layout.rows for r in row.rooms):
        r = rects[spec.name]
        one_door = door_of.get(spec.name, [])
        areas.append(Area(name=spec.name, x=r.x, y=r.y, w=r.w, h=r.h, desc=spec.desc, floor=_floor(spec.floor),
                          door=one_door[0] if len(one_door) == 1 else ""))
    areas.sort(key=lambda a: a.w * a.h)
    by_name = {a.name: a for a in areas}
    for name, tiles in openings:  # after the rooms, so a room's name still finds its main rectangle first
        xs, ys = [t[0] for t in tiles], [t[1] for t in tiles]
        main = by_name[name] if name in by_name else None
        areas.append(Area(name=name, x=min(xs), y=min(ys), w=max(xs) - min(xs) + 1, h=max(ys) - min(ys) + 1,
                          desc=main.desc if main else "", floor=main.floor if main else _floor("wood")))
    for name, (r, o) in out_rects.items():
        areas.append(Area(name=name, x=r.x, y=r.y, w=r.w, h=r.h, desc=o.desc,
                          floor=_floor(OUTSIDE_FLOOR.get(o.kind, o.kind))))
    areas.append(Area(name="lawn", x=0, y=0, w=width, h=height, desc="grass around the building", floor=_floor("grass")))

    room = Room(width=width, height=height, building=building, outdoors=outdoors, furniture=furniture, areas=areas, spots={})

    # furniture, one piece at a time, never cutting off part of a room
    landmarks: list[tuple[str, Furniture]] = []
    for spec in layout.furniture:
        kind = KIND_ALIASES.get(spec.kind.lower().strip(), spec.kind.lower().strip())
        target = rects.get(spec.room) or (out_rects[spec.room][0] if spec.room in out_rects else None)
        if target is None:
            warnings.append(f"{spec.kind} is in {spec.room!r}, which doesn't exist")
            continue
        size = tuple(spec.size[:2]) if len(spec.size) >= 2 else DEFAULT_SIZE.get(kind, (1, 1))
        placed = _place(room, target, kind, size, spec, new_id, warnings)
        if spec.landmark and placed:
            landmarks.append((spec.landmark, placed[0]))
    # landmark spots last, so furniture placed later can't land on one
    for name, f in landmarks:
        f.landmark = name
        spot = _free_beside(room, f)
        if spot:
            room.spots[name] = spot
    return room, warnings


def _floor(name: str) -> str:
    return name if name.startswith("#") else FLOORS.get(name.lower(), FLOORS["wood"])


def _in(r: Rect, t: Tile) -> bool:
    return r.x <= t[0] < r.x + r.w and r.y <= t[1] < r.y + r.h


def _edge(b: Rect) -> set[Tile]:
    out = {(x, b.y) for x in range(b.x, b.x + b.w)} | {(x, b.y + b.h - 1) for x in range(b.x, b.x + b.w)}
    return out | {(b.x, y) for y in range(b.y, b.y + b.h)} | {(b.x + b.w - 1, y) for y in range(b.y, b.y + b.h)}


def _corner(t: Tile, b: Rect) -> bool:
    return t[0] in (b.x, b.x + b.w - 1) and t[1] in (b.y, b.y + b.h - 1)


def _segments(tiles: set[Tile]) -> list[dict]:
    """Merge wall tiles into horizontal runs (and leftover single tiles)."""
    out, left = [], set(tiles)
    for y in sorted({t[1] for t in tiles}):
        xs = sorted(x for x, yy in left if yy == y)
        i = 0
        while i < len(xs):
            j = i
            while j + 1 < len(xs) and xs[j + 1] == xs[j] + 1:
                j += 1
            if j > i:
                out.append({"x": xs[i], "y": y, "w": xs[j] - xs[i] + 1, "h": 1})
                left -= {(x, y) for x in xs[i:j + 1]}
            i = j + 1
    for x in sorted({t[0] for t in left}):
        ys = sorted(y for xx, y in left if xx == x)
        i = 0
        while i < len(ys):
            j = i
            while j + 1 < len(ys) and ys[j + 1] == ys[j] + 1:
                j += 1
            out.append({"x": x, "y": ys[i], "w": 1, "h": ys[j] - ys[i] + 1})
            i = j + 1
    return out


def blocked_tiles(room: Room) -> set[Tile]:
    """Same rule as world_map.blocked: the building edge except doors, and blocking furniture."""
    from rehearsal.world_map import blocked

    return blocked(room)


def _place(room: Room, r: Rect, kind: str, size: tuple[int, int], spec: FurnSpec, new_id, warnings: list[str]) -> list[Furniture]:
    """Put `count` pieces in the room where the spec says, skipping any spot that would block a door
    or cut the room in two."""
    placed = []
    for n in range(max(1, min(spec.count, 40))):
        ok = False
        fid = new_id(spec.id or spec.label.removeprefix("the ") or kind)
        for x, y, w, h in _candidates(r, size, spec.place, n, spec.count, spec.at):
            f = Furniture(id=fid, kind=kind, x=x, y=y, w=w, h=h, label=spec.label if spec.count == 1 else "", state=spec.state,
                          spec=spec.id, spec_n=n)
            if _fits(room, r, f):
                room.furniture.append(f)
                placed.append(f)
                for _ in range(spec.chairs):
                    spot = _free_beside(room, f, prefer=(0, 1))
                    if spot:
                        # spec_n -(n+1): it comes with piece n of that desk or table entry (the editor moves the desk instead)
                        room.furniture.append(Furniture(id=new_id("chair"), kind="chair", x=spot[0], y=spot[1],
                                                        spec=spec.id, spec_n=-(n + 1)))
                ok = True
                break
        if not ok:
            warnings.append(f"no room for {spec.label or spec.kind} #{n + 1} ({spec.place}) in the {spec.room}")
        elif not spec.at and n == 0 and any(s in spec.place for s in ("north", "south", "east", "west")) and not _on_wall(r, placed[-1], spec.place):
            warnings.append(f"{spec.id or spec.kind} doesn't fit on the {spec.place} of the {spec.room} (a door or "
                            f"something else is in the way), so it went somewhere else")
        elif spec.at and n == 0 and (placed[-1].x, placed[-1].y) != (r.x + spec.at[0], r.y + spec.at[1]):
            warnings.append(f"{spec.id or spec.kind} can't go at {spec.at}: it would block a door, overlap something "
                            f"or cut off part of the room")
    return placed


def _on_wall(r: Rect, f: Furniture, place: str) -> bool:
    return (("north" in place and f.y == r.y) or ("south" in place and f.y + f.h == r.y + r.h)
            or ("west" in place and f.x == r.x) or ("east" in place and f.x + f.w == r.x + r.w))


def _candidates(r: Rect, size: tuple[int, int], place: str, n: int, count: int, at: list[int] | None = None):
    """Spots to try, best first, for piece n of count."""
    L, D = size
    place = place.lower()
    x0, y0, x1, y1 = r.x, r.y, r.x + r.w - 1, r.y + r.h - 1
    if at:  # an exact spot: try it first, then fall back like any other piece
        yield (x0 + at[0] + n * (L + 1), y0 + at[1], L, D)
    spread = lambda lo, hi, length: lo + max(0, ((hi - lo + 1 - length) * (2 * n + 1)) // (2 * max(count, 1)))  # noqa: E731
    tries = []
    def along(first: int, lo: int, hi: int) -> list[int]:  # positions on a wall, nearest the preferred one first
        return sorted(range(lo, hi + 1), key=lambda p: abs(p - first))
    if "north" in place:
        tries += [(p, y0, L, D) for p in along(spread(x0, x1, L), x0, x1 - L + 1)]
    elif "south" in place:
        tries += [(p, y1 - D + 1, L, D) for p in along(spread(x0, x1, L), x0, x1 - L + 1)]
    elif "west" in place:
        tries += [(x0, p, D, L) for p in along(spread(y0, y1, L), y0, y1 - L + 1)]
    elif "east" in place:
        tries += [(x1 - D + 1, p, D, L) for p in along(spread(y0, y1, L), y0, y1 - L + 1)]
    elif "corner" in place:
        corners = [(x0, y0), (x1 - L + 1, y0), (x0, y1 - D + 1), (x1 - L + 1, y1 - D + 1)]
        tries += [(cx, cy, L, D) for cx, cy in corners[n % 4:] + corners[:n % 4]]
    elif "row" in place or "grid" in place:
        # desks in rows with an aisle: columns every L+2 tiles, rows every D+2 tiles
        cols = max(1, (r.w - 1) // (L + 2))
        cx, cy = n % cols, n // cols
        tries.append((x0 + 1 + cx * (L + 2), y0 + 1 + cy * (D + 2), L, D))
    else:  # center
        cx, cy = x0 + (r.w - L) // 2, y0 + (r.h - D) // 2
        tries.append((cx + (n - (count - 1) / 2).__floor__() * (L + 2), cy, L, D))
    # fall back: anywhere in the room, scanning from the top left
    for yy in range(y0, y1 - D + 2):
        for xx in range(x0, x1 - L + 2):
            tries.append((xx, yy, L, D))
    yield from tries


def _fits(room: Room, r: Rect, f: Furniture) -> bool:
    tiles = {(f.x + dx, f.y + dy) for dx in range(f.w) for dy in range(f.h)}
    if not all(_in(r, t) for t in tiles):
        return False
    taken = {(g.x + dx, g.y + dy) for g in room.furniture if not in_wall(g) for dx in range(g.w) for dy in range(g.h)}
    if tiles & taken:
        return False
    doors = list(doorways(room))
    if any(abs(t[0] - d[0]) + abs(t[1] - d[1]) <= 1 for t in tiles for d in doors):
        return False  # keep doorways clear
    if f.kind not in BLOCKING:
        return True
    # would it cut off part of the room?
    before = blocked_tiles(room)
    free = [(x, y) for x in range(r.x, r.x + r.w) for y in range(r.y, r.y + r.h) if (x, y) not in before | tiles]
    return not free or len(_reach(room, free[0], before | tiles, r)) == len(free)


def _reach(room: Room, start: Tile, walls: set[Tile], r: Rect | None = None) -> set[Tile]:
    """Tiles reachable from start, up and down stairs too (unless kept inside r)."""
    from rehearsal.world_map import links
    stairs = links(room) if r is None else {}
    seen, q = {start}, deque([start])
    while q:
        x, y = q.popleft()
        for n in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)) + ((stairs[(x, y)],) if (x, y) in stairs else ()):
            if n in seen or n in walls or not (0 <= n[0] < room.width and 0 <= n[1] < room.height):
                continue
            if r is not None and not _in(r, n):
                continue
            seen.add(n)
            q.append(n)
    return seen


def _free_beside(room: Room, f: Furniture, prefer: Tile = (0, 1)) -> Tile | None:
    """A walkable tile next to a piece of furniture, on the `prefer` side first."""
    walls = blocked_tiles(room)
    taken = {(g.x, g.y) for g in room.furniture if g.kind == "chair"}
    sides = []
    for dx in range(f.w):
        sides += [((f.x + dx, f.y + f.h), (0, 1)), ((f.x + dx, f.y - 1), (0, -1))]
    for dy in range(f.h):
        sides += [((f.x + f.w, f.y + dy), (1, 0)), ((f.x - 1, f.y + dy), (-1, 0))]
    sides.sort(key=lambda s: s[1] != prefer)
    doors = doorways(room)
    for t, _ in sides:
        if (0 <= t[0] < room.width and 0 <= t[1] < room.height and t not in walls and t not in taken
                and t not in doors and (room.building is None or not _corner(t, room.building))):
            return t
    return None


# ---------------------------------------------------------------- checks

def check_map(room: Room, people: dict[str, Tile] | None = None) -> list[str]:
    """Everything wrong with a map, in plain words. Empty means it's fine."""
    from rehearsal.world_map import seat_at

    problems = []
    walls = blocked_tiles(room)
    inside = lambda t: 0 <= t[0] < room.width and 0 <= t[1] < room.height  # noqa: E731
    for f in room.furniture:
        if not (inside((f.x, f.y)) and inside((f.x + f.w - 1, f.y + f.h - 1))):
            problems.append(f"{f.label or f.id} is off the map")
    for d in (f for f in room.furniture if in_wall(f)):
        own = tiles_of(d)
        free = {(x + dx, y + dy) for x, y in own for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1))}
        free = [t for t in free - own if inside(t) and t not in walls]
        if len(free) < 2:
            problems.append(f"{d.label or d.id} is blocked on one side")
    floor = [(x, y) for x in range(room.width) for y in range(room.height) if (x, y) not in walls]
    if floor:
        reached = _reach(room, floor[0], walls)
        cut = [t for t in floor if t not in reached]
        if cut:
            names = sorted({_area_name(room, t) for t in cut})
            problems.append(f"{len(cut)} tiles can't be reached ({', '.join(names)})")
    free = set(floor)
    for a in room.areas:
        if a.name != "lawn" and not any(t in free for t in room.area_tiles(a.name)):
            problems.append(f"the {a.name} has no floor anyone can stand on")
    for name, t in room.spots.items():
        if not inside(tuple(t)) or tuple(t) in walls:
            problems.append(f"the landmark {name} is inside a wall or furniture")
    seen: dict[Tile, str] = {}
    for who, t in (people or {}).items():
        t = tuple(t)
        if not inside(t) or (t in walls and not seat_at(room, t)):
            problems.append(f"{who} starts inside a wall or furniture")
        if t in seen:
            problems.append(f"{who} and {seen[t]} start on the same tile")
        seen[t] = who
    return problems


def _area_name(room: Room, t: Tile) -> str:
    c = room.cell(t)
    return c.area if c.area and not c.wall else "outside"


def start_tile(room: Room, where: str, taken: set[Tile]) -> Tile | None:
    """Where a character starts: a landmark, a furniture id (a seat is sat on), a room name, or "tile:x,y"."""
    walls = blocked_tiles(room)
    target: Tile | None = None
    seats = SEATS
    # a furniture id, or the landmark named on a piece of furniture ("back_sofa" is often both)
    f = next((f for f in room.furniture if f.id == where), None) \
        or next((f for f in room.furniture if f.landmark and f.landmark == where), None)
    if f is not None and f.kind in seats:  # sit on it: the first free tile of the seat
        for dy in range(f.h):
            for dx in range(f.w):
                if (f.x + dx, f.y + dy) not in taken:
                    return (f.x + dx, f.y + dy)
    if where.startswith("tile:"):
        x, y = (int(v) for v in where[5:].split(","))
        target = (x, y)
        on_seat = any(g.kind in seats and g.x <= x < g.x + g.w and g.y <= y < g.y + g.h for g in room.furniture)
        if (target not in walls or on_seat) and target not in taken:
            return target
    elif where in room.spots:
        target = tuple(room.spots[where])
    elif f is not None:
        target = (f.x + f.w // 2, f.y + f.h // 2)
    else:
        tiles = room.area_tiles(where)
        if not tiles:
            return None
        mid = (sum(t[0] for t in tiles) / len(tiles), sum(t[1] for t in tiles) / len(tiles))
        target = min(tiles, key=lambda t: (t[0] - mid[0]) ** 2 + (t[1] - mid[1]) ** 2)
    seen, q = {target}, deque([target])
    while q:
        t = q.popleft()
        if t not in walls and t not in taken and _area_name(room, t) == _area_name(room, target):
            return t
        for n in ((t[0] + 1, t[1]), (t[0] - 1, t[1]), (t[0], t[1] + 1), (t[0], t[1] - 1)):
            if n not in seen and 0 <= n[0] < room.width and 0 <= n[1] < room.height:
                seen.add(n)
                q.append(n)
    return None


def ascii_map(room: Room, people: dict[str, Tile] | None = None) -> str:
    """A text picture of the map, for checking a layout by eye. # wall, + door, letters for furniture,
    digits for people, . floor, , outside."""
    grid = [["," for _ in range(room.width)] for _ in range(room.height)]
    for y in range(room.height):
        for x in range(room.width):
            c = room.cell((x, y))
            if c.area and not c.wall:
                grid[y][x] = "." if room.indoors((x, y)) else ":"
    for t in blocked_tiles(room):
        grid[t[1]][t[0]] = "#"
    letters = LETTERS
    from rehearsal.catalog import KINDS
    for f in sorted(room.furniture, key=lambda f: bool(KINDS.get(f.kind) and KINDS[f.kind].on_top)):  # on top last
        if f.kind in ("wall",):
            continue
        ch = "+" if in_wall(f) else letters.get(f.kind, "?")
        for dx in range(f.w):
            for dy in range(f.h):
                if 0 <= f.y + dy < room.height and 0 <= f.x + dx < room.width:
                    grid[f.y + dy][f.x + dx] = ch
    legend = []
    for i, (who, t) in enumerate((people or {}).items()):
        grid[t[1]][t[0]] = str(i % 10)
        legend.append(f"{i % 10}={who}")
    return "\n".join("".join(r) for r in grid) + ("\n" + "  ".join(legend) if legend else "")


def resolve_scenario(d: dict) -> tuple[dict, list[str]]:
    """A scenario file as written (maybe with a "layout" and "start" places) -> one with a "room" and every
    character's "pos". Returns the scenario and the problems found (empty if the map is fine)."""
    from rehearsal import catalog, library
    d = library.apply(dict(d))  # people linked to a character file get who they are from it
    if isinstance(d.get("room"), dict) and not d.get("things"):
        # a scenario carries no objects, so every container starts full: a "filled" saved by mistake would leave
        # the fruit bowl empty for good (docs/PROBLEMS.md, Thanksgiving's empty bowl)
        d["room"] = {**d["room"], "furniture": [{k: v for k, v in f.items() if k != "filled"} for f in d["room"].get("furniture", [])]}
    if d.get("catalog"):  # objects and floors made in the workshop, saved with the scenario
        catalog.add_entries(d["catalog"].get("objects"), d["catalog"].get("tiles"))
    problems: list[str] = []
    if not d.get("room"):
        if not d.get("layout"):
            raise LayoutError("a scenario needs a 'room' or a 'layout'")
        room, problems = build(Layout.model_validate(d["layout"]))
        d["room"] = room.model_dump()
    room = Room.model_validate(d["room"])
    taken: set[Tile] = set()
    chars = []
    for c in d.get("characters", []):
        c = dict(c)
        if "pos" not in c:
            t = start_tile(room, c.get("start", ""), taken)
            if t is None:
                problems.append(f"{c.get('name', c.get('id'))} starts at {c.get('start')!r}, which isn't a room, landmark or object")
                t = start_tile(room, room.areas[0].name, taken) or (0, 0)
            c["pos"] = list(t)
        taken.add(tuple(c["pos"]))
        chars.append(c)
    d["characters"] = chars
    problems += check_map(room, {c["id"]: tuple(c["pos"]) for c in chars})
    return d, problems


if __name__ == "__main__":
    # uv run python -m rehearsal.layout path/to/scenario-or-layout.json  -> prints the map and any problems
    import json
    import sys

    data = json.loads(open(sys.argv[1]).read())
    if "rows" in data:
        built, notes = build(Layout.model_validate(data))
        print(ascii_map(built))
        notes += check_map(built)
    else:
        scen, notes = resolve_scenario(data)
        print(ascii_map(Room.model_validate(scen["room"]), {c["id"]: tuple(c["pos"]) for c in scen["characters"]}))
    print("\n".join(f"! {n}" for n in notes) or "map OK")
