# Rehearsal

Practice a hard conversation in a simulated room, before you have it for real.
The other people have RimWorld-style inner state: a mood made of thoughts with timers, and an
opinion of everyone else made of memories with reasons. You can see all of it, rewind, and try again.

## Run

```bash
./dev.sh              # opens http://localhost:5173
```

By default each turn runs `claude -p` (Claude Code in headless mode, with tools turned off), so it
uses your Claude Code login and subscription. About 3–6 seconds per turn with Opus.
Other options, set with `REHEARSAL_BACKEND`:
- `api`: the Anthropic Python SDK (needs `ant auth login` or `ANTHROPIC_API_KEY`). Faster to start each call, billed to your Console account.
- `mock`: offline.

`REHEARSAL_BACKEND=mock ./dev.sh` runs offline. Characters react with canned lines and keyword
rules. That's enough to work on the UI, but not for real practice. If a Claude call fails mid-session,
the app switches to offline mode and says so at the bottom.

## Controls

- **Right-click the floor** to walk there. **Right-click** a person or object (the coffee counter, the bench) for a menu of actions.
- **Left-click** a person to see their mood, thoughts and opinions.
- **Say / Do** (Tab switches): Say sends your words. Do asks Claude to plan the action first and shows
  the steps and how long it takes; press Enter to do it, or edit it. Starting a line with `*` also means Do.
- **Stay silent**, drag or WASD to look around, scroll to zoom, the numbers top right rewind.

See [docs/MECHANISMS.md](docs/MECHANISMS.md) for every mechanism in detail.

Changing the code? [docs/PLAYTHROUGH.md](docs/PLAYTHROUGH.md) says how to check your change.

## How a turn works

1. You act: say something, walk, do something, follow a suggestion, or stay silent. Each takes game time.
2. People are grouped into **scenes**: everyone who can see or hear each other. Walls and closed doors
   block sight; walls muffle sound. Each scene where someone perceived something new gets **one model call**,
   and all scenes run in parallel. People who perceived nothing new get no call and keep doing what they were doing.
3. Each call returns a **clip**: a summary, a few timed key moments, and the outcome (mood thoughts, opinion
   changes with reasons, where people end up, what they're doing, their own notes on what's going on).
   Scenes you're in are written line by line (the "Live lines" box). Other scenes stay folded until you open them.
4. The engine keeps running rounds until something should hand control back to you: someone speaks to you,
   someone comes into or leaves your view, you notice an event, or a minute passes.
5. `engine.py` applies clips and limits every number (no change bigger than ±20, no mood thought lasts more than a day).

Every line is stored once, with who witnessed it and how (heard clearly, caught fragments, only saw it).
Each person's memory in the prompt is that log filtered to what they witnessed.

## Timeline

Top right: one row per person. Striped bars are folded clips, solid bars are written line by line, yellow ticks
are key moments. Click a clip to see it; **Expand** writes it line by line (matching the outcome already stored);
**Break in** rewinds to that moment and lets you take over. While a scene you're in plays, **Interrupt** does the same.
The numbered chips rewind to the end of a turn.

## Scenarios

`backend/scenarios/*.json`. The Menu button opens the start screen. Each file is a lot (building, rooms with
descriptions and floors, furniture, landmarks), the people (traits, private knowledge, mood, opinions, activity),
and scripted events. A generator would write the same format.

The game is saved to `backend/sessions/current.json` after every turn, so restarting the server keeps it.
Every turn's full state is saved, so rewinding just goes back to an earlier one.

## Layout

```
backend/
  src/rehearsal/state.py        characters, thoughts, memories, room, world
  src/rehearsal/engine.py       the turn loop and its limits
  src/rehearsal/reactor.py      Claude prompt + offline mock
  src/rehearsal/storyteller.py  scripted complications
  src/rehearsal/server.py       HTTP API (state, say, rewind, reset)
  scenarios/resignation.json    the room, people, and events for one situation
  tests/                        uv run pytest
web/
  src/room.ts                   Phaser: room, characters, speech bubbles
  src/main.ts                   side panels, input, timeline
```

The simulation knows nothing about the screen. The same code can run with no UI, many times in
parallel, which is the plan for running 1,000 rehearsals.

## Add a scenario

Copy `backend/scenarios/resignation.json`. Lay out the room on a grid (tiles; walls are the outer
ring), name the spots where people can stand, write each character's traits and private knowledge,
and add a few complications. Furniture kinds: desk, chair, counter, board, window, glass, door, plant.

## Next steps

- Scenario builder: describe a situation in a sentence and have Claude write the JSON, room included.
- A room editor, so you can lay out your real office or kitchen.
- One Claude call per character instead of one for everyone, so each person only knows what they saw.
- Voice: text-to-speech per character, microphone input.
- Run with no UI, many times: same scenario, different random seeds and personalities, and report what usually happens.
