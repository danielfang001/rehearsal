# Plans: what actions turn into

How the player's actions and people's errands name objects and handle failure. Fixes linking objects when the
plan is written (docs/PROBLEMS.md, "You hand the beer to Marcus" with the beer still in your hand).

## The rule

A plan says what to do with which **kind or category** (docs/GLOSSARY.md). The **object** is picked when the step
runs, against the world as it is then. A step that can't happen says so in the log, never logged as done.

## A step

Player plan steps (`actions.PlanStep`) and errand steps (`state.ErrandStep`) have the same parts:

- where to go first (`move_to`, `door`), what is said (`say`), how long it takes (`minutes`)
- `use`: what is done, as a use from the catalog. Two forms:
  - `<object id>:<use>` for something that exists when the plan is written: `cooler:Take a beer from {the}`,
    `tv15:Turn the TV on`
  - `held:<kind or category>:<use>` for something in hand by then: `held:beer:Give {the} to {name}@marcus`,
    `held:drink:...`. Matched to what the person holds when the step runs (`uses.bind`).
- `checks`: conditions that must hold when the step comes, asked of the world then (`uses.check`):
  `here:<person id>`, `has:<object id>:<kind or category>`, `holding:<kind or category>`,
  `state:<object id>:<state>`. A failed check gives a reason: "Marcus isn't around".
- `if_fails` (player plans): `stop` drops the rest of the plan, `skip` goes on to the next step.
  Errands always stop (the errand ends).

The planner is shown the uses of objects here (OBJECT USES) and of kinds once held (HELD USES, with their
category), so it can plan steps for things that don't exist in hand yet.

## When a step fails

| What failed | Player's log | Errand's log |
|---|---|---|
| a check | "You try to hand Marcus a beer, but Marcus isn't around." | "gives up on scold Dad: Dad isn't around." |
| `held:` with nothing matching in hand | "You try to hand the beer to Marcus, but you're not holding a beer." | "gives up on ...: there's no beer in hand." |
| an empty container | "You reach for a beer in the cooler, but there's none left." | the same, third person (`errands.missing`) |

A scene's beat naming `held:` gets the object held then; with nothing held the use is skipped.

## Where it runs

- Player: `engine.run_steps`. Interrupted plans keep their steps as written, so `held:` and checks are worked
  out again when they resume.
- Errands: `errands._next`. The builder's `set_routines` accepts `held:` (the kind or category must exist) and
  `checks`.
- Scene beats: `engine._fill_from_use`.

## Every step does one use

Every step names exactly one use in `use`, and only what a use does happens:
- one of the OBJECT USES: "tv15:Turn {the} off" (opening or closing a door is the door's own use)
- a HELD USE: "held:beer:Give {the} to {name}@dad". HELD USES list every kind the player could hold here (things
  in containers, objects on the map like Dad's lighter) and what finishing one leaves (a banana's peel), so a
  later step can bin it.
- one of your own: "go" (walk to `move_to`), "say" (only talk, the words in `say`), "wait" (let `minutes` pass),
  "act" (something with your own body that changes no object: stretch, nod). The other characters' beats follow
  the same rule (docs/MECHANISMS.md).
- a use nobody has written yet: "new:plant16:water it with the water in hand". When the object is here but none
  of its uses does it, the planner asks for one instead of stretching a close use ("Throw the water away" for
  watering the plant) or standing in "act". A model then writes that use from blocks (`writer.py`,
  docs/FREEDOM.md layer 2), it's checked and saved, and the planner plans again, told the new use. If it can't
  be written, the planner hears why and plans again; failing that, the step is marked "no use does this yet" and
  doesn't run; the steps before it do.
- only how a thing is changes ("half drunk", "pushed aside"): "act" with `conditions`, no use. A model checks
  every "act" step and sends back one that changes an object without saying so in its conditions.
- something an earlier step takes out (`brings_out`) has no id yet: later steps name it by its words, in `new:`
  ("new:scrap of paper:write a note on it"), in held uses and in conditions ("held:scrap of paper"), as they name
  a thing taken earlier by kind ("held:beer").

A step that does two things is two steps. Words can go with any step (`say`).

## One planner for everyone

`actions.plan_all` takes a list of items, each who does it and their words: the player's Do is a list of one
("do"); a scene is every beat with an action and every errand in it ("beat 2", "errand 1"), in one call. Same
prompt, same lists, same check, for the player and the other characters.

## The planner's answer is checked, not repaired

`actions.plan_problems` checks the answer (every item planned once): a step with no use, a use that isn't listed, "go" with nowhere to go,
"say" with no words, a place or door that isn't here, and, for anyone but the player, a step with no
`others_see` (the log and the other people read that as what they do). Problems go back to the planner in the same conversation
("step 2 names no use...") and it answers again (`llm.ask_checked`, up to 3 answers). We never fill anything in
ourselves (CLAUDE.md, "Reject, don't patch"). What's still wrong after 3 answers is marked on its step
(`problem`), shown in the plan as "won't happen: ...", and the step doesn't run: the log says you tried and
couldn't.

A use is checked against every state of its object ("Close the door" after a step that opens it); whether it can
really happen is decided when the step runs.

## Where a step with a use goes

When a step's use walks somewhere (onto the sofa, to the cooler), its walk wins: a use done from the wrong spot
isn't done. The step's own `move_to` only picks which part: on a seat, the free spot nearest it. The planner works
out "next to Nani" itself: SEATS lists each seat's spots by tile with who sits there and who each free spot is
beside ("6,7 free beside Nani; 7,7 Nani"), and it sends the Sit use to "tile:6,7". A use that doesn't walk
(drinking what you hold) keeps the step's walk.

## What the player sees

Settings, "Plan detail": Summary (one line), Steps (default), or Full, for testing: where each step walks, its
door, use, condition changes, minutes, checks and if-it-fails. A step with a problem shows "won't happen: ..." at
every level.

## Decided against

- **Reserving objects** (RimWorld sets aside an object for the job that will use it). Here nobody knows what
  the player plans, so if Leo takes the last beer first, the player finding the cooler empty is what really
  happens. Things in someone's hands already can't be used by anyone else.
