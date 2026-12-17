# Builder problems

Problems with what the scenario builder makes: maps, people, routines and new kinds that leave out or get wrong
what the game then needs. Problems found while playing a map, whoever made it, go in [PROBLEMS.md](PROBLEMS.md).
The test: if the fix is in the builder (its instructions, its tools, a check before saving), it goes here; if
it's in the engine, the planner, the catalog or the page, it goes there. One cause can show up in both: write it
where the fix is, and point to it from the other.

Each entry: what was seen and its status; the cause (checked in the code, not guessed) and the fix proposed at the
time are optional. Status: unchecked (seen, cause not looked at), open, fixed, or predicted (found by reading code or in hand-made maps, not yet seen in a map the builder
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

### The builder's own tries skip the room's fixtures, so try_scenario passes while ordinary things fail
- **Seen:** 2026-12-17, replica part 1, second run (builder-fixes): breakfast passed the builder's try_scenario,
  then failed 5 of replica's 6 tries: "get the milk from the fridge" ("The fridge only has water"), "pour myself
  some cereal", "make toast", "pour a glass of orange juice", "put my bowl in the sink". The builder's own tries
  were "sit down at the kitchen table; eat the pancakes; get a glass of water at the sink; walk over to Mom; sit
  next to Dad": nothing from the fridge, nothing made. Across the 10 places, things named in the text went from
  223/306 to 307/323, and player tries only from 39/61 to 40/61.
- **Seen again:** 2026-12-17, third run (main, cce4f1a): breakfast 1/6 again, the same five refusals; the family
  fridge again holds only water. Across the places, 7 of the 17 failed tries are food or drink the place would
  have (milk, cereal, bread, juice, soda, a water jug).
- **Tags:** missing freedom
- **Cause:** AGENT_SYSTEM asks for "3-6 things a player would really do in this kind of place" and the builder picks
  them; it picks what the map already supports (sit, walk, the food it just placed). The containers then keep
  whatever it set: the family fridge holds 2 waters (it took the default beers out, rightly, and put in nothing
  a family has at breakfast: milk, juice, eggs).
- **Proposed fix:** the tries cover the place, not the story: at least one try per basic of each room (the fridge:
  "get <what's usually in it>"; the stove: "cook something"; the sink: "wash a dish"), and what each container
  holds is what that place has (a family fridge: milk, juice, eggs), made with make_object when missing.
- **Status:** open

### try_scenario wants one particular seat: Nora at her table, on the other chair, is flagged
- **Seen:** 2026-12-17, replica second run (bar), from the builder's gap log: "try_scenario flagged Nora on chair2
  (also beside her table) as 'not on chair', apparently wanting the one chair with id 'chair'". It moved her.
- **Tags:** builder tools
- **Cause:** trial.py: the text check's model names one object id the sitter is on (`Seated.on`), and the code
  flags them unless they're on that object's tiles. "At a table" fits any of its chairs.
- **Proposed fix:** the model gives every object that fits ("at her table": the table's chairs), and the check
  passes if they start on any of them.
- **Status:** open

### change_person `holding` on the player "didn't stick" in try_scenario
- **Seen:** 2026-12-17, replica second run (cafe), from the builder's gap log: "change_person holding on the player
  ('you') reported success but didn't stick: try_scenario said the player had no books". It put the books on the
  sidewalk instead.
- **Tags:** builder tools
- **Cause:** not found. Checked: loading the saved cafe scenario with the player holding ["Daniel's books"] and
  `things.migrate` gives the player the books. trial.py also leaves the player out of the text it checks
  (`if c.is_player: continue`), so it may be that the check never saw what the player holds.
- **Proposed fix:** reproduce in a builder session (change_person on "you" with holding, then try_scenario) before
  changing anything.
- **Status:** predicted

### Tools let values into the world that match nothing: states, event places, what people hold
- **Seen:** 2026-12-17, reading every builder tool after replica part 1 (step 8 of the builder plan).
- **Tags:** builder tools
- **Cause:** `place_furniture`, `change_furniture`, `change_door` took any `state` ("playing" for a TV, which no
  use or mood rule matches); `set_bothers` took any `state` for `near`; `set_event` took any `at` (an unknown
  one silently became an event with no place, storyteller.fire) and any place in `moves`; `change_person
  holding` took any words ("two drinks" became a "thing" no use can find, things.kind_for).
- **Fix:** each is checked and sent back with what's allowed: the kind's states, places that resolve on the map,
  people who exist, kinds the catalog has.
- **Status:** fixed (2026-12-17)

### set_needs finds the uses that fill a need by words in their labels
- **Seen:** 2026-12-17, the same reading.
- **Tags:** builder tools, word matching
- **Cause:** `Need.filled_by` is "words of uses that fill it" (["Eat"]), matched against use labels: a debt
  under CLAUDE.md "No word-matching" (a use called "Have a bite of" fills nothing).
- **Proposed fix:** a need names uses by reference, like plan steps ("<kind>:<use label>" or a category), or
  uses say which need they fill (an effect `fills: "hunger"`), checked when set.
- **Status:** open: changes how needs work, so not done with the builder fixes.

### Later requests told the builder there was no draft, and it forgot its own work
- **Seen:** 2026-12-17, reading agent.py for step 7 of the builder plan.
- **Tags:** builder tools
- **Cause:** `BuildSession._prompt` looked for `data["layout"]`, but a draft keeps its map in `data["room"]`
  (set_layout saves only the room), so every request after the first said "There's no draft yet." Each request
  was also a new `claude -p --no-session-persistence` run that saw only the last 11 chat lines.
- **Fix:** the prompt checks `room`; one claude conversation per build (`--session-id`, then `--resume`), so
  the builder remembers what it did and why; if it can't be resumed, a new one starts with the recent chat.
- **Status:** fixed (2026-12-17)

### The builder could finish with problems left, and tell the user how the system works
- **Seen:** 2026-12-17, reading agent.py after replica part 1: the builder's "is it ready" message came before any
  check, and nothing stopped it from finishing while `look` listed problems. Its instructions also invited "things
  to check" lists in its reply, which a player who doesn't know the game can't act on.
- **Tags:** builder tools
- **Cause:** `BuildSession._run` ran `claude -p` once per request and took whatever it ended with; `look`'s
  PROBLEMS were only advice.
- **Fix:** `draft.problems_left` (what look lists, including "not tried since the last change"). When a run that
  changed the draft ends with problems left, the builder is sent back with them, out of the user's sight, up to
  3 times; it then says only what's different from what it told them, in plain words ("Our system can't have Leo
  start lying on his bed yet, so he's at his desk"). On the last try it tells the user what still won't work,
  and they can play anyway: Save and play refuses only a scenario that can't be built at all. What's still left
  goes to the gap log. AGENT_SYSTEM: never name tools, ids or problem lists to the user; saying the game can't do something yet is fine.
- **Status:** fixed (2026-12-17)

### The builder leaves out a room's fixtures it has no kind for, instead of making them
- **Seen:** 2026-12-17, replica part 1 (10 places built): the breakfast kitchen has no fridge or sink, the studio's
  bathroom has no toilet, sink or shower, the cafe has no bathroom, Thanksgiving has no oven. Player tries failed
  on each ("get the milk from the fridge": "There's no fridge here"; "wash my hands", "wash the dishes"). The
  builder's gap log says why (breakfast): "The layout catalog has no stove or fridge kind ('stove' became a plain
  counter)... left out the fridge". In the dorm it did make a mini fridge and a microwave, so it can.
- **Tags:** missing freedom
- **Cause:** the catalog has 32 kinds and no fridge, stove, oven, sink or toilet (the names are aliases of counter,
  PROBLEMS.md "A fridge placed on a map became a counter"). AGENT_SYSTEM (agent.py) says to make a new kind with
  make_object "if the user wants an object the catalog doesn't have", and elsewhere "If the tools can't make
  something they asked for... Leave it out". A fridge nobody named isn't "wanted", so it's left out.
- **Proposed fix:** the instructions say: the ordinary basics of the place (the room list in "No list of what each
  kind of room has") and what people's activities need are made with make_object when the catalog lacks them,
  the same as what the user asks for. Longer term: those kinds in base.json, so every map gets the same fridge.
- **Status:** fixed in the instructions and the catalog (2026-12-17): the basics are kinds now, and AGENT_SYSTEM says to
  make what the catalog lacks with make_object, as for what the user asked. Not yet checked with replica.

### Small things are never placed: phones, laptops, plates, food, menus
- **Seen:** 2026-12-17, replica part 1: most of the "text on map" misses are small things people hold or use: Nora "checking her phone", Daniel "working on his laptop", Mom "flipping pancakes",
  Tony "flips the burgers", Marco "picking up menus", Tom "stirring a pan", plates in 4 places. Player tries
  failed on them: "read the menu", "eat some bread", "put a burger on a plate", "stir the pasta".
- **Tags:** missing freedom, text and map disagree
- **Cause:** none of these is a kind in the catalog (base.json: apple, banana, beer, glass, lighter... and no
  phone, laptop, plate, food or menu), and the builder made only 8 kinds across 10 places, all furniture (grill,
  espresso machine, mini fridge...). Its instructions talk about objects and furniture; nothing says what a
  person holds or works with in their activity belongs on the map.
- **Proposed fix:** with "Activities name objects the builder doesn't place": what someone holds or works with in
  their activity is placed (in their hands with change_person `holding`, or on the table or counter they're at),
  made with make_object when missing. A few common kinds in base.json (phone, laptop, plate, pan, menu).
- **Status:** partly fixed (2026-12-17): phone, laptop, plate, pan, menu, turkey and water are in base.json, and
  AGENT_SYSTEM says what people do or hold in their activity is on the map. The check that finds what's still
  missing ("No check that the builder's map works") is next.

### set_routines offers "area:<name>" as a place, and the game rejects it
- **Seen:** 2026-12-17, replica part 1, in 3 of 10 builds (hospital, studio, Thanksgiving): the builder's gap log
  says `move_to "area:balcony" was rejected with "can't find the place"`; it worked around with a landmark.
- **Tags:** builder tools
- **Cause:** set_routines's description (draft.py:875) lists `"area:<area>"` as a move_to, but
  `world_map.resolve` reads only `tile:`, `at:`, `near:` and a plain area name. No `area:` case.
- **Proposed fix:** make the two agree: either `resolve` reads `area:<name>`, or the description says a plain area
  name. One list of place forms that both the tool description and `resolve` use.
- **Status:** fixed (2026-12-17): `resolve` reads "area:<name>" as the plain name, and set_routines no longer
  takes places at all (the planner writes them).

### No check that the builder's map works for what people do in it
- **Seen:** 2026-12-16, freedom tests: every gap above showed up only when a scene ran. Nothing the builder does
  before saving asks "can each person do their activity, and the player the obvious things?".
- **Seen in replica (2026-12-17):** of 61 player tries across the 10 built places, 39 worked. The builder's
  "is it ready" message came before any of these were known. A check like replica's would have found each one.
- **Tags:** missing freedom
- **Cause:** the builder's last steps are `look` and `view_from` (agent.py AGENT_SYSTEM, "How to work"): the map's
  shape, problems and sight lines. No step runs the planner on the scenario.
- **Proposed fix:** before finishing, one `actions.plan_all` call over each person's activity, their routines,
  and a few things the player would do in that kind of place ("make a coffee", "sit next to Alex", "close the
  door"). Each refused item is a problem for the builder to fix (place the object, make the kind, rewrite).
- **Status:** fixed (2026-12-17): the `try_scenario` tool (trial.py) plans each activity and 3-6 player tries the builder
  writes, and checks the text against the map; `look` lists its problems, or "not tried since the last change".
  AGENT_SYSTEM says to run it and fix what it finds. Routines are planned when set, so it doesn't plan them
  again; the draft's problems list any that no longer fit. On Thanksgiving it found Marcus's and Leo's phones,
  Priya's cheese and platter, the shed and the coats; on roommates, the stove off while Sam cooks.

### Routines are checked for a valid use only when one is given
- **Seen:** 2026-12-16, freedom tests on Thanksgiving (hand-made): Mom's routine "opens the oven and bastes the
  turkey" has no use and runs every 15 minutes with no oven (PROBLEMS.md, "A scenario routine's steps skip the
  planner").
- **Seen in replica (2026-12-17):** 62 routine steps across 10 places; e.g. Tom "lays out plates and cutlery on
  the little table" (studio) was refused by the planner: no plates, and nothing can be set on the table. The
  builder saved it.
- **Tags:** missing freedom
- **Cause:** `draft.set_routines` rejects a use that doesn't exist (`uses.find`), but a step with no use passes
  (`elif s.use and not uses.find(...)`). The instructions ask for "real places and object uses from the map", but
  nothing makes a step name one.
- **Proposed fix:** plan the routines when they're set, or in the background when the scenario is saved (the
  user's comment in PROBLEMS.md: routines are written ahead, so plan them ahead): `plan_all` on each step; a step
  it can't plan goes back to the builder as a problem.
- **Status:** fixed (2026-12-17): `set_routines` takes words and plans them at once (the user chose: when set, not in the
  background); see PROBLEMS.md "A scenario routine's steps skip the planner".

### No list of what each kind of room has
- **Seen:** 2026-12-16, freedom maps: a kitchen with no oven or pots (Thanksgiving), a studio kitchen with only
  a counter (my studio map before I added kinds). The player's "get a soda from the fridge" and Mom's cooking had
  nothing to use.
- **Seen in replica (2026-12-17):** see "The builder leaves out a room's fixtures": no fridge or sink in a family
  kitchen, no toilet in a bathroom, no coffee machine in a hospital waiting area (the player asked for one).
- **Tags:** missing freedom
- **Cause:** AGENT_SYSTEM says "Only build what the person described... except the ordinary basics of that kind of
  place", and doesn't say what the basics are. The catalog has no fridge, stove, oven, sink or toilet of its own
  ("fridge", "stove" and "sink" are aliases of counter, catalog/base.json; PROBLEMS.md "A fridge placed on a map
  became a counter").
- **Proposed fix:** a short list per kind of room in the instructions (kitchen: fridge, stove or oven, sink, a pot;
  bathroom: toilet, sink; bar: bar, fridge or cooler, glasses; office: desks, a coffee counter), and those kinds
  in the catalog with their uses.
- **Status:** fixed (2026-12-17): fridge, stove, oven, sink, toilet, pot, pan and plate are in base.json with their uses;
  AGENT_SYSTEM lists the basics of a kitchen, bathroom, bar, office and dining room. Not yet checked with replica.

### Text names things the map doesn't have, and nothing checks
- **Seen:** 2026-12-15 and 16: Thanksgiving's setting said football and loud music with the TV off (PROBLEMS.md);
  Nora "waiting at a table with two drinks" with no drinks (my bar map), so her beat "holds up the two drinks"
  was refused.
- **Seen in replica (2026-12-17):** 223 of 306 things the text names are on the map (73%); per place from 46%
  (breakfast) to 90% (bar). The builder writes the text itself, and still names a tablet, pancakes and a coffee
  for Dad (breakfast) without placing them.
- **Tags:** text and map disagree
- **Cause:** set_story, set_person and change_area take the text as given; `look` lists map problems
  (layout.check_map) but nothing compares the words with the objects.
- **Proposed fix:** before saving, one model call lists every object the setting, area descriptions, activities and
  routines name, with any state ("TV: on"); code looks each up on the map, and each miss is a problem for the
  builder.
- **Status:** fixed as proposed (2026-12-17), inside try_scenario: the model names an object id (or none) and a state for
  each thing the text needs, and code looks each up.

### Activities name objects the builder doesn't place
- **Seen:** 2026-12-16, freedom tests on Thanksgiving (hand-made): Mom is "fussing over the turkey at the stove",
  Priya "arranging cheese on a platter"; there's no turkey, oven, pot, cheese or platter. Their beats were
  refused or stood in "act"/"wait" in every run that touched them (PROBLEMS.md "Mom opens the oven a crack").
- **Seen in replica (2026-12-17):** in every place; see "Small things are never placed".
- **Tags:** missing freedom, text and map disagree
- **Cause:** AGENT_SYSTEM asks routines to use "real places and object uses from the map" but says nothing of
  the sort for a person's `activity`, which set_person takes as free words.
- **Proposed fix:** the instructions say: what a person is doing and holding at the start must be on the map (place
  it, or make the kind); and the check above covers activities.
- **Status:** fixed (2026-12-17): try_scenario plans each activity and checks its objects; AGENT_SYSTEM says what
  people do or hold is on the map.

### Where people start doesn't follow what they're doing; a map can have no landmarks
- **Seen:** 2026-12-15 and 16 (hand-made maps): Nani and Dad "on the big sofa" started one tile in front of it
  (fixed by hand in thanksgiving.json); my studio and hospital maps had no landmarks, and the planner crashed on
  them (PROBLEMS.md "A map with no landmarks crashes the first Do").
- **Seen in replica (2026-12-17):** 15 of 19 seated people start on a seat. Office: Dana, Raj and Mei are "at
  their desks" and start standing (a desk isn't a seat; the chairs are beside them). Hospital: Beth "sitting in
  the waiting area" starts standing; Walt, meant to be in bed, starts on the visitor's chair (a bed isn't a seat,
  the builder said in its gap log), so the player's "sit in the chair next to Grandpa's bed" was refused. Every
  built map had landmarks.
- **Tags:** text and map disagree
- **Cause:** `start` takes a room, landmark or object (layout.py), and an object that's a seat puts them on it,
  but nothing compares it with the activity ("on the sofa", "at a table"). `layout.check_map` doesn't require a
  landmark.
- **Proposed fix:** the check above also compares sitting words in an activity with a seat start; `check_map`
  reports a map with no landmarks.
- **Status:** fixed (2026-12-17), differently from proposed: try_scenario's text check names what each sitter is on
  (`on`, an object id, or "" for the floor) and code checks they start on it; no matching of sitting words. A
  map with no landmarks no longer crashes (`nearest_landmark` returns ""), so `check_map` doesn't require one.
  Starting in bed is still a game gap (PROBLEMS.md "Nobody can start lying in bed"); try_scenario says so.

### The builder's new kinds ignored their categories' defaults
- **Seen:** 2026-12-15, found by a test while moving `finish` onto uses: a chocolate made under food wasn't
  consumable.
- **Tags:** invented world
- **Cause:** `make_object` passed the entry with every field filled in (`model_dump(exclude_none=True)`), so
  unwritten fields like `consumable: false` or `portable: false` overrode what the categories give.
- **Proposed fix:** pass only the fields the builder wrote (`exclude_unset=True`).
- **Status:** fixed. None of your saved kinds was affected: they were all made before categories gave defaults.
  (Moved here from PROBLEMS.md on 2026-12-16.)
