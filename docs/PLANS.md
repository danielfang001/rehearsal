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

## What the player sees

Settings, "Plan detail": Summary (one line), Steps (default), or Full (each step's use, checks and if-it-fails,
for testing).

## Decided against

- **Reserving objects** (RimWorld sets aside an object for the job that will use it). Here nobody knows what
  the player plans, so if Leo takes the last beer first, the player finding the cooler empty is what really
  happens. Things in someone's hands already can't be used by anyone else.
