# The game framework

How to build every idea in docs/GAME.md (heists, the hitman party, detective, the campaign, rehearsals as levels)
without writing each one in code. A mode, a job and a campaign are data. A small layer of code reads that data and
runs it on the engine. Written 2026-12-17; part of it is built, see "What's built" below.

## Three layers

| Layer | What it is | Who writes it | Changes |
|---|---|---|---|
| **1. Engine** (exists) | The world: map, senses, log, objects and uses, the planner, scenes, routines | us, in Python | often, driven by evals |
| **2. Rules** (new, small) | A few kinds of blocks that check the world and act on it: conditions, judges, triggers, gates, meters, phases, endings | us, in Python | rarely; each new block is reviewed |
| **3. Content** | Modes, jobs, campaigns, as JSON | designers, the builder agent, players | all the time |

Each layer only talks to the one below. The content never reaches into the engine directly, so the engine can keep
changing while the jobs keep working. It's the same split docs/FREEDOM.md uses for objects (blocks we trust, uses
anyone writes), applied to the game.

## The contract with the engine

The rules layer reads and changes the world through a short list of calls, kept stable while the engine changes
behind them:

| Reads | Acts |
|---|---|
| `holds(who)`, `where(who)`, `area_of(who)`, `state(object)`, `inside(box)` | fire an event (`StoryEvent`: text, moves, thoughts, loudness) |
| `beliefs(who)`, `opinion(who, of)`, `mood(who)`, `memories(who)` | start an errand for someone (words, planned by the planner) |
| `witnessed(who, line)`, `log(since)`, `clock`, `present(who)` | set an object's state, add a thing, add a thought |
| | end the run with an ending |

If the engine renames something, only this list changes. A job never mentions engine internals.

## Layer 2: the rules

### Conditions: one language for every check

Everything a game asks of the world is a condition: goals, endings, gates, triggers, meters, campaign branches.
One small set of blocks, combined with `all`, `any` and `not`:

| Block | True when | Checked by |
|---|---|---|
| `holds: {who, kind or id}` | they hold it | code |
| `at: {who, place}` | they're there (area, object, near someone) | code |
| `state: {object, state}` | the object is in that state | code |
| `present: {who}` | they're in the scene, not gone | code |
| `opinion: {who, of, min or max}` | their opinion of someone is past a number | code |
| `time: {after or before}` | the clock is past or before a time | code |
| `saw: {who, event or line kind, of}` | they witnessed it (the log keeps witnesses) | code |
| `believes: {who, claim}` | they believe a claim the job declares | a small model, choosing yes / no / unsure |
| `count: {of: condition per person, min}` | at least this many people meet it | code |

The engine already has three partial versions of this: a mood situation's `near`/`person`/`area`/`alone`
(`state.Situation`), the step checks `holding:`/`here:`/`has:`/`state:` (`uses.CHECKS`), and a storyteller
event's `earliest_minute`/`needs`. The rules layer would grow from them, and they'd end up using it.

### Claims and the judge: beliefs without matching words

A person's beliefs are free notes the model writes ("I think the new guy is the buyer"). A game needs a yes or
no. So each job **declares its claims**, short and fixed:

```json
"claims": {
  "player_is_buyer": "the player is the buyer Marguerite is expecting",
  "player_took_painting": "the player took the painting"
}
```

`believes` asks a small model (`pick.pick`) to choose yes, no or unsure for one person and one claim, shown that
person's beliefs and what they witnessed. The answer must be one of the three, or it's sent back. The same judge
covers anything else that needs reading: "did the player lie in this line?" (for a "never lie" goal) is a claim
about a line.

### Gates: trust the engine enforces

A gate puts a condition on a use. The planner still offers the use; when it's tried and the condition fails, the
engine refuses it, and the scene's model writes how the person says no.

```json
"gates": [
  {"use": "alarm_key:Give {the} to {name}", "unless": {"any": [
    {"opinion": {"who": "marguerite", "of": "player", "min": 12}},
    {"believes": {"who": "marguerite", "claim": "player_is_buyer"}}]}}
]
```

This is how nobody hands over the vault code because you asked once, without scripting what they say.

### Meters: numbers worth showing

