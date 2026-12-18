# Rehearsal

Before calling a change done, check it as described in [docs/PLAYTHROUGH.md](docs/PLAYTHROUGH.md): backend
tests, the type check, `scripts/playthrough.sh`, and a look at the screenshots for the screens you changed.

How the game works: [docs/MECHANISMS.md](docs/MECHANISMS.md). Open work: [TODO.md](TODO.md).

Where the world is headed (the model writes rules, the engine checks and runs them): [docs/FREEDOM.md](docs/FREEDOM.md).

Who sees and hears what, conditions and stats: [docs/SENSES.md](docs/SENSES.md).

Object categories: [docs/CATEGORIES.md](docs/CATEGORIES.md). Categories exist first to give kinds shared attributes
(defaults and required fields), and second to sort them. Keep that first wherever categories are described.

Words with a fixed meaning (kind, object, category...): [docs/GLOSSARY.md](docs/GLOSSARY.md). Use them as defined;
add a word there when it first needs explaining.

Problems found while playing, their causes, proposed fixes and patterns: [docs/PROBLEMS.md](docs/PROBLEMS.md).
Add an entry for each new one. The cause (checked in the code) and a proposed fix are optional: an entry with
only what was seen is better than no entry.
Problems whose fix is in the builder (what it puts on a map, its instructions or checks) go in
[docs/BUILDER_PROBLEMS.md](docs/BUILDER_PROBLEMS.md) instead.

## Raising a problem

When something goes wrong in play, tell the user in this format, in as few words as possible:
- **Problem:** what the player saw.
- **Cause:** checked in the code, not guessed. Say "not checked" if you haven't looked yet.
- **Fix:** what would change. It can wait until the cause is known.
- **Check:** how we'll know it's fixed: a test in backend/tests if the cause is in code, otherwise a named freedom or
  replica test (and how many runs must pass) or a playthrough step. Say if it still has to be written.
- **Now or later:** fix now when the fix is general (it fixes a whole kind of problem, not one line of one scene)
  or the game is broken without it, and say why. Otherwise it waits in docs/PROBLEMS.md, and say why it can wait.

Either way, add it to docs/PROBLEMS.md with its check. A problem seen but not looked into yet still gets an entry,
with only what was seen and status "unchecked"; it gets its cause, fix and check when someone looks. Remove an
entry once its check passes (git keeps the history); keep the pattern's general fix.

## No word-matching

Never fix behavior by matching words in what the player or the model wrote (a list like "next to", "beside",
"near"; a regex on "sit"; a keyword that picks a branch). Someone will always phrase it another way. Put the
meaning in a field the model fills (a use, a target, a `through`), and check the result in the world after it
runs. Where word lists still exist (`ANIMAL_SOUND`), they are debts to remove, not patterns to copy.

## Reject, don't patch

What the model hands in is checked at the door. If it's wrong (a step with no use, a use that isn't on offer),
send it back with the reason and let the model fix it; after a few tries, run it with a visible warning. Never
fill in or repair the model's output ourselves, and never let a bad value into the world, where it corrupts
later turns.

## Comments

Code and tests decide what's true. A comment is at most a hint: if it disagrees with the code, the comment is wrong.

Only three kinds of comment are allowed:
- **Why** the code looks odd, when reading it won't tell you ("the API returns rows sorted, so we don't sort").
- **A pointer** to the doc that explains it ("see docs/SENSES.md").
- **One line** at the top of a file saying what it is for.

Nothing else: no rules ("never...", "must..."), no description of what the code does, no history ("used to...",
"fixed after..."; git keeps that). A rule about how the game works goes in the doc it belongs to (MECHANISMS,
SENSES, ...), and if it can be checked, in a test. Before adding it to a doc, read the doc for anything it
contradicts and fix that too.

Text the model reads is not a comment: docstrings on pydantic models (they become the schema's descriptions),
`Field(description=...)`, tool descriptions and prompts. Keep those, and write them as prompts.
How to fill a field Claude fills in ("-1 if unknown", "empty keeps it") goes in its `Field(description=...)`,
never in a `#` comment: Python drops comments, so Claude never sees them.
