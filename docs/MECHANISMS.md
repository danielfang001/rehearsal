# How the simulation works

Every mechanism in the game, what it does, and where it lives in the code. Keep this up to date when you change one.
Code paths are under `backend/src/rehearsal/` unless they start with `web/`.

## 1. The map

`world_map.py`, scenario files in `backend/scenarios/*.json`.

- The map is a grid of tiles. A **lot** holds one **building** (`Room.building`). The building's edge is wall,
  except where there are doors.
- **Areas** are named rectangles with a description and a floor colour, e.g. "kitchen: fridge, counter, small
  dining table". `area_of(tile)` returns the first area in the list that contains the tile, so small areas go
  before big ones. A door tile counts as "doorway". The last area is usually "lawn", which covers the whole lot.
- **Furniture** is every object: doors, desks, the sofa, trees, the car. Some kinds block walking
  (`BLOCKING`). Doors are open or closed.
- **Seats** (chairs, benches, sofas): you can't walk through a bench or sofa, but a walk can end on one. Someone
  standing on a seat tile is sitting, and their prompt and other people's prompts say so ("sitting on the den
  couch"). `at:<seat id>` picks a free spot on the seat, next to whoever already sits there.
- **Places.** `resolve()` turns a place into a tile:
  - a landmark name (`coffee_machine`)
  - an area name (`kitchen`). This picks a tile that really belongs to the area. For a big area like the lawn,
    it picks the part closest to whoever is walking.
  - `at:<object id>` (for a door, that means standing in the doorway), `near:<person id>`, or `tile:x,y`
- **Paths** go the shortest way and avoid closed doors when there's another way. If there isn't, they go through
  the closed door.
- Tests check that every map has a menu for every tile and that every door has a free tile on both sides.

## 2. Senses

`world_map.py` (`sees`, `hearing`, `perceives`) and `perception.py`.

- **Sight:** a straight line, up to 14 tiles. Walls, closed doors, shelves and trees block it. Glass, windows
  and low furniture don't. People are not given a facing direction yet.
- **Hearing:**
  - clear within 5 tiles, and only fragments within 9
  - a wall in between (no line of sight) counts as 4 extra tiles
  - an open door between inside and outside counts as 3 extra tiles
  - a closed door, or inside to outside with no open door, means nothing is heard
- Two people **perceive** each other if either one sees or hears the other.

## 3. The event log and memory

`engine.log()`, `perception.py`.

- Everything that happens is one line in `World.log`: speech, actions, events, and clip summaries.
- Each line records its **witnesses** and how each one got it: `clear`, `partial` (fragments only) or `saw`.
- A person's **memory** is the log filtered to lines they witnessed. Partial lines show as fragments, e.g.
  "you caught: …new job…". There is no separate memory store per person or per scene. Both are views of
  this one log.
- **Beliefs** are each person's own notes on what's going on, written by the model in their words. They can
  be wrong.
- `last_seen`: where and when each person last saw each other person.
- `seen_upto`: how far into the log the model has already shown that person. Lines after it are news to them.

## 4. What a person knows (the prompt block)

`perception.perceive()` builds one block per person:

- where they are, plus the area's description
- who they can see
- who they can't see, and where they last saw them
- nearby objects
- their memory and beliefs
- any agreement they're waiting on

A person's block holds only what they perceived. The prompt marks each block "ONLY X KNOWS THIS BLOCK".

## 5. Scenes

`perception.scenes()`, `scenes.py`.

- A **scene** is a group of people connected by perceiving each other. For example, the people in the
  backyard form one scene and the people in the living room form another.
- Each scene that has news for someone in it gets **one model call**. All the scenes run at the same time.
  A scene where nobody has news gets no call, and its people keep doing their current activity.
- One call per scene lets people in the same scene answer each other, and the model decides who stays quiet.
- `LLMDirector` uses `claude -p` or the API. `MockDirector` follows keyword rules and is used in tests.

## 6. Clips

`state.Clip`, `engine.make_clip`, `engine.apply_clip`.

A scene call returns a **clip**, which holds:

- a **summary** and a duration in seconds
- key **moments** with times
- **effects**: mood thoughts and opinion changes, each with a reason and an id
- **ends**: where each person ends up, what they're doing, and their new beliefs
- **beats**: lines and actions with times. Each beat lists the effects it brings about (`causes`).

A clip is written in one of two ways:

- **Detail:** for scenes you're in, when "Live lines" is on. The call writes the beats right away.
- **Folded:** for other scenes. The clip has the summary and outcome only. **Expand** writes beats that match
  the outcome already stored (`engine.expand`). The world before each round is kept in `snaps[turn][round]`
  so the expansion starts from the right state.

Numbers are limited when a clip is applied: no change bigger than ±20, and nothing lasts longer than 4 hours.

**Movement only happens through `move_to`.** The prompt says: any line where someone changes place must say
where they end up (an area, a landmark, `at:<door id>` for a doorway, `at:<seat id>` to sit). Otherwise the
person stays where they are, whatever the text says. If a line's action sounds like a move ("walks", "steps into",
"sits down on") but has no destination, the server logs a warning: `move with no move_to`.

## 7. A turn

`engine.take_turn`.