A meter is a number worked out from conditions, per person or for the whole level, shown on screen:

```json
"meters": {
  "suspicion": {"per": "person", "of": "player",
                "add": [{"if": {"believes": {"claim": "player_took_painting"}}, "points": 60},
                        {"if": {"saw": {"kind": "action", "of": "player", "in": "back_room"}}, "points": 30},
                        {"if": {"opinion": {"of": "player", "max": -5}}, "points": 10}]}
}
```

### Triggers: what happens on its own

When a condition becomes true, do something once (or each time):

```json
"triggers": [
  {"when": {"meter": {"suspicion": {"who": "cop", "min": 70}}}, "do": {"errand": {"who": "cop", "words": "stop the player and ask what they're doing"}}},
  {"when": {"time": {"after": "21:30"}}, "do": {"state": {"object": "alarm", "state": "off"}}},
  {"when": {"holds": {"who": "player", "id": "painting"}, "and_not": {"present": {"who": "sol"}}}, "do": {"end": "check"}}
]
```

Routines and storyteller events already do some of this. Triggers are what lets a job react to the player.

### Phases: how a run is played

A phase sets the rules of play. A mode is a list of phases:

| Setting | Rehearsal | Opening night |
|---|---|---|
| `rewind` | yes | no |
| `minds` (see moods, thoughts, beliefs) | everyone | none; meters only |
| `budget` | 5 runs | 1 |
| `director` (changes from earlier runs) | off | 2 changes |
| `ends_when` | the player stops | an end trigger, or the clock |

### Endings: the first one that's true

At the end, the endings are checked in order and the first true one is the ending:

```json
"endings": [
  {"id": "clean", "if": {"all": [{"holds": {"who": "player", "id": "painting"}}, {"at": {"who": "player", "place": "street"}},
                                 {"count": {"of": {"believes": {"claim": "player_took_painting"}}, "max": 0}}]},
   "title": "Clean", "text": "Nobody saw a thing."},
  {"id": "suspected", "if": {"all": [{"holds": {"who": "player", "id": "painting"}}, {"at": {"who": "player", "place": "street"}}]},
   "title": "Suspected"},
  {"id": "caught", "if": {"present": {"who": "police"}}, "title": "Caught"},
  {"id": "walked_away", "if": {"not": {"holds": {"who": "player", "id": "painting"}}}, "title": "Walked away"}
]
```

### The Director: changes picked from a list

The job lists the changes the Director may make on opening night. The Director (a model, docs/STORYTELLER.md)
picks which, from that list only, based on how the rehearsals went. The engine applies them.

```json
"director": {"changes": [
  {"id": "early_buyer", "text": "The buyer arrives at 9:00", "do": {"routine": {"who": "buyer", "arrive": "21:00"}}},
  {"id": "sol_skips_smoke", "text": "Sol skips his smoke break", "do": {"remove_routine": {"who": "sol", "id": "smoke"}}},
  {"id": "bad_mood", "text": "Marguerite starts the night upset", "do": {"thought": {"who": "marguerite", "label": "the buyer is late", "mood": -8}}}
]}
```

Picking the change that targets how the player won in rehearsal is what makes opening night tense.

## Layer 3: content

### A mode

```json
{"id": "heist", "phases": ["rehearsal", "opening_night"],
 "panels": ["goals", "meters:suspicion", "timeline"],
 "between_runs": "coach_notes"}
```

The hitman party is the same framework with every guest given a secret goal:

```json
{"id": "hitmen", "phases": ["opening_night"],
 "every_person": {"secret_goal": {"knockout": "<one other guest, drawn at start>"}},
 "panels": ["meters:suspicion"]}
```

Detective adds a phase before the player arrives:

```json
{"id": "detective", "phases": ["simulate_crime", "investigate"],
 "simulate_crime": {"player": "absent", "until": "21:30"}}
```

### A job

A job is a scenario (map, people, routines; the builder makes it) plus its rules:

```text
jobs/gallery_opening.json
  scenario:  "gallery_opening"      the map and cast, made with the builder
  mode:      "heist"
  briefing:  client, goal, what you know
  claims, gates, meters, triggers, endings, director   (layer 2 blocks)
  goals:     optional goals for mastery, as conditions
  routes:    the intended ways in, for the level test
```

