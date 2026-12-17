# Bigger maps: from a house to a town

What breaks when a map grows, what we measured, and the ideas for getting past it. Nothing here is built yet.
Started 2026-12-14.

## How big is a town

A tile is about one step. Today's maps are 30 to 60 tiles across: one flat or one office. 300 x 300 tiles is
about 200 m: a few streets. A real small town is 1 to 2 km, so 1,500 to 3,000 tiles across.

RimWorld, for comparison, caps one map at 325 x 325 and never puts a town on one map. Other settlements are dots
on a separate world map, and each gets its own small map when you go there.

## How the map is stored today

Two parts, like a floor plan with stickers on it.

**The ground** is rows of text, one letter per tile, plus a key saying what each letter means. A real piece of
the roommates map:

```
aaaaaaa...............      a = patio, grey floor
bbbbbbbbbbbbbbbbbbb...      b = wall
ccccccccddddddddddbeee      c = living room, wood floor
ccccccccddddddddddbeee      d = kitchen, light tile floor
                            e = stairwell     . = grass
```

The code reads this to know what a tile is: walls stop walking and block sight, the letter under someone says
which room they're in, the browser colours tiles by it. Every room-and-floor pair needs its own letter.

**Objects** (doors, the TV, the sofa, the fruit bowl) are a separate list, each with an id, kind, position, size
and state: `tv12, kind tv, at [5, 5], 3 tiles wide`. Things in hands or inside containers are a second list.

**What the builder agent sees** is a third thing: `look` draws a text picture of the whole map for it (`#` wall,
`.` floor, `+` door, a letter per piece of furniture, a digit per person), plus lists of rooms, doors, furniture
and people.

## What we measured

A test town built with the builder's own tools (`draw_room`, `add_door`, `place_furniture`): three-room houses with
a sofa, TV, counter and bed, and people placed at random. Engine time only; offline mode stands in for the model.
The script: `scripts/town_bench.py`.

| | 60 tiles (today) | 120 | 200 | 300 |
|---|---|---|---|---|
| Houses / people | 6 / 11 | 28-30 / 30 | 90 / 63 | 100 / 123 |
| Who's with whom (`scenes`) | 5 ms | 155 ms | 1.6 s | 6.9 s |
| One turn, a 5-minute wait, no model | 14 ms | 0.2 s | 1.7 s | 7.7 s |
| Scene prompt | 9k chars | | 61k | 75k |
| One builder edit | 4 ms | 32 ms | 0.2 s | 0.45 s |
| Builder's `look` | 11k chars | | 83k | 138k |
| Builder's map picture | 0.1 s | 0.3 s | 0.8 s | 1.9 s |
| One saved copy of the world | 39 KB | | 282 KB | 398 KB |

Building 220 houses on a 300-tile map ran for over 20 minutes of engine time (about 2,200 edits) and was stopped.

## What breaks, worst first

1. **The ground runs out of letters.** About 84 usable characters, one per room-and-floor pair. A map with more
   than about 28 three-room houses crashes with a raw error (`StopIteration` in `Room.paint`). This hits before
   any size limit.
2. **Hard limit of 120 x 120** in `Room.resize`.
3. **Scene prompts list the whole map.** At 200 tiles, 93% of a scene prompt is every object use (34k chars) and
   every doorway (15k) in town, even for two people in one kitchen. That's slower and costlier calls, and more for
   the model to get wrong.
4. **Who's with whom compares every pair of people**, and each comparison rebuilds the walls of the whole map
   (sight and hearing have no cache). Time grows with people x people x map size, every round.
5. **The builder slows down and floods its own context.** Each edit reloads and rechecks the whole world.
   `look` is the whole map as text. The map picture is 24 pixels a tile (7,200 pixels across at 300 tiles), which
   the model shrinks until a tile is a few pixels. One agent building a town means thousands of edits.
6. **Saves.** Every turn keeps a full copy of the world, map included, plus one before each round, and the whole
   file is rewritten every turn. At 300 tiles that's about 400 KB a copy, so tens of MB rewritten each turn after a
   few dozen turns (estimated from the copy size, not measured).
