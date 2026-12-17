---
name: fix-problems
description: Work through open entries in docs/PROBLEMS.md and docs/BUILDER_PROBLEMS.md - fix up to two whose check can be made to pass, and draft messages for the agents working on the rest. Use when the user runs /fix-problems or asks to clear lingering problems.
---

# Fix lingering problems

Each open entry in docs/PROBLEMS.md and docs/BUILDER_PROBLEMS.md names a **Check**: the test that shows it's fixed.
A run of this skill fixes at most **two** entries end to end, and hands the rest to whoever is working near them.
Follow CLAUDE.md throughout, above all "No word-matching" and "Reject, don't patch".

## 1. List what's open

Read both files. For each entry note: title, status, Check, and the files its cause names. Skip:
- **predicted** entries (wait for play, unless the Check says how to reproduce it);
- **partly fixed** entries whose remaining part is a decision for the user.

## 2. See who is working where

```bash
git worktree list
# for each worktree: last commit time and uncommitted files
git -C <path> log -1 --format=%ci; git -C <path> status --short
```

A worktree is **active** if it committed or changed files in the last 2 hours. If an active worktree has
uncommitted changes in the files an entry's fix needs, don't fix that entry: draft a message for that agent (step 6).

## 3. Pick at most two

Prefer, in order: entries whose Check is a test in backend/tests (cheap, offline); fixes that are general (fix a
whole kind of problem); entries in the same pattern as each other. Leave an entry whose fix needs a design choice
(it changes how a system works, or the entry says "the user chose") and ask the user instead.

## 4. Fix each one

1. Work in your own worktree: `git worktree add .claude/worktrees/fix-<slug> -b fix-<slug> main`.
2. **Write the check first** if it says "to write", and run it. It must **fail**. If it passes, the problem isn't
   reproduced: update the entry (what you tried, that it didn't fail) and don't fix anything for it.
3. Fix the cause the entry names, checked again in the code (it may have moved). Never fix by matching words; put
   the meaning in a field the model fills, or let a small model choose from a list (`pick.pick`).
4. Run the entry's Check until it passes. Freedom tests cost model calls: run the named test with
   `FREEDOM_RUNS=3`. A replica run takes up to an hour: ask the user before starting one.
5. Run the project checks (docs/PLAYTHROUGH.md): backend tests, `npx tsc --noEmit`, and `scripts/playthrough.sh`
   with nothing else running (it uses fixed ports and fails under load).
6. Remove the entry; keep its pattern's general fix, and update the pattern's entry list. Commit on your branch
   with what the check showed. No AI credit lines.

If a fix turns out bigger than the entry said, stop, write what you found in the entry, and tell the user.

## 5. Merge only when asked

Don't push or merge. Tell the user the branch is ready, and whether `main` has moved since you branched.

## 6. Draft messages for the rest

For an entry an active agent should fix, write a message the user can paste: the entry's title, the cause in one
line, the Check that must pass, and the files involved. One message per agent, covering all its entries.

## 7. Report, briefly

- **Fixed:** entry, the check and its result, the branch.
- **Messages:** each ready to paste, with which worktree it's for.
- **Skipped:** entry and why (predicted, needs your decision, not reproduced).

Delete anything temporary you made (scratch files, stopped processes). Keep the worktree until it's merged.
