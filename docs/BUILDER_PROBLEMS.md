# Builder problems

Problems with what the scenario builder makes: maps, people, routines and new kinds that leave out or get wrong
what the game then needs. Problems found while playing a map, whoever made it, go in [PROBLEMS.md](PROBLEMS.md).
The test: if the fix is in the builder (its instructions, its tools, a check before saving), it goes here; if
it's in the engine, the planner, the catalog or the page, it goes there. One cause can show up in both: write it
where the fix is, and point to it from the other.

Each entry: what was seen, the cause (checked in the code, not guessed), the fix proposed at the time, and its
status: open, fixed, or predicted (found by reading code or in hand-made maps, not yet seen in a map the builder
made). Replica (eval/replica) builds maps from descriptions and checks them; it confirms or clears predicted
entries. Add new entries at the top of "Entries".

## Patterns

**missing freedom: the map lacks what people do there.** The builder writes what people are doing and will do
(activities, routines, the setting) but doesn't place the things those need, or the ordinary things any such
place has. Then the planner can only refuse their actions or stand in "act"/"wait" (PROBLEMS.md: "Mom opens the
oven a crack"). Entries: activities without their objects, no room basics, routines not planned, no freedom
check.

**text and map disagree.** The setting, an area's description, an activity or a routine names something the map
doesn't have, or has in another state. Entries: text not checked against the map, start positions.

## Entries

### No check that the builder's map works for what people do in it
- **Seen:** 2026-12-16, freedom tests: every gap above showed up only when a scene ran. Nothing the builder does
  before saving asks "can each person do their activity, and the player the obvious things?".
- **Tags:** missing freedom
- **Cause:** the builder's last steps are `look` and `view_from` (agent.py AGENT_SYSTEM, "How to work"): the map's
  shape, problems and sight lines. No step runs the planner on the scenario.
- **Proposed fix:** before finishing, one `actions.plan_all` call over each person's activity, their routines,
  and a few things the player would do in that kind of place ("make a coffee", "sit next to Alex", "close the
  door"). Each refused item is a problem for the builder to fix (place the object, make the kind, rewrite).
- **Status:** predicted

### Routines are checked for a valid use only when one is given
- **Seen:** 2026-12-16, freedom tests on Thanksgiving (hand-made): Mom's routine "opens the oven and bastes the
  turkey" has no use and runs every 15 minutes with no oven (PROBLEMS.md, "A scenario routine's steps skip the
  planner").
- **Tags:** missing freedom
- **Cause:** `draft.set_routines` rejects a use that doesn't exist (`uses.find`), but a step with no use passes
  (`elif s.use and not uses.find(...)`). The instructions ask for "real places and object uses from the map", but
  nothing makes a step name one.
- **Proposed fix:** plan the routines when they're set, or in the background when the scenario is saved (the
  user's comment in PROBLEMS.md: routines are written ahead, so plan them ahead): `plan_all` on each step; a step
  it can't plan goes back to the builder as a problem.
- **Status:** predicted

### No list of what each kind of room has
- **Seen:** 2026-12-16, freedom maps: a kitchen with no oven or pots (Thanksgiving), a studio kitchen with only
  a counter (my studio map before I added kinds). The player's "get a soda from the fridge" and Mom's cooking had
  nothing to use.
- **Tags:** missing freedom
- **Cause:** AGENT_SYSTEM says "Only build what the person described... except the ordinary basics of that kind of
  place", and doesn't say what the basics are. The catalog has no fridge, stove, oven, sink or toilet of its own
  ("fridge", "stove" and "sink" are aliases of counter, catalog/base.json; PROBLEMS.md "A fridge placed on a map
  became a counter").
- **Proposed fix:** a short list per kind of room in the instructions (kitchen: fridge, stove or oven, sink, a pot;
  bathroom: toilet, sink; bar: bar, fridge or cooler, glasses; office: desks, a coffee counter), and those kinds
  in the catalog with their uses.
- **Status:** predicted

### Text names things the map doesn't have, and nothing checks
- **Seen:** 2026-12-15 and 16: Thanksgiving's setting said football and loud music with the TV off (PROBLEMS.md);
  Nora "waiting at a table with two drinks" with no drinks (my bar map), so her beat "holds up the two drinks"
  was refused.
- **Tags:** text and map disagree
- **Cause:** set_story, set_person and change_area take the text as given; `look` lists map problems
  (layout.check_map) but nothing compares the words with the objects.
- **Proposed fix:** before saving, one model call lists every object the setting, area descriptions, activities and
  routines name, with any state ("TV: on"); code looks each up on the map, and each miss is a problem for the
  builder.
- **Status:** predicted

### Activities name objects the builder doesn't place
- **Seen:** 2026-12-16, freedom tests on Thanksgiving (hand-made): Mom is "fussing over the turkey at the stove",
  Priya "arranging cheese on a platter"; there's no turkey, oven, pot, cheese or platter. Their beats were
  refused or stood in "act"/"wait" in every run that touched them (PROBLEMS.md "Mom opens the oven a crack").
- **Tags:** missing freedom, text and map disagree
- **Cause:** AGENT_SYSTEM asks routines to use "real places and object uses from the map" but says nothing of
  the sort for a person's `activity`, which set_person takes as free words.
- **Proposed fix:** the instructions say: what a person is doing and holding at the start must be on the map (place
  it, or make the kind); and the check above covers activities.
- **Status:** predicted

### Where people start doesn't follow what they're doing; a map can have no landmarks
- **Seen:** 2026-12-15 and 16 (hand-made maps): Nani and Dad "on the big sofa" started one tile in front of it
  (fixed by hand in thanksgiving.json); my studio and hospital maps had no landmarks, and the planner crashed on
  them (PROBLEMS.md "A map with no landmarks crashes the first Do").
- **Tags:** text and map disagree
- **Cause:** `start` takes a room, landmark or object (layout.py), and an object that's a seat puts them on it,
  but nothing compares it with the activity ("on the sofa", "at a table"). `layout.check_map` doesn't require a
  landmark.
- **Proposed fix:** the check above also compares sitting words in an activity with a seat start; `check_map`
  reports a map with no landmarks.
- **Status:** predicted

### The builder's new kinds ignored their categories' defaults
- **Seen:** 2026-12-15, found by a test while moving `finish` onto uses: a chocolate made under food wasn't
  consumable.
- **Tags:** invented world
- **Cause:** `make_object` passed the entry with every field filled in (`model_dump(exclude_none=True)`), so
  unwritten fields like `consumable: false` or `portable: false` overrode what the categories give.
- **Proposed fix:** pass only the fields the builder wrote (`exclude_unset=True`).
- **Status:** fixed. None of your saved kinds was affected: they were all made before categories gave defaults.
  (Moved here from PROBLEMS.md on 2026-12-16.)
