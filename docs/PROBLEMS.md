# Problems found while playing

Problems whose fix is in the builder (what it puts on the map, its instructions, its checks) go in
[BUILDER_PROBLEMS.md](BUILDER_PROBLEMS.md); this file is for the game: engine, planner, catalog, page.

Each problem found in play gets an entry: what happened, the cause (checked in the code, not guessed), the fix
proposed at the time, the check that shows it's fixed, and its status. The check is the cheapest one that shows
the problem: a test in backend/tests when the cause is in code (it runs offline and keeps the problem from coming
back), a named freedom or replica test with how many runs must pass when only a real model shows it, or a
playthrough step when it's on screen. If the test doesn't exist yet, say so ("to write: ..."). When the check
passes, the entry is removed; git keeps its history. Keep the pattern's general fix and lesson.

Each entry has one or more pattern tags. When a tag collects several entries, look for one general fix instead of
patching each case. Status is one of: open, partly fixed, or predicted (found by reading code, not seen in play;
wait for play before fixing). Add new entries at the top of "Entries". Keep the proposed fix as it was written,
even after a different fix is made: write what was done under "Done".

## Patterns

**invented world: the model writes things the game doesn't have.** The scene writer fills gaps with plausible
details: music that isn't playing, a roll nobody had. No open entries; the general fix is still to do.
- General fix in sight: the prompt states what's absent as well as what's there ("quiet: no TV or music on"),
  and a check after the scene catches lines naming things that don't exist (as the object check does now).

**name matching: code decides by reading words.** Code turns a name or a piece of text into a choice (a kind, a use,
a person) by comparing words: equal, ends with, contains. It works for the names its author thought of and breaks on
the rest ("a pint" isn't a beer, "an apple pie" would be an apple). Done: a thing's kind from its name
(`things.kind_for`). Found by reading code, still open: label conditions in the catalog (`When.label`), finding held
things by substring (`things.find_held`, `uses.held`), `GONE` words, `ANIMAL_SOUND`, needs filled by words in a
use's label, the area-name floor colours in the browser.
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

**game can't: no use for something people really do.** The thing is there, but nothing in the catalog does the
action, so the planner picks a use that's close and the world ends up wrong. Entries: the whiteboard, the TV
and window, beds.

This and fake success are what the freedom tests (eval/freedom) look for.

## Entries

### Only the first person keeps what they carry when a map loads
- **Seen:** 2026-12-17, bank heist (built by the builder): Hank's cigarette and lighter and Tess's cheque and phone
  were gone at the start; only Dolores (listed first) held her keycard and phone. Hank's 3:55 smoke then failed
  ("no cigarette"), so the heist's main time window never opened.
- **Tags:** game can't
- **Cause:** `things.migrate` (things.py:245) loops over people and calls `make` for each item; `make` calls
  `refresh` (things.py:39), which rewrites every person's `holding` from the objects that exist. After Dolores's
  first item, everyone else's `holding` text is wiped before the loop reaches them.
- **Proposed fix:** in `migrate`, read every person's `holding` text first, then make the objects.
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
