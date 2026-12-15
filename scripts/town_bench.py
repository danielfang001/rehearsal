"""How the game copes with a town-sized map: build one with the builder's own tools, then time everything.
Background and results: docs/SCALE.md.

    cd backend && REHEARSAL_BACKEND=mock uv run python ../scripts/town_bench.py <map size> <houses> <people>
    e.g. 200 90 60.  SPLIT=1 also breaks the scene prompt down by part; CALLS=1 counts scenes and calls.

For the test it lifts the 120 x 120 limit and adds tile letters (both break today's game past ~28 houses)."""
import inspect, json, random, statistics, sys, time
from rehearsal import draft, server, state, perception, scenes as scenes_mod, engine, world_map, picture
from rehearsal.state import Character, World
from rehearsal.actions import PlayerAction
from rehearsal.scenes import MockDirector

# lift the 120x120 cap for the test
src = inspect.getsource(state.Room.resize).replace("w > 120 or h > 120", "w > 2000 or h > 2000")
ns = {}
exec("from rehearsal.state import *\n" + "\n".join(l[4:] for l in src.splitlines()), state.__dict__, ns)
state.Room.resize = ns["resize"]

state._CODES = state._CODES + "".join(chr(c) for c in range(0x100, 0x2000) if chr(c).isprintable() and not chr(c).isspace())  # more tile codes for the test
SIZE, HOUSES, PEOPLE = (int(a) for a in sys.argv[1:4])
T = {}
def timed(name, fn, *a, n=1, **k):
    t0 = time.perf_counter()
    for _ in range(n):
        r = fn(*a, **k)
    T[name] = (time.perf_counter() - t0) / n
    return r

d = draft.Draft()
d.data = json.loads(json.dumps(server.load_scenario("roommates").model_dump(mode="json")))
r0 = d.room()
ok = d.run("resize_map", {"east": SIZE - r0.width, "south": SIZE - r0.height})
assert ok[1], ok[0]
op_times = []
built = 0
x0, y0 = r0.width + 2, 2
x, y = x0, y0
for h in range(HOUSES):
    if x + 20 > SIZE:
        x, y = 2, y + 14
        if y < r0.height + 2:
            x = x0
    if y + 12 > SIZE:
        break
    n = f"h{h}"
    ops = [("draw_room", {"name": f"{n} living", "rect": [x + 1, y + 1, 7, 5], "floor": "wood"}),
           ("draw_room", {"name": f"{n} kitchen", "rect": [x + 9, y + 1, 5, 5], "floor": "tile"}),
           ("draw_room", {"name": f"{n} bedroom", "rect": [x + 1, y + 7, 7, 4], "floor": "carpet"}),
           ("add_door", {"between": [f"{n} living", f"{n} kitchen"], "state": "open"}),
           ("add_door", {"between": [f"{n} living", f"{n} bedroom"], "state": "closed"}),
           ("add_door", {"tile": [x + 4, y], "state": "closed", "label": f"{n} front door"}),
           ("place_furniture", {"kind": "sofa", "room": f"{n} living", "place": "north wall"}),
           ("place_furniture", {"kind": "tv", "room": f"{n} living", "place": "south wall"}),
           ("place_furniture", {"kind": "counter", "room": f"{n} kitchen", "place": "north wall"}),
           ("place_furniture", {"kind": "bed", "room": f"{n} bedroom", "place": "corner"})]
    for tool, args in ops:
        t0 = time.perf_counter()
        try:
            msg, good = d.run(tool, args)[:2]
        except StopIteration:
            print("CRASH: ran out of tile codes at house", h); raise
        op_times.append(time.perf_counter() - t0)
    built += 1
    x += 18
T["builder op (median, last 20)"] = statistics.median(op_times[-20:])
T["builder op (median, first 20)"] = statistics.median(op_times[:20])
look = timed("look", lambda: d.run("look", {})[0])
w, problems = timed("draft.world (load + map checks)", d.world)
room = w.room
print(f"map {room.width}x{room.height}, houses {built}, furniture {len(room.furniture)}, areas {len(room.areas)}, problems {len(problems)}")
print(f"look: {len(look):,} chars")

# people: spread over houses and the streets
rng = random.Random(1)
walk = [t for t in ((x, y) for y in range(room.height) for x in range(room.width)) if world_map.walkable(room, t)]
p = w.player()
w.characters = [p] + [c for c in w.npcs()]
for i in range(PEOPLE):
    t = rng.choice(walk)
    w.characters.append(Character(id=f"p{i}", name=f"P{i}", role="neighbour", color="#888888", pos=t))
print(f"people {len(w.characters)}")

timed("_opaque (walls for sight)", world_map._opaque, room)
timed("blocked (walls for walking)", world_map.blocked, room)
a, b = walk[0], walk[-1]
timed("path corner to corner", world_map.path, room, a, b)
timed("sees (one pair)", world_map.sees, room, a, walk[5], n=20)
timed("hearing (one pair)", world_map.hearing, w, a, walk[5], n=20)
timed("scenes (who's with whom)", perception.scenes, w)
timed("perceive (one person's block)", perception.perceive, w, w.char("p0"))
groups = perception.scenes(w)
g = max(groups, key=len)
prompt = timed("scene prompt (_blocks)", scenes_mod._blocks, w, g)
print(f"biggest scene: {len(g)} people; scene prompt {len(prompt):,} chars")
js = timed("save (world to JSON)", w.model_dump_json)
print(f"saved world: {len(js):,} bytes")
timed("deep copy (a snapshot)", w.model_copy, deep=True)
w2 = timed("take_turn: wait 5 min (mock)", engine.take_turn, w, MockDirector(), PlayerAction(wait_minutes=5))
png = timed("see_map picture (PNG)", picture.png, w); print(f"picture: {len(png):,} bytes")
for k, v in T.items():
    print(f"  {k:38s} {v * 1000:10.1f} ms")
import os
if os.environ.get("SPLIT"):
    parts = {}
    for line in prompt.split("\n"):
        key = line.split(":")[0][:30] if line[:1].isupper() and ":" in line[:40] else "people blocks + log"
        parts[key] = parts.get(key, 0) + len(line)
    for k, v in sorted(parts.items(), key=lambda kv: -kv[1])[:8]:
        print(f"   prompt part {k!r}: {v:,} chars")
if os.environ.get("CALLS"):
    from rehearsal.perception import worth_a_call
    sizes = sorted((len(g) for g in groups), reverse=True)
    print(f"scenes: {len(groups)}; with 2+ people: {sum(s > 1 for s in sizes)}; sizes {sizes[:12]}")
    calls = [c for c in w2.clips if c.turn == w2.turn and not c.id.endswith('.you')]
    print(f"model calls in one 5-minute wait (mock): {len(calls)}, in {len({c.round for c in calls})} rounds")
