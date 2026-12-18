# How the simulation works

Every mechanism in the game, what it does, and where it lives in the code. Keep this up to date when you change one.
Code paths are under `backend/src/rehearsal/` unless they start with `web/`.

## Words we use

- **Scene:** a group of people who can see or hear each other right now. Join another group and you're in their
  scene; your words reach them and not the others. Section 5.
- **Clip:** what one scene does in one round, written by one model call. Section 6.
- **Turn:** your action plus the rounds of scenes until a pause rule hands control back. Section 7.
- **Status** (a person): where they are, what they're doing, what's in their hands, what they're up to on their
  own. It changes any minute. The "Status" part of the person panel. Different from who they are (their character
  file) and how they feel (mood: thoughts and opinions).
- **State** (an object): one of the states its kind lists, which the game acts on: a dishwasher "running" hums
  and finishes by itself; a door "closed" blocks sight.
- **Condition** (an object): a few free words the model writes and the game only remembers and shows:
  "half-eaten", "gone cold", "crumpled" (docs/OBJECTS.md).
- **Errand / routine / set-up:** something someone does on their own / an errand with a when / a routine at an
  exact time, set up on purpose. Section 15.

## 1. The map

`world_map.py`, scenario files in `backend/scenarios/*.json`.

- The map is a grid of tiles. A **lot** holds one **building** (`Room.building`). The building's edge is wall,
  except where there are doors.
- **Areas** are named places with a description and a floor colour, e.g. "kitchen: fridge, counter, small
  dining table". Each tile says which area it belongs to, and `area_of(tile)` reads that. A door tile counts
  as "doorway". A tile with no area is "lawn" if the map has a lawn, otherwise "outside".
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
- **Layouts** (`layout.py`): a scenario can describe its place in plain terms instead of tiles, and code
  builds the tiles. The building is rows of rooms with widths. There are doors between named rooms (or a room
  and an outside strip), openings with no wall, strips outside (sidewalk, street, yard) on any side, and
  furniture placed by room and position ("north wall", "center", "corner", "rows"), with chairs and landmark
  names. Furniture is never put next to a door or anywhere that would cut a room in two. Characters can say
  where they start ("start": a room, landmark or object id) instead of giving tile positions. An example:

  ```json
  {"rows": [{"height": 8, "rooms": [{"name": "open office", "width": 16, "floor": "carpet"},
                                    {"name": "meeting room", "width": 7, "floor": "carpet"}]},
            {"height": 5, "rooms": [{"name": "kitchen", "width": 10}, {"name": "hallway", "width": 13}]}],
   "doors": [{"between": ["open office", "meeting room"], "id": "meeting_door", "state": "closed"},
             {"between": ["hallway", "sidewalk"], "id": "front_door", "label": "the front door"}],
   "open_between": [["open office", "hallway"]],
   "outside": [{"side": "south", "name": "sidewalk", "depth": 3, "kind": "sidewalk"},
               {"side": "south", "name": "street", "depth": 4, "kind": "street"}],
   "furniture": [{"kind": "desk", "room": "open office", "place": "rows", "count": 6, "chairs": 1},
                 {"kind": "counter", "room": "kitchen", "place": "north wall", "size": [6, 1],
                  "label": "the coffee counter", "landmark": "coffee_machine"}]}
  ```

  Rows go from north to south. One tile is about a meter. Rooms in a row sit side by side with a one-tile wall
  between them, and the last room in a row stretches to the width of the widest row unless it has
  `keep_width`. `gap_before` leaves that many tiles of open ground west of a room. `open_between` takes the
  wall away between two rooms. For furniture, `size` is [length along the wall, depth], and `at` (an exact
  [x, y] from the room's north-west corner) overrides `place`.
- **Map checks** (`check_map`) run whenever a scenario loads:
  - every door is free on both sides
  - every floor tile can be reached
  - every area has floor
  - landmarks aren't inside furniture
  - nobody starts inside furniture or on someone else

  View any map as text with `uv run python -m rehearsal.layout <file>.json`.
- Your own scenarios go in `backend/scenarios/mine/`, which git ignores. They show on the start screen with
  the others.
- Tests check that every map has a menu for every tile and passes the map checks.

## 2. Senses

`world_map.py` (`sees`, `hearing`, `perceives`) and `perception.py`.

- **Sight:** a straight line, up to 14 tiles. Walls, closed doors, shelves and trees block it. Glass, windows
  and low furniture don't. People are not given a facing direction yet.
- **Hearing:**
  - clear within 5 tiles, and only fragments within 9
  - a wall in between (no line of sight) counts as 4 extra tiles
  - between two areas where one has its own door: 3 extra tiles if the door lets sound through, nothing heard
    if it doesn't (a closed door)
  - from inside to outside nothing is heard, open door or not. A front doorway counts as outside.
- Two people **perceive** each other if either one sees or hears the other.

## 3. The event log and memory

`engine.log()`, `perception.py`.

- Everything that happens is one line in `World.log`: speech, actions, events, and clip summaries.
- Each line records its **witnesses** and how each one got it: `clear`, `partial` (fragments only) or `saw`.
- Each line also records the objects that changed since the line before (`changes`), and the map shows each
  change when its line plays. So code changes an object first and then logs the line about it; the other way
  round, the change shows on the next line.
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
- **Leak check** (a setting in the pause menu, off by default): after a scene with line-by-line beats is written,
  a second call (`find_leaks`) gets each speaker's own block and their lines, and lists lines that use a fact
  they couldn't know (a talk they didn't hear, someone's private plan). If it finds any, the scene is written
  once more with a note naming them, and the game's notice says what was caught. Guesses, reactions to what
  they can see, and reactions to fragments they half heard are allowed. Costs about 3 to 4 seconds per scene
  with lines; scenes written only as summaries aren't checked.
- Every catch is saved to `backend/leaks/<date>.jsonl` (git-ignored; `REHEARSAL_LEAKS` moves it): the lines, the
  reasons, the block each leaking person was shown, the draft, the rewrite, and any leaked line still in the
  rewrite. Read these now and then to fix causes at the source. If the fact is in the person's block, it's a bug
  in what we show them (`perceive`). If not, it's the model or the rules. A leak that keeps coming back becomes
  a test.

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

Numbers are limited when a clip is applied: no change bigger than ±20, and no mood thought lasts longer than a day (opinion
memories last 4 hours, changed by `lets_go`). The prompt gives example sizes for both, and says when an opinion
should change as well as mood: when the feeling is about what a person did to them.

**Movement only happens through `move_to`.** The prompt says: any line where someone changes place must say
where they end up (an area, a landmark, `at:<door id>` for a doorway, `at:<seat id>` to sit). Otherwise the
person stays where they are, whatever the text says. If a line's action sounds like a move ("walks", "steps into",
"sits down on") but has no destination, the server logs a warning: `move with no move_to`.

