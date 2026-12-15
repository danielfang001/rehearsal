# Object categories

Every kind of object in the catalog sits in one category: the apple in "food/fruit", the sofa in
"furniture/seating", the lighter in "personal". The list is in `backend/catalog/base.json` under `categories`.

## What other games do, and what we take

- **The Sims (1 to 3)** sorted Buy mode "by function" (seating, surfaces, appliances, plumbing, lighting,
  decorative) as well as by room. Players missed it when The Sims 4 sorted mostly by room. We sort by what a
  thing is for, not where it usually stands: a mug is kitchenware whether it's on the desk or in the sink.
- **RimWorld** keeps a tree of categories (foods, then meals and raw food) and its storage filters tick whole
  branches. We use two levels: a top ("food") and a sub-category under it ("food/fruit"). Later, a fridge that
  holds "food" and "drink" can name branches instead of every kind.
- **Cataclysm: DDA** gives each category its own data (a name, a sort order, where it's stored) apart from what
  the item does. Its catch-all OTHER hid items, because a missing category was filled in silently, and players
  asked for a warning whenever something landed there. We keep the category written in every entry, and
  anything saved as "other" goes in the gap log.
- **Project Zomboid** sorts the inventory by display category (food, drink, tools, electronics...), and mods that
  add finer ones are among its most used. The categories should be easy to add to.

## The rules

- One category per kind, the most specific that fits: "food/fruit", not "food".
- A top category can stand alone when it has nothing under it ("plumbing", "containers", "personal").
- **other** is for what fits none of them. It's never a silent default: the builder and the drawer must pick one,
  and every entry saved as "other" adds a line to the gap log (kind "uncategorized"). When a few pile up that
  belong together, add a category for them and move them.
- Leftovers after a use (an apple core, an empty bottle) are "trash", not the category of what they came from.
- A saved entry whose category was since renamed or removed loads as "other", with a warning in the log.

## Who picks

- Built-in kinds: written in `base.json`.
- The builder's `make_object` and the in-play drawer (`drawer.py`) must give a category: a missing one or a
  made-up name is refused, never quietly made "other".
- Choosing "other" also needs `new_category`: the category it would need ("musical instruments"). It goes into
  the gap log entry as `wanted`, so when several ask for the same thing, that's the next category to add.
- Your own older entries (`catalog/mine/`) have none yet, so they show as "other" until sorted in the objects tab.

## Defaults by category

A category can give every kind in it some fields (`defaults` in `base.json`), so a new kind only says what's
different. A croissant written as just `{"category": "food/baked", "look": [...]}` is carried, stands on tables,
and can be eaten.

| Category | Gives |
|---|---|
| food | carried, stands on tables, Eat (it's gone) |
| drink | carried, stands on tables, Drink (it's gone) |
| trash, personal, tools/kitchen, electronics/devices | carried, stands on tables |
| furniture/seating | a seat, Sit on |
| furniture/surfaces | solid, a surface |
| furniture/beds | solid |
| structure/walls | solid, blocks sound |

The rules (`catalog.resolve`):
- The top category's defaults, then the sub-category's, then the kind's own fields. The kind always wins: a fake
  apple can say `portable: false`.
- Uses are all or nothing: a kind with any uses of its own keeps only those. The orange's "Peel and eat" isn't
  joined by food's plain "Eat".
- What's saved is the kind as written; the defaults are filled in when it's loaded. Moving a kind to another
  category changes what it gets, and the objects tab says which fields came from the category.
- Adding defaults to a category must not change a built-in kind by surprise: compare every kind before and after.

Physical traits (how thick a wall is, so how much sound it lets through) can be added the same way later.

## Changing the list (add, rename, merge, split)

The list is the `categories` section of `backend/catalog/base.json`. Each key is an id ("food" or "food/fruit";
a sub-category's top must exist), with a `label`, an optional `desc` and optional `defaults`. Code reads it from
there (`catalog.CATEGORIES`); the Objects tab, the builder's make_object instructions and the drawer's prompt all
list it on their own. No other file names a category, except the kinds that are in one.

- **Add:** add a line. Nothing else to do.
- **Split** ("food/baked" into "food/bread" and "food/pastry"): add the new ones, then move the kinds (their
  `category` in `base.json`, or the Objects tab's dropdown).
- **Rename or merge:** kinds point to a category by its id, in three places:
  1. built-in entries: `"category"` in `backend/catalog/base.json`
  2. the user's own entries: `backend/catalog/mine/*.json`
  3. the Objects tab's moves: `backend/catalog/mine/_sorted.json` (`{"sorted": {kind: category}}`)

  Change the id in all three. 2 and 3 are the user's private files: ask before editing them. Anything still
  pointing at an id that no longer exists loads as "other", with a warning in the server log, so nothing breaks,
  but those kinds lose their place and their category's defaults.
- **After any change:** run the backend tests (`test_every_kind_has_a_category_and_other_is_logged` fails if a
  built-in kind points at a missing category), and compare every built-in kind before and after if defaults
  changed (see Defaults by category).
- **What to add next:** the gap log lines with `"kind": "uncategorized"` say what each "other" object wanted
  (`wanted`). Several asking for the same thing is a new category.

Not built: redirects from old ids to new ones, the user's own categories file, and add/rename/merge controls in
the Objects tab. Worth building when categories start being reorganized often.

## Next

1. Physical traits as category defaults: walls and doors with a thickness that sets how much sound gets through.
2. Storage that holds categories (a fridge holds "food" and "drink"), as RimWorld's stockpiles do.
