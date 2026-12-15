# Freedom

On a map, can the player do what a real person did there?

Not built yet. This is the plan.

## Input

A map and a list of real actions taken in that kind of place: from the show's transcripts first ("Kor sits on
the couch next to Tricia", "hands her the coffee"), later from a dataset of everyday actions filmed in real homes
(Charades). Actions are taken as written, not first squeezed into what the game can do.

Some actions a real person couldn't do are mixed in (open a locked door with no key, take an apple from an
empty bowl). For those, the right answer is a refusal; without them a game that says yes to everything would
score 100%.

## Each action

Claude turns the action into a player action and into checks the world can answer: "Kor is on the couch",
"Tricia holds the coffee". The action runs in the engine, two or three times. A script (not a judge) reads the
world after it and gives one result:

- **done:** the world changed as the checks say
- **map missing:** the action needs a thing the map doesn't have (no couch)
- **game can't:** the thing is there but the game couldn't do it, or has no field to store it
- **faked:** the log says it happened, the world didn't change
- **wrongly refused**, or **error**

## Score

Share of possible actions that work, by kind of action (talking, moving, objects, body, time, leaving, private
moves, outside contact). A page at /freedom.
