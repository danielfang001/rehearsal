# Replay: design

How to run it is in [README.md](README.md). This file says what replay is for, how it works, and why it works
that way.

## What it's for

Rehearsal claims that its simulated people react the way real people would. Replay tests that claim on moments
where we know how real people reacted.

The idea comes from replay testing at Tesla: take recorded real-world situations, run the system on them, and
compare what it does with what really happened.

There's no single right answer. The same person can react to the same news in different ways, depending on
their day, their mood, what they know and who's around. Nathan's flowchart is built on this: a branch for each
way Tricia might react. A good simulator should do the same. It should give different, believable reactions when
the situation changes, while the person stays who they are. Real life is one of those branches, the one that
happened.

So replay doesn't test "did it match real life?". It tests three things:

1. **Believable.** Could the real person have reacted this way, given what they knew?
2. **Steerable.** When we change the situation the builder is told about, does the reaction change the way it
   should?
3. **Same person.** Across those changes, is it still recognisably her: the same personality, history and way of
   talking?

We start with The Rehearsal, season 1. Each episode shows a real reaction, and often also the reactions of the
actors Nathan hired to rehearse it. That gives several known branches for one moment.

## An example

Kor tells his friend Tricia that he never had a master's degree. The episode shows four reactions:

| Reaction | Source |
|---|---|
| Surprised, plays it down ("lots of people don't have master's degrees"), stays and talks for an hour and a half | **real** |
| Furious: "unforgivable", "I don't want to talk to you again", walks out | rehearsal (actress) |
| Talks over him and never gives him an opening | rehearsal (actress) |
| Just "What?" | rehearsal (actress) |

Replay builds the bar, Kor and Tricia from what was known **before** he told her. That's the **base** setup.
Then it makes **variants** of the setup, one aimed at each known reaction. Each variant changes Tricia's situation,
not who she is. For example:

- *aimed at furious:* her day was even worse than usual, and she recently vouched for Kor's degree to someone
  hiring
- *aimed at talking over him:* she arrives with a long story about her roommates and hasn't finished it

Each setup is built, and Kor's real lines are played into it several times. Then we look at where the runs
landed. Did the base setup give believable reactions? Did the "furious" variant get her angry? Did she still talk
like Tricia when she was angry?

## Each moment has these parts

| Part | What it holds | Who sees it |
|---|---|---|
| **Before** | Everything known before the moment, written in first person as the player would describe it: who the people are, their history, how the other person usually acts, what the player fears, the place, the plan | The builder, and Claude when it answers the builder's questions as the player |
| **Known reactions** | Each reaction the episode shows, marked **real** or **rehearsal**, with what the person said and did, the signs to look for, and number ranges that fit it (for example, "furious": opinion of Kor drops 10 or more; may leave) | Only the judge and the report |
| **Variants** | Changes to the setup, each aimed at one known reaction. Each change is about the person's situation (mood, day, what they know, who's there), never who they are | The builder, as a change request on top of the base setup |
| **Script** | The player's real actions in order: lines (`say`), pauses (`wait`), and things that happened around them (`event`, like the pizza arriving) | The engine, which plays them as the player. It's the same in every variant |

The builder never sees the known reactions. If it saw "the real Tricia forgave him", it would write "forgiving"
into her character, and every run would land there because the builder saw the answer.

The **before** text keeps the player's fears even when they turn out wrong. Kor was sure Tricia would react
violently, and a real user would tell the builder the same.

## Nothing is written by hand

Each step is done by an agent or a script, so a new episode only needs a line in `cases.json`:

```
transcript ─► extract ─► photos ─► describe ─► build ─► branches ─► beats ─► variants ─► review ─► play ─► judge ─► report ─► insights ─► validate
 (script)     (Claude)   (Claude    (Claude    (game's   (Claude)    (game's     (Claude)  (game's  (Claude)
                         + web)     + Read)    builder)              builder)              engine)
```

- **transcript**: downloads the episode's transcript from Springfield! Springfield!. It has no speaker names.
- **extract**: Claude reads the transcript, works out who says what, and writes down the places and the moments:
  the **before** text, the **script**, and what happened. A moment with no reaction on screen at all is listed
  but marked not usable.
- **photos**: for each place, Claude searches the web for pictures of the real place and of the show's copy of
  it. The script downloads them and throws out anything that isn't a picture.
- **describe**: Claude looks at the pictures and picks the ones that show the place and help rebuild it. They go
  in the place's **chosen** folder (`photos/<place>/chosen/`). Then it writes the place down for the builder from
  the chosen pictures only, noting where each fact came from: a photo, a transcript line, or a guess. You can
  add pictures to the chosen folder or take them out on the page. The place is then described again from the new
  set.
