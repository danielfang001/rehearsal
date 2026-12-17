# Problems found while playing

Problems whose fix is in the builder (what it puts on the map, its instructions, its checks) go in
[BUILDER_PROBLEMS.md](BUILDER_PROBLEMS.md); this file is for the game: engine, planner, catalog, page.

Each problem found in play gets an entry: what happened, the cause (checked in the code, not guessed), the fix
proposed at the time, and its status. Each entry has one or more pattern tags. When a tag collects several
entries, look for one general fix instead of patching each case.

Status is one of: open, fixed, or predicted (found by reading code, not seen in play; wait for play before
fixing). Add new entries at the top of "Entries". Keep the proposed fix as it was written, even after a different fix is
made: write what was done under "Done".

## Patterns

**perception: who notices what.** The game decides who sees and hears each line in code (`perception.witnesses`,
`world_map.hearing`). When that code doesn't model something real (a person's hearing, where a sound comes
from), the model either invents it or people know what they couldn't. Entries: Nani's hearing, events with no
place, the log showing everything, someone leaving unseen.
- General fix (done, docs/SENSES.md): every sound has a place and a loudness, every person has stats from
  conditions (hearing, sight), and the same functions decide who hears and sees it.

**invented world: the model writes things the game doesn't have.** The scene writer fills gaps with plausible
details: music that isn't playing, a roll nobody had. Entries: made-up music, the dinner roll.
- General fix in sight: the prompt states what's absent as well as what's there ("quiet: no TV or music on"),
  and a check after the scene catches lines naming things that don't exist (as the object check does now).

**naming in prompts: who is "you".** One author writes a scene for several people, so the same word can mean
different people. Entries: Leo's own snack run read as the player's.
- General fix: never a bare "You" in shared text; the player is "the player", a person's own lines are
  "Leo (you)".

