---
name: merge-main
description: Bring agents' finished branches into main. List the commits not in main, plan the merges, merge them locally on one branch, run the free checks (tests, type check, playthrough), then push and open a PR. The user merges the PR; afterwards the server folder is moved to the new main. Eval suites run at release, not here. Use when the user runs /merge-main or asks to merge branches into main.
---

# Merge branches into main

Whoever runs this keeps main for everyone. The server serves `~/Code/rehearsal` (uvicorn --reload on 8000, vite on
5173), which has main checked out, so whatever lands there is live at once.

Rules, all the way through:
- An agent that can't ask the user (a subagent, a background job) stops after step 2 and hands back the plan.
- **Never merge the PR.** The user merges it.
- **Never touch another agent's worktree.** No checkout, reset, stash or commit there. Read it only (`git -C <path>
  status`, `git log`). Uncommitted work in it isn't ready: leave it, and say so in the plan.
- **Never commit in `~/Code/rehearsal`.** It only moves forward to origin/main (step 7).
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

Eval suites don't run here; they run when a version is tagged (the release skill). One exception: when the
merged branches change the builder (agent.py, draft.py, trial.py, mcp_tools.py) or the planner (actions.py,
scenes.py) in a big way, say so in the PR and suggest one suite (replica for the builder, freedom for the planner).
Don't run it unless the user says so.

## 5. PR

```bash
git push -u origin merge-<date>
gh pr create --base main --title "..." --body "..."
```

The body: the branches merged (one line each on what they bring), conflicts and how they were resolved, what was
left out and why, the checks, and any suite suggested for a big change. Tell the user the PR is ready, with its link.

If main moves before the user merges, merge origin/main into the round branch and run the checks again.

## 6. Wait for the merge

The user merges. Don't poll; carry on when they say so.

## 7. After the merge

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
