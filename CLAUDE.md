# Rehearsal

Before calling a change done, check it as described in [docs/PLAYTHROUGH.md](docs/PLAYTHROUGH.md): backend
tests, the type check, `scripts/playthrough.sh`, and a look at the screenshots for the screens you changed.

How the game works: [docs/MECHANISMS.md](docs/MECHANISMS.md). Open work: [TODO.md](TODO.md).

Who sees and hears what, conditions and stats: [docs/SENSES.md](docs/SENSES.md).

Object categories: [docs/CATEGORIES.md](docs/CATEGORIES.md). Categories exist first to give kinds shared attributes
(defaults and required fields), and second to sort them. Keep that first wherever categories are described.

Words with a fixed meaning (kind, object, category...): [docs/GLOSSARY.md](docs/GLOSSARY.md). Use them as defined;
add a word there when it first needs explaining.

Problems found while playing, their causes, proposed fixes and patterns: [docs/PROBLEMS.md](docs/PROBLEMS.md).
Add an entry for each new one, with the cause checked in the code and the fix proposed at the time.

## Raising a problem

When something goes wrong in play, tell the user in this format, in as few words as possible:
- **Problem:** what the player saw.
- **Cause:** checked in the code, not guessed.
- **Fix:** what would change.
- **Now or later:** fix now when the fix is general (it fixes a whole kind of problem, not one line of one scene)
  or the game is broken without it, and say why. Otherwise it waits in docs/PROBLEMS.md, and say why it can wait.

Either way, add it to docs/PROBLEMS.md (fixed ones too, so the patterns stay complete).
