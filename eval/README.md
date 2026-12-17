# Eval

Tests of how close Rehearsal gets to real life. The aim: on a map close to a real person's place, the engine
should let people do what they really do, and react the way real people react. Each test checks one part of
that, with its own input, score and page.

| Test | Question | Compared with |
|---|---|---|
| [replica](replica/DESIGN.md) | Can the scenario builder make a map close to a real place, from what a player would tell it? Part 1: can people do what they'd do there, on the map it made? | Part 1: hand-written places and things to try. Later: real floor plans (CubiCasa5K) and photos of real places |
| [freedom](freedom/DESIGN.md) | On our own scenarios, can the player do what a real person could? Pytest-style tests on the real engine and model. | The world after each action: who holds what, where, who heard |
| [replay](replay/README.md) | Do the people react the way the real people did? | Real moments (The Rehearsal, season 1) |

They depend on each other in one direction. Replay's results mean little if the map is missing the couch
(replica) or the player couldn't sit on it (freedom). Freedom can run on a hand-made map, so it doesn't need
replica.

Replica and replay compare against recordings of real life (a floor plan, a photo, a transcript). Claude may
turn a recording into something the game can test, but never invents the reference, and never writes it by
looking at our own map, because then the test only asks for what the map already has. Freedom and replica's
part 1 are the exception: their tests are things we think of and write by hand.

## Running them after a change

The suites run on each version of the game: `/release` (.claude/skills/release) runs them on one commit of main,
compares with the last version and tags it (v0.0.1, v0.0.2...). Merging into main (`/merge-main`) runs only the
free checks. `python3 eval/suggest.py` says what changed since each suite last ran, without running anything: it
takes each suite's last commit from RUNS.md, lists the code changed since then that the suite runs, and lists
changed entries in docs/PROBLEMS.md and docs/BUILDER_PROBLEMS.md that name a freedom test or replica, since a fix
there should be confirmed by the suite that found it. `/release` asks before running any of them. Every run is a
row in [RUNS.md](RUNS.md).