7. **Model calls.** Any two people meeting with news get a call, even far from the player. The 300-tile test had
   18 groups of two or more at once; with routines running, many could want a call each round (estimated: the test
   people had no routines).
8. **Not measured:** the browser. It draws the ground once as one shape per tile; 300 x 300 is 14,400 pixels across.
   Probably fine, unchecked.

## Ideas

### A tree of maps

A coarse top level (say an 8 x 8 grid), where each cell can open into its own detailed map, and those cells can
open again. A town is the top; a street, a house, a room are lower levels. Close to RimWorld's world map and local
maps, with more levels.

What it gives:
- **Partial prompts by default.** A scene gets its own cell in full, the cells next to it in short form ("the
  street outside: a cafe, a bus stop"), and the rest only by name.
- **Level of detail follows the tree.** People in your cell get full scenes; people in other cells run errands
  with no calls; people far away move between cells as summaries ("Sam is at the cafe").
- **Building follows the tree** (next idea).
- **Saves and who's with whom** only look inside one cell at a time.

Hard parts: the edges. Walking from one cell into the next; seeing or hearing across an edge (shouting heard
through a window from the street); an errand whose path crosses several cells; a person whose cell isn't loaded.

### Many builder agents, one to join them

One planner lays out the town (streets, lots, what goes where). Several agents each build one lot at the same
time, each seeing only its own lot, so `look` stays small. A last agent joins the seams: doors facing the street,
paths that connect, names that don't clash, the map checks passing. With the tree, it's one agent per cell and a
joiner per level.

Needs: a way to give an agent one part of the map; edits that can't touch outside its part; the joiner's checks.

### Scene agents that look around (the plan for scene prompts)

Today every scene call gets the whole map: every object with its uses, every doorway, every place. That's
because a scene can send people anywhere: an errand it starts ("I'll get the photo album" needs the bedroom
shelf's id), where people end up (`move_to`), a suggested move ("let's go out to the bench"). The lists were
written when every map was one flat, so "the whole map" and "what's near" were the same.

Instead, a scene works like an agent exploring a filesystem: it doesn't read the whole disk. With the tree of
maps the world already looks like folders:

```
town/
  maple street/
    number 12/
      kitchen      (fridge_3, kettle_2, Grandma, you)
      living room  (sofa_1, tv_4, Mom, Dad)
      bedroom      (shelf_4, bed_2)
  the cafe/
```

- A scene starts with its own room and the rooms next door in full (objects and their uses), and the rest
  only as names.
- When it needs more (Mom goes for the photo album), it looks with tools: what's in the bedroom, what's next
  door, what can be done with shelf_4. Then it writes the errand with real ids.
- The tools are plain code, no model: list a place's contents, list the places next to one, show an object's
  uses. Same set-up as the builder agent (`claude -p` with our tools through `mcp_tools.py`).
- The tools return map facts only (places, objects, uses), never someone's private block or a talk they
  didn't hear; otherwise a scene could look up what a character can't know.

The cost is speed: each look-around is another round trip to the model, about 1 to 3 seconds. Kept small by
starting with a good view (most scenes need no lookups), and by the player's own scene staying fast (scenes away
from the player are summaries, where a few seconds matter less).

First step: a trial on one scenario. Count how often scenes look around and how much time it adds.

Routines don't change: the builder writes them seeing the map, and code runs them with no model call. Only
errands a scene starts depend on what the scene can see.

The Do planner's rework (docs/PLANS.md) is done: plans name kinds and categories, and objects are picked when
each step runs. That makes the next idea possible.

### An agent version of the Do planner, for large maps only

Built next to today's planner, not replacing it. The plan it hands back is the same (steps with `use`, `checks`,
`if_fails`) and goes through the same `check_plan` and `run_steps`, so nothing after the planner changes. Only how
it finds out about the map differs:

- Today's planner: one prompt with every object's uses on the map, one answer.
- The agent version: starts with the player's room and the rooms next door in full, looks further with tools
  ("what's in the bedroom?" gives `shelf_4: Take the photo album`), then answers. `claude -p` with a read-only tool
  server, apart from the builder's editing tools.

