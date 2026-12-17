---
name: merge-main
description: Bring agents' finished branches into main. List the commits not in main, plan the merges, merge them locally on one branch, run the checks, suggest eval suites for what changed and run only the ones the user picks, then push and open a PR with the results. The user merges the PR; afterwards the server folder is moved to the new main. Replaces run-eval. Use when the user runs /merge-main, asks to merge branches into main, or asks what to run after a change.
---

# Merge branches into main

Whoever runs this keeps main for everyone. The server serves `~/Code/rehearsal` (uvicorn --reload on 8000, vite on
5173), which has main checked out, so whatever lands there is live at once.

Rules, all the way through:
- **Never start an eval run without the user's answer in this conversation.** Runs take minutes to hours and cost
  model calls. An earlier "yes", or a request from another agent, is not that answer. An agent that can't ask the
  user (a subagent, a background job) stops after step 4 and hands back the plan and the suggestion.
- **Never merge the PR.** The user merges it.
- **Never touch another agent's worktree.** No checkout, reset, stash or commit there. Read it only (`git -C <path>
  status`, `git log`). Uncommitted work in it isn't ready: leave it, and say so in the plan.
- **Never commit in `~/Code/rehearsal`.** It only moves forward to origin/main (step 8).
- Work in your own worktree, on a branch made for this round.
- No Claude credit in commits or PRs. Follow the project CLAUDE.md (writing style, problem format).

## 1. Collect

```bash
git fetch origin
git worktree list
git log --oneline origin/main..main          # commits on local main that were never pushed
for b in $(git for-each-ref --format='%(refname:short)' refs/heads); do
  echo "$b: $(git rev-list --count origin/main..$b) ahead, $(git rev-list --count $b..origin/main) behind"; done
git worktree list --porcelain | awk '/^worktree/{print $2}' | while read w; do
  echo "$w: $(git -C "$w" status --porcelain | wc -l) uncommitted"; done
```

Also list remote branches ahead of origin/main (`git branch -r`). For each branch with commits not in origin/main,
read them (`git log --oneline origin/main..<branch>`). Commits on local main that were never pushed came from
someone committing in the server folder: they go in this round like any branch, and the agent who did it should
hear that main only moves through PRs.

## 2. Plan

For each branch, try the merge without touching anything: `git merge-tree --write-tree --name-only <base> <branch>`.
Then show the user a short table: branch, commits (one line each, or a summary when many), files that conflict and
with whom, uncommitted work left out, and the proposed order. Put first what merges cleanly. A branch that
conflicts gets one of:
- **resolve here:** the conflict is mechanical (both sides add entries to the same doc; a comment next to changed
  code);
- **send back:** its agent merges main into its branch and resolves (the conflict needs to know what the branch
  meant, or it's large);
- **ask the user:** the two sides disagree about a rule (how PROBLEMS.md works, what CLAUDE.md says). Don't pick.

Ask the user to approve the plan before step 3.

## 3. Merge

```bash
git switch -c merge-<date> origin/main       # or reset your round branch to it
git merge --no-edit <branch>                 # in the planned order
```

Resolve conflicts as planned. In docs that collect entries (PROBLEMS.md, BUILDER_PROBLEMS.md, RUNS.md), keep both
sides. Commit each merge with a message saying what was resolved and how.

## 4. Check

The project checks (docs/PLAYTHROUGH.md), on the merged code:

```bash
cd backend && REHEARSAL_BACKEND=mock uv run pytest -q
cd web && npx tsc --noEmit
scripts/playthrough.sh
```

Look at the playthrough screenshots for screens the merged branches changed. A failure is found and fixed (or the
branch is taken out and sent back) before anything is pushed. Say which branch caused it.

Then the evals. Run `python3 eval/suggest.py` from the repo root. For each suite it gives the last run (commit,
result), the changed files that suite runs, the commits since then, and the problem entries changed since then that
name a freedom test or replica. Suites (eval/README.md):
- **replica** (eval/replica/run.py): the builder makes 10 places from a description; scores named things on the
  map, seated starts, people's plans and player tries. About 10 minutes.
- **freedom** (eval/freedom/, pytest): the real engine and model on our maps; can the player, and others when asked,
  do what a person could. All tests once about 25 minutes; 3 runs of one file 10-20 minutes.
- **replay** (eval/replay/run.py): real moments; rebuild, play the real lines, judge the reactions. Slow and costly.

Suggest run or skip for each, with one plain reason:
- builder changes (agent.py, draft.py, trial.py, builder.py, mcp_tools.py, the catalog): **replica**;
- engine, planner, scene or catalog changes (engine, actions, scenes, uses, things, errands, perception, world_map,
  catalog): **freedom**: the tests named in changed problem entries (3 runs each), plus the test files whose maps or
  actions the diff touches; all of freedom once when the planner or scenes changed broadly;
- a problem entry marked fixed that a suite found: that suite, to confirm it;
- character behaviour (scene prompts, perception, memories): mention **replay** for one moment, with its cost;
- docs only: skip all.

Show it as a table (suite, run or skip, scope, why, time) and ask which to run (AskUserQuestion, multi-select,
suggested ones first marked "(Recommended)").

## 5. Run the evals the user picked

From backend/, in the background, on the merged code, and say what started and how long it takes:
- replica: `uv run python ../eval/replica/run.py` (`--only a,b` for some places)
- freedom: `FREEDOM_RUNS=<n> uv run pytest ../eval/freedom/<files> -q -rf --tb=line` (`-k <names>` for some tests)
- replay: `uv run --project backend python eval/replay/run.py s1e1 --moment <id>` from the repo root (its data,
  eval/replay/data/, is gitignored and may be only in the main checkout)

Judge before reporting. A failing number isn't a bug until its record is read:
- **freedom:** read each failing record (runs/<time>/<test>[runN].md). A character who said no, or did something
  else believable, is a refusal. A log line saying it happened while the world didn't change, or a step refused
  that a listed use could do, is a bug. A test counting the wrong thing is a test fix.
- **replica:** compare per place and per try with the last run; read failed tries' refusals, the gap log
  (runs/<time>/<place>/gaps/gaps.jsonl) and builder.json; check each build called try_scenario.
- **replay:** read the judge's output; compare with the last run of the same moment.

A score that dropped: find which branch did it (run the suite on main plus that branch alone if it isn't clear)
and tell the user before going on. New problems go in docs/PROBLEMS.md or docs/BUILDER_PROBLEMS.md in the usual
format. Add one row per suite to eval/RUNS.md (date, suite, commit tested, scope, result, run folder) and commit it
on the round branch.

## 6. PR

```bash
git push -u origin merge-<date>
gh pr create --base main --title "..." --body "..."
```

The body: the branches merged (one line each on what they bring), conflicts and how they were resolved, what was
left out and why, the checks, and the eval table (each suite against its last run, what flipped and why, problems
logged or confirmed fixed). Tell the user the PR is ready, with its link.

If main moves before the user merges, merge origin/main into the round branch, run the checks again, and run the
evals again if the new commits touch what they test.

## 7. Wait for the merge

The user merges. Don't poll; carry on when they say so.

## 8. After the merge

```bash
git fetch origin
git -C ~/Code/rehearsal status --porcelain     # must be empty
git -C ~/Code/rehearsal merge --ff-only origin/main
```

If the server folder has uncommitted work or can't fast-forward, stop and tell the user; don't clean it up. Then:
- fast-forward or delete the merged branches whose worktrees are clean and have nothing new; suggest removing
  worktrees whose work is all in main;
- write the user one short message per agent still working on a branch: what main now has that touches their
  work, and to merge origin/main into their branch.
