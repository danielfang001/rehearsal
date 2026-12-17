# Replica

Can the scenario builder make a map close to a real place, from what a player would tell it? Named after the
show, where Nathan has a full-size copy of the bar built for Kor to rehearse in.

Three parts. Part 1 is built; parts 2 and 3 are the plan.

## Part 1: can people do things on the map? (built)

`run.py`, from backend/: `uv run python ../eval/replica/run.py` (all places, about an hour), `--only bar,cafe`,
or `--check runs/<time>` to check maps already built. Results: `runs/<time>/summary.md`, and per place
`report.md`, `map.png`, `scenario.json`, `builder.json` (the builder's chat).

Input: `places.json`, ten places a player might describe (Thanksgiving, a bar, a hospital room, an office, a
studio flat, a cafe, a dorm room, a barbecue, a family breakfast, a restaurant). Each has the request as the
player would type it, `know` (more about the people and place, used to answer the builder's questions), and
`tries`: 6-7 things a real person would do there. Like freedom's tests, these are written by hand.

The builder makes each map in a private copy of the backend: its own catalog folder, character files and gap
log, so the user's saved kinds don't help it and nothing it makes leaks into the game. Then, with no playing:

| Check | How | A miss |
|---|---|---|
| Text on map | Claude lists every object the setting, areas, activities and routines name or need, and which object on the map is it; code checks it's there, in the state the text says | "Mom is basting the turkey": no turkey, no oven |
| Seated starts | Claude lists who the text has sitting or lying; code checks they start on a seat | Leo "sprawled on the bed" starts beside it |
| Plans | the game's planner (`actions.plan_all`) on each activity, each routine step and each try | "open the oven": refused |
| Map | the map check, and at least one landmark | a map with no landmarks crashes the planner |

Plans that only act or wait are counted apart: fine for "watch the game", a stand-in for "baste the turkey". The
text check says which object is missing.

The hand-made Thanksgiving, as a baseline: text 35/54, seated starts 2/4, plans 25/28, player tries 4/7.

First run, 2026-12-17 (each place built once, 1-3 minutes each; 223 of 306 named things on the map, 39 of 61
player tries worked):

| Place | Text on map | Seated starts | Plans | Player tries | Only act/wait | Map problems |
|---|---|---|---|---|---|---|
| bar | 28/31 | 2/2 | 15/15 | 6/6 | 3 | 0 |
| barbecue | 24/33 | 0/0 | 15/17 | 4/6 | 2 | 0 |
| breakfast | 11/24 | 2/2 | 9/12 | 3/6 | 6 | 0 |
| cafe | 17/27 | 3/3 | 13/15 | 4/6 | 6 | 0 |
| dorm | 24/30 | 1/1 | 11/12 | 5/6 | 3 | 0 |
| hospital | 18/23 | 1/2 | 10/15 | 2/6 | 0 | 0 |
| office | 25/31 | 0/3 | 11/13 | 4/6 | 1 | 0 |
| restaurant | 14/20 | 4/4 | 12/15 | 3/6 | 4 | 0 |
| studio | 12/23 | 1/1 | 7/10 | 4/6 | 2 | 0 |
| thanksgiving | 50/64 | 1/1 | 27/30 | 4/7 | 8 | 0 |

What it found is in BUILDER_PROBLEMS.md (fixtures left out, small things never placed, `area:` rejected, starts)
and PROBLEMS.md (the whiteboard, TV volume, windows, lying in bed).

Second run, 2026-12-17 (builder-fixes: room basics and small things in the catalog, routines planned when set,
and the builder's own `try_scenario`, which it called in all 10 builds, 1-4 times each; builds 2-4 minutes):

| | First run | Second run | Third run (main, cce4f1a) |
|---|---|---|---|
| Named things on the map | 223/306 (73%) | 307/323 (95%) | 296/307 (96%) |
| Seated people on a seat | 15/19 | 18/18 | 18/18 |
| People's activities and routine steps planned | 91/93 | 108/109 | 112/112 |
| Player tries | 39/61 | 40/61 | 44/61 |

The first three are what try_scenario checks itself (the same text check), so their rise is expected. Player
tries are the held-out score: the builder writes its own tries and never sees these. 8 tries were fixed (oven,
sinks, menu, pasta, a bathroom, the hospital chair, a ball) and 7 newly failed. Two of those passed loosely the
first time (cereal and juice "from the counter", a catch-all use, before kitchens had a real fridge). Two need a
fact the builder never got: the bar's bathroom and Sam's old room are only in `know`, and the builder asks about
the people, not the place. Next time the inputs change, move place facts into `request` (that resets the
baseline).

Third run, 2026-12-17, on main (the retry loop, one conversation per build, checks on what people hold, states
and event places): all 10 builds ended with no problems left, 2-4 minutes each. Player tries 44/61: 5 fixed
(the bar's bathroom, a burger on a plate, the waiting-room coffee machine, Sam's old room, a plate on the table),
1 newly failed (no ball at the barbecue). Of the 17 still failing, 7 are food and drink a place would have but
doesn't (breakfast: milk, cereal, bread, juice; the dorm's soda; the restaurant's bread and water jug), and 6 are
uses the game lacks (TV volume, a window, the whiteboard, sitting on a bed, dishes in a sink, carrying a glass
to someone). Breakfast is still 1/6.

Problems found go in [docs/BUILDER_PROBLEMS.md](../../docs/BUILDER_PROBLEMS.md).

## Part 2: layout from real floor plans

Source: [CubiCasa5K](https://zenodo.org/records/2613548), 5,000 real home floor plans (mostly Finnish), each
with every room, wall, door, window and built-in fixture labelled (toilet, sink, stove, closet, sauna bench).
License CC BY-NC-SA 4.0. The download is one 5.5 GB zip; we read only the homes we need out of it.

For each home:
1. Read the labels into a reference: the rooms and their types, which rooms a door joins, which fixtures are
   in which room.
2. Write it up the way a player might describe their own home: "3-bedroom flat; the kitchen opens into the
   living room; the bathroom is off the hall; a balcony from the bedroom". Written only from the reference.
3. Give that to the game's builder, as a new scenario request.
4. A script compares the built map with the reference:
   - rooms: each real room matched to a built one of the same type
   - doors: each pair of rooms joined in the real home is joined on the map (walk from one to the other
     without crossing a third)
   - fixtures: each one on the map, in the matching room

Furniture drawn on the plans (beds, sofas, tables) is not in the labels, so the layout test doesn't score it.

## Part 3: objects from photos of real places

Source: the chosen photos of each place in replay (eval/replay/data/<case>/places/). Claude lists what is
visible in the photos (the reference). The builder gets the photos, as a player would give them. The script
checks each visible thing is on the map and can be used the way it really can (a fridge opens and holds food).

## Score

Per home or place: share of rooms, doors and fixtures (or objects) found, with every miss listed. A page at
/replica, like replay's.
