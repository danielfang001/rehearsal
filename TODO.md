The order of items says nothing about priority.

## From me

- Characters saved, viewed and edited from the main page. Their fields will grow over time, so the editor has to
  handle many and changing fields.

- Character memories: characters should build up memories naturally, and I should be able to see, edit and
  prompt them.

- Work more on character spec (mood...): current one is good enough but worth look more into

- Characters that act like real people. Since generation is agentic, characters could work in a similar way
  without being real agents: an agent can add itself a skill, and a character could decide, when bored, to go
  out for a cigarette or make a drink. Should we give them these actions as tools to pick from, or let them make
  actions up when needed? Either way they should act like real people: actually walk to the table with the
  coffee machine, or go outside, find they forgot the lighter, and go back for it. For rehearsal we also want
  control over this, so we can set up those moments on purpose.

- Level of detail: simulate near the player finely (every person, every line) and far away coarsely (schedules,
  summaries), and decide how to switch between the two as the player moves. This was the hard part in
  world-substrate.

- Leak check: flag lines where someone mentions something they couldn't have perceived, and regenerate that
  scene.

- Storyteller: nathan fielder?

- Self-evolution: the platform should be able to change its own code to make a request happen. Example: "add
  my golden retriever" needed a new kind of character (animals), new drawing code and new prompt rules. Today a
  developer does that by hand. Instead, a session like a Claude Code session would edit the code, run the tests,
  take screenshots of the game and check the result. Needs rules and a system prompt: what it may change, which
  tests must pass, how it checks its work, and how a person reviews and undoes a change. This also covers the
  old "Workshop" idea: the builder making new objects, tools and interactions in the world (how they look and
  what you can do with them), not just placing furniture that already exists.

- Keep talking to the builder: treat a new scenario like a coding agent I build with and keep talking to.

- Playthrough (dev): a written process for checking the game, so every person or agent changing the project
  knows how to test their change the way Claude does (walk through the game, take screenshots).

- Sound effects: not needed for now. Music only.

## From Claude

- Character library: one file per character in `characters/`, reused across scenarios. Split "who they are"
  (name, looks, personality, how they talk, backstory, relationships, long-term memories) from "their part in
  this scenario" (role, what they want or hide here, start, starting mood). A scenario lists "Mom from the
  library" plus the scene-only details, so editing Mom once changes her everywhere.

- Characters tab on the main page, next to Scenarios: a card per character, a form for the simple fields, a list
  of memories to edit or delete, and a chat box using the same agent as the builder. Build the form from the
  character's field list, so a new field shows up without editor work.

- Long-term memories: when a rehearsal ends, Claude writes a few lines from each person's point of view
  ("Dec 13: you told me you're moving out. I took it badly at first."). I keep, edit or drop each one; the kept
  ones go into the character file and the next scenario reads them.

- Builder as one long session: resume the same `claude -p` session (`--resume`) instead of starting fresh each
  message.

- Pet bed: decide whether to keep "pet bed" as a furniture kind.

- Docs: add the pause menu, music and sitting on seats to docs/MECHANISMS.md.

- Credits screen: 8 downloaded audio files are CC-BY and must be credited in the game. The text is ready in
  web/public/audio/CREDITS.md.

- Music: listen to the tracks and replace weak ones (the tense track may sound sci-fi; the 5-minute piano piece
  doesn't loop cleanly). Maybe pick music by the mood of the scene, not only the place.

- My house draft: still has the filler areas "wall space" and "laundry", and Ben's breed is blank.

- Commit this session's work (nothing is committed yet).
