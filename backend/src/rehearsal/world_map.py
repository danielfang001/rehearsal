"""The map as a grid: where people can walk, how they get there, which area a tile is in,
and who can hear whom.

Positions are tiles (x, y). Claude never sees raw coordinates. It sees "in the kitchen, near the
coffee machine, 3 tiles from you", and asks for places by name ("coffee_machine", "kitchen",
"near:priya"). This file turns those names back into tiles.
"""

from collections import deque
from math import hypot

from rehearsal.state import Room, World

BLOCKING = {"desk", "counter", "board", "plant", "glass", "wall", "window", "tree", "bench", "bin", "car", "bed", "sofa", "tv", "shelf"}

SEATS = {"chair", "bench", "sofa"}  # you can't walk through a bench or sofa, but you can end a walk on it and sit

Tile = tuple[int, int]

# hearing distances, in tiles
CLEAR = 5
PARTIAL = 9


def blocked(room: Room) -> set[Tile]:
    out: set[Tile] = set()
    b = room.building
    if b:
        for x in range(b.x, b.x + b.w):
            out |= {(x, b.y), (x, b.y + b.h - 1)}
        for y in range(b.y, b.y + b.h):
            out |= {(b.x, y), (b.x + b.w - 1, y)}
    for f in room.furniture:
        if f.kind in BLOCKING:
            out |= {(f.x + dx, f.y + dy) for dx in range(f.w) for dy in range(f.h)}
        if f.kind == "door":  # doors are in walls; make them walkable
            out.discard((f.x, f.y))
    return out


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
    closed = {(f.x, f.y) for f in room.furniture if f.kind == "door" and f.state == "closed"} - {start, goal}
    walls = blocked(room) - {goal}  # a seat can be where you end up
    return (_bfs(room, start, goal, walls | closed) if closed else []) or _bfs(room, start, goal, walls)


def _bfs(room: Room, start: Tile, goal: Tile, walls: set[Tile]) -> list[Tile]:
    prev: dict[Tile, Tile | None] = {start: None}
    q = deque([start])
    while q:
        cur = q.popleft()
        if cur == goal:
            break
        x, y = cur
        for nxt in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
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
    ("kitchen"), "near:<character id>", or "tile:x,y"."""
    where = where.strip()
    if not where:
        return None
    if where.startswith("tile:"):
        x, y = (int(v) for v in where[5:].split(","))
        return nearest_free(w, (x, y), mover)
    if where.startswith("at:"):
        f = next((f for f in w.room.furniture if f.id == where[3:]), None)
        if f and f.kind in SEATS:
            seat = free_seat(w, f, mover)
            if seat:
                return seat
        return nearest_free(w, (f.x + f.w // 2, f.y + f.h // 2), mover) if f else None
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


def free_seat(w: World, f, mover: str) -> Tile | None:
    """A free spot on a seat: next to whoever already sits there, else the one closest to the mover."""
    others = {tuple(c.pos) for c in w.characters if c.id != mover and c.status == "present"}
    spots = [(f.x + dx, f.y + dy) for dx in range(f.w) for dy in range(f.h)]
    free = [t for t in spots if t not in others]
    if not free:
        return None
    me = next((tuple(c.pos) for c in w.characters if c.id == mover), free[0])
    sitting = [t for t in spots if t in others]
    if sitting:
        return min(free, key=lambda t: (min(dist(t, s) for s in sitting), dist(t, me)))
    return min(free, key=lambda t: dist(t, me))


def inside(room: Room, t: Tile) -> bool:
    b = room.building
    return bool(b) and b.x < t[0] < b.x + b.w - 1 and b.y < t[1] < b.y + b.h - 1


def area_of(room: Room, t: Tile) -> str:
    """The first area that contains the tile (list small areas before big ones)."""
    if any(f.kind == "door" and (f.x, f.y) == t for f in room.furniture):
        return "doorway"
    for a in room.areas:
        if a.x <= t[0] < a.x + a.w and a.y <= t[1] < a.y + a.h:
            return a.name
    return "outside"


def nearest_landmark(room: Room, t: Tile) -> str:
    return min(room.spots, key=lambda s: hypot(room.spots[s][0] - t[0], room.spots[s][1] - t[1]))


def dist(a: Tile, b: Tile) -> float:
    return hypot(a[0] - b[0], a[1] - b[1])


def hearing(w: World, speaker: Tile, listener: Tile) -> str:
    """'clear', 'partial' (catches fragments) or 'none'."""
    d = dist(speaker, listener)
    if inside(w.room, speaker) != inside(w.room, listener):
        return "none"  # walls: nobody outside hears what's said inside, and the other way round
    a, b = area_of(w.room, speaker), area_of(w.room, listener)
    if a != b:
        for area in w.room.areas:
            if area.door and (a == area.name or b == area.name):
                door = next((f for f in w.room.furniture if f.id == area.door), None)
                if door and door.state == "closed":
                    return "none"
                d += 3  # through an open door
    if not sees(w.room, speaker, listener):
        d += 4  # through a wall: muffled
    if d <= CLEAR:
        return "clear"
    if d <= PARTIAL:
        return "partial"
    return "none"


# ---------------------------------------------------------------- vision

SIGHT = 14  # tiles
SEE_THROUGH = {"glass", "window", "desk", "chair", "counter", "plant", "bench", "bin", "car", "board"}


def _opaque(room: Room) -> set[Tile]:
    """Tiles that block sight: building walls and closed doors. Furniture is low or see-through."""
    out: set[Tile] = set()
    b = room.building
    if b:
        for x in range(b.x, b.x + b.w):
            out |= {(x, b.y), (x, b.y + b.h - 1)}
        for y in range(b.y, b.y + b.h):
            out |= {(b.x, y), (b.x + b.w - 1, y)}
    for f in room.furniture:
        tiles = {(f.x + dx, f.y + dy) for dx in range(f.w) for dy in range(f.h)}
        if f.kind == "door":
            out -= tiles
            if f.state == "closed":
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


def sees(room: Room, eye: Tile, target: Tile, opaque: set[Tile] | None = None) -> bool:
    if dist(eye, target) > SIGHT:
        return False
    opaque = _opaque(room) if opaque is None else opaque
    return not any(t in opaque for t in _line(eye, target)[1:-1])


def perceives(w: World, a: Tile, b: Tile) -> bool:
    """Can someone at a notice someone at b at all (see them or hear them)?"""
    return sees(w.room, a, b) or hearing(w, a, b) != "none"
