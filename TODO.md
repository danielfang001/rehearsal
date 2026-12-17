The order of items says nothing about priority.

## From me

- Drawer leftovers: when the drawer makes a consumable whose leftover doesn't exist yet (a cigarette's butt, a soda's empty can), it must say it leaves nothing, because it can make only one kind at a time. Let it make the leftover too (docs/CATEGORIES.md).
- Floors and walls as kinds with categories, states and changes: mowing's "becomes cut grass" still sits on the mower's use, not on the grass; walls are a true/false flag, so how much sound they let through is one number for all (docs/CATEGORIES.md).
- Moving as a stat: a condition could change how fast someone walks (on crutches, a toddler, carrying something heavy), like hearing and sight do now (docs/SENSES.md).
- Work more on character spec (mood...): current one is good enough but worth look more into

- Characters that act like real people. Since generation is agentic, characters could work in a similar way
  without being real agents: an agent can add itself a skill, and a character could decide, when bored, to go
  out for a cigarette or make a drink. Should we give them these actions as tools to pick from, or let them make
  actions up when needed? Either way they should act like real people: actually walk to the table with the
  coffee machine, or go outside, find they forgot the lighter, and go back for it. For rehearsal we also want
  control over this, so we can set up those moments on purpose.
  Goes together with level of detail (next item): how much of this runs depends on how far they are from you.
  Design for both: docs/LIFE.md. First version built (errands, routines, needs, mood, set-ups, who gets a
  call); next is playing with it to tune the idle minutes and see which interactions come out of it.

- Level of detail: simulate near the player finely (every person, every line) and far away coarsely (schedules,
  summaries), and decide how to switch between the two as the player moves. This was the hard part in
  world-substrate.

- Storyteller: something that watches the whole run and changes it to help the player, modelled on how Nathan
  runs rehearsals in The Rehearsal (from the season 1 transcripts): docs/STORYTELLER.md.

- Self-evolution: the platform should be able to change its own code to make a request happen. Example: "add
  my golden retriever" needed a new kind of character (animals), new drawing code and new prompt rules. Today a
  developer does that by hand. Instead, a session like a Claude Code session would edit the code, run the tests,
  take screenshots of the game and check the result. Needs rules and a system prompt: what it may change, which
  tests must pass, how it checks its work, and how a person reviews and undoes a change. This also covers the
  old "Workshop" idea: the builder making new objects, tools and interactions in the world (how they look and
  what you can do with them), not just placing furniture that already exists. Design: docs/WORKSHOP.md.

- Keep talking to the builder: treat a new scenario like a coding agent I build with and keep talking to.

- Speed: game feels slow, the latency is high, this is big friction in a game (e.g. loading screen games)
  Measured and two fixes done (about 2 to 3 s a turn): docs/SPEED.md. Next: show lines as they're written.

- Tutorial: in game on screen tutorial, a manual that can always open like rimworld. Tutorial for both editor and game. PLAYING guide rendered in the page gamelike in menu and esc popup.

- More advanced object system: object can have attributes like thickness, this would affect how sound can penetrate (e.g. if I say I my room is not very sound proofed, this would mean building giving the walls a low thickness and then our hearing scope should have some sort of algo). I think this is more like physical attributes that we haven't been thinking about.

- Group plans (from RimWorld's Lords, docs/RIMWORLD.md section 11): moments that are group activities, like
  dinner (gather at the table, eat, clear up), a party (arrive, mingle, cake, leave) or a family meeting. Each
  stage says where people are and what they're doing; stages move on by time, an object's state (the food is
  gone), someone leaving, or the scene saying so. The builder writes the stages; code runs them; the model still
  writes what people say. Today nothing makes Thanksgiving dinner start or end. Write a fuller design first.

## From Claude

- Bigger maps, up to a town: what breaks (the map runs out of tile letters past ~28 houses; scene prompts and
  `look` list the whole map), what we measured, and the ideas (a tree of maps, many builder agents and one to
  join them, partial scene prompts): docs/SCALE.md.

- Rotate objects: Turn only swaps width and height, so a 1x1 toilet doesn't change and a sofa's back stays on
  top. Each object on the map needs a direction (up, right, down, left); Turn steps through them; the browser
  (web/src/catalog.ts) and Python (picture.py) both rotate the drawing, and the drawing check compares the turned
  versions too. The builder gets the same option. (From the builder's gap log: the toilet's tank pointed into
  the room.)

- Builder as one long session: resume the same `claude -p` session (`--resume`) instead of starting fresh each
  message.

- Pet bed: decide whether to keep "pet bed" as a furniture kind.

- Docs: add the pause menu and music to docs/MECHANISMS.md (sitting on seats is in).

- Credits screen: 8 downloaded audio files are CC-BY and must be credited in the game. The text is ready in
  web/public/audio/CREDITS.md.

- Music: listen to the tracks and replace weak ones (the tense track may sound sci-fi; the 5-minute piano piece
  doesn't loop cleanly). Maybe pick music by the mood of the scene, not only the place.

- My house draft: still has the filler areas "wall space" and "laundry", and Ben's breed is blank.
