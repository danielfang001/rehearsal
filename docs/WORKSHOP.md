# The workshop: objects and tiles as data

Status: steps 1 to 6 done (the catalog, drawing from it, uses, states that change behaviour with doors in the
catalog, the hold, drop, give, state, add and remove effects, floors as tile kinds, cover, take_along and
noise, and the builder's make_object, make_tile and see_object). How the game works today: [MECHANISMS.md](MECHANISMS.md).

## The problem

What each object is and does is spread through the code:

- `world_map.py` lists which kinds block walking (`BLOCKING`), which you can sit on (`SEATS`) and which you can
  see through (`SEE_THROUGH`).
- `room.ts` has drawing code for each of 17 kinds (sofa, bed, tree, car...).
- `actions.py` builds the right-click menu by hand. A counter labelled "Coffee" gets "Make yourself a coffee"
  because the code checks for that exact label.
- Using something changes nothing. "Fills a glass at the fridge" is a line in the log: nobody holds a glass, and
  the fridge is the same afterwards.

So adding a lawn mower means editing Python and TypeScript, and mowing the lawn can't change the grass.

## The idea

1. Every object kind and tile kind is an entry in a **catalog** (data): how it looks, whether it blocks walking
   or sight, its states, and its **uses**.
2. A use is a list of **effects**. Effects come from a small, fixed set of building blocks that the engine
   runs. The engine never knows what a "mower" is; it knows "take this object along", "change the tile under
   you" and so on.
3. The **workshop** is the builder writing catalog entries when you ask for something new ("add a lawn mower").
   If your request needs a building block that doesn't exist yet, that's a code change (self-evolution, TODO.md),
   made once, and then any entry can use it.

## The building blocks

Each effect is one of these. The first group is what the game already does, the rest is new.

Already exists (moved into data):

| Effect | What it does | Example |
|---|---|---|
| `go` | walk to the object: in front, beside, or onto it | go to the fridge |
| `sit` | end on the object, seated | sit on the sofa |
| `wait` | take some minutes | 3 minutes to make coffee |
| `door` | open or close (doors only, for now) | close the meeting room door |

New:

| Effect | What it does | Example |
|---|---|---|
| `hold` | the person now holds an item (a name, not an object on the map) | holding a coffee |
| `drop` | they stop holding it, optionally leaving an object behind | put the mug on the desk |
| `give` | hand what they hold to someone nearby | give Priya the coffee |
| `state` | set an object's state; each state can have its own look | fridge "open", mower "running" |
| `take_along` | the object moves with the person until they put it down | push the lawn cart |
| `cover` | walk over every tile of an area (or a set of tiles), one by one | mow the whole front lawn |
| `tile` | change tiles: the one under you, the ones you cover, or an area | long grass -> cut grass |
| `add` / `remove` | put an object on the map or take one away | plant a tree; finish a drink |
| `noise` | the use makes noise for its duration: people nearby hear it, and it covers quiet talk | the mower is loud |

### States that change behaviour, and objects in walls

A state can change how the object behaves, not only how it looks: each state may set `solid`, `see_through` and
`blocks_sound`. And `in_wall: true` means the object takes the place of wall tiles; all of its tiles count, not
only its corner. With these, a door is an ordinary entry:

```json
"double door": {
  "size": [2, 1], "in_wall": true, "states": ["closed", "open"],
  "state_rules": {
    "open":   { "solid": false, "blocks_sound": false },
    "closed": { "solid": true,  "blocks_sound": true }
  },
  "uses": [{ "label": "Open", "if_state": "closed", "effects": [{ "state": "open" }] }]
}
```

Other uses of the same two ideas: a garage door (4 tiles), a garden gate, a sliding glass door (see-through when
closed), a curtain (closed: blocks sight, not sound), a window you can open (lets sound through). Today about 15
places treat a door as one tile at its corner; step 3 turns them into "every tile of the object, by its current
state", and today's door becomes the first entry of this kind.

Effects can carry a condition: `"if": "holding a coffee"`, `"if_state": "closed"`, `"if_tile": "long grass"`.
A use whose condition isn't met doesn't show in the menu.

These cover the two test cases: a lawn cart (`take_along`, `state` "full", `sit`) and a mower (`take_along`,
`cover`, `tile`, `noise`). Things no block covers (water that spreads, a car you can drive down the street) wait
for a new block.

## What an entry looks like

```json
{
  "objects": {
    "lawn mower": {
      "size": [1, 1],
      "solid": true,
      "see_through": true,
      "states": ["off", "running"],
      "look": {
        "off":     [{ "rect": [0.2, 0.3, 0.6, 0.5], "color": "#b8423b" }, { "circle": [0.5, 0.55, 0.15], "color": "#333" }],
        "running": [{ "rect": [0.2, 0.3, 0.6, 0.5], "color": "#d9534f" }, { "circle": [0.5, 0.55, 0.15], "color": "#333" }]
      },
      "uses": [
        {
          "label": "Mow the lawn",
          "say": "mows the lawn",
          "effects": [
            { "take_along": true },
            { "state": "running" },
            { "noise": "loud" },
            { "cover": "area", "minutes_per_tile": 0.2,
              "each_tile": [{ "tile": "under", "from": "long grass", "to": "cut grass" }] },
            { "state": "off" }
          ]
        }
      ]
    },
    "fridge": {
      "size": [1, 1],
      "solid": true,
      "look": [{ "rrect": [4, 2, 40, 44], "r": 3, "fill": "#e8ecef", "stroke": "#9aa3ab", "width": 2 }],
      "uses": [
        { "label": "Get a drink", "say": "gets a drink from the fridge",
          "effects": [{ "go": "front" }, { "wait": 1 }, { "hold": "a cold drink" }] }
      ]
    }
  },
  "tiles": {
    "long grass": { "look": { "color": "#4f7a3a", "pattern": "tufts" }, "walk": "slow" },
    "cut grass":  { "look": { "color": "#6a9a4a", "pattern": "stripes" } }
  }
}
```

A look is a list of shapes, or one list per state (`{"on": [...], "off": [...]}`). Each shape is one of:

- `rect` or `rrect` (rounded, corner radius `r`): [left, top, width, height]
- `ellipse`: [centre x, centre y, width, height]
- `circle`: [centre x, centre y, radius]
- `line`: [x1, y1, x2, y2]

with `fill`, `stroke`, `width` and `alpha`. Numbers are pixels on the object's tiles, at 48 pixels a tile. A
number can be a formula, so one look fits any size: `"w-4"`. A formula has numbers, `+ - * / %`, brackets and
`floor()`, and these names: `w` and `h` (the object's size in pixels), `fw` and `fh` (its size in tiles), `T`
(pixels a tile) and `i` (which copy, from 0). The catalog rejects any other name. Two pieces of code read
formulas and must agree: `web/src/catalog.ts` for the map and `backend/src/rehearsal/picture.py` for the
builder's pictures (the drawing check in docs/PLAYTHROUGH.md compares them).

- `fill: "floor"` paints with the colour of the floor the object stands on.
- `repeat` (a number or formula) draws the shape that many times, with `i` counting up; `colors` gives each
  copy its own colour.
- `when` draws the shape only for some objects of the kind: by `label`, `label_ends` or `label_not`, by `wide`
  (wider than deep, or not), or by `wall` (`flat` or `upright`).

## Where the catalog lives

- **Built-in:** `backend/catalog/base.json`, in git: today's 17 kinds and tiles, turned into entries.
- **Yours:** `backend/catalog/mine/*.json`, git-ignored like your scenarios, written by the workshop.
- A scenario saves the entries it uses inside itself, so it still loads if the catalog changes or an entry is
  deleted. When it loads, an entry saved in it is added only if the catalog has no entry by that name: the
  catalog's own always wins.

## What changes in the game

| Part | Today | With the catalog |
|---|---|---|
| Map drawing (`room.ts`) | one block of code per kind | draws any entry from its shapes, by state |
| Walking and sight (`world_map.py`) | fixed lists of kinds | read `solid`, `see_through`, `seat` from the entry |
| Right-click menu (`actions.py`) | hand-written per kind | one item per use whose condition is met |
| Your actions (`PlanStep`) | free text plus a place | a step can name an object and a use: `use: "mower:Mow the lawn"` |
| Other people (scene prompt) | only furniture names | each object's uses and current state; what everyone holds |
| Scene output (`Beat`) | `action` is free text | a beat can also name an object and a use, and the engine runs its effects |
| World state | furniture with a `state` for doors | any object's state, tiles that change, what each person holds |
| Hearing (`perception.py`) | distance and walls | plus noise from objects in use |

The free-text `action` stays. Not everything needs a use ("rubs the back of the neck"). Uses are for things that
change the world.

## How Claude sees it

People must react to a changed world, so the scene prompt gets lines like:

- `objects: fridge (uses: get a drink); lawn mower (off; uses: mow the lawn)`
- `the front lawn: half mowed (14 of 30 tiles cut grass)`
- `Sam is holding: a cold drink`

And the rules say: when someone uses an object in a way that changes something, name the object and use in the
beat (`use`), so the change really happens.

## The workshop (the builder side)

A new builder tool, `make_object` (and `make_tile`): the builder writes an entry, the server checks it, and it
is saved to `catalog/mine/`. The check:

- every effect is a known building block with valid fields
- states named in `state` effects exist in `states`
- tiles named in `tile` effects exist (or are made in the same call)
- the look draws without errors (the builder sees a picture of it, like it sees the map)

If the user asks for something the blocks can't do, the builder says so plainly ("the game can't make water
spread yet") instead of faking it with text.

### The builder's gap log

Whenever the builder hits something the game doesn't let it do, or that gets in its way, it reports it with a
tool, `report_gap`, and keeps going with what it can do. This applies to the whole builder, not only objects:

- a missing building block ("no way to make water spread")
- a tool that doesn't do what it needs ("set_person can't give someone a limp")
- a tool that's awkward or confusing ("had to place 40 fence tiles one by one")
- a check that rejects something reasonable

Each report is one JSON line appended to `backend/gaps/gaps.jsonl` (another folder: set `REHEARSAL_GAPS`) (git-ignored: it quotes your requests):
the time, the scenario, what you asked for, what blocked it, what the builder did instead, and how much it
mattered ("blocked" or "worked around"), marked `"kind": "reported"`. The builder also tells you in its reply.
Its rule is to report every problem it would mention to you, including ones it worked around, before it
writes the reply.

The log also gets a line for every builder tool call that fails (`"kind": "tool error"`: the tool, its
arguments and the error), without the builder deciding anything. Your own edits by hand aren't logged. A
model can skip a rule; these lines catch what it hits anyway. Many are slips it fixes on the next try (a
circle with 4 numbers); the same error again and again means a tool or its description needs fixing.

A report can include a proposed fix, and the fix must be **general**: a building block or tool change that
would serve many requests, not a patch for this one. It has to come with at least two other examples where the
same fix would help, besides the one that blocked it. For example:

- Bad: "add a `mow_lawn` effect."
- Good: "add a `cover` effect: walk over every tile of an area, running effects on each tile. Here: mowing the
  lawn. Also: vacuuming a room, painting a wall section, raking leaves, searching a room for lost keys."

If the builder can't think of two other uses, it reports the gap without a fix. A one-off fix would fill the
game with special cases, which is the problem this design removes.

The log is the to-do list for new building blocks and tool fixes: read it now and then, fix the most common
gaps, and say in the log entry's scenario when a gap is fixed. Later, self-evolution can read the same log.

## Build order

1. **Catalog and drawing.** (Done.) `backend/catalog/base.json` holds the 17 kinds; `catalog.py` loads and checks
   it, and walking, sight, seats, other names, default sizes, the builder's text map and picture read it. The
   browser gets it from `GET /api/catalog` and draws every object from its shapes (`web/src/catalog.ts`); the
   builder palette comes from it too. Compared pixel by pixel with the old drawing on all four built-in maps, the
   only change is a few edge pixels of the plants' circles. Doors are still drawn by code (they open and close),
   and tiles aren't in the catalog yet (step 4). Looks use formulas (`"w-4"`) and conditions (`label`, `wide`) so
   the old drawings could be copied exactly; simple new objects don't need them.
2. **Uses with today's blocks.** (Done.) Each kind has `uses` made of `go` (here, onto a seat, or to a person),
   `wait` and `door`; `uses.py` works out which apply now (by label, shape and state) and what they mean. The
   right-click menu is built from them; the old hand-written menu is gone, and all 184 object menus in the four
   built-in scenarios came out exactly as before. Action steps and scene beats can name a use
   (`"door_patio:Close {the}"`), and the engine fills in where to go and the door. The planner and scene prompts
   list each object's uses. With real Claude, the planner named a use for every step of "close my door, sit on
   the couch, turn on the TV", and Sam's beats named the patio door and the sofa, and both really happened.
   `door` is a catalog kind now for its uses, but still drawn and placed by code (step 3).
3. **State and holding.** `hold`, `drop`, `give`, `state`, `add`, `remove`; the prompt shows states and what
   people hold. States that change behaviour and `in_wall`, with doors moved into the catalog (and a double door
   as the test). **First half done:** `state_rules`, `in_wall`, looks per state (with `wall: flat/upright` and the
   fill `"floor"`), and helpers in `catalog.py` (`tiles`, `in_wall`, `rule`, `doorways`) that walking, sight,
   hearing, the builder and the layout use instead of "a door is one tile at its corner". `add_door` takes a
   `kind`, so the builder can place a `double door`. The four built-in maps still match the old drawing, doors
   included. **Second half done:** the effects `state`, `hold`, `drop` (`"*"` = what you hold), `give`, `add`
   and `remove`; `if_holding` on a use, with `{held}` in its label; `Character.holding`, which people nearby
   see; uses done for someone are named `<object id>:<use>@<person id>`. The TV now has on and off states,
   coffee ends up in someone's hands, and a bin takes what you throw away. A use can have several walks: its effects are
   cut at each `go`, and each part is one step (`<ref>#1`, `<ref>#2`), with `say` as a list, one line per part.
   "Make a coffee for Priya" walks to the counter, then to Priya.
4. **Moving things and changing tiles.** `take_along`, `cover`, `tile`, `noise`. **First part done:** floor
   kinds are in the catalog's `tiles` (colour, and `stripe` for every other row); a map's tile names a kind, or
   for older maps gives a colour that matches one, and "" is grass. The `tile` effect (`{"to": "cut grass",
   "only": "grass"}`) changes the floor under the person, and the change is saved with the map. **Second part
   done:** `take_along: true` makes the object follow its person one tile behind on every walk (`false` lets
   go); `cover` (`radius`, `minutes_per_tile`, `each_tile`) walks every free tile of the same floor near them,
   row by row. On the map, a changed floor is repainted when someone walks onto it, and a pushed object
   follows them step by step. **Third part done:** a `noise` effect (`{"sound": "a lawn mower roaring",
   "reach": 12}`) is a sound in the log, heard by everyone within reach (half as far through walls). A state
   can make noise too (`state_rules.on.noise`: the TV playing): people within reach are told they hear it,
   and talk near it carries less far.
5. **The workshop tool.** (Done.) `make_object` and `make_tile` check an entry (known building blocks, states
   and floors that exist, a look that draws), save it to `backend/catalog/mine/<name>.json` (git-ignored) and add
   it at once; built-in names can't be replaced. `see_object` shows the builder a picture of each state, drawn
   from the look in Python (`picture.object_png`). A scenario saved from the builder keeps a copy of the entries
   it uses (`"catalog"` in its file), so it loads even without those files. The builder screen fetches the
   catalog again when it changes.
6. **Test with real requests.** (Done.) With the real builder, on roommates: "add a lawn mower and let me mow
   the lawn" made the mower in 20 seconds, using the built-in cut grass. Mowing through the game cut 47-49
   tiles, which stayed cut the next turn. "Add a lawn cart I can push, and load the clippings into it" made a cart
   (push, let go, load when holding clippings, empty) and remade the mower to leave you holding clippings; all
   four steps worked in play. What it found, now fixed: short colours like `#222` were read differently by the
   browser and Python (they're spelled out now, and a drawing check guards it, docs/PLAYTHROUGH.md); "Push" and
   "Let go" showed at once (new use condition `if_carried`); the builder couldn't read an entry it made
   (`show_entry`); new kinds showed as "?" on the text map (each kind gets a free letter). Then: the
   builder described problems in its reply instead of calling `report_gap`. Fixed after: the report_gap rule
   now covers anything it worked around, and failed tool calls are logged by themselves. Rerun, the same two
   requests logged 2 tool errors and 1 report (a cart can't fill by how much grass was cut).

## Open questions

- Can a held item be put down as a real object (a mug on the desk), or are held items only names at first?
  Proposed: names first; `drop` can `add` an object if the entry says so.
- Should people use objects on their own (habits, "today")? That's the "characters acting like real people"
  item; with uses in data, the scene prompt can offer them.
- How big can the catalog get before the prompt is too long? Proposed: list only objects within sight.
