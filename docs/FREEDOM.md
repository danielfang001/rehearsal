# A world as free as possible

The goal: a player can try almost anything a real person could do, and what they try really happens in the world,
or honestly doesn't. This doc is the plan for objects; people and places are near the end.

## Where AI games are stuck

- **The model tells the story.** Free, but nothing is real: it says you handed Grandpa his phone, and nobody holds
  it. Our "fake success" problems (docs/PROBLEMS.md) are this.
- **The engine has fixed rules** (classic sims). Honest, but you can only do what the designers wrote.

## Our way out

The model doesn't say what happened. It writes rules; the engine checks them and runs them.

- **Real:** every change in the world goes through blocks the engine runs, so who holds what, what's open, what's
  left is always true.
- **Free:** when someone needs a use or a kind that doesn't exist, the model writes it on the spot.
- **Grows:** a rule written once works for everyone after. The more people play, the freer the world gets.

## Three layers

### 1. Blocks: the physics (Python, ours)

A small, closed set of verbs we write and trust: `go`, `take`, `put_in`, `hand_to`, `state`, `becomes`, `finish`,
`add`, `noise`... (`catalog.Effect`). Each block is a promise the engine keeps. The model can't add one.

### 2. Uses and kinds: the vocabulary (data, anyone writes)

A use is a list of blocks on a kind: "Give {the} to {name}" is `[go: person, hand_to]`. Kinds share uses through
categories (docs/CATEGORIES.md). Most of what looks like it needs new physics is a use nobody wrote yet:

| What happens | As a use |
|---|---|
| Drink half a glass | `state: "half full"` |
| Spill the cup | `state: "empty"`, `add: "puddle"` |
| Light the candle | on the candle, `if_holding: "lighter"`, `state: "lit"` |
| Cut the bread | on the bread, `if_holding: "knife"`, `becomes: "sliced bread"` |

**Made during play (next to build):** the player says "slice the bread" holding a knife, and the bread has no such
use.
1. The planner finds no listed use that does it, and may propose one, as blocks on an object.
2. The engine checks it like any use: real blocks; the kinds it names exist, or go to the drawer (`drawer.py`),
   which reuses a kind that matches or draws a new one.
3. The use is saved to the kind, marked as made during play, and the step runs it.
4. From then on every bread has it.

Kinds already work this way: a thing someone brings out during a scene is drawn by `drawer.py` in the background.

### 3. Reactions: what happens on its own (data, anyone writes)

Rules for chains nobody started on purpose: "water on something electronic breaks it", "a lit candle near paper
sets it burning". Written on categories, so one rule covers every phone, laptop and TV. When something happens that
no reaction covers, the model may write one, checked like a use. Needs layer 2 first.

## Every rule goes through the door

The same as the planner (CLAUDE.md, "Reject, don't patch"; "No word-matching"): the model proposes, the engine
checks, wrong answers go back to the model with the reason, nothing is repaired by us. What still fails is an
honest "can't do that here".

## The hard parts

- **Plausible but wrong:** a use that passes the check but means something odd. Each one made during play is
  logged where the user can see it and remove it.
- **Contradictions:** two reactions that disagree.
- **Cost and waiting:** a model call for each new rule, and drawing a new kind the first time it appears. Only
  when nothing listed fits.
- **Named states get clumsy for amounts:** "half full" works; "a third full, refilled twice" doesn't, and nothing
  knows half plus half is full.
- **Verbs no block does** (smell, changing two objects at once, writing that others read): the game logs "needs a
  new block". That list is our roadmap for Python.

## How we know it's working

`eval/freedom`: the share of things people try that really happen as they said, with nothing faked. Each layer
should push it up. Every "won't happen" and infeasible plan is a record of something someone wanted to do: count
them, and the most common is the next use, reaction or block.

## What the lab found (2026-12-17)

`eval/lab` compares three ways of making an action nobody planned for real, on the same actions:
1. **Today:** only the uses that exist.
2. **Blocks:** when no use fits, a model writes new uses and reactions from blocks; the engine checks them, adds them
   to the catalog for the run, and the planner plans again. Reactions run after every use with no model call.
3. **Freestyle:** no blocks; a model writes how the world ends up, and it's applied.

A model judge reading each action's changes favoured freestyle: it reads words, and freestyle writes words that
read well. So the test that counts is **sequences** (`eval/freedom/sequences.py`): short stories with checks
between steps that the engine decides, not a judge. Turn the TV on: Dad hears it. Pour water on it: it's broken,
nobody hears it, and it doesn't come back on. Ask Dad: his answer must agree with what he perceives.

| | actions that happened | states nothing can read | things made up |
|---|---|---|---|
| Today | 3/11 | 0 | 0 |
| Blocks | 10/11 | 0 | 0 |
| Freestyle | 11/11 | 4 | 1 |

Freestyle does the most, but its changes don't reach the rest of the game: "burning", "open, half drunk" are
states no use or rule knows, and the note came from paper that never existed. Blocks keep the world consistent,
and a rule written once is reused: on the second pass the writer ran 2 times instead of 13. (`eval/lab/compare.py`
plays every action twice; the second pass starts from a fresh map but keeps the uses and reactions the first wrote.)

What it took for blocks to work, all now in the game:
- the planner asks for a use nobody wrote (`new:<object>:<what>`) instead of stretching a close one;
- a block can act on the thing in hand (`on_held`), so one use changes two objects;
- `if_holding` matches a category ("any drink");
- nothing comes from nothing: a use that makes an object uses up or changes something (checked by the writer);
  taking out something new is `brings_out`, judged by a model, not a condition.

So blocks are in the game (2026-12-17): `writer.py` writes uses, kinds and reactions when the planner asks for a
use (`new:`), checks them, and saves them to `catalog/mine/_played.json`; the planner then plans again.
`reactions.py` runs reactions after every use, with no model call: each fires once per object (and once per thing
it's near), and a chain of one reaction setting off another stops after 4 rounds. `REHEARSAL_WRITER=off` turns
the writer off (arm 1 in the lab); a step no use does then doesn't happen, and says so. Freestyle stays in
the lab only, as the thing to compare against.

Still open: a block that puts a thing onto an object (the pot on the stove), and a second model reviewing new uses
for "plausible but wrong" (water used up to make a note).

## People and places

- **People** act through the same system as the player: the scene's model writes what they do in words, and the
  same planner turns it into steps that each do one use (`actions.plan_all`). Their freedom is in their minds
  (what they want, feel and say); the engine checks only what they could know (docs/SENSES.md).
- **Places are fixed by the map.** The map is the constraint: no rooms or places made during play. What the
  player can reach is what the builder built; asking for somewhere else is an honest "not here".

## Order

1. Free uses (Take, Put down, Give, Throw away, Put in) move from `uses._free` into a category in `base.json`, so
   uses come from one place.
2. Uses made during play: done (`writer.py`, saved to `catalog/mine/_played.json`).
3. Reactions: done (`reactions.py`), written by the same writer. A page to see and remove what was written is
   still to do.
