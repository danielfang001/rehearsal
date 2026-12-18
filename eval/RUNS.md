# Eval runs

One row per run of a suite, newest at the bottom. `commit` is the code the run tested (HEAD when it started, with
no uncommitted engine or builder changes). `eval/suggest.py` reads this table to see what changed since each
suite last ran; the release skill adds a row after each run. Run folders are gitignored, so the result column is
the record that lasts.

| date | suite | commit | scope | result | run folder |
|---|---|---|---|---|---|
| 2026-12-16 | freedom | 4abd063 | all tests (roommates, Thanksgiving, office, studio, bar, hospital), 1 run each | 14 of the 27 earlier failures pass; 12 fail, all game causes (PROBLEMS.md) | eval/freedom/runs/2026-12-16_095635 |
| 2026-12-16 | freedom | b4bade8 | test_others.py, 3 runs each | 30/30 after test fixes; 3 bugs to PROBLEMS.md | eval/freedom/runs/2026-12-17_000250 |
| 2026-12-17 | replica | 3a67113 | 10 places | named 223/306, seated 15/19, people's plans 91/93, player tries 39/61 | eval/replica/runs/2026-12-17_084203 |
| 2026-12-17 | replica | 6661ba5 | 10 places | named 307/323, seated 18/18, people's plans 108/109, player tries 40/61 | eval/replica/runs/2026-12-17_102836 |
| 2026-12-17 | replica | cce4f1a | 10 places | named 296/307, seated 18/18, people's plans 112/112, player tries 44/61 | eval/replica/runs/2026-12-17_111043 |
| 2026-12-18 | replica | 40a005a | v0.0.1: 10 places (breakfast, restaurant run again after the computer slept) | named 317/328, seated 19/19, people's plans 176/185, player tries 52/61 | eval/replica/runs/2026-12-18_113940, 2026-12-18_140149 |
| 2026-12-18 | freedom | 40a005a | v0.0.1: all tests, 1 run each | 64/73; 4 test fixes (fridges), 2 open, 2 new unchecked, 1 believable | eval/freedom/runs/2026-12-18_113939 |
