# Problems found while playing

Problems whose fix is in the builder (what it puts on the map, its instructions, its checks) go in
[BUILDER_PROBLEMS.md](BUILDER_PROBLEMS.md); this file is for the game: engine, planner, catalog, page.

Each problem found in play gets an entry: what happened, the cause (checked in the code, not guessed), the fix
proposed at the time, the check that shows it's fixed, and its status. The check is the cheapest one that shows
the problem: a test in backend/tests when the cause is in code (it runs offline and keeps the problem from coming
back), a named freedom or replica test with how many runs must pass when only a real model shows it, or a
playthrough step when it's on screen. If the test doesn't exist yet, say so ("to write: ..."). When the check
passes, the entry is removed; git keeps its history. Keep the pattern's general fix and lesson.

An entry can start with only what was seen and status "unchecked", when there's no time to look further (an AI
playtest that logs several at once). It gets its cause, fix and check when someone looks.

Each entry has one or more pattern tags. When a tag collects several entries, look for one general fix instead of
patching each case. Status is one of: unchecked (seen, not looked into yet), open, partly fixed, or predicted
(found by reading code, not seen in play; wait for play before fixing). Add new entries at the top of "Entries".
Keep the proposed fix as it was written, even after a different fix is made: write what was done under "Done".

## Patterns

**invented world: the model writes things the game doesn't have.** The scene writer fills gaps with plausible
details: music that isn't playing, a roll nobody had. Entries: Dad and the oven. The general fix is still to do.
Done: a thing someone takes out is `brings_out`, judged by a model before it appears, not a condition
(docs/OBJECTS.md); the writer sends back a use that only waits, makes noise or sets a state nothing reads (it's a
condition), and one the kind already has.
- General fix in sight: the prompt states what's absent as well as what's there ("quiet: no TV or music on"),
  and a check after the scene catches lines naming things that don't exist (as the object check does now).

