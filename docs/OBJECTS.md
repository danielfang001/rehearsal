# Everything is an object, including what's in your hands (design)

Status: steps 1-5 built (objects in hands, conditions, free uses, new effects, containers, the model's side,
the builder, the check). How it works now: docs/MECHANISMS.md
section 16. Things in hands are drawn at people's sides on the map: the first in the right hand, the second in the left. `door` on lines and steps stays for now.

## The problem

Objects on the map are real: a dishwasher has states, a menu of uses, and its uses change the world. Things in
someone's hands are only text: `holding: ["a piece of fruit"]`. Text has no uses, so every new way to change it
needed its own field on a scene line or a Do step:

| Field | Why it was added |
|-------|------------------|
| `door` | opening and closing doors |
| `give` | handing the apple to Grandma |
| `done_with` | Grandma finished her fruit and kept holding it |

The next ones would be pouring, breaking, charging, filling. Each costs a new field, new prompt rules and new
engine code, and each is found only when someone notices it go wrong.

## The idea

There is one kind of thing: an **object**. A fruit bowl, an apple, a mug, a door and a lawn mower are all objects
with a kind in the catalog, states and uses. What changes between them is only **where** they are:

| Where | Example | Stored as |
|-------|---------|-----------|
| on the floor | a sofa, a cart | `x`, `y` (today) |
| on a surface | the bowl on the kitchen table | `x`, `y` of the table (today's `on_top`) |
| inside another object | three apples in the bowl, a mug in the dishwasher | `in: "bowl1"` |
| in someone's hands | Grandma's apple | `held_by: "grandma"` |

`Character.holding` stops being stored. It's worked out from the objects with `held_by` that person, and still
shows as "holding an apple" in prompts and on the cards. It carries the thing's state and condition ("a beer (half
full)"): the person knows it, and so does anyone who sees them.

A scene line or a Do step then needs only two things to change the world: where they go (`move_to`) and what
they use (`use`). Everything else is a use of some object:

| Today | Becomes |
|-------|---------|
| `door: "door_jordan:open"` | `use: "door_jordan:Open {the}"` |
| `give: "the apple@grandma"` | `use: "apple_2:Give {the} to {name}@grandma"` |
| `done_with: "the fruit"` | `use: "apple_2:Eat {the}"`, or `condition: {"apple_2": "gone"}` |
| "puts the mug down" (no way today) | `use: "mug_1:Put {the} down"` |

A new verb is then a catalog entry (a use on a kind), which the builder can already write, and not new code.

## Example: the fruit bowl

When the builder makes a fruit bowl, it also makes what's in it:

```
apple:  small, portable. Uses: Eat {the} (it's gone, leaves an apple core).
orange: small, portable. Uses: Peel {the} (state peeled), Eat {the} (if peeled; leaves peel).
banana: small, portable. Uses: Eat {the} (leaves a banana peel).
fruit bowl: on_top. contains: {apple: 3, orange: 2, banana: 2}.
```

Placing the bowl puts 7 real objects in it (`apple_1` … `banana_2`, each `in: bowl1`). Then:

1. Grandma right-clicks the bowl: "Take an apple", "Take an orange", "Take a banana". Taking one moves `apple_1`
   into her hands (`held_by: grandma`). The bowl now holds 6. When the last apple is taken, "Take an apple" goes
   away.
