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

### Partial scene prompts

Even without the tree: list only the objects, doorways and places near the people in the scene (their area, the
areas next to it, and anything within sight), and name the rest of the map in one line. Helps today's maps too.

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
2. Partial scene prompts (helps every map now).
3. Who's with whom: cached walls, nearby pairs only.
4. Then a design for the tree of maps and the many-builder build, before more code. The tree changes how
   prompts, level of detail, saves and the builder work, so the smaller fixes above should fit it, not fight it.