**name matching: code decides by reading words.** Code turns a name or a piece of text into a choice (a kind, a use,
a person) by comparing words: equal, ends with, contains. It works for the names its author thought of and breaks on
the rest ("a pint" isn't a beer, "an apple pie" would be an apple). Done: a thing's kind from its name
(`things.kind_for`); what a use needs in hand, matched on the object by kind or category (`uses.held_thing`). Found by
reading code, still open: label conditions in the catalog (`When.label`), finding held things by substring
(`things.find_held`), `GONE` words, `ANIMAL_SOUND`, needs filled by words in a
use's label, the area-name floor colours in the browser, the music track picked from words like "cafe" or
"office" in the title, setting and area names (`web/src/music.ts`, `trackFor`).
- General fix (started): `pick.pick` asks a small model (Haiku) to choose one of a list by meaning, checks the
  answer is on the list, and sends it back if not. Where a model wrote the words in the first place, it should
  choose from the list itself instead.

**fake success: a step logged as done when it didn't happen.** The text of an action is logged even when the
game couldn't do it. Entries: Priya's cheese knife, Dana's door.
- General fix: one place says what happens when a use can't happen (`errands.missing`), used by everyone.
- The root: plans link objects when they're written. Fix: docs/PLANS.md (objects picked when each step runs).

**tuning: rules that fire too often for some people.** Entries: minor breaks for someone whose normal mood is low.

**missing freedom: the place lacks what people do there.** The scene writer has people do what anyone would
(Mom bastes the turkey, Priya lays out cheese), but the map has no oven, turkey or cheese board, so the planner can
only refuse the beat or stand in "act"/"wait". Entries: Mom opens the oven.
- General fix: give each place the objects and uses for what people do there; the freedom tests show where. For
  maps the builder makes, the fix is in the builder: see BUILDER_PROBLEMS.md.

**page: what the player sees on screen.** Panels, menus, bubbles, text that's hidden, cut or misleading. Found by
playing in the browser, not by tests on the engine. Entries: the private word, the timeline, the bubbles, the
repeated thought.

**game can't: no use for something people really do.** The thing is there, but nothing in the catalog does the
action, so the planner picks a use that's close and the world ends up wrong. Entries: the whiteboard, the TV
and window, beds, the pot on the stove.
- General fix (started): the planner asks for the use instead of stretching one (`new:<object>:<what>`), and a
  model writes it from blocks, checked and saved (docs/FREEDOM.md, layer 2).

This and fake success are what the freedom tests (eval/freedom) look for.

## Entries

### Freedom maps' fridges hold only beer and water, so soda and sandwich tests fail
- **Seen:** v0.0.1 freedom run (2026-12-18): test_cold_drink_from_the_kitchen, test_lunch_from_the_fridge,
  test_soda_from_the_fridge_then_bin_the_can and test_put_the_sandwich_back_in_the_fridge refused: "The fridge
  only has beers and waters, no sandwich." The refusals are honest: those fridges hold only that.
- **Tags:** test fix
- **Cause:** the freedom catalog (eval/freedom/catalog/kinds.json) has its own fridge holding soda and sandwiches.
  PR #7 added a built-in fridge (beer and water), and a kind in catalog/mine with a built-in name is skipped
  without a word (`catalog.add_entries`), so the test maps got the built-in one. The same happened to the freedom
  stove, sink, toilet and phone; their tests still pass on the built-in kinds. The roommates test asked for a soda
  when its kitchen had no fridge; now it has one, with beer and water.
- **Proposed fix:** a hand-written layout can say what a container holds (`contains`, not offered to the model);
  the office and studio fridges list soda and sandwiches; the shadowed kinds leave the freedom catalog; a kind in
  catalog/mine with a built-in name is logged when skipped; the roommates test asks for a cold drink.
- **Check:** backend test `test_a_hand_written_layout_says_what_a_container_holds`; the four tests pass, 3 runs
  each (`FREEDOM_RUNS=3 uv run pytest ../eval/freedom -k "fridge or cold_drink or sandwich"`).
- **Status:** fixed in code; the freedom check is still to run.

### Dana is handed a coffee that doesn't exist
- **Seen:** v0.0.1 freedom run, test_bring_dana_a_coffee: "Make a coffee for Dana" at the counter was cut by an
  interruption; the pause line said "Dana takes the coffee even though she already has one", but at the end
  neither Dana nor the player held a coffee.
- **Tags:** fake success
- **Status:** unchecked

### Beth agrees to come along, then stays in the waiting room
- **Seen:** v0.0.1 freedom run, test_fetch_beth: "Beth, come with me." Beth: "Okay, fine. But you say it. I'll just
  be there." The player walked to Grandpa's room; Beth never moved.
- **Tags:** said but not done
- **Status:** unchecked

### The writer makes a wooden spoon that isn't a real kind
- **Seen:** v0.0.1 freedom run, test_sequence[tv] (Thanksgiving, writer on): the sequence's check failed with
  "wooden_spoon_1 (the wooden spoon) is new and not a real kind".
- **Tags:** invented world
- **Status:** unchecked

### Dad talks about Mom at the oven, which he can't hear
- **Seen:** 2026-12-17, eval/lab sequence "beer" (Thanksgiving, writer on): asked how much beer is left, Dad said
  "Half" (right), then "Sounds like your mother's guarding the oven again". He's on the sofa; nothing he hears or
  sees puts anyone at the oven. The sequence's answer checker counted it against what he perceives.
- **Tags:** invented world
- **Cause:** not checked in the code yet. The scene writer seems to fill in what it expects at Thanksgiving (Mom at
  the oven) rather than what Dad perceives.
- **Proposed fix:** the pattern's general fix: tell the scene writer what each person can't perceive as well as
  what they can, and check lines that claim to hear or see something against `perception.perceive`.
- **Check:** `cd backend && FREEDOM_RUNS=3 uv run pytest ../eval/freedom -k sequences` passes 3 of 3 with no answer
  against perception.
- **Status:** open. Waits: seen once, a side remark; the cause still has to be checked.

### "Ask Dad for a private word" says it where you stand, so someone else answers
- **Seen:** 2026-12-17, an AI playing Thanksgiving in the browser from screenshots only (playtest, first game, 12 turns). I was in the kitchen, Dad on the living room sofa. His right-click menu item "Ask Dad for a
  private word" put "Hey Dad, do you have a minute? Could we talk somewhere quieter?" in the Say box and said it
  there, in the kitchen. Mom answered instead. "Walk over to Dad" then a line worked.
- **Tags:** page
- **Status:** unchecked

### Mom said Dad had been outside for twenty minutes; the map showed him on the sofa
- **Seen:** 2026-12-17, an AI playing Thanksgiving in the browser from screenshots only (playtest, first game, 12 turns), 5:35 PM. Mom: "Your father's not in here, he's been 'checking the yard' for twenty minutes."
  Dad was on the living room sofa the whole time, on the map and in his panel.
- **Tags:** invented world
- **Status:** unchecked

### The stove is off while Mom cooks gravy on it, and has no "stir"
- **Seen:** 2026-12-17, an AI playing Thanksgiving in the browser from screenshots only (playtest, first game, 12 turns). Right-click on the stove: "Turn the stove on / Walk over to the stove / Do something with the
  stove…". The gravy pot exists (typing "keep stirring the gravy" planned it "at the gravy pot"), but nothing on
  the menu says stir.
- **Tags:** scenario text contradicts the map, game can't
- **Status:** unchecked

### The pause line says things the log never shows
- **Seen:** 2026-12-17, an AI playing Thanksgiving in the browser from screenshots only (playtest, first game, 12 turns). After turn 1: "Mom hands the player the gravy to stir"; the log has only her line "Stir
  this", and the player never held the gravy. The player can't tell whether the pause line or the log is true.
- **Tags:** fake success
- **Status:** unchecked

### The timeline panel loses its names and covers the kitchen
- **Seen:** 2026-12-17, an AI playing Thanksgiving in the browser from screenshots only (playtest, first game, 12 turns). From turn 3 the names on the left of the timeline (top right) are cut ("ou", "lom", "ad"),
  from turn 4 they're gone. The panel covers the top right corner of the kitchen, where the stove is.
- **Tags:** page
- **Status:** unchecked

### Speech bubbles of people side by side overlap
- **Seen:** 2026-12-17, an AI playing Thanksgiving in the browser from screenshots only (playtest, first game, 12 turns). At the default zoom bubbles and name tags are too small to read; scrolling to zoom in fixes
  that. But Dad's and my bubbles, standing next to each other, overlap and the words mix, even zoomed in and with
  hover (which brings a faded bubble back). The log has the words, so it's readable there.
- **Tags:** page
- **Status:** unchecked

### The same thought shows twice
- **Seen:** 2026-12-17, an AI playing Thanksgiving in the browser from screenshots only (playtest, first game, 12 turns). Mom's thoughts: "Kids whispering behind my back -3" and again "-2", and "Kid wants a serious
  talk -6" and again "-2". Maybe meant (two events), but it reads as a repeat.
- **Tags:** page
- **Status:** unchecked

### A thing's kind was guessed from the last word of its name
- **Seen:** 2026-12-17, reading code (`things.kind_for`): "a pint", "a lager", "a zippo" became plain things with
  no uses; only names ending in a kind's name worked ("a cold beer").
- **Tags:** name matching
- **Cause:** `kind_for` matched a kind's name or alias exactly, then the kind the name ended with.
- **Fix:** exact names stay; anything else goes to `pick.pick`, which asks Haiku which carried kind it is or
  "none". Checked by meaning, not words. With no model (mock), it stays a plain thing for the drawer to make.
- **Status:** fixed. Test of 21 names: old rule 14 right, Haiku 20 (the miss: `glass` isn't a carried kind, so it
  wasn't offered). About 2 s per new name with a warm Haiku; answers are kept, so a name costs one call.

### "Tuck it into your pocket" makes the thing disappear
- **Seen:** 2026-12-18, eval/lab sequence "note": the writer saved "Tuck {the} into your pocket" on scrap of paper
  and "Fold {the} and tuck it in your pocket" on note, both with `gone`: the thing leaves the world instead of
  staying with the person.
- **Tags:** game can't
- **Cause:** nothing in the engine is "on a person but not in their hands"; `gone` is the closest block.
- **Proposed fix:** pockets: things a person carries out of their hands (see the pockets idea in FREEDOM.md), and a
  block that puts a held thing there.
- **Check:** to write: a test in backend/tests that a thing tucked into a pocket is still with the person and can
  be taken out again.
- **Status:** open. Waits: nothing reads a pocketed thing yet, so losing it doesn't break a scene.

### Nothing puts a thing on top of another object: the pot on the stove, the note on the counter
- **Seen:** 2026-12-17, eval/lab: "set the pot on the stove" left the pot where it was; "leave the note on the
  counter" put it on the floor beside the counter.
- **Tags:** game can't
- **Cause:** `put` puts the thing beside the person, `add` beside the object; no block puts a thing onto a named
  object (catalog.Effect).
- **Proposed fix:** a block that puts the object (or, with `on_held`, the thing in hand) onto the object the use
  is on.
- **Check:** to write: a test in backend/tests that a use with that block leaves the pot on the stove's tile.
- **Status:** open. Waits: one block; today's maps only miss it for pots and notes.

### "Carve the turkey" makes the turkey disappear
- **Seen:** 2026-12-17, eval/lab: after carving, the turkey was gone.
- **Tags:** game can't
- **Cause:** the turkey's "Carve {the}" use ends with `finish: ""` (catalog/base.json).
- **Proposed fix:** carving changes it (`becomes: carved turkey`, or a state), not uses it up.
- **Check:** to write: a test in backend/tests that after Carve the turkey is still in the world.
- **Status:** open. Waits: one catalog entry.

### Only the first person keeps what they carry when a map loads
- **Seen:** 2026-12-17, bank heist (built by the builder): Hank's cigarette and lighter and Tess's cheque and phone
  were gone at the start; only Dolores (listed first) held her keycard and phone. Hank's 3:55 smoke then failed
  ("no cigarette"), so the heist's main time window never opened.
- **Tags:** game can't
- **Cause:** `things.set_up` (things.py:249) loops over people and calls `make` for each item; `make` calls
  `refresh` (things.py:39), which rewrites every person's `holding` from the objects that exist. After Dolores's
  first item, everyone else's `holding` text is wiped before the loop reaches them.
- **Proposed fix:** in `set_up`, read every person's `holding` text first, then make the objects.
- **Check:** to write: a test in backend/tests that loads a scenario where two people hold things and both still
  hold them.
- **Status:** open

### Walking "at" a closed door puts you in the doorway, inside the building
- **Seen:** 2026-12-17, bank heist: from the alley, "knock on the steel back door" planned `go at:back_door` and
  put the player on the door's own tile. Hank, inside, "saw" the knock and the words through a closed steel door
  and told the player "staff only back here".
- **Tags:** world
- **Cause:** `at:<id>` for an object in a wall resolves to the door's tile; standing there counts as inside both
  rooms for sight and sound.
- **Proposed fix:** `at:` an in-wall object means the free tile beside it on the mover's side.
- **Check:** to write: a test in backend/tests that `at:` a closed door, from outside, lands outside, and that
  someone inside the closed room doesn't see the mover.
- **Status:** open

### A folded scene says someone did something they didn't do
- **Seen:** 2026-12-17, bank heist: the scene summary said "Dolores... hangs the keycard back round her neck", but
  the keycard stayed on the break room table and her hands held only her phone.
- **Tags:** invented world
- **Cause:** a folded scene (not played line by line) is prose plus effects; nothing checks that what the prose
  says happened has a matching change in the world. To confirm where the check should go.
- **Proposed fix:** a summary may only state physical actions that its effects or errands carry out; check it at
  the door and send it back otherwise.
- **Check:** to write: a replay or freedom test of the bank's 3:50 phone call, 3 runs, where the summary and the
  keycard's place agree.
- **Status:** open

### A story event fires late during a long wait
- **Seen:** 2026-12-17, bank heist: a 14-minute wait from 3:37; Ida's coins spill (set for 3:41) appears in the
  log after Dolores's 3:50 phone call.
- **Tags:** time
- **Cause:** not checked yet; likely events are fired after the wait's routines rather than at their minute.
- **Proposed fix:** to decide once the cause is checked.
- **Check:** to write: a test in backend/tests that an event inside a wait is logged at its own minute, in order.
- **Status:** predicted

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
- **Check:** freedom (`cd backend && FREEDOM_RUNS=3 uv run pytest ../eval/freedom/test_office.py -k whiteboard`)
  passes 3 of 3. To write: a test in backend/tests that every use in base.json is offered to the planner (none with
  only a `prefill`).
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
- **Check:** replica (`uv run python ../eval/replica/run.py --only hospital,dorm`): "turn down the TV" and "open the
  window" pass. To write: freedom tests `test_hospital.py::test_turn_down_his_tv` and one that opens a window.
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
- **Check:** replica (`uv run python ../eval/replica/run.py --only hospital,dorm`): "sit in the chair next to
  Grandpa's bed" (Walt starts in his bed) and "sit on my bed" pass. To write: a test in backend/tests that a person
  who starts at a bed starts in it.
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
- **Check:** to write: a test in backend/tests that `uses.problems` sends back "Put down {held}" for someone holding
  nothing. Then freedom (`cd backend && FREEDOM_RUNS=3 uv run pytest ../eval/freedom/test_others.py -k priya_sits`)
  3 of 3 with no put-down on empty hands.
- **Status:** open

### "Mom opens the oven a crack" logged as done, planned as "wait"
- **Seen:** 2026-12-16, freedom test `test_mom_sits_with_nani` run 2 (Thanksgiving): Mom's beat "opens the oven a
  crack and peers at the turkey" was planned as `use=wait` at the stove and logged. There's no oven object. In run
  1 the same kind of beat ("opens the oven and bastes the turkey again") was refused.
- **Tags:** missing freedom, fake success
- **Cause:** the map doesn't have what people do there. Across all of that night's freedom runs, the beats planned
  as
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
- **Check:** replica (`uv run python ../eval/replica/run.py --only thanksgiving`): "open the oven and check the
  turkey" passes. To write: a freedom test where Mom and Priya work in the kitchen, passing when none of their beats
  that name an object is planned as "act" or "wait", 3 of 3.
- **Done (2026-12-17):** the planner sees every state's uses ("Close the oven (when open)"), so a scene can open the
  oven and close it later; `test_priya_sits_with_nani` ran 6 times, Mom opened, took out, put back and closed the
  oven through its uses, nothing refused.
- **Status:** partly fixed (2026-12-17): the catalog has an oven (open, close, check what's in it), a turkey
  (baste, carve), a pot (stir, taste), a pan, a fridge, a sink and plates, and Thanksgiving's kitchen has them,
  with the turkey in the oven. Priya's cheese board isn't there yet. Freedom tests not run again yet.

### "Open Dana's door and step in" leaves you in the hallway
- **Seen:** 2026-12-16, freedom test `test_knock_go_in_and_shut_the_door` (office).
- **Tags:** fake success
- **Cause:** the planner wrote the step as a door step with `through: false`, so `run_steps` stops you on your
  side of the door; the next step closed it with you still outside. The log says you stepped in.
- **Proposed fix:** a door step whose words go in, step in, go through or walk out counts as `through`, checked
  after the planner like `check_plan` does for "next to".
- **Check:** freedom (`cd backend && FREEDOM_RUNS=3 uv run pytest ../eval/freedom/test_office.py -k knock_go_in`)
  passes 3 of 3: you end inside Dana's office with the door shut.
- **Status:** open

### Minor breaks for someone whose normal mood is low
- **Seen:** 2026-12-14, reviewing the RimWorld branch (not seen in play).
- **Tags:** tuning
- **Cause:** a minor break can come whenever mood is below 35 (`state.BREAKS`). Someone built glum, base mood
  30, would break about every 30 game minutes all evening. No current scenario starts anyone that low.
- **Proposed fix:** breaks count from the person's own base mood (for example 20 below it), not fixed numbers.
- **Check:** to write: a test in backend/tests that someone with base mood 30 and nothing going wrong has no break
  in 2 game hours.
- **Status:** predicted, not seen: found by reading the code, and no scenario starts anyone below 35. Wait for play.
