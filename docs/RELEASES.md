# Releases

A version is one commit on main, tagged, with the eval suites run on exactly that commit (the release skill,
.claude/skills/release). Newest first.

## v0.0.1 (2026-12-18, 40a005a)

The first version. What's in it since the eval runs before it:
- PR #7: builder fixes (try_scenario, a retry loop of 3, routines written as words), kitchen kinds, tile maps.
- PR #8: freedom-lab (the writer in the game, brings_out, on_held, new uses), game-design (bank and Ashgrove maps,
  new kinds, rules.py), eval (AI playtest with eyes.mjs, suggest.py), the merge-main and release skills.
- PR #9: comments are only a why, a doc pointer or a file header; field instructions in Field(description).
- PR #10: conditions are the planner's, uses are what the game acts on; a plan can use what an earlier step takes out.

| suite | last run before | v0.0.1 |
|---|---|---|
| replica: player tries | 44/61 (cce4f1a) | 52/61 |
| replica: text on map | 296/307 | 317/328 |
| replica: seated starts | 18/18 | 19/19 |
| replica: plans | 112/112 | 176/185 |
| freedom: all tests, 1 run | 2026-12-16, older tests | 64/73 |
| replay | never run | not run |
| AI playtest | no runner yet | not run |

Replica: breakfast went from 1/6 player tries to 6/6; dorm, hospital and office gained one each, the bar lost one.
All 9 failed tries are honest refusals of things the builder left off the map (a drink in hand, a ball, coffee and
sugar, a bathroom, soda, a window, a cup, a water jug), plus the hospital TV, which has no "turn down" use yet. The
first run of breakfast and restaurant was cut by the computer sleeping; both were run again on the same commit.

Freedom, 9 failures:
- 4 test fixes: the test maps' fridges hold only beer and water since the fridge became its own kind.
- 1 already open: "Write on the whiteboard" refused (the planner asks for a new use).
- 3 new, unchecked: Dana handed a coffee that doesn't exist; Beth agrees to come and stays; the writer makes a
  wooden spoon that isn't a real kind (the TV sequence).
- 1 believable: asked for two beers, one for Priya, Marcus handed both to the player (test counts the wrong thing).

Problems added to docs/PROBLEMS.md: the freedom fridges, Dana's coffee, Beth staying, the writer's wooden spoon.
