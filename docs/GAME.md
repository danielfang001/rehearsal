# Rehearsal as a game

How to build it without hard-coding each mode: [GAME_FRAMEWORK.md](GAME_FRAMEWORK.md).

A design for turning Rehearsal into something people play for fun, with a campaign and other modes, built on
what the engine already does. Written 2026-12-17 as research: an ideal to steer toward, not a spec. Where the
engine can't do something yet, the doc says so in "What it needs".

## 1. What we already have that games want

Most games fake the parts we have for real. Those parts are the reason to build a game here at all:

| The engine | Why a game wants it |
|---|---|
| Senses: who sees and hears each line, through walls and doors, with fragments at a distance | Stealth and eavesdropping that work like real rooms: whisper behind a closed door and the guard really didn't hear |
| Memory is only what someone witnessed | Lies, alibis and gossip that spread only by who was there. A lie told to the teller isn't known by the manager until the teller tells her |
| Moods and opinions, each with a reason | Trust you earn and lose for reasons you can read ("thinks you're IT staff: you fixed her printer") |
| Real objects: who holds what is true | A keycard you lifted is in your hand and missing from the manager's lanyard, and she can notice |
| Routines and errands | A level that runs on its own clock: the guard's smoke break at 1:10, the manager's lunch at 12:30 |
| Rewind, break in, timeline of what others did | Practice runs, and seeing afterwards what happened in rooms you weren't in |
| Freedom: try anything plausible, the model writes uses the engine checks | Solutions the designers didn't think of, that still change the world honestly |
| The builder makes maps from words | Many levels cheaply, and levels players make |

**The pitch:** a social stealth game. Like a heist or assassination sandbox (a place full of people on routines,
many ways in, replay to master it), except your main tool is talking. Every person remembers only what they saw,
so information is the real resource.

## 2. Pillars

1. **Practice, then perform.** Rehearsals are free to rewind. Opening night is one take. This is the game's
   structure, and it's already the product's idea.
2. **Words are tools, the world is honest.** You can say anything. What it causes is checked against the world:
   a claim people believe changes what they do; nothing is "done" unless the engine did it.
3. **Information is the resource.** Who knows what is the board you play on. Overhearing, keeping secrets and
   choosing who hears your lie are the main skills.
4. **Endings come from the world, not a script.** At the end, the game reads the world: who holds the money, who
   suspects you, who is still in the building. Different states are different endings.
5. **People have a spine.** Nobody hands over the vault code because you asked nicely once. Trust is a number
   with reasons, and doors open only past a threshold. The model writes how they say no.

## 3. The core loop

One job (a level) goes like this:

1. **Briefing.** The client and the goal ("get the Delacroix painting out of the gallery tonight"), the place,
   and what you know about the people. Optional goals for mastery ("nobody calls the police", "never lie").
2. **Rehearsals** (as many as the budget allows). Play the night. Rewind freely. While rehearsing you can open
   anyone's mind: their mood, thoughts, opinions and beliefs. You learn the routines, who can be talked to, what
   people overhear. Each rehearsal costs one "day before opening night"; the budget is the difficulty.
3. **Opening night.** One take, no rewind, minds closed: you only see what your character sees. The storyteller
   (the Director) changes a few things from the rehearsals, the way real nights differ: the guard swapped
   shifts, the manager is in a bad mood, a guest you never met shows up.
4. **The ending.** Read from the world. Then the replay: the timeline of what everyone did, including what you
   never saw ("while you were in the vault, the teller told the guard you seemed nervous").
5. **Between jobs.** Your crew and your reputation carry over (section 5).

Rehearsing with minds open and performing with them closed is the main difficulty knob, and it makes the
rehearsals worth doing.

## 4. Modes

### 4.1 Heist (the first mode to build)

**Example level, The gallery opening.** A small art gallery's opening party, 7 pm to 10 pm. The painting hangs in
the back room, wired to an alarm the curator switches off at 9:30 to move it for a buyer.

People:
- **Marguerite, the curator.** Has the alarm key on a ribbon. Routine: greets guests, makes a speech at 8,
  disarms the alarm at 9:30. Anxious about the buyer; loves being flattered about the show.
- **Sol, the guard.** Hard of hearing (a condition: whispering near him works). Smokes on the back step at 8:15,
  when the speech starts, because he's heard it.
- **Dev, the caterer.** Goes in and out of the back room for wine all night. Underpaid; open to a bribe, but tells
  his sister everything.