1. **Your action** (section 8) moves the clock forward.
2. The clock **ticks**: thoughts fade and scripted events may fire (`storyteller.py`).
3. **Rounds:** run every scene with news at once, apply the clips, and move the clock by the longest clip.
   Then check the **pause rules**, which hand control back to you when:
   - someone wants your answer (`player_should_respond`)
   - you notice an event
   - someone comes into or goes out of your view
   - a minute of game time has passed
   - nobody has anything new
   - 3 rounds have run
4. A one-line reason shows above the input, e.g. "⏸ Theo went out of view."

## 8. Your actions

`actions.py`, `engine.apply_player`, `engine.run_steps`.

- **Say** is logged as speech and takes time based on word count.
- **Walk:** right-click the floor. It becomes a one-step plan.
- **Do:** free text is turned into a **plan** by one model call, and you confirm it first. A plan is a list of
  **steps**. Each step has:
  - text
  - a place to go (`move_to`)
  - optionally a door to open or close. For a door step you walk up to the door, stopping on your side of it.
  - `through`: true means you go through the door, and closing it leaves you on the far side
  - minutes for the step itself
- The planner is told where each person is and what they're sitting on, and which area each object is in.
  A step done with or next to someone goes to `near:<id>` (or their seat, for sitting). After planning,
  `check_plan` makes sure of it: if a step says "next to Alex" but its place is more than 2 tiles from Alex,
  it's changed to Alex.
- Menu items (right-click on things) are ready-made one-step plans.
- **Every step is carried out** and logged on its own line. Its witnesses are worked out from where you stood
  at that moment.
- **Checkpoints:** if a step brings you into the view of someone who couldn't see you before, your action stops
  there and that scene gets a call. If they speak to you, or you notice an event, the turn ends, and the steps
  left are saved in `World.pending_plan`. A green button then offers to continue: "Continue: … (2 steps left)".
  Otherwise your action carries on. If nobody new notices you, the whole plan runs with no extra calls.
- **Edit** (next to Continue) shows the steps left. Remove steps with ×, or use **Rewrite…** to put them in the
  Do box as text, change them ("…and bring Theo"), and plan again.
- Your action is a clip on your own timeline row, with id `<turn>.you`. Each beat stores the exact tile you
  ended on, so a break-in can replay it.
- **Stay silent** takes 15 seconds. **Wait** takes the minutes you choose.

## 9. Agreements and suggested moves

`engine.suggest`.

- When a scene you're in agrees on a move ("let's go outside"), the model returns a suggested label and place,
  and who comes along. This sets `World.suggestion`.
- The people coming along get a **plan** (`Commitment`) and wait for you. Their prompt says how long they've
  been waiting. The model can drop the plan if they give up (`drops_plan`).
- The green button follows the suggestion. That counts as your action: you and the people coming along walk
  there. Nothing moves you without your input.
- No suggestion is made if you're already there (same area, within 4 tiles).

## 10. Rewind and break-in

`server.py`, `engine.break_in`, `engine.break_in_action`.

- The game is saved after each turn. Every saved world keeps its own copy of the map, so editing a scenario
  doesn't break a saved game; Restart picks up the new map.
- `history` keeps the world at the end of each turn. **Rewind** to any turn with the numbered chips on the
  timeline.
- **Break in** to someone's clip at time t:
  - start from the snapshot taken before that round
  - replay that clip's beats up to t
  - keep the other clips from that round that had already finished by then, and drop the rest
  - everything after is gone, and you act from there
- **Break in to your own action:** start from the previous turn and redo your steps up to t.
- **Interrupt** (while a scene plays) is a break-in at the last line shown.

## 11. Mood (RimWorld-style)

`state.py`, `engine.tick`, `engine.check_breaks`.

- Mood = base mood + active thoughts. Each thought has a value and the minutes it has left.
- **Stacking:** when the model adds a thought that is another case of one the person already has (another
  excuse), it names that thought in `repeats`. The new thought joins its kind and counts 0.75× for each earlier
  thought of that kind still active, and only the newest 3 of a kind stay (`add_thought`). Four excuses at −6
  each used to add up to −24; now they come to about −10. This is how RimWorld's stack limits work.
- Opinions of other people run from −100 to 100 and change with a reason.
- Below `BREAK_MOOD` a person can have a break (they leave, snap, etc.).

## 12. Frontend

`web/src/`.

- `room.ts` draws the map with Phaser, animates walking, shows speech bubbles, and handles the mouse:
  - right-click the floor to walk there
  - right-click a person or object for a menu
  - left-click a person to inspect them
  - older speech bubbles dim so the newest line stands out; hovering over a dimmed one shows it clearly
- `main.ts` handles the panels: the log (with the lines you didn't witness dimmed), the plan preview, the
  green suggestion and continue button, the pause line, the inspector, the clip card, and the start screen.
- `timeline.ts` draws the timeline. Folded clips are striped, written clips are solid, and moments show as
  ticks.
- The player's view sees everything. "Private" shows each person's private info and beliefs.

## Known gaps

- A break-in drops other scenes' clips that hadn't finished. It doesn't cut them partway.
- Events marked `everyone` reach people outside the building too.
- Nothing checks for a person mentioning something they couldn't have perceived (TODO.md).
