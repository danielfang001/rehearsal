# Object categories

**Categories exist first to give kinds shared attributes, and second to sort them.** A category says what every
kind in it is, can do and must declare: everything consumable can be finished and must have a use that
finishes it; everything under food is carried. Browsing in the Objects tab comes from the same tree,
but a category with nothing to share is only a shelf: add one when there's something its kinds have in common.

The list is in `backend/catalog/base.json` under `categories`.

## The tree

A category is a path of any depth: `consumable`, `consumable/drink`, `consumable/drink/alcohol`. Each level
passes its defaults and requirements down; a parent must exist before its children.

```
consumable                    gives: consumable          requires: finish (a use that finishes it)
├─ food                       gives: carried, on tables
│  └─ fruit, baked, meals, snacks
├─ drink                      gives: carried, on tables
│  └─ alcohol, hot, soft
└─ smoking                    gives: carried, on tables
```

## A kind's categories

- **Home** (`category`): the most specific that fits ("consumable/food/fruit", not "consumable"). Where it sits
  in the tree, and it wins when two categories give the same field.
- **Also** (`also`): more categories it takes attributes from. A candle's home is `lighting`, and it's also
  `consumable`, so it must have a use that finishes it ("Let it burn down"). It shows in the Objects tab under each.
- Order, weakest to strongest (`catalog.chain`): the extra categories (the first listed strongest), then the home
  from the top down, then the kind's own fields. The kind always wins: a fake apple can say `portable: false`.

## Defaults and requirements

- `defaults`: fields every kind in the category gets unless it says otherwise. A croissant with just its category,
  look and Eat use is carried and stands on tables (from food), and is consumable (from consumable).
- Uses are all or nothing: a kind with any uses of its own keeps only those (a seat's own uses replace seating's
  "Sit on").
- `requires`: what every kind in the category must write itself; no default can stand in. `consumable` requires
  `finish`: one of the kind's own uses must finish it (see Finishing). That's why food and drink give no default
  Eat or Drink: what's left is each kind's to say. The catalog itself requires `category` and `look` of every kind
  (`requires` at the top of `base.json`).
- `catalog.missing(kind)` lists what a kind lacks. Saving (`check_entry`) refuses it, with the same message for the
  builder and the drawer. Built-in kinds must pass when the catalog loads. A kind of yours made before a
  requirement loads with a warning and shows under "Missing something" in the Objects tab.
- What's saved is the kind as written; defaults are filled in when it's loaded.

| Category | Gives | Requires |
|---|---|---|
| consumable | consumable | a use that finishes it |
| consumable/food, consumable/drink, consumable/smoking | carried, stands on tables | |
| trash, personal, tools/kitchen, electronics/devices | carried, stands on tables | |
| furniture/seating | a seat, Sit on | |
| furniture/surfaces | solid, a surface | |
| furniture/beds | solid | |
| structure/walls | solid, blocks sound | |

## Finishing

**Which uses finish a thing, and what each leaves, is its author's choice, written on the use.** A use finishes
it only if its effects have `finish`, whose value is what's left: `{"finish": "empty bottle"}`, or
`{"finish": ""}` for nothing. Drink, Eat, Smoke finish; "Roll it on the floor" doesn't. Different uses can leave
different things: an apple's "Eat" leaves a core, "Eat it whole" leaves nothing. The kind itself says nothing
about finishing beyond being consumable.

```json
"beer": { "category": "consumable/drink/alcohol", "uses": [
  {"label": "Drink {the}",              "effects": [{"wait": 3}, {"finish": "empty bottle"}]},
  {"label": "Roll {the} on the floor",  "effects": [{"wait": 0.1}]} ] }
```

- Only a consumable can have a finishing use (the catalog refuses one on a sofa), and a consumable must have one
  of its own. The leftover must be a kind already in the catalog.
- `gone` is different: it takes a thing away without finishing it.
- Finished, a thing becomes what the use leaves, or goes if it leaves nothing (`things.finish`). What's left is a
  new kind in its own categories: an empty bottle is trash, not consumable, so it can't be finished again.
- Scenes, errands and the player finish things through those uses; the uses they're shown say "(finishes it,
  leaves empty bottle)". A scene that only writes the condition "gone" gets the kind's first finishing use;
  something with none isn't changed.
- Partly used stays in words ("a few sips taken").
- A thing not drawn yet (a stand-in) just goes.
- Older entries are read the new way; their files stay as they are. `leaves` on the kind with `{"finish": true}`
  on a use, or older still `{"gone": true}` on a consumable's use, become `{"finish": "<what it leaves>"}`.

## What other games do, and what we take

- **RimWorld** keeps a tree of categories (foods, then meals and raw food); its storage filters tick whole
  branches. Its things also carry "comps", parts that give shared behaviour across the tree: our `also`.
- **The Sims (1 to 3)** sorted Buy mode by function (seating, surfaces, appliances), not by room. We sort by what a
  thing is, not where it usually stands.
- **Cataclysm: DDA** gives each category its own data apart from what the item does. Its catch-all OTHER hid
  items, so players asked for a warning whenever something landed there: our gap log.
- **Project Zomboid**: mods that add finer categories are among its most used. The list must be easy to grow.

## Who picks

- Built-in kinds: written in `base.json`.
- The builder's `make_object` and the in-play drawer (`drawer.py`) must give a home category, any extra ones, and
  what their categories require (a consumable's finishing use, with its leftover). A missing or made-up one is refused, never quietly made "other".
- **other** is for what fits nothing. It also needs `new_category`, the category it would need ("musical
  instruments"), which goes into the gap log (kind "uncategorized", `wanted`). Several asking for the same thing
  is the next category to add.

## Changing the list (add, rename, merge, split)

The list is the `categories` section of `base.json`: each key is a path with a `label`, optional `desc`,
`defaults` and `requires`. Code reads it from there (`catalog.CATEGORIES`); the Objects tab, the builder's
instructions and the drawer's prompt list it on their own.

- **Add:** add a line (its parent must exist). Give it something to share; otherwise it's only a shelf.
- **Move or rename** (food became consumable/food): add the new paths, move the built-in kinds in `base.json`,
  and add the old path to `moved` (`{"food": "consumable/food"}`). Everything still naming the old path (your own
  entries in `catalog/mine/`, the Objects tab's moves, the builder or drawer naming it) is read as the new one, paths
  under it too (`catalog.current`). No private file needs editing.
- **Split:** add the new ones, then move the kinds (`base.json`, or the Objects tab's dropdown).
- **After any change:** run the backend tests, and compare every built-in kind before and after if defaults or
  requirements changed.

## Next

1. Storage that holds categories (a fridge holds consumable/food and consumable/drink), as RimWorld's stockpiles do.
2. Floors and walls as kinds with categories (docs/SENSES.md, TODO.md).