### A campaign

Jobs in order, with branches decided by the ending:

```json
{"id": "the_company", "carry": ["crew", "reputation", "items"],
 "jobs": [
   {"job": "say_no_to_leo"},
   {"job": "party_crash", "next": {"caught": "lawyer_call", "*": "gallery_opening"}},
   {"job": "gallery_opening"}
 ]}
```

`carry` says what moves between jobs: crew are characters whose memories and opinions are saved; reputation is
claims people hold about the player ("player_is_a_thief") carried into later jobs whose cast includes them.

## Checks at the door

Content is checked when it loads, like the catalog: every block is one the rules layer has; every person, object,
place, kind and claim it names exists in the job's scenario; every ending can be reached in principle. Anything
wrong is sent back to whoever wrote it (a designer, or the builder agent) with the reason. Nothing is repaired.

**Level tests.** Each job lists `routes`: the intended ways in, as a few player actions each. A test harness (like
eval/freedom) plays each route on the real engine and checks it reaches its ending. A route that stops working
after an engine change shows up here before a player finds it.

## How the ideas in GAME.md map onto it

| Idea | Built from |
|---|---|
| Practice, then opening night | phases |
| People with a spine | gates, opinions, claims |
| Who people think you are | claims ("player_is_buyer"), judged by `believes` |
| Suspicion | a meter, with triggers on it |
| Overhearing the phone call | a routine (the call) + the engine's hearing; a gate that needs the claim it reveals |
| Multiple endings | endings |
| Opening night differs | the Director, choosing from listed changes |
| Hitman party | a mode with secret goals for every person |
| Detective | a mode with a simulate phase |
| Campaign, crew, reputation | campaign + carry |
| Make your own, daily job | the builder writes jobs; checks at the door and level tests keep them sound |
| Mastery goals ("never lie") | goals as conditions; "lie" judged per line as a claim |

A new idea should be new content first. Only when content can't say it does the rules layer get a new block, and
that block is written once and works for every job after.

## What's built: `rules.py` (not wired into the game yet)

The rules layer only reads and judges the world; it never decides what a person does. Whether Dolores hands over
her keycard is hers to decide, from who she is and what she knows (the scene's model). If people are too easily
talked into things, fix how they're played, not by adding a rule here. So a trigger or Director change can only end
the run, fire a scene event, set a flag, set an object's state, or move a routine's time.

A condition is a dict with one block, combined with `all`, `any` and `not`. `believes` asks a small model (`pick.py`)
for yes / no / unsure from what that person knows, and the answer is kept per person, claim and what they knew, so
the same question costs one call. A job with a block that doesn't exist is refused when it loads. Words starting
with `$` are filled in: `$player`, `$self` (the person being measured) and the job's own roles (`$culprit`). The
last ending has no `if`, so every run ends with one.

A job's map and cast are made with the game's own builder, from a description written the way a player would ask:
`cd backend && uv run python games/build_job.py bank` (or `detective`). The builder runs in a private backend
(eval/replay's), answers its own questions from the description, and saves scenario.json, map.png and builder.json
(its chat, steps and problems) in `games/built/<job>/`. Kinds it makes and its gap reports go there too, never into
your own catalog. The job is then edited by hand on top.

## Where it would live

- `backend/src/rehearsal/game/`: conditions, judge, gates, meters, triggers, phases, endings, director, campaign.
- `backend/games/modes/`, `backend/games/jobs/`, `backend/games/campaigns/`: the content.
- `eval/levels/`: level tests.

## Build order

1. **Conditions and endings**, with the existing scenarios as jobs: their goals and endings written as conditions,
   checked at the end. Fold `Situation` and `uses.CHECKS` into the same conditions.
2. **Phases**: rehearsal and opening night (rewind and minds off).
3. **Claims and the judge**, then **gates**.
4. **Meters and triggers**.
5. **The Director** choosing from listed changes.
6. **Level tests.**
7. **Modes with secret goals** (hitman party) and **a simulate phase** (detective).
8. **Campaigns** and what carries between jobs.
