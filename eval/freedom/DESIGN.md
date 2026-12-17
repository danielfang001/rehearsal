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
cd backend && uv run pytest ../eval/freedom -q                  # every test once (59 tests, about 15 s each)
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
  `g.wait(minutes)`, `g.ask(words, minutes=3)` (say, then wait: for asking someone else to do something).
  `do` writes the scenes after it in summary (no beats); `say`, `wait` and `ask` write them line by line, so the
  planner turns each character's actions into steps. Tests of what others do must use those. You can also change `g.w` (the World) before acting, e.g. empty a bowl.
- Looking: `holds`, `held`, `inside` (a container), `area`, `seat`, `apart` (tiles between two people),
  `state` (an object's state), `minutes`, `heard(who, words)` ("clear", "partial", "saw" or ""), `snapshot()`
  (every object's place, holder, state and condition, to check nothing changed).
- Check the world, not the words: "Dad holds a beer", not "the log says you gave him one". A line that says
  something happened when the world didn't change is the kind of failure these tests are for.
- Put the failure in plain words in the assert message, with what the world shows instead.

## The maps

Our own, in `scenarios/`, in the layout format (rooms in rows, doors, furniture by room and place; see "Layouts" in
docs/MECHANISMS.md).

**Make a new map with the builder, then change it by hand.** Describe the place to the game's builder agent
(the way eval/replay runs it, `_builder` in `eval/replay/stages.py`), save its scenario here, then edit what the
tests rely on: ids (`door_dana`, `fruit_bowl`), labels, people's names, an object a test needs. Don't write the
file from scratch: hand-written maps miss things the builder always adds (landmarks), and the bugs they hit may
not be ones a player would. The four maps below were hand-written before this rule; rebuild them with the
builder when they next change.

A test names a map with `play("office")`; a name not found here falls back to the game's own scenarios (`thanksgiving`, `roommates`).

| Map | Situation | What's in it |
|---|---|---|
| `office` | asking Dana for a raise | open office with desks, Dana's office (door shut), kitchen with coffee counter, fridge, sink, fruit bowl, bin; meeting room with whiteboard; hallway, sidewalk |
| `studio` | telling Alex about Berlin, with Tom over | one room with bed, sofa, TV, kitchen (fridge, stove, sink), desk; bathroom (toilet, sink); balcony; stairwell |
| `bar` | telling Nora you can't be her maid of honour | bar, beer cooler, four tables, TV on; restroom (toilet, sink); patio with bench and bin; street |
| `hospital` | visiting Grandpa after his fall | Grandpa's room (bed, visitor's chair, TV, sink, his phone), nurses' station (fridge), waiting room (chairs, fruit bowl), hallway, parking lot with your car |

Print one as text: `cd backend && uv run python -m rehearsal.layout ../eval/freedom/scenarios/office.json`.

## Our own kinds

`catalog/kinds.json` adds what the game's catalog doesn't have yet: fridge (holds sodas and sandwiches), soda,
sandwich, stove (off/on), sink (wash hands, fill a glass of water), glass of water, toilet, phone, car keys, and
what's left after (empty can, empty glass). The harness points `REHEARSAL_CATALOG_MINE` at this folder, so the
tests never read or change your own `catalog/mine`.

## The files

- `test_objects.py`, `test_moving.py`, `test_privacy.py`, `test_refusals.py`: on Thanksgiving and the roommates flat
- `test_office.py`, `test_studio.py`, `test_bar.py`, `test_hospital.py`: one per map above
- `test_others.py`: what other characters do when asked (Dad turns off the TV, Marcus fetches two beers), and
  one thing no use covers (juggling) that must change nothing. A character may refuse: read the record before
  calling a failure a bug. Each record lists every character's beat with its use, or its problem, and any beat or
  errand the planner refused (from the gap log, which the harness sends to runs/gaps).

When a test fails, the cause goes in docs/PROBLEMS.md like any problem found in play: the map is missing the
thing, the game can't do it, or it pretended to.

## Sequences

`sequences.py` holds short stories played step by step, checking after each step that the change is real for the
rest of the game, not just for one object. Turn the TV on: Dad hears it. Pour water on it: it's broken, and Dad
stops hearing it. Ask Dad: what he says agrees with what the engine says he hears.

Each step is an action (`do`, the player's action, run by whatever makes actions real), something said (`ask`,
then the people there get a turn to answer or act), or both. Then:
- checks on the world that the engine decides: did it happen (`happened`), and is it consistent (`consistent`);
- if the step names a person (`probe`), their answer to `ask` is checked by a model against what the engine says
  they perceive (`perception.perceive`), not against the story;
- after every step: every state set is one its kind knows (some use, reaction or rule can read it), and every new
  object is a real kind.

The same sequences run in `test_sequences.py` (today's game) and in `eval/lab/sequences_lab.py` (each lab arm: only
the player's actions go through the arm; everyone else, and every question, go through the real game).
`test_sequences.py` fails on `consistent` checks and answers against perception, and only records `happened`
ones: an honest "no use does this yet" is today's game working as built (doing it is docs/FREEDOM.md layer 2).

Known gap: the drawer (`drawer.py`), which makes a real kind for a new thing taken out ("a pen" from the desk),
runs only from the server (`server.py`), not from these harnesses. So a thing brought out shows as "not a real
kind" and fails the consistency check: the "note" sequence fails on it.
