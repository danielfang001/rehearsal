# Glossary

Words with a fixed meaning in this project. One line each, with an example. Add a word when it first needs
explaining; change the entry when its meaning changes.

- **Category**: shared attributes for kinds first, a way to sort them second; like a parent class. Gives its
  defaults (uses, portable...) and requirements to every kind in it, at any depth. A kind has a home category and
  can be in more (`also`). Example: "consumable" makes beer finishable and requires a use that finishes it;
  "consumable/drink" gives it Drink. See docs/CATEGORIES.md.
- **Consumable**: a kind that can be finished (eaten, drunk, smoked, burned down), by the uses its author marks
  with `finish`. Each such use says what's left: beer's Drink leaves an empty bottle. Partly used stays words ("a
  few sips taken").
- **Required field**: a field a kind must write itself because a category (or the catalog) requires it: every
  kind's `category` and `look`; a consumable's use that finishes it (`finish`).
- **Kind**: one catalog entry, like a class: how a thing looks and what you can do with it. One slot in the
  Objects tab. Example: "beer".
- **Object**: one real thing in the world, an instance of a kind. Example: one of the 6 beers in the cooler.
- **Use**: something you can do with a kind, from the catalog or its category. Example: "Give {the} to {name}"
  for anything portable, "Drink {the}" for drinks.
- **Check**: a condition a plan or errand step needs when it comes, asked of the world then. Example:
  `here:marcus` ("Marcus isn't around" if he left). See docs/PLANS.md.
- **Condition** (of a person): something about a person that changes a stat, with a free label. Example: "hard of
  hearing", hearing × 0.5. See docs/SENSES.md.
- **Condition** (of an object): free words on one object that the game stores and shows but never acts on.
  Example: an apple "half-eaten", a coffee "gone cold"; it's shown as "an apple (half-eaten)". Set by a plan step's
  `conditions`. "gone" is the one exception: it takes the object away. See docs/OBJECTS.md.
- **State**: what an object is in, from its kind's list, that the game acts on. One at a time, alongside its
  condition. Example: the TV "on" (it makes noise, and "Turn the TV off" is offered); a door "closed" (it blocks
  sight).
- **Stat**: a number the game reads about a person, from a fixed list (`state.STATS`: hearing, sight).
  Conditions multiply it; 1 is ordinary.