- **The buyer.** Arrives at 9:15. Nobody has met him, so if you get there first, you can be him.
- **Guests, a journalist, a cop off duty.** The cop is the danger: he notices people who are where they shouldn't
  be.

Ways in, none of them scripted, all from the systems:
- **Become the buyer.** Arrive at 9:00 and say you're him. Marguerite's belief "the player is the buyer" lets you
  into the back room at 9:30. The real buyer shows up at 9:15 unless Dev, bribed, tells him the show is closed.
- **The speech.** During the 8 pm speech everyone faces the front and Sol is outside. Ten minutes, the alarm still
  on: you need the key from Marguerite's ribbon before she goes up.
- **Get Dev to do it.** He goes into the back room anyway. Convince him, then keep his sister from hearing about it.
- **Overhear first.** Stand near Marguerite and the buyer's phone call at 7:40 and hear (in fragments, if you're
  too far) that the buyer has never seen a photo of her.

Endings, each a state of the world:
- **Clean:** you leave with the painting and nobody believes it was you.
- **Suspected:** you have it, but the cop or Marguerite believes you took it. The epilogue says what that costs.
- **Caught:** the cop or Sol holds you, or the painting is still in the building when the police arrive.
- **The double-cross:** your crew member leaves with it.
- **Walked away:** you never take it. Some clients pay for nerve; some for the painting.
- **Found out, then talked down:** Marguerite catches you, and you persuade her to let you go (or to join you).

### 4.2 Party of hitmen (social deduction)

Everyone at a dinner party is an assassin with a secret target, you included. Nobody knows who targets whom. Each
person acts on their own beliefs, through the same planner as you. Killing is stylized: a "knockout" with the
poisoned olive, the person sleeps it off on the sofa and is out of the game. Nothing graphic.

What makes it work here: every guest reads the room only from what they witnessed, so they can be wrong in the
same ways you can. If Anika saw you near the olives, she believes you're dangerous; if she didn't, she doesn't.

Endings: last one standing; your target out and you unseen; or nobody goes down because you got everyone to
admit their contracts at once (the talky ending, the hardest).

### 4.3 Detective (the crime is simulated first)

The game runs the crime before you arrive: a person with a motive acts on a routine, everyone sees what they would
see, and the log keeps it. You arrive and question people. Their memories are real, so the evidence is
consistent: the waiter really saw someone go up the stairs at 9:12, and only the waiter did. The culprit lies, and
the lie has to fit what others saw.

AI mystery games are weak where this is strong: in one, reviewers called the suspects cryptic and the game
"without direction", because the truth wasn't held anywhere. Here the truth is in the log.

### 4.4 Rehearsal (what exists today, as a mode)

The original purpose stays: practice a hard conversation. It gains the same structure: rehearsals, then one
"real" run, an ending read from the world ("Priya heard it from you first, and still thinks well of you"), and a
replay. It's also the campaign's tutorial.

### 4.5 Make your own

