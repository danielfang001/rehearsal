# Senses: who sees and hears what

Every check of who sees or hears something goes through two functions in `world_map.py`, `sees` and `hearing`
(with `sound_distance` and `carries` for other sounds). Each takes the senses of whoever is looking or listening.

## Conditions and stats

A person's `conditions` (state.Character) say what changes how they sense things:

```
{"label": "hard of hearing", "effects": {"hearing": 0.5}}
{"label": "noise-cancelling headphones on", "effects": {"hearing": 0.1}}
{"label": "short-sighted, no glasses", "effects": {"sight": 0.5}}
```

- The **label** is free: the builder or the user writes anything.
- The **stats** are fixed, because the game reads them: `state.STATS` (hearing, sight). Each is a multiplier,
  1 ordinary, 0 none. `state.sense(person, stat)` multiplies a person's conditions together.
- To add a stat: add it to `STATS`, then make the code that should depend on it read `sense(c, "<stat>")`.
- The builder sets conditions with change_person and is refused a stat that isn't in `STATS`.
- The scene writer sees them in the person's block ("About you: hard of hearing"), and the inspector shows them.

How the stats are used:
- **hearing**: talk is clear within `CLEAR * hearing` tiles and fragments within `PARTIAL * hearing`; any other
  sound carries `reach * hearing`. Nani at 0.5 gets fragments where Dad hears clearly.
- **sight**: sees up to `SIGHT * sight` tiles (still blocked by walls and floors).

## Sounds through walls and floors

`sound_distance`: the distance, plus `THROUGH_WALL` for a wall between, twice that for the building's outside
wall, and `THROUGH_FLOOR` per floor. (A wall used to double the distance, so a sound reached upstairs but not the
next room.)

## Events

A scenario event (state.StoryEvent) can say where it happens and which senses notice it:

```
{"id": "timer", "text": "The oven timer shrieks.", "at": "stove", "perceived_by": ["hearing"], "loudness": "shout"}
{"id": "smoke", "text": "Smoke curls out of the oven.", "at": "stove", "perceived_by": ["seeing"]}
```

- `at`: an object id, landmark or area. The logged text gets "(in the kitchen)" so the scene writer knows.
- `perceived_by`: only these checks run (`perception.sensed`). Hearing: clear within the loudness, muffled up to
  half again as far, scaled by each listener's hearing. Seeing: anyone who can see the place.
- `loudness`: talk, shout or alarm (`world_map.LOUDNESS`, tiles).
- The people the event gives thoughts to or moves always notice it.
- Without `at`, the old rule: the people in it and whoever sees them, or everyone with `everyone`.

Speech and actions follow the same idea with fixed senses: speech is heard (or seen being said), an action is seen.

## Quiet

Each person's block always says what they can hear, "no TV, music or other sound" included, and the scene writer
is told not to mention sounds that aren't listed.