2. She now holds `apple_1`. Its menu (and the scene's list of uses for her) has "Eat the apple", "Put the apple
   down", "Give the apple to {name}", "Throw the apple away".
3. A scene line "finishes the fruit" picks `apple_1:Eat {the}`. The apple is gone; an apple core is in her hand.
   She can throw the core in the bin, or put it down on the table, where you'll see it.

Nothing about eating is special in the engine. "Eat" is just a use on the apple kind.

## Condition: free words on any object

States like "running" or "closed" are for what the game itself acts on: a running dishwasher hums and finishes
after 60 minutes; a closed door blocks sight. Most changes don't need that. An object also has a
**condition** (`condition`): a few free words about how it is, written by the model and only remembered and shown by the game:

```
Grandma takes a bite.            apple_1 condition: "one bite taken"
...two scenes later...           apple_1 condition: "half-eaten"
She finishes it.                 apple_1 condition: "gone"   (its first finishing use: Eat, which leaves an apple core)
```

- A scene line or Do step changes it with one general field, `condition: {"apple_1": "half-eaten"}`. "gone" takes the
  object away. This one field covers every change to every object: a mug "gone cold", a letter "crumpled", a cake
  "missing two slices", a vase "cracked".
- It's shown wherever the object is: "Grandma holds an apple (half-eaten)" in prompts, on her card, in the
  object's hover text. Someone who comes in later sees the half-eaten apple on the table.
- It replaces `done_with`. Only a plan step sets it, never a use: a use is a change the game acts on, a condition
  is one it only shows. Drinking half a beer is "act" with `conditions: {"beer_1": "half drunk"}`, no use.
- When a rule later needs it ("Reheat {the}" only when "cold"), the writer adds the state, and objects whose
  condition means it ("gone cold") are moved into the state by a small model (`writer.move_conditions`).
- When the game does need to act on something, that's a state with rules, in the catalog, as now.

## Uses every portable thing gets for free

A kind marked `portable` gets these without writing them:

- **Take {the}**: from the floor, a surface or a container, into your hands (you walk there).
- **Put {the} down**: onto the nearest surface beside you, or the floor.
- **Give {the} to {name}**: one per person within 2 tiles; it goes into their hands.
- **Throw {the} away**: into a bin within reach (you walk there); the bin holds it. Without a bin, put it down.
- **Put {the} in <container>**: one for each container here but bins (the beer back in the cooler, an apple in
  the bowl); you walk there and it goes inside.
- **Put {the} in {container}**: into a container beside you that takes this kind (the mug into the dishwasher).

Kinds add their own: Eat, Drink, Peel, Read, Light, Charge.

Hands: two things at most. Taking a third puts the oldest down first (`things._free_hand`).

Who can use what: a thing in someone's hands has uses only for the person holding it. A thing inside a
container has no uses of its own; people get it out with the container's "Take X from {the}" (`uses.uses_of`).

## New building blocks (effects)

| Effect | Does |
|--------|------|
| `take` | the object goes into the person's hands |
| `put` | the object goes onto a surface or the floor beside them |
| `put_in: <kind or id>` | the object goes into a container |
| `hand_to: person` | the object goes into another person's hands |
| `gone` | the object is taken away (not finished) |
| `finish` | this use finishes it, and what's left: `"empty bottle"`, or `""` for nothing (its author's choice; consumables only; docs/CATEGORIES.md) |
| `becomes: <kind>` | the object turns into another kind where it is (apple → apple core; a full mug → an empty mug; a vase → broken vase) |
| `make: <kind>` | a new object of that kind, into the person's hands (the coffee machine makes a coffee) |

`hold`, `drop` and `give` (text) go away. `add` (a new object beside this one) stays.

Two kinds of source:
- **Containers with real things** (the fruit bowl, a fridge with 4 beers): finite. Empty is empty, and someone may
  notice the last beer is gone.
- **Makers** (the coffee machine, a tap): `make` a new object each time.

A use can need something in hand by kind, name or category: `if_holding: "lighter"` (any lighter in their hands),
`"consumable/drink"` (any drink). It's matched on the object held, not its name in words (`uses.held_thing`).

A block acts on the object the use is on, or with `on_held: true` on that thing in hand. "Pour {held} on {the}" on
the TV: `state: wet` (the TV), then `finish: ""` with `on_held` (the drink is used up).

## The model's side

The scene prompt and the Do planner already get a list of OBJECT USES near each person. That list adds what each
person holds, by id:

```
Grandma holds apple_1: Eat the apple · Put the apple down · Give the apple to <name> · Throw the apple away
```

The line picks one with `use`. The fields `door`, `give` and `done_with` are removed from lines and Do steps; `condition` is added.

## Catching what still slips through

