"""The map as a grid: where people can walk, how they get there, which area a tile is in,
and who can hear whom.

Positions are tiles (x, y). Claude never sees raw coordinates. It sees "in the kitchen, near the
coffee machine, 3 tiles from you", and asks for places by name ("coffee_machine", "kitchen",
"near:priya"). This file turns those names back into tiles.
"""

from collections import deque
from math import hypot

from rehearsal.state import Room, World

from rehearsal import catalog
from rehearsal.catalog import BLOCKING, SEATS, SEE_THROUGH  # noqa: E402 (from the catalog: backend/catalog/base.json)

# SEATS: you can't walk through a bench or sofa, but you can end a walk on it and sit

Tile = tuple[int, int]

# hearing distances, in tiles
CLEAR = 5
PARTIAL = 9
THROUGH_FLOOR = 6  # tiles of distance a floor or ceiling adds to a sound
THROUGH_WALL = 6  # ...and a wall (the building's outside wall twice)


def blocked(room: Room) -> set[Tile]:
    """Wall tiles and blocking furniture; a door (anything in a wall) makes its wall tiles walkable."""
    out: set[Tile] = room.wall_tiles() | room.open_air()
    for f in room.furniture:
        if f.kind in BLOCKING:
            out |= catalog.tiles(f)
    return out - catalog.doorways(room)


def links(room: Room) -> dict[Tile, Tile]:
    """Stairs: the tile of one end leads to the tile of the other end, on another floor."""
    ids = {f.id: f for f in room.furniture}
    return {(f.x, f.y): (ids[f.link].x, ids[f.link].y) for f in room.furniture if f.link in ids}


def seat_at(room: Room, t: Tile):
    """The seat (chair, bench, sofa) on this tile, if any."""
    return next((f for f in room.furniture if f.kind in SEATS and f.x <= t[0] < f.x + f.w and f.y <= t[1] < f.y + f.h), None)


def sitting_on(w: World, c) -> str:
    """'the den couch' if this person is sitting on something, else ''."""
    f = seat_at(w.room, tuple(c.pos))
    return (f.label or f"a {f.kind}") if f else ""


def walkable(room: Room, t: Tile) -> bool:
    return 0 <= t[0] < room.width and 0 <= t[1] < room.height and t not in blocked(room)


def path(room: Room, start: Tile, goal: Tile) -> list[Tile]:
    """Shortest walk from start to goal (both included), or [] if there's no way.
    Goes around closed doors when it can; through them (as if opening them) when it can't."""
    if start == goal:
        return [start]
    closed = {t for f in room.furniture if catalog.in_wall(f) and catalog.rule(f, "solid") for t in catalog.tiles(f)} - {start, goal}
    walls = blocked(room) - {goal}  # a seat can be where you end up
    stairs = links(room)
    return (_bfs(room, start, goal, walls | closed, stairs) if closed else []) or _bfs(room, start, goal, walls, stairs)


def _bfs(room: Room, start: Tile, goal: Tile, walls: set[Tile], stairs: dict[Tile, Tile] | None = None) -> list[Tile]:
    prev: dict[Tile, Tile | None] = {start: None}
    q = deque([start])
    while q:
        cur = q.popleft()
        if cur == goal:
            break
        x, y = cur
        steps = ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1))
        if stairs and cur in stairs:
            steps += (stairs[cur],)  # up or down the stairs: the next tile is on the other floor
        for nxt in steps:
            if nxt not in prev and nxt not in walls and 0 <= nxt[0] < room.width and 0 <= nxt[1] < room.height:
                prev[nxt] = cur
                q.append(nxt)
    if goal not in prev:
        return []
    out = [goal]
    while (p := prev[out[-1]]) is not None:
        out.append(p)
    return out[::-1]


def nearest_free(w: World, target: Tile, mover: str) -> Tile | None:
    """The closest walkable tile to target that nobody else is standing on."""
    walls = blocked(w.room)
    taken = {tuple(c.pos) for c in w.characters if c.id != mover and c.status == "present"}
    seen = {target}
    q = deque([target])
    while q:
        t = q.popleft()
        if t not in walls and t not in taken and 0 <= t[0] < w.room.width and 0 <= t[1] < w.room.height:
            return t
        x, y = t
        for n in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
            if n not in seen and 0 <= n[0] < w.room.width and 0 <= n[1] < w.room.height:
                seen.add(n)
                q.append(n)
    return None