Which one runs: the builder sets `map_size: small | large` in the scenario when it builds or resizes the map.
Scenarios without it are small. If a small map has more than about 150 objects (number to set with
`scripts/town_bench.py`), `look` lists it under PROBLEMS so the builder reconsiders. Offline mode uses today's
planner.

Why the planner before scenes: one call, easy to measure; the player waits on it, so the speed cost is felt at
once; its tools are the ones scene agents will use.

Merging later: when the agent version is fast enough on small maps too, it becomes the only one.

Steps: read-only tools; agent planner; `map_size` and the builder rule; tests (offline falls back); then the
300-tile test town, both planners on the same requests, comparing time and whether the plans are right.

### Far-away people: not paused, not frozen

What runs today for every present person wherever they are, with no model: the clock, needs, mood, errands
and routines (`errands.py` walks everyone each turn). Model calls (`perception.worth_a_call`): your own scene when
there's news; two or more people together anywhere when one saw or heard something new (a summary away from you);
someone alone only when they heard talk or an event happened.

Where it falls short in a town:
1. Quiet people stay quiet. Two people together far away with nothing new get no call and never start talking;
   someone with no routine stands still forever. With 100 people, most would look frozen.
2. Too many calls the other way: every far meeting with news gets its own call (18 groups at once at 300 tiles).
3. Nothing happens by itself: no events (a delivery, a power cut, a knock at the door). The storyteller, TODO.md.

Idea, by distance from the player:
- Near (you see or hear them): full scenes, as now.
- Same building (or cell): summary calls when there's news, as now.
- Far (another house, the cafe): no call per meeting. Code moves them along a daily schedule ("Sam: cafe 2-4 pm").
  Once an hour of game time, one call covers every far meeting as a list ("Sam and Jordan met at the cafe; both
  annoyed about rent. What happened?"), a line each, with mood and opinion changes. One call for the town.
- Keeping things moving: a daily schedule per person written by the builder; boredom as a need, so idle people go
  do something; the storyteller adding events.
- When you walk in, the last summary is where the scene starts: you arrive at the tail of the argument.

### Hearing and seeing on a big map

The rules (`world_map.py`) are distance and walls, so they work the same at any size. Sight: 14 tiles in a straight
line, walls block, never through a floor. Talk: clear within 5 tiles, fragments within 9; +4 for a wall between,
+3 through an open door, +4 with a TV on near the listener; a closed door blocks it; inside and outside don't hear
each other.

Missing for a town:
- Seeing far outdoors: 14 tiles is fine inside, but on a street you'd see someone 50 tiles away.
- Loud sounds: a shout, a car horn, a fire alarm should carry further. Only objects have their own reach today;
  talk is always 5 and 9.
- Speed: who notices whom compares every pair (fix under "Smaller fixes").
- With the tree of maps: hearing across a cell's edge (a shout from the house heard on the street). Same rule,
  the code has to look across the edge.

### Smaller fixes, each on its own

- **Ground storage:** more letters (two characters a tile, or a wider alphabet), or a number per tile. Fixes 1.
- **Raise the 120 limit** once 3 to 5 are in. Fixes 2.
- **Cache walls once per round**, and only compare people within 14 tiles (sight range) of each other, using a
  grid of who's where. Fixes 4.
- **Builder tools that do more per call:** stamp a house from a template, lay out a street grid, copy a building.
  `look` and the map picture for one part of the map. Recheck only what an edit touched. Fixes 5.
- **Saves:** keep the map once (it rarely changes during play) and only what changes per turn; add to the file
  instead of rewriting it. Fixes 6.
- **A third ring of level of detail:** far-away people meeting get no call, or a cheap rule, or a rare batched
  summary. Fixes 7.

## Order

1. Ground storage (what crashes today).
2. The agent Do planner for large maps, then scene agents that look around (helps every map now).
3. Who's with whom: cached walls, nearby pairs only.
4. Far-away people: daily schedules, one batched call for far meetings; needs the storyteller for events.
5. Then a design for the tree of maps and the many-builder build, before more code. The tree changes how
   prompts, level of detail, saves and the builder work, so the smaller fixes above should fit it, not fight it.
