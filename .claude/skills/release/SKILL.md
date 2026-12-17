---
name: release
description: Make a new version of the game. Run the eval suites on the newest main, compare them with the last version, write the release notes, and on the user's OK tag the commit (v0.0.1, v0.0.2...) and push the tag. Never starts a suite or pushes a tag without the user's answer. Use when the user runs /release or asks to tag a version or run the evals on main.
---

# Release a version

A version is one commit on main, tagged `vX.Y.Z`, with the eval suites run on exactly that commit. The first is
`v0.0.1`. Merging into main happens all the time (the merge-main skill, free checks only); a release is when the
user decides the game is worth measuring and naming, for example before a playtest.

Rules:
- **Never start a suite without the user's answer in this conversation.** Suites take minutes to hours and cost
  model calls. An earlier "yes", or a request from another agent, is not that answer. An agent that can't ask the
  user stops after step 2 and hands back the plan.
- **Never push a tag without the user's OK** on the version number and the notes.
- Run on a clean copy of the commit, never in another agent's worktree or in `~/Code/rehearsal`.
- No Claude credit in commits, tags or notes. Follow the project CLAUDE.md (writing style, problem format).

## 1. Pick the commit and the number

```bash
git fetch origin --tags
git describe --tags --abbrev=0 origin/main 2>/dev/null   # the last version, if any
git log --oneline <last tag>..origin/main                 # what's new since then
```

The commit is origin/main as it is now. If an open PR is about to land, ask whether to wait for it.

The number: add one to the last number (`v0.0.1` → `v0.0.2`) for an ordinary release. Add one to the middle
number (`v0.0.4` → `v0.1.0`) when saves or scenarios made by the last version no longer load as they were, or the
user calls it a big step. Suggest one; the user decides.

## 2. Plan the runs

The whole suite runs at each release, so versions compare. The suites (eval/README.md):
- **replica** (eval/replica/run.py): the builder makes 10 places from a description; scores named things on the
  map, seated starts, people's plans and player tries. About 10 minutes.
- **freedom** (eval/freedom/, pytest): the real engine and model on our maps; can the player, and others when asked,
  do what a person could. All tests once, about 25 minutes.
- **replay** (eval/replay/run.py): real moments; rebuild, play the real lines, judge the reactions. Slow and costly:
  suggest it only when people's reactions changed since the last version, for one moment, with its cost.

`python3 eval/suggest.py` lists what changed since each suite's last run and the problem entries that name a
freedom test or replica: use it to say what to look at in the results, and to add 3-run checks of tests whose
problem entries were marked fixed.

Show the plan (version, commit, what's new in one line per merge, each suite with scope and time) and ask which to
run (AskUserQuestion, multi-select, replica and freedom marked "(Recommended)").

## 3. Run

On a clean copy of the commit:

```bash
git worktree add --detach .claude/worktrees/release-vX.Y.Z <commit>
cd .claude/worktrees/release-vX.Y.Z/backend && uv sync
```

From that backend/, in the background, and say what started and how long it takes:
- replica: `uv run python ../eval/replica/run.py`
- freedom: `FREEDOM_RUNS=1 uv run pytest ../eval/freedom -q -rf --tb=line`
- replay: `uv run --project backend python eval/replay/run.py s1e1 --moment <id>` from the copy's root. Its data
  (eval/replay/data/, gitignored) is only in `~/Code/rehearsal`: copy it in, don't link it.

Replica and freedom can run at the same time.

## 4. Judge

A failing number isn't a bug until its record is read:
- **freedom:** read each failing record (runs/<time>/<test>[runN].md). A character who said no, or did something
  else believable, is a refusal. A log line saying it happened while the world didn't change, or a step refused
  that a listed use could do, is a bug. A test counting the wrong thing is a test fix (say so; fix it on a branch).
- **replica:** compare per place and per try with the last version; read failed tries' refusals, the gap log
  (runs/<time>/<place>/gaps/gaps.jsonl) and builder.json; check each build called try_scenario.
- **replay:** read the judge's output; compare with the last version on the same moment.

A score that dropped: find which merge since the last version did it. Run that suite on the merges in between
(each in its own detached worktree) until one shows the drop.

New problems go in docs/PROBLEMS.md or docs/BUILDER_PROBLEMS.md in the usual format, with the version they were
seen in. Problems a run shows fixed: say so, and update the entry as PROBLEMS.md says.

## 5. Notes

Write the version's section at the top of docs/RELEASES.md (make the file if it's the first):

```
## v0.0.2 (2026-12-20, <short commit>)
What's new: one line per merge since the last version.
| suite | v0.0.1 | v0.0.2 | |
What changed in the results and why (tests or tries that flipped, with the cause).
Problems found / confirmed fixed: titles, with their file.
```

Add one row per suite to eval/RUNS.md, its columns as they are, with the version at the start of the scope
("v0.0.1: 10 places"). These two files go
to main by the merge-main flow, on a branch of your own; the tag doesn't wait for them.

## 6. Tag

Show the user the notes and the number, and ask before tagging. On their OK:

```bash
git tag -a vX.Y.Z <commit> -m "vX.Y.Z: <one line on what's new>"
git push origin vX.Y.Z
```

Then remove the release worktree (`git worktree remove .claude/worktrees/release-vX.Y.Z`) once its run folders
are copied to where eval keeps them, and tell the user the version is tagged.