def resolve(w: World, where: str, mover: str) -> Tile | None:
    """Turn a place name into a free tile. Accepts a landmark ("coffee_machine"), an area
    ("kitchen" or "area:kitchen"), "at:<object id>", "near:<character id>", or "tile:x,y"."""
    where = where.strip()
    if where.startswith("area:"):  # the same as the plain name; tools and prompts have offered both
        where = where[5:]
    if not where:
        return None
    toward = None
    if "|toward:" in where:  # "at:sofa|toward:7,8": the part of it nearest that tile (sit next to someone)
        where, _, t = where.partition("|toward:")
        toward = tuple(int(v) for v in t.split(","))
    if where.startswith("tile:"):
        x, y = (int(v) for v in where[5:].split(","))
        return nearest_free(w, (x, y), mover)
    if where.startswith("at:"):
        f = next((f for f in w.room.furniture if f.id == where[3:]), None)
        if f and f.kind in SEATS:
            seat = free_seat(w, f, mover, toward)
            if seat:
                return seat
        return nearest_free(w, toward or (f.x + f.w // 2, f.y + f.h // 2), mover) if f else None
    if where.startswith("near:"):
        other = next((c for c in w.characters if c.id == where[5:]), None)
        return nearest_free(w, tuple(other.pos), mover) if other else None
    if where in w.room.spots:
        return nearest_free(w, tuple(w.room.spots[where]), mover)
    area = next((a for a in w.room.areas if a.name == where), None)
    if area:
        # aim for the middle of the area, but only at tiles that really belong to it (a big area like
        # the lawn has rooms on top of it); if the mover is already in it, stay close
        me = next((c for c in w.characters if c.id == mover), None)
        here = tuple(me.pos) if me else None
        if here and area_of(w.room, here) == where:
            return here
        mid = (area.x + area.w // 2, area.y + area.h // 2)
        walls = blocked(w.room)
        taken = {tuple(c.pos) for c in w.characters if c.id != mover and c.status == "present"}
        tiles = [(x, y) for x in range(area.x, area.x + area.w) for y in range(area.y, area.y + area.h)
                 if (x, y) not in walls and (x, y) not in taken and area_of(w.room, (x, y)) == where]
        if not tiles:
            return None
        if here and area.w * area.h > 150:  # a big area: the nearest part of it
            return min(tiles, key=lambda t: dist(t, here))
        return min(tiles, key=lambda t: dist(t, mid))
    return None


def free_seat(w: World, f, mover: str, toward: Tile | None = None) -> Tile | None:
    """A free spot on a seat: the one nearest `toward` if given (sit next to Nani), else next to whoever already
    sits there, else the one closest to the mover."""
    others = {tuple(c.pos) for c in w.characters if c.id != mover and c.status == "present"}
    spots = [(f.x + dx, f.y + dy) for dx in range(f.w) for dy in range(f.h)]
    free = [t for t in spots if t not in others]
    if not free:
        return None
    me = next((tuple(c.pos) for c in w.characters if c.id == mover), free[0])
    if toward:
        return min(free, key=lambda t: (dist(t, toward), dist(t, me)))
    sitting = [t for t in spots if t in others]
    if sitting:
        return min(free, key=lambda t: (min(dist(t, s) for s in sitting), dist(t, me)))
    return min(free, key=lambda t: dist(t, me))


def inside(room: Room, t: Tile) -> bool:
    """Under the roof. A doorway counts as inside only if every floor next to it is inside (a front door doesn't)."""
    if t in catalog.doorways(room):
        near = [n for n in ((t[0] + 1, t[1]), (t[0] - 1, t[1]), (t[0], t[1] + 1), (t[0], t[1] - 1)) if not room.cell(n).wall]
        return bool(near) and all(room.indoors(n) for n in near)
    return room.indoors(t)


def area_of(room: Room, t: Tile) -> str:
    """The first area that contains the tile (list small areas before big ones)."""
    if t in catalog.doorways(room):
        return "doorway"
    c = room.cell(t)
    if c.area and not c.wall:
        return c.area
    return "lawn" if room.area("lawn") else "outside"


def nearest_landmark(room: Room, t: Tile) -> str:
    """The closest landmark on the same floor (any, if that floor has none); "" on a map with no landmarks."""
    same = [s for s in room.spots if room.floor_at(tuple(room.spots[s])) is room.floor_at(t)] or list(room.spots)
    if not same:
        return ""
    return min(same, key=lambda s: hypot(room.spots[s][0] - t[0], room.spots[s][1] - t[1]))


def where(room: Room, t: Tile) -> str:
    """'the kitchen', or 'the bedroom (upstairs)' on another floor."""
    f = room.floor_at(t)
    return f"the {area_of(room, t)}" + (f" ({f.name})" if f else "")


def dist(a: Tile, b: Tile) -> float:
    return hypot(a[0] - b[0], a[1] - b[1])


LOUDNESS = {"talk": 9, "shout": 18, "alarm": 40}  # tiles a sound carries (an event's `loudness`)


def sound_distance(w: World, source: Tile, listener: Tile) -> float:
    """How far a sound has to carry, in tiles. Like a floor (THROUGH_FLOOR), a wall between adds a fixed amount
    (THROUGH_WALL), and the outside wall of the building more. A wall used to double the distance, so the oven
    timer reached Leo upstairs but not the next room (docs/SENSES.md)."""
    if w.room.level(source) != w.room.level(listener):
        return dist(w.room.on_plan(source), w.room.on_plan(listener)) + THROUGH_FLOOR * abs(
            w.room.level(source) - w.room.level(listener))
    d = dist(source, listener)
    if inside(w.room, source) != inside(w.room, listener):
        d += 2 * THROUGH_WALL
    elif not sees(w.room, source, listener):
        d += THROUGH_WALL
    return d


def carries(w: World, source: Tile, listener: Tile, reach: int, ears: float = 1.0) -> bool:
    """Does a noise from `source` reach `listener`? `ears`: the listener's hearing (state.sense)."""
    return sound_distance(w, source, listener) <= reach * ears


def noises(w: World) -> list[tuple[Tile, str, int]]:
    """Sounds going on now: objects whose state makes noise (a TV that's on). (where, sound, reach)"""
    out = []
    for f in w.room.furniture:
        r = catalog.KINDS[f.kind].state_rules.get(catalog.state(f)) if f.kind in catalog.KINDS else None
        if r and r.noise:
            out.append(((f.x, f.y), r.noise, r.reach))
    return out


def hearing(w: World, speaker: Tile, listener: Tile, ears: float = 1.0) -> str:
    """'clear', 'partial' (catches fragments) or 'none'. A noise near the listener (the TV on, within half its
    reach) makes talk carry less far. Through a floor or ceiling, talk is never clear: only fragments, and only
    from close above or below. `ears`: the listener's hearing (state.sense): 0.5 hears clearly from half as far."""
    r = w.room
    if r.level(speaker) != r.level(listener) or r.floor_at(speaker) is not r.floor_at(listener):
        d = dist(r.on_plan(speaker), r.on_plan(listener)) + THROUGH_FLOOR * abs(r.level(speaker) - r.level(listener))
        return "partial" if d <= PARTIAL * ears else "none"
    d = dist(speaker, listener)
    for at, _, reach in noises(w):
        if dist(at, listener) <= reach / 2 and carries(w, at, listener, reach):
            d += 4
            break
    if inside(w.room, speaker) != inside(w.room, listener):
        return "none"  # walls: nobody outside hears what's said inside, and the other way round
    a, b = area_of(w.room, speaker), area_of(w.room, listener)
    if a != b:
        for area in w.room.areas:
            if area.door and (a == area.name or b == area.name):
                door = next((f for f in w.room.furniture if f.id == area.door), None)
                if door and catalog.rule(door, "blocks_sound"):
                    return "none"
                d += 3  # through an open door
    if not sees(w.room, speaker, listener):
        d += 4  # through a wall: muffled
    if d <= CLEAR * ears:
        return "clear"
    if d <= PARTIAL * ears:
        return "partial"
    return "none"


# ---------------------------------------------------------------- vision

SIGHT = 14  # tiles


def _opaque(room: Room) -> set[Tile]:
    """Tiles that block sight: building walls and closed doors. Furniture is low or see-through."""
    out: set[Tile] = room.wall_tiles()
    for f in room.furniture:
        tiles = catalog.tiles(f)
        if catalog.in_wall(f):
            out -= tiles
            if not catalog.rule(f, "see_through"):
                out |= tiles
        elif f.kind in SEE_THROUGH:
            out -= tiles
        elif f.kind in ("tree", "wall", "shelf"):
            out |= tiles
    return out


def _line(a: Tile, b: Tile) -> list[Tile]:
    """Tiles on the straight line from a to b (Bresenham), both ends included."""
    (x0, y0), (x1, y1) = a, b
    dx, dy = abs(x1 - x0), -abs(y1 - y0)
    sx, sy = (1 if x0 < x1 else -1), (1 if y0 < y1 else -1)
    err, out = dx + dy, []
    while True:
        out.append((x0, y0))
        if (x0, y0) == (x1, y1):
            return out
        e2 = 2 * err
        if e2 >= dy:
            err += dy
            x0 += sx
        if e2 <= dx:
            err += dx
            y0 += sy


def sees(room: Room, eye: Tile, target: Tile, opaque: set[Tile] | None = None, sight: float = 1.0) -> bool:
    """`sight`: the looker's (state.sense): 0.5 sees half as far. Geometry checks (is a wall between) leave it 1."""
    if dist(eye, target) > SIGHT * sight or room.floor_at(eye) is not room.floor_at(target):
        return False  # nobody sees through a floor
    opaque = _opaque(room) if opaque is None else opaque
    return not any(t in opaque for t in _line(eye, target)[1:-1])


def perceives(w: World, a: Tile, b: Tile, sight: float = 1.0, ears: float = 1.0) -> bool:
    """Can someone at a notice someone at b at all (see them or hear them)? With the senses of the one at a."""
    return sees(w.room, a, b, sight=sight) or hearing(w, b, a, ears) != "none"
