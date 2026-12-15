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
- The builder's `make_object`: its instructions list the categories, and a made-up name is refused.
- Things drawn during play (`drawer.py`): the model picks when it draws one.
- Your own older entries (`catalog/mine/`) have none yet, so they show as "other" until sorted in the objects tab.

## Next

1. **An objects tab** next to scenarios and characters: every kind by category with its drawing, uses and
   other names. A filter for "made during play" and "other", to review and sort them.
2. **Defaults by category:** food gets Eat and is carried; drinks get Drink; furniture is solid. Later, physical
   traits (how thick a wall is, so how much sound it lets through) can hang off categories too.