The builder makes a job from a description ("a casino on its last night before closing; steal the owner's
ledger"). The author sets the goal and optional goals; a level test (section 7) checks it can be done. Players
share jobs, and a daily job gives everyone the same level and the same Director changes.

## 5. Campaign: the rehearsal company

**Premise.** You work for a small company that rehearses things for clients. At first the jobs are ordinary:
saying no to a friend's startup, quitting a job. Then a client asks you to rehearse a breakup that's really a way
to get a house key. Then one wants to rehearse a robbery "for a film". The jobs get stranger, and so does the
company.

**Acts:**
1. **Ordinary clients (tutorial).** The current scenarios. They teach Say and Do, reading minds, rewinds, and
   how overhearing works.
2. **Grey clients.** Cons with small stakes: get into a party you weren't invited to; get a reference from a boss
   who dislikes you; get a ring back from an ex's flat.
3. **The heists.** The gallery, a jeweller's, a casino. You hire crew.
4. **The party.** The hitman dinner (4.2), where you learn someone at the company took a contract on you.
5. **Endings of the campaign.** Decided by your reputation with the company and crew, and by what the
   people from earlier jobs believe about you.

**What carries over between jobs:**
- **Crew** with opinions of you and memories with reasons ("left me behind at the jeweller's"). A crew member who
  resents you may sell you out on opening night.
- **Reputation:** what people in the city believe about you. The journalist from the gallery shows up at the
  casino and recognizes you, if she saw your face.
- **Money and kit:** a fake badge, a lockpick set, a phone you can call crew on.

## 6. What it needs, beyond the engine today

Ordered by how much each mode needs it. Each follows the project rules: the model chooses from what's offered
and the engine checks; no matching words.

1. **Goals and endings as checks on the world.** A level lists its goals as conditions on world state: who holds
   what, where people are, what someone believes. Physical ones the engine checks directly. Belief ones ("does
   the cop believe the player took it?") a small model judges from that person's beliefs and memories, choosing
   from a fixed list (yes / no / unsure), with the evidence shown.
2. **Who people think you are.** A belief each person holds about the player's role ("the buyer", "IT staff",
   "a guest"). It decides what they let you do. Changed by what you say and what they see, and it spreads only by
   who tells whom.
3. **Gates with reasons.** Some uses need trust: "give the alarm key" needs Marguerite's opinion of you above a
   threshold, or her belief that you're the buyer. The engine checks the gate; the model writes how she reacts.
   This is the answer to characters agreeing to anything, the most common complaint about shipped AI games.
4. **Suspicion.** A meter per person, read from their beliefs and opinions about you, shown on opening night as
   the only window into minds. When it crosses a line they act: watch you, tell the guard, call the police.
5. **Rehearsal budget and opening night.** Count rewinds; on opening night turn off rewind and mind-reading, and
   let the Director (docs/STORYTELLER.md) make a few changes from the rehearsals.
6. **Crew.** People you can tell what to do, who do it through the same planner, and can refuse or betray.
7. **Level items.** A few kinds with game meaning: keys and keycards that open locked doors, alarms (an event with
   loudness), phones that bring someone, money. Mostly uses on kinds, which the catalog already supports.
8. **Endings screen and replay.** Which ending, the goals met, the timeline of what everyone did.
9. **Persistence across jobs.** Crew, reputation and items saved between levels.

## 7. Keeping it fun

**Readable systems.** Players forgive hard games, not unfair ones. Show who heard each line (the log already
knows), show fragments as fragments ("...the buyer... never met..."), and in the replay show why each person
did what they did.

**Short opening nights.** A turn takes 3-6 seconds. An opening night should fit in 15-30 turns: the level is
tight (one evening, a few rooms), and rehearsals can be skimmed (jump to a time, rewind to a moment).

**Failure is a story.** Getting caught should be funny or tense, never a dead end: talk your way out, run, or
watch the replay of exactly where it went wrong.

**Mastery through replay.** Each level has optional goals (never lie, nobody calls the police, finish before the
speech ends) and a list of endings found. Hitman-style games live on this.

**Level tests.** Before a level ships, a test plays each intended way in (like eval/freedom) and checks it can
be done. A level where becoming the buyer can't work is a broken level.

**Content.** Crime is stylized: knockouts, not deaths; no real methods for real crimes (lockpicks and alarm keys
are game items with uses, not instructions). The tone is a caper.

## 8. Roadmap

Each step is playable on its own.

1. **Rehearsals become levels.** Goals checked on the world, an endings screen, opening night (no rewind, minds
   closed). Uses the existing scenarios. Shows whether the structure is fun before any crime content.
2. **The gallery opening, as a vertical slice.** Who-you-are beliefs, trust gates, suspicion, keys and the alarm,
   one crew member, and a level test for each way in. Playtest with five people; watch where they get stuck.
3. **The Director on opening night.** Changes from the rehearsals, from docs/STORYTELLER.md.
4. **Party of hitmen.** Reuses the party map; adds secret goals for every guest.
5. **Detective.** Run a crime with nobody watching, then investigate it.
6. **Campaign.** The company, 8-10 jobs, crew and reputation that carry over.
7. **Make your own and the daily job.** The builder writes jobs; level tests check them before they're shared.

## Sources

- What reviewers liked and disliked in shipped games with AI characters: [Suck Up!](https://store.steampowered.com/app/2726370/Suck_Up/)
  (a trust system for difficulty; the "danger with LLM AI is it agreeing to things that the game doesn't support"),
  [Vaudeville review](https://game8.co/articles/reviews/vaudeville-review) ("no direction"; suspects cryptic),
  [Vaudeville FAQ](https://store.epicgames.com/p/vaudeville-faq-dd3e5b) (suspects follow a script),
  [Whispers from the Star](https://vaporlens.app/app/3730100/whispers_from_the_star.md).
- Models in social deduction games: [Verbal Werewolf](https://arxiv.org/html/2506.00160v2),
  [hidden-role game evaluation](https://arxiv.org/html/2605.22826),
  [deception quality in Mafia](https://www.alphaxiv.org/abs/2601.13709).
- How rehearsals are run, for the Director: docs/STORYTELLER.md.