## 7. A turn

`engine.take_turn`.

1. **Your action** (section 8) moves the clock forward.
2. The clock **ticks**: thoughts fade, objects' timers end (the dishwasher finishes), errands move on (section
   15), and scripted events may fire (`storyteller.py`).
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
  A step done with or next to someone goes to `near:<id>`; to sit beside someone, the planner picks the free spot
  beside them from SEATS. Every step does exactly one use (go, say and wait are uses too); the plan is checked
  and sent back to the planner until it's right, never repaired by the game (docs/PLANS.md).
- A step or line can change objects' **conditions** (`conditions`: [{thing, condition}]): "half-eaten", "gone cold";
  "gone" when it's finished; only for objects that exist. Taking out something new (a phone, a pen from a drawer)
  is `brings_out`, judged by a model before it happens (docs/OBJECTS.md). Handing over, eating or putting down is a
  use of the thing in hand (section 16).
- Menu items (right-click on things) are ready-made one-step plans.
- **Every step is carried out** and logged on its own line. Its witnesses are worked out from where you stood
  at that moment.
- **Checkpoints:** if a step brings you into the view of someone who couldn't see you before, your action stops
  there and that scene gets a call. If they speak to you, or you notice an event, the turn ends, and the steps
  left are saved in `World.pending_plan`. A green button then offers to continue: "Continue: … (2 steps left)".
  Otherwise your action carries on. If nobody new notices you, the whole plan runs with no extra calls.
- **Edit** (next to Continue) shows the steps left in the same preview as a new Do: remove steps with ×, change
  a step's words (then "Update the plan" plans them again, e.g. "…and bring Theo"), or change its line.
- Your action is a clip on your own timeline row, with id `<turn>.you`. Each beat stores the exact tile you
  ended on, so a break-in can replay it.
- **Stay silent** takes 15 seconds. **Wait 5 min** lets five minutes pass, so people get on with their routines.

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

`state.py`, `engine.tick`, `engine.situations`, `engine.check_breaks`, `engine.broke`.

