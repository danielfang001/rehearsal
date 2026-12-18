# Checking your change

Anyone changing this project, person or agent, checks their work the same way before calling it done.
Unit tests catch broken rules. They don't catch a button covering the map, a menu that won't close, or people
standing next to the sofa instead of on it. For that you have to look at the game, so this guide has both.

## 1. Run the checks

From the repo root:

```bash
cd backend && REHEARSAL_BACKEND=mock uv run pytest -q    # rules: engine, map, builder tools
cd web && npx tsc --noEmit                                # the web code type-checks
scripts/playthrough.sh                                    # the game in a browser (about 30 seconds)
```

All three must pass. `REHEARSAL_BACKEND=mock` runs offline: no Claude calls, no cost, the same answers every
time.

## 2. The playthrough

`scripts/playthrough.sh` plays through the app in a headless Chrome and checks each step:

1. The start screen shows and lists the scenarios.
2. An example scenario (the café) starts and shows its people.
3. You say a line, a turn runs, and your line is in the log.
4. Esc opens the pause menu and closes it again.
5. "Choose a scenario" goes back to the start screen, and "New scenario" opens the builder, which makes a draft.
6. A sofa placed from the furniture bar ends up in the draft.
7. The drawing check (`/drawtest.html`): every kind of object, in every state, is drawn by the browser (the map's
   code, `web/src/catalog.ts`) and by Python (the builder's pictures, `backend/src/rehearsal/picture.py`), and
   the two must match. If you change how either draws, change both. Open the page yourself to see the
   differences in red. It includes objects made in the workshop (`backend/catalog/mine/`), which it only reads.

It prints `ok` or `FAIL` per check, and saves a numbered screenshot per step in `playthrough/` (git ignores the
folder). It fails if the page shows any error.

**It runs its own copy of the app**: an offline backend on port 8100 with an empty temporary save folder, and a
web server on port 5174. Your own servers (8000 and 5173), your saves in `backend/sessions/` and your scenarios
in `backend/scenarios/mine/` are never touched, so you can keep playing while it runs. It does this with
environment variables that move each save folder: `REHEARSAL_SESSIONS` (the game in progress, saved to
`current.json` after every change and loaded again when the server restarts, and the builder's draft),
`REHEARSAL_MINE` (your scenarios) and `REHEARSAL_CHARACTERS` (the character library).

Needs Google Chrome. If it isn't in the usual macOS place, set `CHROME=/path/to/chrome`.

### How the drawing check works

Objects are drawn from their catalog look (shapes in `backend/catalog/base.json`) by two pieces of code: the map
in the browser (`drawObject` in `web/src/catalog.ts`) and Python, for the pictures the builder gets from
`see_object` (`draw_kind` in `backend/src/rehearsal/picture.py`). If they disagree, the builder checks its work
against a picture that isn't what you'll see. The check makes sure they agree:

1. The backend lays out one cell per kind and state (every kind, sorted by name, stacked top to bottom, with 12
   pixels around each) and draws them all into one picture: `GET /api/catalog/sheet` returns the picture and the
   cells.
2. `web/drawtest.html` draws the same cells with the map's own code, at the same size (48 pixels a tile), on the
   same floor colour.
3. It compares the two pictures pixel by pixel. A pixel counts as different if a colour channel is off by more
   than 48 (out of 255), which ignores the slightly different smoothing of edges. A cell fails if more than 2%
   of its pixels differ.
4. The page shows the browser's picture, Python's picture, and the differences in red, and puts the results in
   `window.drawtest`. The playthrough reads them and fails naming each cell that differs, for example
   `tree 26.5%`.

To look yourself, open `/drawtest.html` on a running app (for example http://localhost:5173/drawtest.html).

When it fails: open the page, find the red, and make the two drawings agree. Usually one side handles a shape,
a colour or a `when` condition differently. Fix whichever side is wrong; don't loosen the limits. The catalog
spells out every colour as `#rrggbb` (`#222` becomes `#222222`) because the two sides used to read short
colours differently. Proof that it works: making Python's circles 40% too big fails exactly the kinds with
circles (bin, plant, tree).

## 3. Look at the screenshots

Passing checks aren't enough. Open the screenshots for the screens your change touches and look:

- Does anything overlap or get cut off (panels over the map, buttons over buttons, text out of its box)?
- Is the thing you changed actually visible, and does it look like the rest of the game?
- Are people where the scenario says they are (on the sofa, at the counter, in the right room)?

## 4. Check your own change

The playthrough covers the main path. For what you changed, add a check:

- **A rule** (engine, map, builder tools): add a test to `backend/tests/test_sim.py`.
- **Something on screen**: add a step to `web/scripts/playthrough.mjs` if it's part of the main path, or write a
  one-off script next to it for a closer look. In the browser, `window.scene` is the map scene (dev builds
  only): `window.scene.tileToScreen([x, y])` gives the screen point of a tile, so a script can click a tile.

## Rules

- **Never test against someone's real saves.** Use `scripts/playthrough.sh`, which uses its own folder. If you
  must use the main app, copy `backend/sessions/` first and put it back after.
- **Don't change backend files while someone is using the builder.** The backend restarts on every saved
  change, which stops the builder agent mid-answer. Check first that no builder turn is running
  (`ps aux | grep "claude -p"`).
- **Say what you checked and what you didn't.** "The playthrough passed and I looked at the builder
  screenshots" is useful. "Done" isn't. If you couldn't check something (a sound, a real Claude answer), say so.
