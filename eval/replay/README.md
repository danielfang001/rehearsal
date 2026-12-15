# Replay

Tests the simulator on real moments where we know how people reacted. To start with, that's the six episodes of
The Rehearsal, season 1. For each moment, replay rebuilds the scene with the game's own builder. It also makes
variants of the situation (her day, her mood, what she knows), plays the real person's lines through the engine
several times, and checks three things: the reactions are believable, changing the situation changes the reaction,
and the person stays who they are. Real life is one of the known reactions, marked "real".

What it's for and how it works: [DESIGN.md](DESIGN.md). What each word on the page means: [Words on the page](DESIGN.md#words-on-the-page).

Nobody writes the cases by hand. For each episode, Claude reads the transcript, finds the moments, searches the
web for pictures of the places, and gives the builder a description, the same way a user would.

## Run

```bash
uv run --project backend python eval/replay/run.py s1e1                     # every stage that hasn't run yet
uv run --project backend python eval/replay/run.py s1e1 --moment m6_kor_confesses_to_tricia   # only some moments
uv run --project backend python eval/replay/run.py s1e1 --from variants     # redo from a stage on
uv run --project backend python eval/replay/run.py s1e1 --only judge        # one stage
uv run --project backend python eval/replay/run.py s1e1 --runs 5            # runs per setup (default 3)
```

The stages, in order: transcript, extract, photos, describe, build, branches, variants, review, play, judge. Each
one is a function in `stages.py`, and DESIGN.md says what each does.

**The page.** Start `eval/replay/dev.sh` (replay's server, port 8200) next to the game's `./dev.sh`, then open
http://localhost:5173/replay. The episode view lists the moments and each place's chosen pictures. Click a moment
for its result: where the runs landed and what went wrong. Everything else is folded underneath. The page has
buttons to run or redo, and you can add pictures to a place's chosen ones or take them out.

Episodes are listed in `eval/replay/cases.json`. Everything a run makes goes in `eval/replay/data/<case>/`, which git
ignores. That includes transcripts, downloaded pictures (each place's `chosen/` folder holds the ones the rebuild
uses), built setups and runs.

Each Claude call uses your Claude Code login (`claude -p`), like the game does. One moment is roughly 100 to 150
calls: the builder runs once for the base setup and once per variant, and there are 3 runs per setup.

## Test

The parts that don't need Claude (playing a script, the number checks, what a variant changed, the report):

```bash
cd backend && REHEARSAL_BACKEND=mock uv run pytest ../eval/replay/test_replay.py -q
```
