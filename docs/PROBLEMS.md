# Problems found while playing

Each problem found in play gets an entry: what happened, the cause (checked in the code, not guessed), the fix
proposed at the time, and its status. Each entry has one or more pattern tags. When a tag collects several
entries, look for one general fix instead of patching each case.

Add new entries at the top of "Entries". Keep the proposed fix as it was written, even after a different fix is
made: write what was done under "Done".

## Patterns

**perception: who notices what.** The game decides who sees and hears each line in code (`perception.witnesses`,
`world_map.hearing`). When that code doesn't model something real (a person's hearing, where a sound comes
from), the model either invents it or people know what they couldn't. Entries: Nani's hearing, events with no
place, the log showing everything, someone leaving unseen.
- General fix in sight: every line that makes a sound has a place and a loudness, every listener has a hearing
  level, and one function decides who hears it (speech, noises and events alike).

**invented world: the model writes things the game doesn't have.** The scene writer fills gaps with plausible
details: music that isn't playing, a roll nobody had. Entries: made-up music, the dinner roll.
- General fix in sight: the prompt states what's absent as well as what's there ("quiet: no TV or music on"),
  and a check after the scene catches lines naming things that don't exist (as the object check does now).

**naming in prompts: who is "you".** One author writes a scene for several people, so the same word can mean
different people. Entries: Leo's own snack run read as the player's.
- General fix: never a bare "You" in shared text; the player is "the player", a person's own lines are
  "Leo (you)".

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

**tuning: rules that fire too often for some people.** Entries: minor breaks for someone whose normal mood is low.

## Entries

### A finished beer vanished instead of leaving an empty bottle
- **Seen:** 2026-12-15, Thanksgiving: Marcus "sets the empty bottle on the cooler lid"; no bottle appeared.
- **Tags:** invented world
- **Cause:** the scene marked the beer `gone` instead of its Drink use (which turns it into an empty bottle)
  and Put down.
- **Proposed fix:** the object check prefers an object's own use when one fits ("finishes the beer" is Drink, not
  gone). A prompt change: test with real-model turns.
- **Status:** open (later: small, needs real-model turns)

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
- **Status:** open

### Hearing ignores the listener (Nani is hard of hearing)
- **Seen:** 2026-12-14, Thanksgiving. Nani is hard of hearing only in her description, so she can quote lines
  she'd really have missed.
- **Tags:** perception
- **Cause:** `world_map.hearing(w, speaker_tile, listener_tile)` uses distance, walls, floors and noise. Nothing
  about the listener.
- **Proposed fix:** a per-person hearing level (normal / hard of hearing), set by the builder and the character
  file. For a hard-of-hearing listener distances count about double, so they get fragments where others hear
  clearly.
- **Status:** open

### Dad mentions music that isn't playing
- **Seen:** 2026-12-14, Thanksgiving, turn 3: "Ma, with this music you could've heard anything." The TV was off
  and nothing else on the map makes sound.
- **Tags:** invented world
- **Cause:** the scene prompt lists sounds that are playing; when it's quiet it says nothing, and the model fills
  the silence.
- **Proposed fix:** say when it's quiet ("no TV or music on"), and a rule: don't mention sounds that aren't
  listed. A prompt change: test with real-model turns.
- **Status:** open

### Minor breaks for someone whose normal mood is low
- **Seen:** 2026-12-14, reviewing the RimWorld branch (not seen in play).
- **Tags:** tuning
- **Cause:** a minor break can come whenever mood is below 35 (`state.BREAKS`). Someone built glum, base mood
  30, would break about every 30 game minutes all evening. No current scenario starts anyone that low.
- **Proposed fix:** breaks count from the person's own base mood (for example 20 below it), not fixed numbers.
- **Status:** open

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
