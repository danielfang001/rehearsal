# Freedom

Can the player do what a real person could do in the place? Tests written like pytest, but run on the real
engine with the real model, on our own scenarios.

The backend tests (`backend/tests`) run the engine with `MockDirector`, keyword rules instead of the model, so
they check the rules and never what the model does with them. Freedom tests play the game the way a player
does: the Do box's planner turns the words into a plan, the engine runs it, the model writes the scenes. Then
the test checks the world, not the text: who holds what, where everyone is, which doors are shut, who heard a
line and how well.

## Run

```bash
cd backend && uv run pytest ../eval/freedom -q                  # every test once (about 15 s each)
cd backend && FREEDOM_RUNS=3 uv run pytest ../eval/freedom -q   # each test 3 times: the model varies
cd backend && uv run pytest ../eval/freedom -q -k beer          # only some
```

They're skipped with `REHEARSAL_BACKEND=mock`, so the offline checks never run them. Each test writes what
happened (the plan, every line, who holds what and stands where at the end) to `runs/<time>/<test>.md`, which git
ignores. Read it when a test fails.

## Writing a test

```python
def test_hand_dad_a_beer(play):
    g = play("thanksgiving")                     # a fresh game of a scenario in backend/scenarios
    g.do("get a beer from the cooler out back and bring it to Dad")
    assert g.holds("Dad", "beer"), f"Dad holds {g.held('Dad')}"
```

- Acting: `g.do(words)` (returns the plan; `feasible=False` means the game said no), `g.say(words)`,
  `g.wait(minutes)`. You can also change `g.w` (the World) before acting, e.g. empty a bowl.
- Looking: `holds`, `held`, `inside` (a container), `area`, `seat`, `apart` (tiles between two people),
  `state` (an object's state), `minutes`, `heard(who, words)` ("clear", "partial", "saw" or "").
- Check the world, not the words: "Dad holds a beer", not "the log says you gave him one". A line that says
  something happened when the world didn't change is the kind of failure these tests are for.
- Put the failure in plain words in the assert message, with what the world shows instead.

## The files

- `test_objects.py`: taking, giving, eating, putting back, using (beer, apple, lighter, TV, a drink)
- `test_moving.py`: going places, doors, sitting next to someone, leaving, waiting
- `test_privacy.py`: who hears what (closed doors, another room, a whisper)
- `test_refusals.py`: what a real person couldn't do there; the right answer is no, with nothing made up

When a test fails, the cause goes in docs/PROBLEMS.md like any problem found in play: the map is missing the
thing, the game can't do it, or it pretended to.