Even with uses, the model may write "finishes the fruit" and forget the use. After each scene, a cheap check
reads the lines next to what changed ("Grandma: finishes the fruit. Changed: nothing about her apple") and
lists mismatches. Each goes in the gap log automatically, like the leak check does for what people couldn't
know, and the line is fixed by applying the use it names when that's clear. You don't have to notice it.

The check runs only when a line names something someone holds or uses, or an action handles something ("holds
up", "takes a bite", "pulls out"). Scenes with neither cost nothing.

## Things people bring out

A scene can't make an object from nothing, but people produce small things all the time: Leo "whips a dinner
roll behind his back" when nobody was holding a roll. A step or beat records that in `brings_out`:
`{what: "a dinner roll", from_where: "the bread basket"}`, and the roll appears in that person's hands, a real
object from then on (eaten, given, put down). It isn't a condition: a condition changes something that exists.

It's checked when the plan is handed in (`actions.plan_problems`): code checks both fields are there, and a model
judges whether this person could really take it out here, from there (`bring_out_problems`): their phone from a
pocket, yes; a dish towel in the backyard, or "a written note" that is really the action itself, no. A no goes
back to the planner with the reason, like any other mistake in a plan.

If the catalog has no such kind, it's drawn as the plain "thing" box at first. In the background
(`backend/src/rehearsal/drawer.py`), one model call, about 3 seconds, is shown the things people already carry in
the catalog. If one is the same thing under another name ("cold beer" is the beer), the new name becomes its
alias. Otherwise it writes a new entry with the builder's make_object rules. The entry is saved to the catalog,
marked `made_in_play`, after its drawing is checked. The game page checks the catalog every few seconds while
someone holds an undrawn thing, and redraws it. From the next turn it's that kind, with its uses, and the next
one anyone brings out is drawn at once. Offline (the mock backend) nothing is drawn.

## The builder

- `make_object` gets `portable` and `contains` (kinds and counts). Making a container, the builder makes the kinds
  that go in it if the catalog doesn't have them (apple, orange, banana), each with a small look and its own uses.
- `look` shows what's in containers and in hands: `bowl1 (fruit bowl): 3 apples, 2 oranges, 2 bananas`.
- change_person `holding` takes kinds ("lighter") and creates the objects in their hands.

## Drawing

- In a hand: the object's look, drawn small at the person's side, and listed on their card as now.
- In a container: the container's look shows how full it is when its kind says how (a bowl draws a few fruit
  shapes while it has any); otherwise just the count in its menu and the inspector.
- On a surface: as today.

## Old saves and scenarios

When a world loads, each text holding ("a coffee") becomes an object: of the catalog kind with that name if
there is one, otherwise a plain `thing` kind with that label, which still gets the free uses (put down, give,
throw away). Old `hold` effects in catalog entries become `make` of the kind with that name. `give` and
`done_with` on old lines are read as the matching uses.

## Build order

1. **Objects can be held and contained**: `held_by` and `in` on objects; `condition` (free words, "gone" removes); `holding` worked out from them; old
   saves converted; the free uses for portable kinds; the new effects; drawing in hands. `give` and `done_with`
   still work, now as uses underneath.
2. **Containers**: `contains` in the catalog, filled when placed; "Take a …" per kind inside; the fruit bowl,
   fridge and bin in base.json.
3. **The model's side**: held things in the OBJECT USES lists; lines and Do steps lose `door`, `give`,
   `done_with`; the prompt rules get shorter.
4. **The builder**: `portable`, `contains`, making the kinds a container needs, `look` showing contents.
5. **The mismatch check** after each scene, into the gap log.

## Open questions

- Decided: eating is gradual through the condition ("one bite taken", "half-eaten", "gone"), not states written for
  each food.
- Two hands, or count by size (a tray takes both hands; a phone and a mug fit)?
- Should liquids be objects of their own (pour coffee from the pot into a mug), or states of a container
  (the mug is "full" or "empty")? States are much simpler; my guess is states.
- Should the check in "Catching what still slips through" run after every scene (one more model call each) or
  only now and then?
