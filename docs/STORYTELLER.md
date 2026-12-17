# Storyteller: Nathan, watching the rehearsal

Something that watches the whole run and changes it from outside, to help the player get ready for the real
conversation. Modelled on how Nathan Fielder runs rehearsals in *The Rehearsal*. Nothing here is built yet.
Started 2026-12-15.

## Where this comes from

Season 1's six episodes, from Springfield! Springfield! (the same source `eval/replay` uses). Season 2 isn't on
the site. The transcripts are subtitles with no speaker names and some lines missing, so who says what is worked
out from context. Three readers went through two episodes each and listed every time Nathan watches a rehearsal
and then changes it. Line numbers below are into those files (`s01e01.txt` = E1).

The episodes:
- E1: Kor confesses to his friend Tricia, at trivia night, that he never had a master's degree.
- E2, E3, E5, E6: Angela tries out parenthood with a child (Adam) played by actors who age fast; Nathan joins as
  co-parent.
- E3: Patrick prepares to ask his brother for his share of their grandfather's inheritance.
- E4: Nathan's acting school, where actors secretly study real people to play them.

## How Nathan works

### He watches everything, and looks for what's really in the way

He has cameras everywhere (16 in Angela's house, E5) and reviews the footage. What he finds is usually not the
obvious problem:
- Kor can say the confession, but a bad trivia round makes him forget it: "when he didn't know an answer, he
  couldn't focus on anything else" (E1 662).
- Kor knew the words and still froze: "I failed to prepare him for how he would feel" (E3 252).
- Nathan notices his own habit in the rehearsal: "I have a tendency to let my partner take the reins" (E5 142).
- Angela drops the exercise whenever he's away (E5 560).
- The night worker for the robot baby fell asleep, "giving her the impression that motherhood was a walk in the
  park" (E2 233). The simulation was too easy.

### What he changes

| Technique | Example | In our game |
|---|---|---|
| Run it again, harder each time | "We ran through the entire night 13 times"; "new variables were introduced" each run (E1 796, 818) | rewind, then a harder variant |
| Rehearse the worst case | The actress plays Tricia furious: "It's unforgivable" (E1 858) | the other person's mood and beliefs set to the worst plausible |
| Prepare for every reaction | A flowchart of Tricia's possible replies with Kor's answer to each (E1 530) | a map of how people reacted across runs |
| Drop in an interruption | A waiter; their table taken (E1 880); an elderly swimmer (E1 275) | an event or set-up, written mid-run |
| Clear what's not the point | Planting the trivia answers so trivia stops distracting Kor (E1 756); "make sure your drink isn't empty" so the server doesn't interrupt (E1 810) | move or remove a distraction so the hard moment happens |
| Raise the stakes so feelings are real | A fake grandpa whom Patrick bonds with, who leaves him gold, then "dies" (E3 288-358) | give the people in the scene a real reason to care |
| Change the set | Chairs in a circle (E4 172); a replica of the bar (E1 418) | builder edits |
| Ask the actor, out of character | "What's your real name?" The actor says a real 15-year-old would resent him; they redo it: "Look who decided to show up" (E4 562-585) | ask a character's agent what they'd really feel, then rerun |
| Play the other side | Nathan relives his own class as a student, Thomas (E4 129) | the player plays the other person |
| Jump time | Adam ages 3 to 6 in a minute (E3 742); back to 6 after age 15 goes badly (E4 681) | move the clock, or rewind to an easier start |
| Coach between takes | "Kor, I think you need to take control of the conversation, she's not going to give you an opening" (E1 592) | notes to the player between runs |
| Fix the simulation when it's too easy | Waking up the robot-baby night worker (E2 239) | notice people being too agreeable, and fix them |

### What went wrong, and what not to copy

- **Hidden changes to the person's real life backfired.** Kor won trivia with planted answers and then: "you've
  ruined the whole thing for me" (E1 1154). Patrick was deceived about who was an actor; he never showed up for
  the real talk (E3 710).
- **It started serving Nathan.** He made himself co-parent (E2 604), built a bar for himself (E5 506), kept going
  after Angela left "to stand up for my own values" (E5 728).
- **He ignored what the participant asked for.** Angela: "I could have been a collaborator with you on this... No
  direction" (E5 663). She left.
- **The prepared worst case didn't happen.** The real Tricia was kind and stayed an hour and a half (E1 1086). What
  worked was Kor improvising, not the script.
- **No way to tell when it's ready.** Signals were feelings: "That's when you know the rehearsal is working"
  (E3 765), or someone else's confidence (E6 595).

## What this means for the game

The game has an advantage Nathan didn't: everything is inside the simulation. The storyteller changes the
simulated world, never the player's real life, so most of the ethical problems above don't arise. What carries
over: stay tied to the player's goal, let the player ask for changes, and say what was changed.

### What the storyteller can see

Everything Nathan's cameras would: the whole log, every person's mood, thoughts, opinions and beliefs, where
everyone is, the player's goal, and past runs (rewinds and how they went). Unlike characters, it isn't limited by
sight or hearing.

### What it can change (pieces that exist today)

- **Events** (`StoryEvent`: text, thoughts it causes, people it moves or brings back). Today written in advance
  and fired in order by `storyteller.py`; the storyteller would write them as the run goes. The game checks
  after your action and after each round of scenes. At each check, the next unfired event fires if its
  `earliest_minute` has passed, with a 35% chance, and for certain once it is 5 game minutes late. At most one
  fires per check. An event whose `needs` includes someone who isn't present is skipped for good.
- **Set-ups**: an errand at a time ("Sam steps out for a smoke at 7:45").
- **A person's situation**: mood, thoughts, beliefs, what they know. The replay variants already work this way
  ("she's had an even worse day than usual") through the builder.
- **The map**, through the builder.
- **Asking a character out of character** (`/api/characters/{cid}/ask` changes a character from a request).
- **Rewind** to any turn or round.

### Two times it acts

1. **During a run (live).** Every few turns, or when something triggers it: the player seems stuck, the scene is
   going nowhere, the goal moment hasn't come, or someone is being far too easy. It acts through events and
   set-ups, and keeps it believable: an interruption, someone walking in, a phone call. Hidden while it plays, so
   the run feels real.
2. **Between runs (review).** Like Nathan with the footage: what happened, what was really in the way, what to try
   next. It writes notes to the player ("you never gave her an opening"), proposes the next variant (harder,
   the worst case, a different mood), or suggests the player play the other side. The player picks or asks for
   something else.

### Rules

- Every change serves the player's goal, and says which part of it.
- After a run, the player sees every change it made ("I had Marcus walk in at 3:12 to see if you'd stop"). No
  late confession: Kor's anger came from finding out afterwards.
- The player can ask for changes and say no to them (Angela's complaint).
- Keep the people believable: don't make someone act out of character to force a moment. Change their
  situation instead (worse day, a reason to care), as the replay variants do.
- Prepare for a range, not one script: the real person may react in a way never rehearsed.

## First version: plan

Start simple. The storyteller can do two things: drop in events, and tell people other than the player what to
do or say. It can steer anyone in the scene except the player. It's a storyteller mode in settings (Base or Nathan), and
each part has its own switch.

**When it runs.** Once at the start of each turn, before the rounds. One model call. It sees what Nathan's cameras
would: the whole log so far, every person's mood, thoughts, opinions and where they are, the player's goal, and
the scenario's premise. It answers with a short list of moves, or nothing. Most turns it should do nothing.

**Its moves:**
1. **Event**: the existing `StoryEvent` (text, thoughts it causes, people it moves or brings back), fired now with
   `storyteller.fire`. "The fire alarm goes off", "Marcus's phone rings: it's his wife".
2. **Direction to a person**: who, what to do or say, and why. Two kinds:
   - **say/act**: goes into that person's block in their next scene prompt as a private note ("Something pushes
     you to: ask him straight out if he's leaving. Do it now, in your own words."). They still say it as
     themselves, so it fits who they are and what's happening.
   - **go do something**: becomes an errand (`errands.start`), the same as one a scene starts ("go to the
     kitchen and make tea"). The character walks there and does it, seen by whoever can see.

Each move carries `why`: which part of the player's goal it serves.

**What the player sees.** Nothing while it plays. A "Storyteller" list in the run's log, folded, shows every move
with its why, and the timeline marks where each happened. A setting can hide it until the run ends.

**Settings** (in the settings panel, stored in the browser like "Plan detail" and the leak check, sent with each
turn):
- Storyteller mode:
  - **Base**: what the game does today. No storyteller call; the scenario's scripted events fire in order
    (`storyteller.maybe_fire`).
  - **Nathan**: the storyteller call each turn, firing events and directing people as the run goes. The
    scenario's scripted events still fire too.
- In Nathan mode: Events on / off, Directing people on / off.
- Show its moves: during the run / after the run

**Code:**
- `storyteller.py`: `decide(w)` makes the call and returns the moves; `apply(w, moves)` fires events, adds notes
  and starts errands. Offline mode: a simple rule (if the player hasn't spoken for 3 turns, someone asks them a
  question) so tests can run it.
- `state.py`: `Character.direction` (the note, cleared after their next scene); `World.storyteller_log`.
- `scenes._blocks`: show the note in that person's block.
- `engine.take_turn`: call it at the start of the turn in Nathan mode.
- `actions.PlayerAction` (or the request): the mode and the switches.
- Web: the mode and switches in settings; the folded list in the log.

**Tests:** Base mode makes no storyteller call; each switch off means that kind of move never happens; a direction shows up in that person's prompt
and only theirs; an errand direction moves the person; an event fires once; offline rule works.

**Check with the real model:** play roommates and resignation a few times with it on. Does it step in at the
right moments, too often, or never? Do directed lines still sound like the person?

**Later** (not in the first version): between-run notes to the player, choosing the next variant, the player
asking it for something, a trigger instead of every turn.

## Open questions

- How often does it look during a run, and is it one call per look? (Cost and speed, like everything else.)
- When is the player ready? A proposal: they've handled the hard moment in several different variants, including
  the worst one.
- Does it get a face in the game (a director's voice between runs), or stay invisible?
- Its own big-map role: making sure far-away people aren't frozen (docs/SCALE.md, "Far-away people").
