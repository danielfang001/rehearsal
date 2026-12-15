# Eval

Tests of how close Rehearsal gets to real life. The aim: on a map close to a real person's place, the engine
should let people do what they really do, and react the way real people react. Each test checks one part of
that, with its own input, score and page.

| Test | Question | Compared with |
|---|---|---|
| [replica](replica/DESIGN.md) | Can the scenario builder make a map close to a real place, from what a player would tell it? | Real floor plans (CubiCasa5K) and photos of real places |
| [freedom](freedom/DESIGN.md) | On a map, can the player do what a real person did there? | What the world should look like after each real action |
| [replay](replay/README.md) | Do the people react the way the real people did? | Real moments (The Rehearsal, season 1) |

They depend on each other in one direction. Replay's results mean little if the map is missing the couch
(replica) or the player couldn't sit on it (freedom). Freedom can run on a hand-made map, so it doesn't need
replica.

One rule for all three: what we compare against comes from recordings of real life (a floor plan, a photo, a
transcript). Claude may turn a recording into something the game can test, but never invents the reference, and
never writes it by looking at our own map, because then the test only asks for what the map already has.
