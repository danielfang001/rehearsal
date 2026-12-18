# Builder problems

Problems with what the scenario builder makes: maps, people, routines and new kinds that leave out or get wrong
what the game then needs. Problems found while playing a map, whoever made it, go in [PROBLEMS.md](PROBLEMS.md).
The test: if the fix is in the builder (its instructions, its tools, a check before saving), it goes here; if
it's in the engine, the planner, the catalog or the page, it goes there. One cause can show up in both: write it
where the fix is, and point to it from the other.

Each entry: what was seen, the cause (checked in the code, not guessed), the fix proposed at the time, the check
that shows it's fixed (as in PROBLEMS.md: a test, "to write: ..." if it doesn't exist yet), and its status:
unchecked (seen, not looked into yet: only what was seen is needed), open, partly fixed, or predicted (found by
reading code or in hand-made maps, not yet seen in a map the builder made). Replica (eval/replica) builds maps
from descriptions and checks them; it confirms or clears predicted entries. Add new entries at the top of
"Entries"; remove an entry when its check passes.

## Patterns

**missing freedom: the map lacks what people do there.** The builder writes what people are doing and will do
(activities, routines, the setting) but doesn't place the things those need, or the ordinary things any such
place has. Then the planner can only refuse their actions or stand in "act"/"wait" (PROBLEMS.md: "Mom opens the
oven a crack"). Entries: the builder's tries skip the room's fixtures.

## Entries

### An unknown floor name paints wood, and a floor made in the session isn't known
- **Seen:** 2026-12-17, reading code while moving field notes into descriptions (comment cleanup). Predicted.
- **Cause:** `layout._floor` turns any floor name it doesn't know into wood, with no error (`layout.py:242`).
  The names it knows (`layout.FLOORS`) are read from the catalog once, when the server starts, so a floor made
  with `make_tile` paints as wood until a restart, though `make_tile` says to paint with it.
- **Proposed fix:** refuse an unknown floor name with the reason, and read the floors from the catalog at the
  moment of the call (CLAUDE.md, "Reject, don't patch").
- **Check:** to write: a test in backend/tests that runs `make_tile`, then `paint` with the new floor and gets
  it, and `paint` with a made-up name and is refused.
- **Status:** predicted.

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
- **Check:** replica (`uv run python ../eval/replica/run.py --only breakfast`, then the full run): "get the milk
  from the fridge", "pour myself some cereal" and "make toast" pass, and player tries overall go up from 40 of 61.
- **Status:** open

### try_scenario wants one particular seat: Nora at her table, on the other chair, is flagged
- **Seen:** 2026-12-17, replica second run (bar), from the builder's gap log: "try_scenario flagged Nora on chair2
  (also beside her table) as 'not on chair', apparently wanting the one chair with id 'chair'". It moved her.
- **Tags:** builder tools
- **Cause:** trial.py: the text check's model names one object id the sitter is on (`Seated.on`), and the code
  flags them unless they're on that object's tiles. "At a table" fits any of its chairs.
- **Proposed fix:** the model gives every object that fits ("at her table": the table's chairs), and the check
  passes if they start on any of them.
- **Check:** to write: a test in backend/tests that trial.py's text check passes someone "at her table" on any of
  its chairs. Then replica (`uv run python ../eval/replica/run.py --only bar`): no such flag in the gap log.
- **Status:** open

### change_person `holding` on the player "didn't stick" in try_scenario
- **Seen:** 2026-12-17, replica second run (cafe), from the builder's gap log: "change_person holding on the player
  ('you') reported success but didn't stick: try_scenario said the player had no books". It put the books on the
  sidewalk instead.
- **Tags:** builder tools
- **Cause:** not found. Checked: loading the saved cafe scenario with the player holding ["Daniel's books"] and
  `things.set_up` gives the player the books. trial.py also leaves the player out of the text it checks
  (`if c.is_player: continue`), so it may be that the check never saw what the player holds.
- **Proposed fix:** reproduce in a builder session (change_person on "you" with holding, then try_scenario) before
  changing anything.
- **Check:** to write: a test in backend/tests that runs change_person on "you" with `holding`, then try_scenario,
  and finds the player holding it. It has to fail first, or the problem isn't reproduced.
- **Status:** predicted

### set_needs finds the uses that fill a need by words in their labels
- **Seen:** 2026-12-17, the same reading.
- **Tags:** builder tools, word matching
- **Cause:** `Need.filled_by` is "words of uses that fill it" (["Eat"]), matched against use labels: a debt
  under CLAUDE.md "No word-matching" (a use called "Have a bite of" fills nothing).
- **Proposed fix:** a need names uses by reference, like plan steps ("<kind>:<use label>" or a category), or
  uses say which need they fill (an effect `fills: "hunger"`), checked when set.
- **Check:** to write: a test in backend/tests that a use with no need's word in its label ("Have a bite of {the}")
  fills hunger because it says so, and that `engine.fill_needs` no longer reads labels.
- **Status:** open: changes how needs work, so not done with the builder fixes.
