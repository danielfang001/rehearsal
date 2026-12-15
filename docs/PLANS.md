# Plans: what the player's actions turn into

Status: partly built (see "Built so far"). Replaces linking objects when the plan is written (docs/PROBLEMS.md,
"You hand the beer to Marcus" with the beer still in your hand).

## Built so far

- A step names something in hand by kind or category: `use: "held:beer:Give {the} to {name}@marcus"`
  (`uses.HELD`). `engine.run_steps` matches it to what the player holds when the step runs (`uses.bind`).
- The planner sees what each kind here can do once held, with its category (HELD USES, `uses.held_listing`).
- Each step has `if_fails`: "stop" (default, drop the rest) or "skip". A failed step logs what happened:
  "You try to hand the beer to Marcus, but you're not holding a beer." An empty container works the same way.
- Not built: CHECK, reserving, the detail setting, errands. Objects named by id (the cooler, the TV) still work
  as before; they exist when the plan is written.

## The problem

The planner turns "grab a beer from the cooler and hand it to Marcus" into steps, and links each step to a real
object when it writes the plan. The beer that will be handed over is still in the cooler then, so the give step
can't be linked; it runs as plain words and is logged as done. A link made early also goes stale: interrupted
after step 1, Marcus takes your beer, the plan resumes, and step 2 points at a beer you no longer have.

## Words

- **Kind**: a class. "beer" is one catalog entry: its look and its uses. One slot in the Objects tab.
- **Object**: an instance. One real beer in the cooler.
- **Category**: a parent class. "drink" gives Drink to every kind in it (catalog category defaults).

## The rule

A plan says what to do with which **category or kind**. The **object** is picked when the step runs, against
the world as it is then.

## A plan is a short program

Fixed control flow, open actions.

- **Blocks** (fixed, never grow): GO, USE, SAY, WAIT, CHECK. Every block that can fail says what happens then:
  stop and say why, skip it, or do another block instead.
- **USE** names a use and what it's used on: `USE "Give to Marcus" ON a beer I'm holding`. Uses come from the
  kind and its category in the catalog, so they exist before any object does, and new kinds made during play
  bring theirs. Take, Give, Put down, Eat, Drink are uses like any other, not blocks.
- **What it's used on** is described, at the most general level that fits:
  - a category: "something to drink"
  - a kind: "a beer"
  - one known object: "the TV", "the beer I'm holding"
  - and where: "from the cooler", "on the counter", "the one Marcus holds"
- **CHECK** asks about the world, never about uses: am I holding a beer, is there a beer in the cooler, is
  Marcus here, is the TV on. New kinds need no new checks.

Example:
```
GO    the cooler
USE   "Take a beer from"  ON the cooler           if it fails: stop, "the cooler's empty"
GO    Marcus                                       if he's gone: stop, "Marcus isn't around"
USE   "Give to Marcus"    ON a beer I'm holding    if there's none: stop
```

## Running it

- Each step picks its object when it starts. No object, or the use doesn't apply to it: the step fails as the
  plan says, and the log says what really happened ("You go to give Marcus the beer, but you're not holding
  one"). Never a step logged as done that didn't happen.
- **Reserve** (from RimWorld's jobs): when a step picks an object for later steps (the beer to hand over),
  nobody else's errand or scene takes it until the plan ends or fails.
- **Interrupted:** the steps left are kept as written (descriptions, not objects) and picked again when they
  resume.

## What the player sees

The blocks are internal. A setting chooses how much of the breakdown the action preview shows: the summary only,
the steps, or the full blocks with their checks (for debugging).

## Scope

1. The player's actions (`actions.py` plans, `engine.run_steps`).
2. Later, errands use the same blocks (they already check `needs` and find an empty bowl at run time).
3. Scenes stay written lines; an object use in a beat is already looked up when it plays.

## What changes in the code

- The planner is shown uses by **kind and category** (from the catalog), plus the objects that matter where
  you are, instead of uses of existing objects only (`uses.listing` lists objects today).
- `PlanStep` holds a block: the use, a description of what it's used on, and what to do if it fails, instead of
  an object id in `use`.
- `run_steps` picks the object for each step when it starts, applies the use, and follows the step's
  if-it-fails rule.