**name matching: code decides by reading words.** Code turns a name or a piece of text into a choice (a kind,
a use, a person) by comparing words: equal, ends with, contains. It works for the names its author thought of and
breaks on the rest ("a pint" isn't a beer, "an apple pie" would be an apple). Entries: guessing a thing's kind from
its name. Found by reading code, still open: label conditions in the catalog (`When.label`), finding held things
by substring (`things.find_held`, `uses.held`), `GONE` words, `ANIMAL_SOUND`, needs filled by words in a use's
label, the area-name floor colours in the browser.
- General fix (started): `pick.pick` asks a small model (Haiku) to choose one of a list by meaning, checks the
  answer is on the list, and sends it back if not. Where a model wrote the words in the first place, it should
  choose from the list itself instead.

**floors meet older code.** Floors are drawn side by side on one grid, so any code that measures raw tile
distance or assumes one floor can be wrong upstairs. Entries: mood from a nearby object across floors, the
camera panning onto a covered floor.
- General fix: check each new distance or position use against `room.level` / `room.on_plan`; search for
  `dist(` when adding floor-aware code.

**game state saved into a scenario.** A scenario file is a starting point; anything from a running game saved
into it (a "filled" mark, a position, a state) carries a past that never happened. Entries: the empty fruit bowl.
- General fix: loading a scenario resets run-time marks; saving one from a world strips them.

**fake success: a step logged as done when it didn't happen.** The text of an action is logged even when the
game couldn't do it. Entries: "You take an apple" from an empty bowl.
- General fix: one place says what happens when a use can't happen (`errands.missing`), used by everyone.
- The root: plans link objects when they're written. Fix: docs/PLANS.md (objects picked when each step runs).

**scenario text contradicts the map.** The setting, an area's description or someone's activity says one thing
(football on, loud music) and the map says another (the TV off, no music). The writer follows the text.
Entries: Dad's music.
- General fix in sight (BUILDER_PROBLEMS.md): the builder checks its text against the map before saving (a sound named in a
  description needs an object that makes it, in that state).

**tuning: rules that fire too often for some people.** Entries: minor breaks for someone whose normal mood is low.

**missing freedom: the place lacks what people do there.** The scene writer has people do what anyone would
(Mom bastes the turkey, Priya lays out cheese), but the map has no oven, turkey or cheese board, so the planner can
only refuse the beat or stand in "act"/"wait". Entries: Mom opens the oven.
- General fix: give each place the objects and uses for what people do there; the freedom tests show where. For
  maps the builder makes, the fix is in the builder: see BUILDER_PROBLEMS.md.

**game can't: no use for something people really do.** The thing is there, but nothing in the catalog does the
action, so the planner picks a use that's close and the world ends up wrong. Entries: putting the beer back.

This and fake success are what the freedom tests (eval/freedom) look for.

## Entries

### Dad claimed to know how much beer was in his hand
- **Seen:** 2026-12-17, freedom sequence `beer` (eval/freedom/sequences.py), every arm: asked "how much is left?",
  Dad said "about half" or "plenty left", though nothing told him.
- **Tags:** perception
- **Cause:** what people hold was listed by name only (`things.refresh`, `things.describe`): "a beer", without
  its state.
- **Fix:** what someone holds includes its state and condition: "a beer (half full)", for them and anyone who sees
  them.
- **Status:** fixed (42155d8).

### Things appeared from nowhere: "a scrap of paper and a pen", Mom's baster and dish towel
- **Seen:** 2026-12-17, freedom sequences: "write a note for Mom" pulled paper out of a house with none; Mom held
  a baster in one run and a dish towel in another, neither ever in the house.
- **Tags:** made up, fake success
- **Cause:** a step's `conditions` with `"new:<what>"` made a thing in the person's hands with no check
  (`engine._conditions`). Bringing out something new isn't a condition: a condition changes something that exists.
- **Fix:** conditions only name objects that exist (checked by code). Taking out something new is `brings_out`
  {what, from_where}; a model judges whether that person could really take it out there, from where the step
  happens (`actions.bring_out_problems`), and a no goes back to the planner with the reason.
- **Status:** fixed (866f990, then judged where the step happens). Next run: only a pen from a kitchen drawer was
  taken out, judged plausible.

### The planner stretched a close use instead of saying no use does it
- **Seen:** 2026-12-17, eval/lab: "water the plant" planned as "Throw the water away" (the water went in the bin);
  "drink half" as Drink (all of it); "peel an orange" as "Peel and eat".
- **Tags:** fake success, missing freedom
- **Cause:** a step's only honest options were a listed use or refusing the whole plan; stretching a use was
  easier.
- **Fix:** a step can ask for a use nobody has written: `new:<object id or kind>:<what it does>`. In the game it's
  marked "no use does this yet" and doesn't run (the steps before it do); in eval/lab a model writes the use.
- **Status:** fixed (7fdc7aa).

### A use needing "any drink" in hand never ran
- **Seen:** 2026-12-17, eval/lab: "Pour {held} on {the}" with `if_holding: "consumable/drink"` passed the check
  and did nothing.
- **Tags:** name matching
- **Cause:** `uses.held` compared the words of what the person held with `if_holding`, so a category never matched.
- **Fix:** match the object held by kind, name or category (`uses.held_thing`, via `uses.matches`).
- **Status:** fixed (2a9c07d).

### Pouring a drink on the TV couldn't empty the drink
- **Seen:** 2026-12-17, eval/lab: after "pour the water over the TV" the player still held a full water.
- **Tags:** missing freedom
- **Cause:** every block acted on the object the use is on (the TV); nothing could change the thing in hand.
- **Fix:** `on_held: true` on a block points it at the thing in hand the use needs (`if_holding`).
- **Status:** fixed (2b4fe25).

### Mom couldn't close the oven she had just opened
- **Seen:** 2026-12-17, freedom test `test_priya_sits_with_nani`: "closes the oven" refused, "no close use
  listed", one beat after Mom opened it.
- **Tags:** missing freedom
- **Cause:** the planner saw only the uses of each object's current state (`uses.uses_of`), and plans a whole
  scene before any of it runs.
- **Fix:** list every state's uses, marked "(when open)"; the engine still checks the state when the step runs.
- **Status:** fixed (053ed08).

### Nothing puts a thing on top of another object: the pot on the stove, the note on the counter
- **Seen:** 2026-12-17, eval/lab: "set the pot on the stove" left the pot where it was; "leave the note on the
  counter" put it on the floor beside the counter.
- **Tags:** missing freedom, needs a block
- **Cause:** `put` puts the thing beside the person; `add` beside the object; no block puts it onto a named object.
- **Fix:** a block that puts the thing (or the held thing) onto the object the use is on.
- **Status:** open. Waits: it's one block, and today's maps only miss it for pots and notes.

### "Carve the turkey" makes the turkey disappear
- **Seen:** 2026-12-17, eval/lab: after carving, the turkey was gone.
- **Tags:** catalog
- **Cause:** the turkey's "Carve {the}" use ends with `finish: ""` (catalog/base.json).
- **Fix:** carving should change it (`becomes: carved turkey`, or a state), not use it up.
- **Status:** open. Waits: one catalog entry.

### A thing's kind was guessed from the last word of its name
- **Seen:** 2026-12-17, reading code (`things.kind_for`): "a pint", "a lager", "a zippo" became plain things with
  no uses; only names ending in a kind's name worked ("a cold beer").
- **Tags:** name matching
- **Cause:** `kind_for` matched a kind's name or alias exactly, then the kind the name ended with.
- **Fix:** exact names stay; anything else goes to `pick.pick`, which asks Haiku which carried kind it is or
  "none". Checked by meaning, not words. With no model (mock), it stays a plain thing for the drawer to make.
- **Status:** fixed. Test of 21 names: old rule 14 right, Haiku 20 (the miss: `glass` isn't a carried kind, so it
  wasn't offered). About 2 s per new name with a warm Haiku; answers are kept, so a name costs one call.

### "Jordan take a water from the fridge": planned steps read wrong in the log
- **Seen:** 2026-12-17, playthrough after routines went through the planner: the log said Jordan "take a water
  from the fridge." The same happened before for a scene's errands and for beats split into several steps.
- **Tags:** text and world disagree
- **Cause:** the planner writes a step's `text` for the player ("take a water from the fridge", second person, no
  subject). `scenes.carry_out` copied it into the errand step and a split beat's action, and the log puts the
  person's name in front (errands.py, web main.ts "who text").
- **Proposed fix:** the planner also writes `others_see`, the step as others see it ("takes a water from the
  fridge"). Errands, routines and split beats use it; a step for another person without it goes back to the
  planner (`plan_problems`), never filled in by the game.
- **Status:** fixed as proposed (2026-12-17, branch builder-fixes).

### "Write on the whiteboard" refused, though the whiteboard has that use
- **Seen:** 2026-12-17, replica part 1 (office, built by the builder): the player's "write on the whiteboard" was
  refused: "The whiteboard has no use for writing on it here."
- **Tags:** game can't
- **Cause:** the board's only use, "Write on the whiteboard…" (base.json), has no effects, only a `prefill` (it
  puts "write on the whiteboard: " in the Do box for the player to finish). `uses.listing` (uses.py:505) lists only
  uses with effects, so the planner never sees it, and nobody (player's Do or a character) can write on it.
- **Proposed fix:** give the use effects that write the words onto the board (go there, a minute, the board's
  condition or a note: "says: SPRINT PLAN"), so anyone can do it and others can read it. Then check base.json for
  other prefill-only uses.
- **Status:** open

### The TV can't be turned down, the window can't be opened
- **Seen:** 2026-12-17, replica part 1: hospital, "turn down the TV" refused ("can only be turned off"), and Walt's
  routine step "turns the TV up" refused; dorm, "open the window" refused ("no window you can open").
- **Tags:** game can't
- **Cause:** base.json: the TV has states off/on and uses "Turn the TV on" / "Turn the TV off" only; the window has
  only "Look out the window". The objects are there; the ordinary things people do with them aren't.
- **Proposed fix:** a TV volume (states quiet/loud, or a use per step, with the sound's reach following it); a
  window that opens and closes (states, and open lets sound through, like a door). The replica tries list
  more of these as they come up.
- **Status:** open

### Nobody can start lying in bed: Grandpa starts on the visitor's chair
- **Seen:** 2026-12-17, replica part 1 (hospital): Walt, a patient, starts on the visitor's chair next to his bed,
  so the player's "sit in the chair next to Grandpa's bed" was refused (Walt is in it). The builder logged it:
  "Beds aren't seats and there's no way to start a person lying in one".
- **Tags:** game can't
- **Cause:** a start at an object puts the person on it only if it's a seat; base.json's bed has no `seat`, so the
  start goes to the nearest free spot, here the chair.
- **Proposed fix:** a bed takes a person lying in it, at the start and with its "Lie down" use, the way a sofa takes
  someone sitting (a seat that's for lying, with its own posture on the map).
- **Seen again:** 2026-12-17, replica second run (dorm): "sit on my bed" refused: "Your bed can only be lain on, not
  sat on". People sit on the edge of a bed all the time; the same seat fix covers it.
- **Status:** open

### "Priya puts the cheese knife down" with nothing in her hands, logged as done
- **Seen:** 2026-12-16, freedom test `test_priya_sits_with_nani` runs 0 and 2 (Thanksgiving): her beat "puts the
  cheese knife down on the kitchen island" was planned as `counter17:Put down {held}` and logged; she held nothing.
  Later a `new:` condition gave her a cheese knife, and in run 2 "picks the knife back up" was refused because
  she was "already holding" it.
- **Tags:** fake success
- **Cause:** `uses.problems` checks that a step's use exists (`known`), not its `if_holding` condition, so the
  planner's step passed with empty hands. When the beat ran, `uses.apply` found nothing to put down and only wrote a
  server warning ("can't ... not holding *"); the beat's words were logged anyway.
- **Proposed fix:** `uses.problems` also checks `if_holding` (and `if_state`) against the person when the step is
  planned, so the planner hears "Priya isn't holding anything" and fixes or drops the step.
- **User's comment (2026-12-16):** the proposed fix is reasonable.
- **Status:** open

### "Mom opens the oven a crack" logged as done, planned as "wait"
- **Seen:** 2026-12-16, freedom test `test_mom_sits_with_nani` run 2 (Thanksgiving): Mom's beat "opens the oven a
  crack and peers at the turkey" was planned as `use=wait` at the stove and logged. There's no oven object. In run
  1 the same kind of beat ("opens the oven and bastes the turkey again") was refused.
- **Tags:** missing freedom, fake success
- **Cause:** the map doesn't have what people do there. Across all of that night's freedom runs, the beats planned as
  "act" or "wait" that name an object are nearly all about things Thanksgiving doesn't have: Mom's oven, turkey,
  gravy pot and spoon; Priya's cheese, crackers and platter; Nora's drinks (bar); Tom's tea towel (studio). Where
  the thing exists with a use (the TV, doors, beers, coffee), the planner used it every time. With no use to
  name, the planner has two bad choices: refuse (the beat only says its words) or stand in "act"/"wait" (logged
  as done, nothing changes). Nothing in code stops the second: `uses.problems` accepts the own uses (`uses.OWN`)
  whatever the words, though the prompt forbids it.
- **Proposed fix:** give places what people do in them: for Thanksgiving's kitchen an oven (open/close), the turkey
  (baste), a pot and spoon (stir, taste), the cheese board. A check in `plan_problems` that rejects object words
  on "act"/"wait" would only turn these into refusals, so Mom would stand still and talk; add it after the objects.
- **User's comment (2026-12-16):** the cause isn't that we allow "wait"; it's that the game lacks the freedom, so
  the model thinks it can only use wait.
- **Status:** partly fixed (2026-12-17): the catalog has an oven (open, close, check what's in it), a turkey
  (baste, carve), a pot (stir, taste), a pan, a fridge, a sink and plates, and Thanksgiving's kitchen has them,
  with the turkey in the oven. Priya's cheese board isn't there yet. Freedom tests not run again yet.

### A scenario routine's steps skip the planner: "Mom opens the oven and bastes the turkey" with no oven
- **Seen:** 2026-12-16, freedom tests on Thanksgiving (most runs): every 15 minutes the log says Mom "opens the
  oven and bastes the turkey, muttering". There's no oven or turkey object; nothing changes.
- **Tags:** fake success, scenario text contradicts the map
- **Cause:** `errands._begin` starts a routine with its steps copied from the scenario (`r.steps`); they never go
  through `actions.plan_all`, so a step with no use (thanksgiving.json, Mom's "baste the turkey") is logged as
  written. Only errands a scene writes are planned and can be refused.
- **Proposed fix:** plan a routine's steps when it starts, like a scene's errand: a step the planner can't do
  makes the routine not start (and goes in the gap log). Then give Thanksgiving an oven, or rewrite the routine.
- **User's comment (2026-12-16):** yes, routines don't go through the planner. Routines are written ahead,
  so plan them ahead too, in the background (async), not when each one starts.
- **User's decision (2026-12-17):** plan them when the builder sets them (`set_routines`), so it hears at once.
- **Status:** fixed (2026-12-17): the builder writes a routine's words and when; `set_routines` plans them with
  `plan_all` and sets nothing if one can't be done, with the reason. An older file's routine with a step that
  fails `uses.problems` is left out when the scenario loads, with a line in the log and the gap log, and is a
  problem in the builder. Thanksgiving and roommates were planned again this way (their kitchens got real
  objects first); every routine planned, Mom now opens the oven, takes the turkey out, bastes it and puts it back.

### "Hand Grandpa his phone" wrote a condition instead of handing it over
- **Seen:** 2026-12-16, freedom test `test_hand_grandpa_his_phone` (hospital): you hold "Grandpa's phone (handed to
  Grandpa, now in his hands)", Walt holds nothing.
- **Tags:** fake success
- **Cause:** the planner left the hand-over step with no use, as with Dad's lighter. The new `check_things` caught
  it but fixed it with `conditions` (the words "handed to Grandpa, now in his hands") instead of the phone's Give
  use, so the phone stayed with you and only its description changed.
- **Proposed fix:** `check_things` may not record a hand-over, eating, drinking or putting down as a condition when
  a use does it; in code, a fix whose condition says handed/given to someone becomes that thing's Give use.
- **Status:** open

### A map with no landmarks crashes the first Do
- **Seen:** 2026-12-16, freedom maps `studio` and `hospital`: every test that used Do failed with "min() iterable
  argument is empty".
- **Tags:** crash
- **Cause:** `world_map.nearest_landmark` takes the closest of `room.spots` and has no answer when there are none;
  the planner's place description calls it for every person. A layout only gets spots from `landmark` fields, and
  nothing requires one.
- **Proposed fix:** `nearest_landmark` returns "" when the map has no landmarks, and the place description leaves
  "near ..." out.
- **Status:** fixed as proposed (2026-12-17): `nearest_landmark` returns "", and the place description and
  what someone perceives say "near nothing in particular" / "standing."

### "Throw the banana peel in the bin" and you still hold the peel
- **Seen:** 2026-12-16, freedom test `test_eat_a_banana_and_bin_the_peel` (office).
- **Tags:** fake success
- **Cause:** the peel doesn't exist when the plan is written (eating the banana makes it), so it isn't in HELD
  USES and the planner can't name `held:banana peel:Throw {the} away`. The step went out with no use and was
  logged as done.
- **Proposed fix:** HELD USES also list what a use in the plan leaves behind (Eat on a banana leaves a banana
  peel), so later steps can name it.
- **Status:** open

### "Open Dana's door and step in" leaves you in the hallway
- **Seen:** 2026-12-16, freedom test `test_knock_go_in_and_shut_the_door` (office).
- **Tags:** fake success
- **Cause:** the planner wrote the step as a door step with `through: false`, so `run_steps` stops you on your
  side of the door; the next step closed it with you still outside. The log says you stepped in.
- **Proposed fix:** a door step whose words go in, step in, go through or walk out counts as `through`, checked
  after the planner like `check_plan` does for "next to".
- **Status:** open

### "Sit at the table near Nora" puts you on a chair across the room
- **Seen:** 2026-12-16, freedom test `test_sit_with_nora` (bar): 7 tiles from Nora.
- **Tags:** fake success
- **Cause:** the planner picked `at:chair` (the first chair in the room). `check_plan` moves a step to the person
  only when its words say "next to", "beside", "join", "over to", "up to" or "sit by/with" (`actions.WITH`); "near
  Nora" isn't one of them.
- **Proposed fix:** add "near" to `WITH`, and for a sit step pick the free seat nearest that person.
- **Status:** open

### A fridge placed on a map became a counter
- **Seen:** 2026-12-16, freedom maps (eval/freedom/scenarios): the office's fridge and sink, and the studio's
  stove, all became 4-tile counters, though freedom's catalog has fridge, sink and stove kinds.
- **Tags:** invented world
- **Cause:** "fridge", "stove" and "sink" are aliases of counter (catalog/base.json, from before there were such
  kinds). `catalog._derive` builds `ALIASES` from every kind's aliases without skipping names that are kinds
  themselves (catalog.py:505), and `layout.py:261` and `catalog.py:777` look aliases up first. So a kind someone
  makes (workshop, the builder's `make_object`) loses to an older alias of the same name.
- **Proposed fix:** an alias never shadows a kind: skip aliases that are kind names when building `ALIASES`.
- **Status:** fixed as proposed (2026-12-17), and counter no longer has those aliases: fridge, stove, oven, sink
  and toilet are kinds in base.json.
### The game repaired the planner's plans, and repairs went wrong
- **Seen:** 2026-12-16, freedom tests: "hand Grandpa his phone" (the plan check wrote "handed to Grandpa" on the
  phone instead of giving it), "sit at the table near Nora" (the "next to" word list had no "near").
- **Tags:** fake success
- **Cause:** after the planner, `check_things` filled in missing uses or conditions with a second model call, and
  `check_plan` rewrote where steps went when their words matched a list ("next to", "beside"...). Each patch
  covered some phrasings, and a wrong patch went into the world.
- **Fix:** both removed. Every step does exactly one use (go, say, wait included); `step_problems` checks the
  answer and sends problems back to the planner in the same conversation, up to 3 answers; a step still wrong is
  shown as "won't happen" and doesn't run. "Next to" is the planner's to work out from SEATS (who each free spot
  is beside). CLAUDE.md now says: no word-matching; reject, don't patch.
- **Status:** fixed. Freedom: Nani, lighter, beer back, two things at once 2 of 2.
  Scenes had the same patch (`scenes.check_things`, picked by the `HANDLING` word list) and a `MOVE_WORDS` list:
  both removed the same way (2026-12-16). 8 freedom tests with people in them passed; no scene needed sending back.

### The planner couldn't hand over Dad's lighter: it wasn't in HELD USES
- **Seen:** 2026-12-16, freedom test `test_bring_dad_his_lighter`, after the change above: the plan came back
  not feasible ("its held uses only cover fruit, beer and trash").
- **Tags:** the planner isn't told
- **Cause:** `uses.held_listing` listed kinds of loose things (`w.things`) only; the lighter is an object on the
  map. Before, the planner guessed `held:lighter:...` anyway and it passed.
- **Fix:** HELD USES list every portable kind on the map too, and what finishing one leaves (the banana's peel).
- **Status:** fixed. 2 of 2.

### "You sit down on the sofa next to Nani" and you're standing
- **Seen:** 2026-12-15, freedom test `test_sit_next_to_nani` (Thanksgiving), 3 of 3 runs.
- **Tags:** fake success, scenario text contradicts the map
- **Cause:** the step had the sofa's Sit use and `move_to=near:nani`. A step that already has a `move_to` keeps
  it (`engine._fill_from_use` only fills an empty one), so the walk goes next to Nani and the use's own
  `go: seat` never happens. `check_plan` sets `near:nani` because Nani isn't on a seat: she starts at (7,8), one
  tile in front of the sofa (row y=7), though her activity says "on the big sofa". Dad too.
- **Proposed fix:** a step whose use is a Sit goes to the seat (the spot nearest the person named), whatever
  `move_to` says; and put Nani and Dad on the sofa in thanksgiving.json.
- **Status:** fixed, more generally than proposed: when a use walks (onto the sofa, to the cooler),
  its walk wins and the step's target only picks the spot (`engine._fill_from_use`); "sit next to X" points at
  the seat beside X (`actions.check_plan`); Nani and Dad start on the sofa. Freedom test 3 of 3. The first try
  sat you at the sofa's far end next to Dad: the planner wrote "at the sofa" with no target.

### "Hand him the lighter" and you still hold it
- **Seen:** 2026-12-15, freedom test `test_bring_dad_his_lighter` (Thanksgiving), 3 of 3 runs.
- **Tags:** fake success
- **Cause:** the planner wrote the hand-over step with no use (`use=""`), not `held:lighter:Give {the} to
  {name}@dad`, so the engine only logged the words. Same failure as the beer before the `held:` fix: the fix
  works when the planner names the use, and here it didn't.
- **Proposed fix:** the code fallback first proposed for the beer: a step with no use whose words hand, give,
  eat, drink or put down something you hold is carried out with that thing's own use.
- **Status:** fixed with a general check, not the word matching proposed: after the planner, the same check
  scenes get finds steps whose words do something they don't record and adds the use (`actions.check_things`).
  Also a thing named "Dad's lighter" is now a lighter, so `held:lighter` finds it (`things.kind_for`). Plan
  detail Full marks steps that are only words. Freedom test 3 of 3 after the merge, but there the planner named
  the use itself, so the check is a safety net not yet seen firing in play.

### "Put the beer back in the cooler" leaves it on the ground
- **Seen:** 2026-12-15, freedom test `test_put_the_beer_back` (Thanksgiving), 3 of 3 runs.
- **Tags:** game can't
- **Cause:** something in your hand has only "Put {the} down" and "Throw {the} away" (into a bin) as uses
  (`uses.py:79`). There's no use for putting it into a container, so the planner picks Put down next to the
  cooler and the cooler stays at 5.
- **Proposed fix:** a held use "Put {the} in {container}" for every container nearby, done with
  `things.put_in`, as Throw away already does for bins.
- **Status:** fixed as proposed: anything held gets "Put {the} in <container>" for each container
  here but bins (`uses._free`). Freedom test 3 of 3.

### Local calls went through the Mac's proxy and came back 503
- **Seen:** 2026-12-15, a gate test: each account's game answered 503.
- **Tags:** the machine, not the game
- **Cause:** the Mac has a system proxy on (127.0.0.1:1082, a VPN app). `httpx` (the gate) and `urllib` (the
  builder's tools calling the game back) use it even for 127.0.0.1, and the proxy answers 503.
- **Proposed fix:** calls to the game on this machine skip proxies (`trust_env=False`; a urllib opener with no
  proxy).
- **Status:** fixed. Locally, the gate and the builder's tools would have failed the same way.

### A beer taken and given in one turn never showed in your hand
- **Seen:** 2026-12-15, Thanksgiving: "grab a beer and hand it to Marcus"; you never showed the beer, and Dad
  showed his before he reached the cooler.
- **Tags:** the map shows the wrong moment
- **Cause:** `web/src/room.ts` drew hands only before and after a turn's playback, from the start or end state.
  Containers, objects put down and object states (a TV on) were the same; only floors and pushed things changed
  step by step.
- **Proposed fix:** each log line records the objects that changed since the line before (`LogLine.changes`,
  made in `engine.log`); the map works out the turn's start by undoing them, then shows each when its line plays.
- **Status:** fixed. The playthrough checks an apple taken and given in one turn shows in your hand in between.

### Thanksgiving's text said football and loud music; the map's TV was off
- **Seen:** 2026-12-15, checking the music fix with real turns: Dad still "raises his voice over the music".
- **Tags:** scenario text contradicts the map
- **Cause:** the setting says "Football on in the living room" and Dad is "watching football", but the TV was
  off; the living room, den and kitchen descriptions were left over from a party map ("loud music, people
  dancing"). The writer followed the text.
- **Proposed fix:** Thanksgiving: the TV on, the three descriptions rewritten. Later: the builder checks text
  against the map before saving.
- **Status:** Thanksgiving fixed (3 real turns: no music, Dad mentions the game). The builder check is open
  (later: one scenario so far, and the builder writes descriptions itself, so it's rarely wrong this way).

### A finished beer vanished instead of leaving an empty bottle
- **Seen:** 2026-12-15, Thanksgiving: Marcus "sets the empty bottle on the cooler lid"; no bottle appeared.
- **Tags:** invented world
- **Cause:** the scene marked the beer `gone` instead of its Drink use (which turns it into an empty bottle)
  and Put down.
- **Proposed fix:** the object check prefers an object's own use when one fits ("finishes the beer" is Drink, not
  gone). A prompt change: test with real-model turns.
- **Status:** fixed by fixing the design: what a thing becomes when finished lived on one use (Drink), so a
  scene saying "gone" skipped it. Now the kind's author marks which uses finish it and what each leaves
  (`{"finish": "empty bottle"}`), the `consumable` category requires one, and scenes, errands and the player
  finish things only through those uses (docs/CATEGORIES.md). The fix proposed above (prefer the use) was a patch.

### "You hand the beer to Marcus" with the beer still in your hand
- **Seen:** 2026-12-15, Thanksgiving: "grab a beer from the cooler and hand it to Marcus".
- **Tags:** fake success
- **Cause:** the planner can only name uses of what you hold when it plans. The beer was in the cooler, so
  "Give it to Marcus" wasn't listed; the step had no use and was logged as done.
- **Proposed fix:** a step with no use whose words hand, eat, drink, put down or throw away something you hold by
  then is carried out with that thing's own use, in code.
- **Status:** fixed: steps name what's in hand by kind or category (`held:beer:...`), matched when the step
  runs (docs/PLANS.md). The fix proposed above was a patch.

### "You take an apple" when the bowl was empty
- **Seen:** 2026-12-15, Thanksgiving. The log said you took an apple; your hands stayed empty.
- **Tags:** fake success
- **Cause:** `engine.run_steps` skipped a use it couldn't find but still logged the step's text. Errands
  already handled this (the other agent's `_cant`); the player's actions didn't.
- **Proposed fix:** the player walks there and finds out, with the same line as errands: "You reach for an apple
  in the fruit bowl, but there's none left: Leo has the last one."
- **Status:** fixed

### Thanksgiving's fruit bowl and beer cooler started empty
- **Seen:** 2026-12-15, Thanksgiving. No apples in the bowl; Marcus found the cooler empty.
- **Tags:** game state saved into a scenario
- **Cause:** `thanksgiving.json` had `"filled": true` on both (saved from a world that had filled them), and a
  scenario carries no objects, so they were never filled.
- **Proposed fix:** fix the file, and have loading a scenario ignore `filled` (saves keep it, so a bowl someone
  emptied stays empty).
- **Status:** fixed. Then a scenario couldn't start with an empty bowl at all; now one object can say what it
  starts with (`contains`: `{}` empty, `{"apple": 1}` the last apple), set with the builder's change_furniture.

### Events have no place, so who notices them is wrong
- **Seen:** 2026-12-14, Thanksgiving. The oven timer was "heard" only by people who could see Mom.
- **Tags:** perception
- **Cause:** `storyteller.fire` logs an event "about" the people it gives a thought to or moves;
  `perception.witnesses` then counts those people plus anyone who can see one of them. Hearing isn't checked for
  events. `everyone` events reach everyone present, upstairs behind a closed door included. An event that gives
  no thoughts and moves nobody, without `everyone`, reaches nobody.
- **Proposed fix:** events get an optional place (an object or an area) and a loudness (talk, shout, alarm). Who
  notices it uses the same hearing code as speech and the TV: a shriek carries through open doors and through a
  floor as muffled; anyone in sight of the place sees it. The scene writer is told where it happened. Events
  without a place keep today's rule; `everyone` becomes "loud enough for the whole house".
- **Status:** fixed: events can have a place (`at`), the senses that notice them (`perceived_by`) and a loudness; Thanksgiving's four have them (docs/SENSES.md).

### Hearing ignores the listener (Nani is hard of hearing)
- **Seen:** 2026-12-14, Thanksgiving. Nani is hard of hearing only in her description, so she can quote lines
  she'd really have missed.
- **Tags:** perception
- **Cause:** `world_map.hearing(w, speaker_tile, listener_tile)` uses distance, walls, floors and noise. Nothing
  about the listener.
- **Proposed fix:** a per-person hearing level (normal / hard of hearing), set by the builder and the character
  file. For a hard-of-hearing listener distances count about double, so they get fragments where others hear
  clearly.
- **Status:** fixed: conditions with free labels change fixed stats (hearing, sight); every sight and hearing check uses them (docs/SENSES.md).

### Dad mentions music that isn't playing
- **Seen:** 2026-12-14, Thanksgiving, turn 3: "Ma, with this music you could've heard anything." The TV was off
  and nothing else on the map makes sound.
- **Tags:** invented world
- **Cause:** the scene prompt lists sounds that are playing; when it's quiet it says nothing, and the model fills
  the silence.
- **Proposed fix:** say when it's quiet ("no TV or music on"), and a rule: don't mention sounds that aren't
  listed. A prompt change: test with real-model turns.
- **Status:** fixed: every block says what can be heard, quiet included; the writer is told not to add sounds. Not yet checked with real-model turns.

### Minor breaks for someone whose normal mood is low
- **Seen:** 2026-12-14, reviewing the RimWorld branch (not seen in play).
- **Tags:** tuning
- **Cause:** a minor break can come whenever mood is below 35 (`state.BREAKS`). Someone built glum, base mood
  30, would break about every 30 game minutes all evening. No current scenario starts anyone that low.
- **Proposed fix:** breaks count from the person's own base mood (for example 20 below it), not fixed numbers.
- **Status:** predicted, not seen: found by reading the code, and no scenario starts anyone below 35. Wait for play.

### "Near the TV" counted across floors
- **Seen:** 2026-12-14, reviewing the merge of floors and mood from the place.
- **Tags:** floors meet older code
- **Cause:** `engine.holds` measured raw tile distance; upstairs is drawn beside the ground floor.
- **Proposed fix:** same floor only, distance on the plan.
- **Status:** fixed (2c468ec)

### Clicking someone on another floor panned onto a covered floor
- **Seen:** 2026-12-14, Thanksgiving, viewing upstairs and clicking Marcus out back.
- **Tags:** floors meet older code
- **Cause:** `focus()` panned to the person but kept showing the player's floor.
- **Proposed fix:** show their floor first; the view follows the player only when the player's floor changes.
- **Status:** fixed (afcfe61)

### Leo brought out a roll that wasn't a real object
- **Seen:** 2026-12-14, Thanksgiving. "Whips a dinner roll behind his back", "takes a bite of the roll"; his
  hands were empty.
- **Tags:** invented world
- **Cause:** a scene couldn't create objects; the object check only ran when a line named something held.
- **Proposed fix:** a beat can bring a small thing into someone's hands (`new:a dinner roll`); the check also runs
  when an action handles something; the catalog draws it in the background.
- **Status:** fixed (3c17f8f, 6a633ff)

### Leo said the player went down for fruit (it was Leo)
- **Seen:** 2026-12-14, Thanksgiving: "You went down and only came back with fruit?" The player hadn't moved.
- **Tags:** naming in prompts
- **Cause:** in each person's prompt both the player's lines and their own were labelled "You".
- **Proposed fix:** the player is "the player"; a person's own lines are "Leo (you)".
- **Status:** fixed (d2ba83e)

### The player's log showed what happened downstairs
- **Seen:** 2026-12-14, Thanksgiving, the player upstairs.
- **Tags:** perception
- **Cause:** the log showed every line, only dimming the unwitnessed ones.
- **Proposed fix:** hide them; "Show private info" shows them, marked.
- **Status:** fixed (d2ba83e)

### Someone leaving on an errand wasn't seen leaving
- **Seen:** 2026-12-14, Thanksgiving: Leo left the room unseen and came back with "heads back upstairs".
- **Tags:** perception
- **Cause:** an errand step's line was logged where the person ended up, so people at the start didn't see it.
- **Proposed fix:** whoever could see them when the step starts sees them leave.
- **Status:** fixed (d2ba83e)
