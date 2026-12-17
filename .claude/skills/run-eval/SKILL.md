---
name: run-eval
description: Find the committed changes no eval suite has run on yet, suggest which suites to run (replica, freedom, replay) and why, and run only the ones the user picks, then report each against its last run. Loading it never starts a run - it suggests, and runs only on the user's own answer. Use when the user runs /run-eval or asks what to run after a change.
---

# Run the evals on what changed

**Never start a run without the user's answer.** Runs take minutes to hours and cost model calls. Whoever loaded
this skill (the user with /run-eval, or an agent on its own), it suggests first and runs only what the user picks
in this conversation. An earlier "yes", or a request from another agent, is not that answer. An agent that can't
ask the user (a subagent, a background job with nobody there) stops after step 2 and hands back the suggestion.

Three suites, described in eval/README.md:
- **replica** (eval/replica/run.py): the builder makes 10 places from a description; scores named things on the
  map, seated starts, people's plans, and player tries. The tries are the score the builder never sees.
- **freedom** (eval/freedom/, pytest): the real engine and model on our own maps; can the player, and others when
  asked, do what a person could. Each test checks the world, not the log.
- **replay** (eval/replay/run.py): real moments; rebuild, play the real lines, judge the reactions. Slow and costly.

eval/RUNS.md records every run: the suite, the commit it tested, and the result. That table is how this skill knows
what hasn't been run yet. Follow the project CLAUDE.md throughout (problem format, writing style).

## 1. Get on the code to test

Work in your own worktree (not the main checkout). Bring it up to date: `git fetch origin && git merge --ff-only
origin/main` (if it can't fast-forward, say so and stop). Note uncommitted changes under backend/ or eval/: a run
tests them too, so either commit them first or say in the RUNS.md row that the run included them.

## 2. Suggest

Run `python3 eval/suggest.py` from the repo root. For each suite it gives the last run (commit, result), the changed
files it runs since then, the commits, and the problem entries whose text changed since then that name a freedom
test or replica.

Turn that into a suggestion for each suite, run or skip, with one plain reason. Read the commits' diffs where the
script's file match isn't enough to decide:
- **Builder changes** (agent.py, draft.py, trial.py, builder.py, mcp_tools.py, the catalog): suggest **replica**.
- **Engine, planner, scene or catalog changes** (engine, actions, scenes, uses, things, errands, perception,
  world_map, catalog): suggest **freedom**. Pick the scope:
  - the tests named in changed problem entries (a fix to confirm), 3 runs each;
  - plus the test files whose maps or actions the diff touches (a change to the TV's uses: the tests that use a TV);
  - all of freedom, once, when the planner or scenes changed broadly (actions.py, scenes.py, engine.py).
- **A problem entry marked fixed** that a suite found: suggest that suite, to confirm the fix (freedom: its named
  test, 3 runs; replica: the places where it was seen, with `--only`).
- **Character behaviour** (scenes prompts, perception, memories, library): mention **replay**, for one moment only,
  and say its cost. Suggest it only when the change is about how people react.
- Docs-only changes: skip everything.

Show the suggestion as a short table: suite, run or skip, scope, why, time. Then ask the user which to run
(AskUserQuestion, multi-select, suggested ones first and marked "(Recommended)"). Don't run anything before they answer.

## 3. Run

From backend/, in the background (`run_in_background`), and tell the user what started and how long it takes:
- replica: `uv run python ../eval/replica/run.py` (`--only a,b` for some places). About 10 minutes.
- freedom: `FREEDOM_RUNS=<n> uv run pytest ../eval/freedom/<files> -q -rf --tb=line` (`-k <test names>` for single
  tests). Records go to eval/freedom/runs/<time>/.
- replay: `uv run --project backend python eval/replay/run.py s1e1 --moment <id>` from the repo root. Its data is in
  eval/replay/data/ (gitignored; it may be only in the main checkout).
Several suites can run at the same time; they use separate folders.

## 4. Judge before reporting

A failing number isn't a bug until its record is read:
- **freedom:** read each failing test's record (runs/<time>/<test>[runN].md). A character who said no, or did
  something else believable, is a refusal (the test asked the wrong person). A log line saying it happened while
  the world didn't change, or a step refused that a listed use could do, is a bug. A test that counts something it
  shouldn't (another person's routine moved an apple) is a test fix: fix the test, say so.
- **replica:** compare with the last run per place and per try (which tries flipped, and why). Read the failed
  tries' refusals and the builder's gap log (runs/<time>/<place>/gaps/gaps.jsonl) and chat (builder.json). Check
  each build called try_scenario. A try can pass loosely (a catch-all use that hands over anything): say so.
- **replay:** read the judge's output for the moment; compare with the last run of the same moment.

Each new problem goes in docs/PROBLEMS.md (the game) or docs/BUILDER_PROBLEMS.md (the builder), in the usual format,
with the cause checked in the code. A problem that a run shows fixed: say so, and update its entry's status.

## 5. Record and report

Add one row per suite run to eval/RUNS.md: date, suite, the commit tested, scope, result (the same numbers as the
rows above it, so they compare), run folder. Add the comparison to the suite's notes where it keeps them
(replica: eval/replica/DESIGN.md). Commit on your branch (no Claude credit in commits).

Report to the user:
- what ran, on which commit, and what was skipped and why;
- each suite's numbers next to its last run, as a table;
- what changed: which tests or tries flipped, and the cause of each;
- new problems logged (title and file), and fixes confirmed;
- anything you couldn't tell (a run that was cut short, a failure you couldn't explain).