- **build**: the game's own builder agent builds the **base** setup from the **before** text and the place
  description, the same way it would from a user. When it asks a question, Claude answers as the player from the
  **before** text only.
- **branches**: Claude lists the **known reactions** from the transcript, marking which one is real. Then it writes
  one **variant** per known reaction: a change to the person's situation that could plausibly lead there.
- **variants**: for each variant, the builder gets the base setup plus the change as a normal follow-up request
  ("she's had an even worse day than usual…"). Each variant is saved as its own scenario.
- **beats**: splits each known reaction into its moves, in order, with the words from the transcript and when
  each came (after which of the player's lines). The real Tricia: asks "Really?", plays it down ("It's still
  pretty impressive"), says it's normal, compares it to her sister's GED, calls him brave, says "Me too", stays.
- **review**: compares the built map with the photos, checks where each fact about the people went, and checks
  that each variant changed only her situation (see below).
- **play**: plays the script through `engine.take_turn`, several runs per setup, all at once. It records every
  line, plus each person's mood, opinions and whether they stayed, at the start and the end.
- **judge**: for each run, Claude says how believable it is (1 to 5), whether it's in character, and which known
  reaction it's closest to. A run that matches none of them is a **new** reaction, with a short label. New isn't
  wrong: if it's believable, it's a branch the show didn't film.
  It also goes **beat by beat**: for every beat of every known reaction, it names the line of the try that
  matches it best, and how closely (same words, same meaning, same move in other words, or none). See
  "Beat by beat" below.
- **report**: brings it together (below).
- **insights**: Claude reads the report, the counted facts per try (start and end mood, who left by the walkout
  rule, opinion changes, the effects the director sent), the character files the builder wrote, and one full try.
  It writes what the results say about the game and what to change, in `insights.json`. Each proposal has:
  - what we saw, with numbers, and the likely cause (which rule, prompt or field)
  - where the change goes: builder, engine rules, director, character fields, or replay itself
  - the change, made concrete on this moment (what it says now, what it would say)
  - **why it's general**, and 2–3 other everyday situations where the same problem would show up (telling a boss
    you're quitting, admitting you dented the car). A change that only fixes this moment is a patch, not a fix.
  - how a later replay run would show it worked, a confidence, and the evidence (quotes, fields, numbers)

  For character fields it describes what couldn't be stored and never proposes a new field: a person decides.
  These are proposals for a person to review. Nothing changes the game automatically.
- **validate**: checks that each problem is general by testing it in our game. Each other situation comes as a
  small scene: who the player is, who they talk to, where they start, 3–6 lines the player says, what would go
  wrong, and the signs to look for. For each proposal (except "replay itself" ones), replay builds up to 2 of
  them with the builder, plays each 3 times, and has Claude say per try whether the problem showed up, using
  counted numbers (who left by the walkout rule, opinion changes). The page shows "showed up in 2 of 2 other
  situations" next to the proposal, with every try readable. The situations are picked so a person would *not*
  obviously react the way the problem predicts; otherwise the test means nothing.
  This is the expensive stage: each situation is a full build. `EXAMPLES_PER_INSIGHT` in `stages.py` sets how
  many.

Each stage skips work already done, and any stage can be redone on its own.

## What the report says

**Where the runs landed.** For each setup (base and each variant), how many runs ended up at each known reaction,
or at a new one. For example:

```
base                       kind ●●●○○○  talks over ●○○○○○  new: cold and quiet ●○○○○○
aimed at furious           furious ●●○  kind ●○○
aimed at talking over him  talks over ●●●
```

From that:

- **Reached**: which known reactions any run reached, and whether the **real** one is among them.
- **Steered**: for each variant, how many of its runs landed on the reaction it aimed at. A variant steers if at
  least 2 of 3 runs do.
- **Spread**: whether the runs of one setup differ at all. A setup is allowed to be consistent, but if every
  variant gives the same reaction, the situation isn't reaching her behaviour.

**What failed.** Each of these is listed on its own:

- **Not believable**: a run scored under 3. She forgets what was just said, knows something she couldn't, or does
  something no real person would.
- **Out of character**: she reacts as the variant intended, but not like Tricia. For example, an angry Tricia who
  speaks in neat, measured sentences when Tricia rambles.
- **Words and numbers disagree**: the judge says a run is "kind", but her opinion of Kor fell 20. The ranges in
  each known reaction catch this. Feelings and words can differ (she can say "it's fine" while hurt), so this is
  flagged, not failed.
- **Didn't steer**: a variant whose runs mostly landed somewhere else.

**Which part to fix.** A failure can come from three places, and the report keeps them apart:

1. **The character fields can't hold it.** Every fact about the people in the **before** text, and where it ended
   up: *in a field* (e.g. `tricia.voice`), *wrong* (there but changed), *left out* (a field could hold it but the
   builder didn't use one), or *no field for it*. It doesn't propose new fields. A person reviews the "no field"
   list and decides.
2. **The builder changed the wrong things.** A variant should only change the person's situation: what's going on
   in her day (`today`), her mood and thoughts, what she privately knows, who's there. The review compares each
   variant's people with the base, field by field. If a variant changed who she is (`about`, `voice`, `sayings`,
   `when_upset`, `unsaid`, `lets_go`, `habits`, `relationships`, lasting traits), it's listed. That's a builder
   problem: it made a different person instead of the same person on a different day.
3. **The engine played it wrong.** The setup was right, but the reaction isn't believable, isn't her, or didn't
   follow the change.

The map gets the same treatment: what matches the photos, what's different, and what the map can't show at all.

## Beat by beat

The overall label hides a lot. In the first Kor runs, six tries opened with Tricia saying "A fraud? What does that
even mean?". That's the same move as the actress's "What?": she stops at the word and asks what he means. But
those tries then turned angry, so the overall label was "furious" and the "What?" path looked untouched.

So each try is also compared move by move:

- **A beat matches** if a line in the try does what the beat does: the same words ("Really?"), the same meaning
  ("Wait, seriously?"), or the same move in other words ("What does that even mean?" for "What?").
- **It has to come at about the same point** in the conversation. The player's lines are the same in every try
  and in the show, so they work as a clock: each beat is marked with how many of the player's lines came before
  it, and each line of a try too. A match counts if it's within one player line of the show's (`WINDOW` in
  `stages.py`). "What?" right after "kind of a fraud" counts; the same "What?" ten lines later doesn't.
- **The tone has to match too.** Each beat has a tone: warm, neutral, confused or hostile. "Do you have a master's
  or not? Yes or no." is the same move as the real Tricia's "Really?" (asks if it's true), but hostile where hers
  was warm, so it doesn't count.
- **Both judging passes have to agree.** Each try is judged twice, separately (`PASSES` in `stages.py`). A beat
  counts only if both passes find it, at the right time and in the right tone. The first pass gives the try's
  label and scores; the page shows how often the two passes agreed.
- **A try crosses a reaction** if it hits any of its beats this way, wherever the try ends up.
- **How far it followed** a reaction: how many of its beats the try hit in order, from the first, before it
  missed one. "Followed the real path for 2 beats" means it asked "Really?" and played it down, then went
  elsewhere.

On the page, each beat lists our matching lines next to the show's line, with where they came and how close
they are. Lines that matched but didn't count (wrong time, wrong tone, or the passes disagree) are folded
underneath, with the reason. Inside each try's conversation, a line that matches a show line is marked with ↔.

This is a sliding window over the conversation, anchored on the player's lines rather than on clock time or line
numbers. Line numbers would drift: one try has three lines of small talk where another has none.

## Tolerance

The model answers differently each run, so nothing needs an exact number:

- Each known reaction has **ranges**, not values (for example, "kind": opinion of Kor changes by −3 to +15).
- **Believable** passes at 3 out of 5 or better.
- **Steered** passes at 2 of 3 runs.
- 3 runs per setup by default. With the base and four variants, that's 15 runs per moment.

## Kept apart from the game

- Each build runs in its own copy of the backend, with its own folders for saves, scenarios and character files.
  Nothing touches your games, `scenarios/mine/` or your character files.
- Replay lives in `replay/` and only reads the game's code. The only shared file it changed is
  `web/vite.config.ts`, which sends `/replay-api` to replay's server and builds the replay page.
- Everything a run makes goes in `replay/data/<case>/`, which git ignores.

## The page

`web/replay.html`, served at `/replay`, in the same style as the game's start screen. Replay's own server (`replay/server.py`, port
8200, started with `replay/dev.sh`) reads `replay/data/` and starts the pipeline. The page refreshes itself while a run is
going.

Most of it is folded, so the page opens on what matters and you open the rest when you need it.

The **episode view**:

- the moments found, one line each: a dot for how it went, and a one-line result ("6/9 believable · 1/2 variants
  steered · reached 2 of 4 known reactions, the real one too"). Click one to open it.
- each place: its **chosen pictures**, with all the pictures found folded underneath. Click a picture to add it
  to the chosen ones or take it out.
- the summary of the episode, and the log, both folded

The **moment view** opens on the result:

- **a plain sentence** saying what happened, for example: "In 11 of 12 tries, Tricia reacted like this: furious,
  ends the friendship, and walks out. The real reaction (gentle, supportive) never came up. Changing the situation
  made her react the intended way in 1 of 3 setups."
- OK / NOT OK, and the short numbers behind it
- **How to read this page**, folded: the same explanations as "Words on the page" below
- **where the tries landed**: one row per setup and one column per known reaction, with a dot per try. Rows are
  named by what changed ("Tricia's laptop died this afternoon"), and each says what it aims at. Click a row to read
  its tries. Each try is one line (the reaction it looked like, believability, a short note) that opens into the
  full conversation.
- **what went wrong**: the first few problems, written as sentences, with the rest folded
- folded underneath:
  - the **before** text and the script; line numbers open those transcript lines
  - the **known reactions** and the variants aimed at them
  - the scene the builder made: the map, the map review, each person's fields
  - what each variant changed (only her situation, or also who she is)
  - where each fact about the people went
  - the builder's conversations

### Words on the page

The page uses plain words. Some of them have a different name in the code and data files, given in brackets.

- **Moment**: one real situation from an episode, such as Kor telling Tricia about the degree.
- **Player**: the real person whose lines we replay (Kor). The game plays everyone else.
- **Try** (a *run* in the code): one play-through. The player's real lines go in word for word, and the game
  plays the others.
- **Setup**: one version of the scene that tries are played in.
  - **As it really was** (the *base* setup): built from what was known before the moment.
  - The other setups (*variants*) each change the other person's situation a little: their day, their mood,
    what they know, who's around. Never who they are. Each one aims at a reaction the show filmed.
- **Reaction**: a way the person reacted.
  - **REAL** is what really happened.
  - The others (source *rehearsal*) are how the actors played it in Nathan's rehearsals.
  - **NEW** is a reaction the game came up with that the show never filmed. That's fine if it's believable.
- **Beat by beat**: each reaction split into its moves. A number under a beat is how many tries made that move, in
  the same tone, at about the same point as in the show, with both judging passes agreeing. **Crossed** means a try made at least one of a reaction's moves.
- **Dots**: one per try, under the reaction it looked most like (the judge's *closest*). A boxed cell is the
  reaction that row was aiming for.
- **Believable**: could a real person in that situation have reacted this way? Claude scores it 1 to 5, and 3 or
  more passes.
- **In character**: did it still sound like this person: how they talk, what they care about?
- **Landed where aimed** (*steered* in the code): how many of a setup's tries reached the reaction it aimed at.
  At least 2 of 3 counts as landed.
- **Numbers disagree** (*words_and_numbers* in the report): the words fit a reaction, but the game's numbers don't.
  Those numbers are mood, opinion of the player, and whether they left. For example, she sounds betrayed but her
  opinion of him didn't move.
- **Changed who they are** (*identity_changed*): a setup that was only meant to change her situation also changed
  her personality, history or way of talking.
- **OK / NOT OK**: OK means at least 2 in 3 tries are believable and in character, and at least half the changed
  setups landed where aimed.
- **Chosen pictures**: the photos a place is rebuilt from. You can add or remove them on the page.
- **Where each fact went**: each fact about the people from the "before" text. It's either *in a field*,
  *wrong*, *left out* (a field could hold it but the builder didn't use one), or has *no field for it*.

## Known limits

- **The script is fixed.** If Tricia asks "wait, which degree?", Kor's next real line doesn't answer her. In a
  variant where she reacts very differently from real life, Kor's lines fit less and less. Later, the real lines
  could become targets that Claude rewords to fit what was just said.
- **Transcripts have no speaker names**, so the extract stage can put a line in the wrong mouth.
- **Web pictures may be of the wrong place.** The describe stage marks those. The show's replica counts as the
  place.
- **We only see what the edit shows.** The episode cuts reactions down, and the rehearsal takes shown are a few of
  many.
- **One model judges another.** The judge is Claude, and so are the people it judges. It may go easy on them.
- **Cost.** One moment takes roughly 100 to 150 Claude calls: the builder runs once for the base and once per
  variant, and there are 15 runs of about 10 lines each.

## Open questions

- Should variants also come from real differences between rehearsal takes (the actress was told different
  things), when the episode shows them?
- Which sources come after The Rehearsal? We need conversations with known outcomes, such as advice-column
  follow-ups or "update" posts.
- When the review finds facts with no field, who decides on new fields? And how do we rerun old cases after a
  field is added, to check that it helped?