- Mood = base mood + active thoughts. Each thought has a value and the minutes it has left.
- **Stacking:** when the model adds a thought that is another case of one the person already has (another
  excuse), it names that thought in `repeats`. The new thought joins its kind and counts 0.75× for each earlier
  thought of that kind still active, and only the newest 3 of a kind stay (`add_thought`). Four excuses at −6
  each used to add up to −24; now they come to about −10. This is how RimWorld's stack limits work.
- Opinions of other people run from −100 to 100 and change with a reason.
- **Mood from the place** (`Character.bothers`, written by the builder with `set_bothers`): things around a person
  that change their mood while they're true. "TV blaring during dinner" (−4) while they're near the TV and it's on;
  "Jordan's around" (−3) while Jordan can see or hear them. Conditions: `near` (object id or kind, within 5 tiles or
  in their area) with `state`, `person`, `area`, `crowd` (at least n others in their area), `alone`. Code checks
  them whenever the clock moves, with no model call. They show as thoughts marked "now" in the inspector and
  "while it lasts" in the prompt, and go away when the condition stops being true.
- **Breaks** (RimWorld's mental breaks), three tiers (`state.BREAKS`): minor below mood 35, major below 20, extreme
  below 8. Under a tier, a break comes by chance at the end of each turn: on average after 30, 10 or 3 game minutes
  down there (`1 - e^(-minutes/mean)`). So the same mood can break someone in one run and not in another, and over
  many runs that gives "Dad walks out in 30% of runs".
  - When a break comes, the person is `breaking`. That counts as news, so their scene gets a call even if nothing
    else happened. Their block says BREAKING POINT and their `when_upset` (and, for major and extreme, `unsaid`),
    and the model plays the break the way this person does it: minor is a small crack (goes quiet, snaps, steps
    out), major an outburst or walking off, extreme they leave.
  - After that scene: a "Let it out" thought (+4, +8 or +12 for 90 minutes) so breaks don't chain. At extreme,
    the engine walks them out (as the old single threshold did).
  - The inspector shows "at breaking point (minor)" next to the mood while it's waiting to play.
- **Needs** (`Character.needs`, written by the builder with `set_needs`): things that run down and get filled, like
  hunger or a smoker's smoke. Each has a level (100 full), how much it drops per game hour, a `low` mark, a
  `feeling` and its mood. Below `low` the feeling is a thought ("Starving", −4) and their routines with that
  `need` start, ahead of ordinary routines. Finishing such a routine fills it, and so does any use with one of
  its `filled_by` words in its label ("Eat the apple" for hunger). Shown in the person's prompt block, as bars in
  the inspector, and on the builder card.
- **What they do when upset** (`when_upset`) is what breaks are played from, so it's collected for everyone: the
  interview asks it first ("a bit upset? and really upset?"), the builder asks the user or writes a guess and
  says so, `look` lists who's missing it, and a person card with no character file has a box for it.

## 12. Frontend

`web/src/`.

- `room.ts` draws the map with Phaser, animates walking, shows speech bubbles, and handles the mouse:
  - right-click the floor to walk there
  - right-click a person or object for a menu
  - left-click a person to inspect them
  - older speech bubbles dim so the newest line stands out; hovering over a dimmed one shows it clearly
  - a turn plays in order: each log line carries `walk`, the route its speaker walked just before it
    (`engine.apply_clip`), so the map walks them first and then shows the line. Speech stays up 1.4 to 4.5 seconds
    (longer for longer lines), actions 1.4 seconds. After the last line everyone walks the rest of the way to
    where they end up this turn
- `main.ts` handles the panels: the log (with the lines you didn't witness dimmed), the plan preview, the
  green suggestion and continue button, the pause line, the inspector, the clip card, and the start screen.
- `timeline.ts` draws the timeline. Folded clips are striped, written clips are solid, and moments show as
  ticks.
- The player's view sees everything. "Private" shows each person's private info and beliefs.

## 13. The scenario builder

`builder.py`, `draft.py`, `agent.py`, `mcp_tools.py`, `web/src/builder.ts`.

Start screen → **+ New scenario**. You describe a moment from your life; a builder agent sets it up while
you watch the map.

- **Edit operations** (`draft.py`): every change to a draft is one operation:
  - the place: `set_layout`, `add_room`, `change_room`, `add_door`, `add_furniture`, `change_furniture`…
  - the story and people: `set_story`, `set_person`, `change_person`, `set_event`…
  - looking: `look` (text map, ids, problems) and `view_from` (what one person would see and hear)

  Each operation checks its input and says in plain words what it did or why it couldn't. A failed one
  changes nothing. Every operation is recorded (who did it, what, the result), and **Undo** steps back one
  change.
- **The agent** (`agent.py`): one `claude -p` run per request, using your Claude Code login. It gets the edit
  operations as tools through a small local tool server (`mcp_tools.py`), which passes each call on to the
  backend. So each change lands on the draft you're looking at, and the map redraws live.
  - First request: it asks up to 4 questions with `ask_user` (only what it can't reasonably guess). Then it lays
    out the place, writes the story, people and events, checks sight lines with `view_from`, and fixes
    problems. It finishes with what it guessed.
  - Later requests ("put a window by my desk", "make Chris more sarcastic"): the smallest edits that do it.
  - One claude conversation per build, continued with `--resume`. Every prompt includes the draft as it is now,
    since you may have edited it by hand. If resuming fails before the agent has said anything, a new
    conversation starts with your request, the last 11 chat messages and the draft.
  - **It can't stop with problems left** (`draft.problems_left`, run by `agent._finish` after a request that
    changed the draft). Problems are the map problems, anyone but the player (and animals) with no
    `when_upset`, and, when a model is available, a draft not tried with `try_scenario` since its last change
    (or what that try found). It is sent back with the list up to 3 times; the last time it's told to explain
    to you in plain words what won't work. Whatever is still left goes to the gap log as "left at finish".
  - **`try_scenario`** (`trial.py`) makes two model calls at once. The first matches every object the text
    mentions (setting, areas, activities, holdings) to an object on the map and the state the words need, and
    who the text has sitting where; code then reports a missing object, a wrong state, or someone who should
    be sitting but starts standing or on another seat. The second plans each person's activity and the player
    tries the agent wrote; a step that can't be done is a problem, and a step planned only as "act" or "wait"
    is a note.
- **The screen** (`builder.ts`): the chat on the right shows your messages, the agent's messages and its
  edits, in the order they happened. When it asks something, the box answers it; **Skip** lets it guess.
  Person cards show each person's role, traits and private note.
- **Editing by hand**: while the agent isn't working, you can change the map yourself.
  - Drag furniture to move it. A chair that comes with a desk moves with the desk.
  - Drag a person to change where they start.
  - Click a piece for **Turn** (or R) and **Remove** (or Delete). Click a door to open or close it.
  - **Rooms**: click a room's floor to rename it, change its floor or add a door to a room next to it. Drag a
    room's right wall to change its width, or its bottom wall to change its row's height.
  - **+ Room**, then drag a rectangle: the new room joins the row it starts in. Below the building, it starts
    a new row on the west side. Rooms in a layout sit in rows, so a room can't go just anywhere.
  - The last room in a row normally stretches to the building's width. A room you draw or resize keeps its
    width (`keep_width`), and the space left over becomes wall.
  - **Palette** (chair, desk, sofa, plant…): click one, then click the spot on the map. A spot it doesn't
    fit is refused, not swapped for another spot.
  - **Ask the builder to fix**: shown next to the map problems. It asks the agent to fix them while keeping
    your hand edits where they are.
  - These go through the same edit operations as the agent (`move_piece`, `rotate_furniture`,
    `change_person`, `change_door`), so they show up in the list of edits and **Undo** works on them.
  - A spot that's not allowed (inside a wall, blocking a door, cutting a room in two) is refused, and the
    piece stays where it was. The reason shows at the top of the panel.
  - Each map piece remembers which layout entry it came from (`spec`, `spec_n`). Moving one of 4 desks
    splits it off into its own entry, so the other 3 stay put.
- **Save and play** writes the scenario to `backend/scenarios/mine/` (git ignores it) and starts it. Your own
  scenarios have **Edit in builder** on the start screen.
- The draft and chat are saved in `sessions/draft.json`, so a backend restart doesn't lose them.
- Offline (`REHEARSAL_BACKEND=mock`), the agent builds a fixed sample office with the same operations. Tests
  use this.

### The map is tiles (creative mode)

`state.Room`, `draft.py`, `picture.py`.

- The map is a grid of tiles. `Room.tiles` is one string per row, and `Room.key` says what each character
  means: a floor colour, the area it belongs to, and whether it's wall. Doors are furniture standing on a wall
  tile. Walking, sight and hearing all read the tiles, so any shape works: L-shaped rooms, rooms in the middle of
  the lot, several buildings, paths, holes in walls.
- `set_layout` (rooms in rows) is now only a quick first sketch. Its result is turned into tiles, and every
  edit after that changes tiles directly. Old scenarios and saves are turned into tiles when they load.
- The tools, used by both the agent and the editor: `draw_room` (a floor rectangle with walls around it; the
  same name again extends the room), `paint` (floor, area, wall, or erase to grass), `add_door` /
  `change_door`, `change_area`, `place_furniture` (an exact tile, or roughly with room + place),
  `change_furniture` (move, turn, resize, remove), `resize_map` (any edge).
- In the builder, the tool bar has Select, Room, Floor, Wall, Door and Erase, a floor picker, and buttons to
  grow the map (shift-click shrinks it).
- `look` shows the text map with x and y rulers, so the agent can name exact tiles. `see_map` gives it a picture
  of the map (a small PNG made without an image library).

### The character library

`library.py`. One file per character in `backend/characters/` (git ignores it: these are real people).

- A character file holds who someone is: name, looks, `about` (personality, background), `voice` (how they
  talk), lasting traits, relationships, and memories from past rehearsals. Unknown fields are kept, so the file
  can grow.
- A scenario holds their part in one scene (role, private, start, mood, opinions, activity) and links the file
  with `"profile": "<id>"`. When a scenario loads (`resolve_scenario`), the file fills in the person: name and
  looks from the file, lasting traits first and then the scene's own. Editing Mom once changes her in every
  scenario. The scenario keeps its own name and looks, so it still loads if the file is deleted.
- In the scene prompt each linked person also gets "who they are", "how they talk", "relationships" and "they
  remember, from before today" (the last 12 memories).
- Fields for how this person really behaves, each from published work on imitating real people:
  - `sayings`: things they really say, word for word. Real quotes copy a person's way of talking better than
    labels do.
  - `when_upset`: what they usually do ("goes quiet and starts cleaning").
  - `unsaid`: what they never say out loud. The prompt says feelings and speech often differ: a -12 thought while
    saying "that's great, sweetie".
  - `lets_go`: how long a hurt stays. Bad opinion memories last x0.25 ("in minutes"), x6 ("in a few days") or
    x30 ("holds on for years") of the usual 4 hours (`engine.HURT_LASTS`). Good ones are unchanged.
  - `habits`: what they do on their own. A scenario person can also have `today` ("tired after a double shift").
  - After the long log, each block repeats a one-line reminder (a saying, how they talk, when upset), because
    models pay less attention to the description as the log grows.
- Prompt rules that go with these: speak only as well as this person speaks (most people don't name feelings),
  and an apology softens things a little (+2 to 5) instead of ending the conflict.
- Filling them in: "Ask" in the Characters tab works as an interview. Claude's reply ends with one plain
  question for the next empty field, and the next message is read as the answer (the page sends Claude's last
  reply as `previous`). An almost empty character shows "Interview me about …". The builder also asks these
  questions and saves the answers with `save_to_library`.
- "They wouldn't say that": in a rehearsal, hovering a line by someone with a character file shows ✎. You type
  what the real person would say or do, and Claude updates their file (`/ask`).
- The builder sees the library in `look`, links people with `set_person profile=<id>`, and saves lasting facts
  with `save_to_library`. Changing a linked person's name or looks changes the file too. Save and play adds
  everyone not yet in the library.
- The Characters tab on the start screen lists every character and opens one as a form. The form is built from
  the field list (`GET /api/characters/fields`): each field in `library.Profile` says how to show it ("short",
  "long", "lines", "rows", "face", "color", "choice", "character" (you or another character), "readonly", "hidden"), so a new field shows up with no page code.
  Every change saves at once; saves go one at a time, in order. "Ask" sends a request to Claude
  (`POST /api/characters/{id}/ask`), which returns the changed fields and a short reply. Delete needs two clicks.
- API: `GET /api/characters` (each with the scenarios that use it), `POST /api/characters` (new, from a name),
  `GET`, `PUT` and `DELETE /api/characters/{id}`.

### Long-term memories

`memories.py`, `web/src/remember.ts`.

- The pause menu's "End and remember…" (while playing) asks Claude what each person would remember of this
  rehearsal: 0 to 3 memories each, first person, only from what they witnessed (their log is filtered the same
  way as their prompt; their own lines say "Me (Sam)", because "you" means the player).
- You review them: keep, edit, drop, or add your own. Kept ones are added to the character file with today's date,
  and the next scenario with that person shows them in the prompt ("they remember, from before today").
- Only people with a character file can keep memories. A rehearsal is practice, so the review says to keep only
  what they should remember next time.
- Offline mode proposes the last thing the player said that each person heard clearly.

### Object kinds (the catalog)

`backend/catalog/base.json`, `catalog.py`, `web/src/catalog.ts`. Every kind of object is an entry: its look
(shapes), default size, other names, whether it blocks walking or sight, and whether you can sit on it. The rest of
the game reads these from the catalog instead of keeping its own lists. Plan for the rest: docs/WORKSHOP.md.
- Each kind's `uses` (made of `go`, `wait`, `door`) make its right-click menu. An action step or a scene beat can
  name one (`use: "<object id>:<use label>"`); the engine then walks the person there (beside a door, onto a
  seat) and opens or closes the door. `uses.py`.
- A kind can have states that change how it behaves (`state_rules`: a closed door is solid, opaque and blocks
  sound) and can stand in a wall (`in_wall`). Doors are such kinds: every tile of one is a doorway, so a
  `double door` (2 tiles) works like a door. Its look can differ by state.
- Uses can also change an object's state (the TV goes on), put things in hands (`make`, `take`, `take_out`) or
  take them out (`put`, `put_in`, `hand_to`, `gone`), and add or remove objects. What people hold is real
  objects (section 16); everyone who sees them is told what they hold. `uses.apply` does these after the walk
  and any door. A block with `on_held` acts on the thing in hand the use needs (`if_holding`) instead of the
  object: pouring a drink on the TV wets the TV and empties the drink.
- Uses written during play: when the planner asks for a use nobody wrote (`new:<object>:<what>`), `writer.py`
  has a model write it from these blocks, on a kind or a whole category, with any new kind it needs. It's checked
  (kinds exist, nothing comes from nothing, it changes something the game acts on) and saved to
  `catalog/mine/_played.json`; every kind in that category has it from then on, and the planner plans again.
  `REHEARSAL_WRITER=off` turns it off. A use that only waits, makes a noise, or sets a state nothing reads goes
  back: that's a condition, which the planner writes itself. When a new rule reads a state, objects whose
  condition means it get the state (`writer.move_conditions`, decided by a small model).
- Reactions: what happens by itself, written by the same model: "wet electronics short out" (in a state) or
  "paper next to fire catches" (near something). `reactions.react` runs them after every use, once per object
  (`World.fired`), up to 4 rounds of one setting off the next. No model call.
- Floors are tile kinds in the catalog (`tiles` in base.json: grass, cut grass, wood...). A use's `tile` effect
  changes the floor under the person, for example grass to cut grass.
- `take_along` makes an object follow a person (`Furniture.carried_by`), one tile behind. `cover` walks a person
  over a patch of floor, doing its `each_tile` effects on every tile: mowing is cover + tile.
- Noise: a use's `noise` effect is a "Sound: ..." line heard by everyone within its reach (half as far through
  walls). An object in a noisy state (the TV on) is heard by people within reach, and talk near it carries
  less far: someone 3 tiles away is only half heard.
- Your own entries: the builder's make_object and make_tile save to `backend/catalog/mine/`, loaded after
  base.json. A scenario keeps a copy of the ones it uses.
- In the builder, a click on the map picks one thing and shift-click adds more; the next chat message starts
  with what's picked (ids and places), so "move these closer" is clear. A person's card edits their fields
  in this scenario; "More" puts them in the character library (if they aren't yet) and opens that form.
- The builder's map picture (see_map, `picture.png`) draws every object from its look in its current state, at
  24 pixels a tile, the same drawing as see_object and the drawing check. An edited built-in scenario is saved as
  `<name>_mine`, next to the original.
- A state can end by itself: `state_rules.<state>.after` {minutes, to, say}. Checked whenever game time
  passes (engine.timers), so it ends at the end of the jump it falls in, logged at the minute it was due;
  people who can see the object or are within 6 tiles notice the `say` line.
- Things on surfaces: a kind with `on_top` (small, never solid) can share a tile with one whose kind has
  `surface` (desk, counter, shelf, bench). It's drawn and picked above the surface; moving or removing the
  surface takes it along.
- In the Do preview every step's words can be changed and any step removed. Once you change words, "Do it"
  becomes "Update the plan": the steps go back to the planner as words (your lines in quotes, so they stay
  word for word), since where a step goes and what it uses come from its words.
- A Do step can carry a line (`say`): the planner writes its best guess (quoted words copied exactly), the
  preview shows it in a box you can change or empty, and "+ say something" adds one to any step. It's logged
  as your speech after the step, heard like a Say from where you stand then.
- Handing over is a use of the thing in hand ("Give the apple to Sam"), done within 2 tiles. The planner sees what
  everyone holds and is told to use what's in hand before taking another.
- Use conditions: `if_state`, `if_holding`, and `if_carried` (only while you push or carry it, or only while
  you don't).

## 14. Faces

`looks.py`, `web/src/face.ts`.

- Every person has `looks`: hair (short, buzz, side part, curly, long, ponytail, bun, bob, afro, bald), hair
  color, skin, beard, glasses, age, and `presentation` ("masc", "femme" or "").
- Anything a scenario leaves out is made up from the person's id, so Sam always looks like Sam. Setting one
  part (say `hair: "bun"`) leaves the rest as they were.
- `presentation` is only set when the scenario gives the person's pronouns (Leo, Chris, Priya). Without it,
  nobody gets a beard. Names are never used to guess.
- `face.ts` draws a head-and-shoulders portrait from the looks, in the flat style of RimWorld's colonist
  portraits. The mouth follows mood. The same portrait is used on the start page, in the people bar, on the
  builder's person cards, and as the pawn on the map.
- **Animals.** `looks.species` can be any animal ("dog", "cat", "bird", "horse", ...). Dogs and cats get their
  coat, markings, ears and size from a breed table ("golden retriever", "black lab", "tuxedo"); other animals
  from a species table, and an unknown animal gets a plain brown coat. The portrait is built from those parts,
  so any breed draws. Dogs and cats wear a collar in their character colour, and pawns are sized by the
  animal's size.
- An animal can be a pet, a stray or someone else's; its `role` says which. The scene prompt tells the model
  to play it as that animal: no words, only its own sounds and actions, simple wants, wary of strangers unless
  it's theirs (`ANIMAL_RULES`, plus extra notes for dogs and cats). If the model still gives it words, the line
  is logged as an action instead of speech.
- The builder agent can set looks when you describe someone ("grey beard, glasses"). In the builder, each
  person card has a face editor (hair, hair color, skin, beard, glasses, **New face**). It works for you too.

## 15. Errands: people doing things on their own

`errands.py`. Design and what's still to come: docs/LIFE.md.

- An **errand** is one small thing someone sets out to do: a goal ("make tea") and steps. Each step can walk
  somewhere (`move_to`), use an object (`use`, e.g. `kettle:Boil {the}`), set a door, say a line, and take some
  minutes.
- The simulator carries errands out with **no model call**. Every time the clock moves (`tick`), each step that's
  due starts: the person walks, the use happens, and the step is logged as their action at the time it started,
  with the walk attached so the browser plays it first. Witnesses are worked out as for any action.
- The step someone is on is their visible action, so others' prompts show "Sam (…, puts the kettle on)". Their
  own prompt says what they're in the middle of and what's left; they carry on unless something more important
  comes up.
- The inspector shows "Up to: make tea"; hover for the steps.
- **Routines** (`Character.routines`) are errands with a when: `every` N minutes, between `start` and `end`
  clock times, or a **set-up** at an exact time (`at`). Someone with no errand who hasn't been in a
  conversation for a few game minutes (3-6, fixed per person by the seed) starts the routine that came due
  first. That's worked out inside a jump of the clock, so during a 30-minute Wait people get on with things at
  the right minutes. In your view, two people don't start routines within a minute of each other. A set-up
  starts at its time whatever they're doing.
- **Gone when they get there:** if a step's use can't happen any more (the last apple was taken), they still walk
  there, and the step is logged as what happened: "reaches for an apple in the fruit bowl, but there's none left:
  Sam has the last one" (`errands._cant`). The errand ends with a small thought ("Sam took the last apple", −3).
  Whoever has the thing and sees this has news, so if they're together the next scene plays what happens between
  them, and the prompt says that wanting the same thing goes the way they feel about each other.
- **Needs:** an errand can list things they must hold ("a lighter"). Before the first step that takes time (the
  smoke itself), the game checks. If something's missing and it's on the map (an object whose label or kind
  matches), they go back for it, pick it up, and return. If it's nowhere, they give up with a short annoyed
  thought. They only go back once per thing.
- **Mood:** a routine with `mood: "low"` can only start when their mood is below 35 (after you upset them), and
  comes before their ordinary routines; `"high"` needs a mood above 70.
- **Scenes** start and stop errands: a scene's answer has `errands` (someone sets out to do something: "I'll
  grab us some drinks") and `drops_errand` (someone stops what they were doing because something more important
  came up). A started errand begins when the clip ends. Its steps that take time with no object use are made
  up; each new one goes in the gap log (kind "made up"), so common ones can become real object uses.
- **Errands that meet:** an errand step is an action like any other, so someone who sees it has news, and the
  two get a scene together on the next round. That's where the interesting moments come from.
- **✎ on an errand line** ("Sam goes out back for a smoke") works as on any line, and tells Claude it was part of
  something they do on their own, so it changes their habits, not only that one line. The routine already in
  this scenario stays until the builder rewrites it.
- **Set-ups** are for rehearsing a moment on purpose: "have Sam go out for a smoke around quarter to eight and
  forget his lighter" becomes a routine with `at: "19:45"` and `needs: ["a lighter"]`, Sam starting with empty
  hands (change_person `holding`), and a lighter object on the kitchen counter. At 7:45 he goes out, notices,
  comes back in for it, and anyone in the kitchen sees.
- **Level of detail** (`perception.worth_a_call`): a round makes a model call for your own scene (line by line)
  and for two or more people meeting (a summary), whenever there's news. Someone alone, away from you, gets a
  call only if they heard someone or an event happened; seeing other people's errands go by doesn't need one, and
  their own errand carries on with no call. What they saw stays news until their next call, so they still know
  it then. People who have left the map don't move.
- The builder writes routines with `set_routines` from the person's library habits and the situation, using real
  places and object uses on the map. The person's card lists them with × to remove one. The library's
  "Habits" field is where routines start: say when, and what they need.

## 16. Things in hands and containers

- On the map, what someone holds is drawn small at their sides (`RoomScene.drawHands`): the first thing in the
  right hand, the second in the left. It's redrawn once a turn's lines have played.

`things.py`. Design and what's still to come: docs/OBJECTS.md.

- What someone holds is real objects, like the furniture they came from: a kind, uses, a state and a
  **condition** (free words: "half-eaten"). Objects on the map are in `room.furniture`; objects in someone's hands
  (`held_by`) or inside another object (`inside`, a bin) are in `World.things`, so map code never sees them.
- `Character.holding` is the same thing in words ("an apple (half-eaten)"), kept up to date by `things.py`, which
  every change to hands goes through. Old saves and scenarios that hold text get objects when they load (an
  object of the catalog kind with that name, or a plain `thing` with that label).
- A kind marked `portable` gets uses without writing them: **Take** on the map, and in hand **Put down** (onto a
  surface within reach, otherwise the floor), **Give to …**, **Throw away** (into the nearest bin). Uses of a held
  thing are only for the person holding it; right-click yourself to see them.
- New effects: `take`, `put`, `put_in`, `hand_to`, `gone`, `becomes` (an apple into an apple core), `make` (a new
  object in hand; the old `hold` text does the same).
- Two hands: taking a third thing puts the oldest down first.
- **Containers:** a kind's `contains` ({"apple": 3, "banana": 2}) is put inside each new one when a world loads,
  once (`filled`). Its menu offers "Take an apple from the fruit bowl" for each kind still inside, so the last
  apple taken takes that item away. Prompts list what's inside: "bowl (the fruit bowl, 3 apples, 2 bananas)".
- **The model's side:** the OBJECT USES lists in the scene and planner prompts include what's in people's hands
  ("apple_4 (the apple, in Sam's hands): Eat the apple | Put the apple down | Give the apple to {name}@<id> | …").
  Lines and Do steps hand things over, eat or put down with `use`, and change how a thing is with `conditions`
  ("bitten", "half-eaten", "gone"). The old `give` and `done_with` fields are gone; `door` stays for now, since
  it also decides which side of the doorway you end up on.
- **The builder** makes portable things and containers with `make_object` (`portable`, `contains`; the kinds
  that go inside must exist first), and `look` lists what's in each container.
- **What people do in a scene is planned like the player's Do** (docs/PLANS.md). The scene's model writes only
  the story: who says what, when, and what each person does in plain words ("takes a beer from the cooler and
  hands it to Marcus"), and errands as goals. Then the same planner as the player's turns every action in the
  scene into steps, in one call (`scenes.carry_out`, `actions.plan_all`; none if nobody does anything). Each
  step does one use; mistakes go back to the planner. A beat split into several steps plays as one beat per step;
  a beat that can't be planned only says its line; an errand that can't doesn't start. Each refusal goes in the
  gap log (kind "mismatch", severity "refused"). The game never fills in a use itself (CLAUDE.md, "Reject, don't
  patch").
  The base catalog has a fruit bowl, and apples, oranges and bananas that leave a core or peel when eaten.

## Known gaps

- A break-in drops other scenes' clips that hadn't finished. It doesn't cut them partway.
- Events marked `everyone` reach people outside the building too.
- The leak check only covers scenes with beats, and it is off unless you turn it on.

## 17. Floors

A map can have floors above and below the ground floor. Each is its own block of the tile grid, beside the ground
floor; stairs join them; nobody sees through a floor and talk through one is muffled. The browser shows one floor
at a time. Details: [FLOORS.md](FLOORS.md).
