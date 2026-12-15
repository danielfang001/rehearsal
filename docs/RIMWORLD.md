# What Rehearsal can learn from RimWorld (research)

Written 2026-12-14. Sources are at the end. Facts about RimWorld's code come from community modding guides and
the decompiled game; Ludeon has never published an official modding API, so class names are what modders use,
not a documented interface. Where I wasn't sure of a number, I left it out.

## The short version

RimWorld and Rehearsal show the same thing on screen: a person's mood made of thoughts with timers, and their
opinion of others made of memories with reasons. The big difference is who decides the numbers.

- In RimWorld, every thought ("Ate without a table", "Insulted") is written once in a data file, with its value,
  how long it lasts, how many can stack and which traits cancel it. Code decides when it happens. The same event
  always gives the same thought.
- In Rehearsal, the model writes each thought fresh: its words, its value and its minutes. Two runs of the same
  moment can give "Embarrassed: −8, 20 min" and "Felt brushed off: −14, 90 min".

That's fine for one rehearsal, but bad for the plan to run 1,000 rehearsals and report what usually happens,
because the numbers may not be comparable between runs. RimWorld's answer is a **catalog of thoughts** (section
3). But the model judges how much something hurts a particular person better than a fixed table can, so the first
step is to measure how much the numbers really differ between runs (section 13).

The rest of RimWorld's design mostly confirms choices Rehearsal already made (objects as data, errands run with no
model call, level of detail). A few more ideas are worth taking: traits that change numbers, situational
thoughts worked out by code, tiered mental breaks, group plans with stages, a storyteller that watches tension,
and group norms (from the Ideology expansion). Section 13 says which should be code and which AI.

## 1. How the engine grew

| When | Version | What changed in the engine |
|---|---|---|
| 2013 | Prototype, Kickstarter | One designer (Tynan Sylvester, before that a designer on BioShock Infinite). Built in Unity with C#. |
| 2013 to 2018 | Alpha 1 to Beta 19 | A release every month or two for five years, sold to players the whole time. The core ideas (Things, Defs, Comps, Jobs, Thoughts) were all there early and never replaced. |
| Oct 2018 | 1.0 | Release. Save format and mod format settled. |
| 2020 | 1.1 + Royalty | Quests built from small parts (QuestScriptDef, QuestNode). Psychic powers, noble titles. |
| 2021 | 1.3 + Ideology | Beliefs as data: **precepts** change which thoughts people get ("eating meat: abhorrent"). Rituals as group plans. |
| 2022 | 1.4 + Biotech | Genes that change stats and thoughts, children who grow up, mechanoids you command. |
| 2024 | 1.5 + Anomaly | Horror creatures, new incident types. |
| 2025 | 1.6 + Odyssey | Flying ships, reworked map making. **Variable tick rate**: things off screen or zoomed out update less often. |
| Oct-Dec 2026 | 1.7 | Moved from Unity to Ludeon's own engine, Waylith. Ludeon says 2-4x faster in its tests; saves and most mods keep working. Announced in October on the beta branch; Ludeon says it's out now. |

What this history shows:

- **Each expansion added a layer that changes numbers; none rewrote a system.** Ideology didn't change how
  thoughts work. It added precepts, which say "for people of this belief, this thought is +5 instead of −5".
  Biotech's genes do the same for stats. The thought system from 2014 still runs everything.
- **Data first, code only for new kinds of behaviour.** Most new content in each expansion is XML Defs. New C#
  is written only when a new building block is needed. Rehearsal's catalog and the "workshop" idea
  (docs/WORKSHOP.md) follow the same rule.
- **Saves and mods survive.** Even the 2026 engine change kept both working. Rehearsal already converts old saves
  on load (text in hands becomes objects); keep doing that.
- **Speed came late.** For most of its life RimWorld was slow in late game. The fixes (variable tick rate, the
  new engine) came 7 to 13 years in. Rehearsal's slow part is model calls, not code, so the lesson is different:
  every rule that can run without a call should (section 10).

## 2. The core split: Def and Thing

Everything in RimWorld comes in two parts:

- A **Def**: the data, loaded once from XML. `ThingDef "MealSimple"` says it's food, how nutritious, how it looks,
  that it rots after a few days.
- An **instance**: the live thing in the world. One meal on a shelf, with its own hit points and how long it has
  until it rots. The code reads fixed values through `thing.def`.

There are dozens of Def types, not only for objects: `ThoughtDef`, `TraitDef`, `NeedDef`, `HediffDef` (health
conditions), `InteractionDef` (social talk), `IncidentDef` (events), `JobDef`, `StatDef`, `RoomRoleDef`,
`PreceptDef`, `RulePackDef` (text templates) and more. Each Def can point to a C# "worker" class for the parts
data can't say (`ThoughtWorker`, `IncidentWorker`, `InteractionWorker`).

**Comps.** A Thing's behaviour is assembled from small parts. A `ThingDef` lists `comps` (Refuelable, Flickable,
Glower, Rottable, Explosive...), each with its own settings in the XML. A campfire is "Refuelable + Glower +
HeatPusher". A new kind of object is usually a new combination, not new code.

**Inheritance in data.** A Def can have `ParentName` and inherit everything from an abstract parent:
`MealBase` holds what all meals share, and `MealSimple` only says what differs.

**Patching.** Mods don't copy a Def to change it. They ship small XML patches ("set the nutrition of
MealSimple to 1.0") that apply in load order. Many mods can change the same Def without overwriting each other.
For code, mods use Harmony, which inserts code before or after any game method.

### Rehearsal today

`backend/catalog/base.json` is our Def file for objects, and `mine/` is loaded after it. Kinds already combine
small behaviours (`portable`, `surface`, `contains`, `on_top`, `state_rules`), which is the same idea as Comps.
Everything else (thoughts, traits, events, interactions) is free text written by the model or the builder.

### What to take

1. **More kinds of catalog entry**, not only objects: thoughts (section 3), traits (section 4), needs (section 5),
   events (section 9). Same file format, same `mine/` override, same builder tools to write new ones.
2. **Parents in the catalog.** `apple`, `orange`, `banana` each repeat "portable, Eat, leaves a core". A
   `"parent": "fruit"` field would let them share it. Small change in `catalog.py`.
3. **Patches instead of copies, later.** Today a scenario keeps a copy of each catalog entry it uses. If many
   people make their own objects, "change one field of the base entry" will be easier to merge than copies.
   Not needed yet.

## 3. Thoughts and mood

This is the system Rehearsal copied first, so it's worth knowing in detail.

**A ThoughtDef** holds:

- `stages`: one or more levels, each with a label, description and mood value. "Sleeping in the cold" has
  stages by how cold. "Insulted" has one.
- `durationDays`: how long a memory thought lasts.
- `stackLimit` and `stackedEffectMultiplier`: how many copies can be active, and how much each extra copy counts.
  The usual multiplier is 0.75, which is where Rehearsal's `STACK_FACTOR` came from.
- `nullifyingTraits`: traits that cancel it. A psychopath gets no thought from a colonist's death.
- for social thoughts, `opinionOffset`: the same Def can lower mood and lower opinion of one person.

**Two kinds of thought:**

- **Memory thoughts** happen once and fade: "Insulted by Sam", "Ate a fine meal".
- **Situational thoughts** are true while something is true, and code checks them every so often
  (`ThoughtWorker`): "in a dark room", "wearing ugly clothes", "a rival is nearby", "the room is impressive".
  No event creates them. They come and go as the world changes.

**Mood moves slowly.** The thoughts add up to a target mood. The mood bar moves toward the target over hours, it
doesn't jump. A sudden insult shows on the bar, but the person's state catches up.

**Opinion** of another person is the sum of social thoughts about them, both memories ("had a deep talk with
Sam: +x") and situational ones ("Sam is ugly", "Sam is annoying" from Sam's traits).

### Rehearsal today

`Thought` is `{label, mood, minutes_left, kind}`, all written by the model. `kind` plus `repeats` does stacking.
Mood is `base_mood + sum`, applied at once. There are no situational thoughts: if the TV is loud, nobody feels it
unless the model happens to write a thought about it.

### What to take

1. **A thought catalog.** Entries like:

   ```json
   "interrupted":        { "label": "Interrupted", "mood": -4, "minutes": 20, "stack": 3 },
   "insulted":           { "label": "Insulted by {name}", "mood": -8, "minutes": 240, "opinion": -10,
                           "stack": 3, "cancelled_by": ["thick-skinned"] },
   "apology_accepted":   { "label": "{name} apologised", "mood": 3, "minutes": 60, "opinion": 4 }
   ```

   The scene prompt lists the thought ids near the top (a few dozen to start), and an effect becomes
   `{"thought": "insulted", "by": "sam", "reason": "called my plan naive"}`. The reason stays free words, so the
   inspector still shows why. When nothing fits, the model can still write a free thought, and it goes in the gap
   log (kind "made up"), the same way errands do. Common made-up ones become catalog entries.

   What this buys: the same moment gives the same numbers in every run, so 1,000 runs can be compared; numbers
   can be tuned in one place; and the prompt gets shorter, because the model no longer needs rules on how big a
   change should be (the ±20 limit in `engine.py` becomes a safety net instead of the main rule).

2. **Situational thoughts, worked out by code, no model call.** Each has a check run whenever the clock moves:
   - "The TV is loud" (near an object in a noisy state)
   - "Standing in the rain" (outside, weather event)
   - "Coffee's gone cold" (holding something with that condition)
   - "Sam is here" (someone they dislike, opinion below −40, in their scene)
   - "Cramped" (more people in the area than it has seats)

   These are cheap and make the world feel present in the mood panel. The model sees them in each person's block,
   so it can play them ("rubs her temples at the noise").

3. **Mood that moves toward its target**, at a few points per game minute. The inspector shows both ("mood 42,
   heading to 30"). This stops a single −15 thought from tipping someone into a break the same second, which
   matters once breaks have tiers (section 6).

## 4. Traits

A `TraitDef` doesn't only describe someone. It changes numbers:

- **Stat changes**: "Fast walker" moves faster. "Pessimist" has −6 mood all the time.
- **Thought changes**: cancels some thoughts (`nullifyingTraits` on the thought side), or gives its own
  situational thoughts ("Ascetic" likes a plain room).
- **Mental break changes**: "Volatile" breaks sooner, "Iron-willed" later. Each trait also lists which kinds of
  break it allows or makes likelier.
- **Social changes**: "Abrasive" makes slights likelier, "Kind" makes kind words likelier. Other people's opinion
  is changed by some of your traits ("Annoying voice").
- **Degrees**: some traits are a scale (Neurotic, Very neurotic; Optimist ... Depressive).
- **Conflicts**: a trait lists the ones it can't go with.

### Rehearsal today

`traits` is a list of words ("defensive", "conflict-avoidant") for the model to read. The library's `lets_go` is
the one trait-like field that changes a number (how long hurts last, ×0.25 to ×30). That field has the right
shape.

### What to take

Keep the free words; they're the best way to describe a real person. Add a small set of **mechanical traits**
from the catalog that change numbers the same way `lets_go` does:

- "thin-skinned": criticism thoughts ×1.5
- "slow to anger": breaks happen 10 points later
- "holds grudges": already `lets_go`
- "needs to be liked": opinion thoughts about them hit mood too

The builder and the interview would pick them from the person's description, and the person card shows them
apart from the free words. The model still plays the free words; the catalog traits make the numbers fit.

## 5. Needs

Each pawn has needs (`NeedDef`): food, rest, recreation, comfort, beauty, outdoors. Each is a bar from 0 to 1 that
falls over time and rises when something fills it. A low need gives a thought at set levels ("Hungry",
"Ravenous"), and the AI's priority list sends the pawn to fix it.

### Rehearsal today

None. `today` ("tired after a double shift") is text for the model. Routines run on clock times, not on how
someone feels.

### What to take

A few needs that matter in a conversation, with no model call:

- **tired**: falls through the evening, faster after `today: double shift`. Low: "Worn out" thought, shorter
  temper (breaks 5 points sooner).
- **hungry**: falls until they eat. Eating an apple (a use that already exists) fills it.
- **wants a smoke / a drink / some quiet**: from habits. Low: starts the matching routine.

Needs give routines a reason to start ("Sam is restless; goes out for a smoke") instead of only a clock time,
and give the player things to notice and use ("she's starving, maybe don't do this before dinner"). They also
make two runs of the same scenario differ in a way that's explained: the talk at 9pm goes worse than at 6pm
because Dad is tired, and the inspector shows it.

Keep it to 2 or 3 needs per person, from their habits. RimWorld's full set is for survival, not talk.

## 6. Mental breaks

Three thresholds, by default at mood 35% (minor), 20% (major) and 5% (extreme). Under one, a break isn't
certain: it has a mean time between breaks, so the lower the mood and the longer it stays there, the likelier.
Which break happens depends on traits and the situation (`MentalBreakDef`): minor ones are sulking or a food
binge; major ones are a tantrum or a sad wander; extreme ones are running off or a fight. After a break the pawn
gets **Catharsis**, a big positive thought for a few days, so breaks don't chain.

### Rehearsal today

One threshold (`BREAK_MOOD = 15`): below it, the person can leave. `when_upset` in the library ("goes quiet and
starts cleaning") describes what they really do.

### What to take

- **Three tiers, by chance.** Minor (below 35): their `when_upset`, as an errand ("starts cleaning"). Major
  (below 20): they leave the room, slam a door, or say the thing they never say (`unsaid`). Extreme (below 8):
  they leave the house, or the conversation ends.
- **By chance per game minute, not at once.** The same mood can give a break in one run and not in another. Over
  1,000 runs that gives "Dad walks out in 30% of runs", which is the useful result.
- **Relief afterwards.** A short "let it out" thought after a break, so the scene can move on.

This fits the project well, because how someone breaks is exactly what a person rehearsing wants to see.

## 7. Social interactions

Pawns near each other talk on their own every so often. Each kind of talk is an `InteractionDef` (chitchat, deep
talk, slight, insult, kind words, romance attempt...). How likely each is depends on opinion and traits
(`InteractionWorker.RandomSelectionWeight`): people who dislike each other slight each other more. Each gives
thoughts to the one who started it and the one it was aimed at. The text in the log comes from a grammar
(`RulePackDef`): `[INITIATOR_nameDef] and [RECIPIENT_nameDef] chatted about [topic]`, with lists of topics.
An insult can lead to a social fight, by chance based on opinion and traits.

The text is thin, and players fill in the rest (section 12).

### Rehearsal today

The model writes every line, and it's much better at it than a grammar. That part shouldn't change.

### What to take

The **weights**, not the text. When the model writes a scene, it already decides who says what. But nothing
makes Theo, who dislikes Sam (opinion −50), more likely to take a jab at him than someone neutral, except what the
model happens to notice. Ideas:

- Put a short "how these two feel about each other" line per pair in the scene prompt, with the number and the top
  reason. (Each block shows opinions today; a per-pair line is easier for the model to act on.)
- For the 1,000-run plan, code could roll for small incidents before the call ("Theo will needle Sam this
  scene"), weighted by opinion and traits, and put it in the prompt. The model writes it; the dice decide if.
  That gives variation that follows from the characters, which is what replay wants (eval/replay/DESIGN.md).

## 8. Jobs, errands and who does what

RimWorld's AI, from top to bottom:

- **ThinkTree**: a priority list each pawn walks every so often. Roughly: in danger? hurt? a mental break? a
  starving need? then work, then recreation, then wander. The first branch that returns a job wins.
- **WorkGiver**: one kind of work ("haul things to storage", "cook meals"). It looks for something to do and
  returns a Job.
- **Job**: what to do and to what ("haul this meal to that shelf").
- **JobDriver** turns the job into **Toils**: small steps run in order (go to the meal, pick it up, go to the
  shelf, put it down). Each toil can have fail conditions: if the meal disappears, the job ends.
- **Reservations**: before starting, a pawn reserves the things it will use, so two pawns don't both walk to the
  same meal.
- **Designations**: the player marks things ("cut this tree"), and work givers pick them up.

### Rehearsal today

Errands are Jobs, errand steps are Toils, routines are a simple ThinkTree (the first one due wins), and `needs`
(fetch the lighter or give up) is a fail condition. This is the same design, built independently.

### What to take

- **Reservations.** Two people's errands can both walk to the last apple, or both sit in the same armchair.
  When an errand starts, it should claim what it will use (the apple, the seat); others skip it or pick another.
  Small and prevents odd moments once more people run errands.
- **Fail conditions on every step**, not only `needs`: if the thing a step uses is gone, or the door it needs is
  locked, the errand stops with a short thought, the way missing a lighter does now.
- **A priority order for what starts next**: a break, then a need that's very low (section 5), then a set-up at
  its time, then a routine, then idle. Today it's "set-up, else first due routine". Writing the order down as a
  list in one place makes it easy to add to.

## 9. The storyteller and incidents

The storyteller decides when events happen. Each one (`StorytellerDef`) is made of parts that each roll for
events on their own schedule: "a threat every few days, on and off", "a good event now and then". Cassandra
builds tension and gives breaks; Phoebe leaves long calm gaps; Randy is random. How big a threat is depends on
"threat points", from how rich and strong the colony is, adjusted up or down by how it's been going (pawns lost
recently lowers it).

Each event is an `IncidentDef`: its category (threat, good, misc), a base chance, how many days before it can
happen again, what it needs to be possible (a target, the season), and a worker class that makes it happen.

### Rehearsal today

`storyteller.py`: events written in the scenario, in order, each with a 35% chance per turn once its time comes,
and certain 5 minutes later. TODO.md has "Storyteller: nathan fielder?".

### What to take

1. **Events as a catalog**, not only per scenario: "the phone rings", "someone knocks", "the kettle whistles",
   "a text from work", "the dog barks at the door", each with what it needs (a phone in the scene, a dog), how
   often it may happen, and what it does (a sound, a thought, someone arrives). The builder adds scenario-specific
   ones as today.
2. **A storyteller that watches tension.** Measure tension from the moods in your scene (how far below base, how
   many negative thoughts). If the talk has been calm for a while, pick an interruption; if it's very tense,
   wait, or pick a relief (the food arrives). That's Cassandra's rule, and it fits rehearsing: you want to
   practise staying on track when interrupted, but not while you're mid-sentence about the hard part.
3. **A storyteller choice per scenario**, like RimWorld's difficulty: "calm" (few interruptions), "real life"
   (a normal evening), "Fielder" (tries the complications most likely to throw you, from what you said you're
   practising). The last one is where the TODO's idea fits.

## 10. Ticks, regions and level of detail

**Ticks.** Game time is 60 ticks a second at normal speed. Things that don't need every tick use `TickRare`
(every 250 ticks) or `TickLong` (every 2,000). In 1.6, the **variable tick rate** lets things off screen or
zoomed out update about 4 times a second instead of 60, using the time passed since their last update.

**Regions.** The map is cut into regions (small walkable patches) linked at their edges. Rooms are groups of
regions. "Can this pawn reach that?" is a search over a few hundred regions instead of thousands of tiles. Rooms
keep stats (temperature, how impressive, how clean, what role: bedroom if it has a bed) that are recomputed only
when something in the room changes.

### Rehearsal today

Rehearsal's expensive part is a model call (seconds), not a tick (microseconds), so most of this doesn't matter.
But the idea of level of detail is the same as LIFE.md's rings (near: every line; around: errands and summaries;
away: nothing), and the variable tick rate confirms it: update far things less often and with bigger time steps.

### What to take

- **Room stats from what's in them**, worked out by code: crowded or empty, noisy (TV on), dark, messy (things left
  on surfaces). They feed situational thoughts (section 3) and the area description in the prompt, so the builder
  doesn't have to write "a cramped kitchen" by hand.
- **A room's role from its furniture**, like RimWorld's bedroom-if-bed: an area with a bed is a bedroom, so
  walking in uninvited can give the owner a thought.
- Regions are not worth it until maps are far bigger. The TODO note on map size in prompts is the nearer problem.

## 11. Group plans (Lords)

When several pawns act together (a raid, a party, a caravan, a ritual), a **Lord** runs them. Its `LordJob`
builds a graph of stages (`LordToil`): gather, then party, then go home. **Triggers** move it from one stage to
the next: time passed, someone hurt, half the group gone, it got dark. Each stage gives every member a **duty**
("stand near the fire", "attack the nearest enemy"), which slots into their own priority list.

### Rehearsal today

`Commitment` and `World.suggestion`: when your scene agrees to "go outside", the others wait for you and come
along. It's one stage with one trigger (you press the button, or they give up).

### What to take

Group plans with stages and triggers, for moments that are really group activities: dinner (gather at the
table, eat, clear up), a party (arrive, mingle, cake, leave), a family meeting. Each stage gives members a place
and an activity; triggers move it on (30 minutes passed, the food is gone, someone left in anger). The
Thanksgiving scenario is the obvious test: today nothing makes dinner start or end. The model would still write
what people say; the plan decides where they are and what they're doing.

## 12. Story, not simulation

Tynan Sylvester calls RimWorld a "story generator", not a game that tells a story. His main ideas:

- **Apophenia**: players see more meaning than the mechanics hold. A log line "Sam insulted Theo" plus Theo's
  low mood is enough for the player to build a whole story about their feud. So the game shows simple, clear
  causes ("−10 Insulted by Sam") and lets the player do the rest.
- **Show the reasons.** Every number in RimWorld can be opened to see where it came from: mood as a list of
  thoughts, opinion as a list of memories, a stat as base plus each modifier.
- **Things should be about people.** Mechanics that only touch objects make weak stories; mechanics that
  create feelings and relationships make strong ones.
- **Tales.** Memorable events are saved as tales ("Sam rescued Theo from the fire"), which later show up in art
  descriptions and memories. Big moments outlive the day they happened.

### Rehearsal today

Already doing most of this: the mood and opinion panels with reasons, the log, long-term memories ("End and
remember"), which are Tales by another name.

### What to take

- **Every number gets a breakdown in the inspector**: mood is base + each thought (done); add "heading to"
  (section 3), break chances (section 6), need levels (section 5).
- **A model makes the text so good that apophenia isn't needed as much**, but the rule still holds for numbers:
  keep the causes short and few, so the player can read them at a glance and learn from them. That's the point of
  a rehearsal.

## 13. What to build, and whether it should be code or AI

RimWorld uses fixed rules because it had no model. Rehearsal does, so each idea above should be checked again.
The model can sit in three places, at three costs:

- **Once, when the scenario or character is made** (the builder or the interview). Costs nothing during play.
  The model reads the description and writes numbers or rules that code then runs.
- **Inside the scene call that already happens.** No extra wait: one more field in the answer.
- **A new call.** Adds seconds to a turn.

Code is the right choice for bookkeeping, for anything that runs every game minute, and for anything that must
happen when nobody gets a call (people away from you). The model is the right choice where the answer depends
on who the person is and what was said.

| # | What | Code or AI | How |
|---|---|---|---|
| 1 | Measure first: run one moment 10 times and look at how much the thought values differ | test | If the spread is small, skip the thought catalog |
| 2 | Situational thoughts (TV loud, cold coffee, someone disliked nearby) | AI writes, code runs | The builder writes which ones matter for each person ("Mom hates the TV on at dinner"); code checks them every minute |
| 3 | Breaks | code decides when, AI decides what | Code rolls the chance from mood; the scene prompt says "Dad is at his limit"; the model plays it from `when_upset` and `unsaid` |
| 4 | Group plans (dinner, party) | AI writes, code runs, AI can end a stage | The builder writes the stages; triggers are time, an object's state, someone leaving, or the scene saying so |
| 5 | Storyteller | code decides when, AI decides what | Code watches tension and waits between events; a director call (rare, in parallel) picks or invents the complication, using effects the game already has |
| 6 | Thought sizes | AI with a scale | The model keeps choosing sizes, but against a fixed scale in the prompt (−3 small slight, −8 insult, −15 betrayal) and a kind that sets how long it lasts and how it stacks. Only if step 1 shows a wide spread |
| 7 | Traits as numbers | AI, once per person | The interview turns free words into the few numbers code uses (break threshold, `lets_go`, need rates), saved in the character file. No trait catalog |
| 8 | Mood moves toward its total | code | Arithmetic |
| 9 | Reservations, fail conditions on errand steps | code | Bookkeeping that must be exact and runs off screen |
| 10 | Needs | AI writes, code runs, low priority | The builder picks 1-2 from habits; code lowers them over time |
| - | Parents in the catalog | drop | The builder writes entries; repetition costs it nothing |

**Result of step 1 (2026-12-14, `scripts/thought_spread.py`, 3 moments x 10 runs, Opus):** the numbers barely
move. Priya told of a resignation: −12 to −14 every run, 240 minutes every run. Sam told about the lease: −10 to
−14, 240 minutes. Marcus called sloppy: −5 to −6, 90 to 120 minutes. The words differ ("Blindsided by
resignation", "Can't cover rent alone"), the meaning doesn't. The prompt's scale ("small things ±2 to 5, big news
10 to 20") already works like a catalog. Two other things showed up: big news always hits the 4-hour cap, and the
model almost never changes opinions (1 opinion change in 31 runs, even after "your code review was sloppy").

Fixed the same day: thoughts can now last up to a day, with example lengths in the prompt; and the missing
opinions were a bug, not the model. It wrote opinions about `"player"`, the player's id is `"you"`, and the engine
dropped them without a word. `engine.who` now accepts "player" and names. After both: Marcus's opinion of you
drops −5 to −6 in 10 of 10 runs, Priya's −4 to −6 after the resignation, and Sam's moves −4 to +2.

What changed from the first draft: the full thought catalog and the trait catalog are dropped or made
conditional, because the model judges "how much did that hurt *this* person" better than a table. A fixed table
was RimWorld's answer to not having that judgment. The pattern that keeps coming back is **the model writes the
rule once, code runs it every minute**, which is how routines and errands already work.

What not to take: RimWorld's survival needs, its region system, its text grammar (the model writes better
lines), and its threat points (there are no raids).

## Sources

- [RimWorld on Wikipedia](https://en.wikipedia.org/wiki/RimWorld): release dates, team.
- [Update 1.7 is out now (Steam)](https://steamcommunity.com/games/294100/announcements/detail/672887440046817634),
  [Ludeon on X](https://x.com/LudeonStudios/status/2128600573369016556),
  [PC Gamer](https://www.pcgamer.com/gaming-industry/game-development/rimworld-drops-unity-for-its-own-in-house-engine-says-your-saves-still-work-so-do-most-mods-and-the-whole-thing-runs-twice-as-fast/),
  [GameLeap](https://www.gameleap.com/articles/rimworld-1-7-waylith-engine-update): the Waylith engine.
- [RimWorld 1.6 Mod Updates (wiki)](https://rimworldwiki.com/wiki/Modding_Tutorials/RimWorld_1.6_Mod_Updates) and the
  [1.6 modder primer](https://docs.google.com/document/d/1b7tgCQL6XQ5yZXdnwD_sdxd5p6ctynlQUdDaYqpnfro/export?format=pdf):
  variable tick rate.
- [Ticks (wiki)](https://rimworldwiki.com/wiki/Ticks): tick, rare tick, long tick.
- [Def Types (modding wiki)](https://rimworldmodding.wiki.gg/wiki/Def_Types) and
  [Things, ThingDef and Components](https://github.com/roxxploxx/RimWorldModGuide/wiki/SHORTTUTORIAL%3A-Things-and-ThingDef-and-Components):
  Defs and Comps.
- [Example Mending Job (wiki)](https://rimworldwiki.com/wiki/Modding_Tutorials/Code_MendingJob) and
  [From ThinkTree to Toil (forum)](https://ludeon.com/forums/index.php?msg=177011): jobs and toils.
- [GDC 2017: Contrarian, Ridiculous, and Impossible Game Design Methods](https://gdcvault.com/play/1024686/-RimWorld-Contrarian-Ridiculous-and),
  [How RimWorld generates great stories (RPS)](https://www.rockpapershotgun.com/2016/08/12/how-rimworld-generates-great-stories),
  [How do you create apophenia? (Stanford GDT)](https://gdt.stanford.edu/how-do-you-create-apophenia/): story
  generator and apophenia.
- Thoughts, traits, needs, mental breaks, interactions, Lords, storytellers and regions: the game's own XML
  (Core/Defs) and the RimWorld wiki pages on each. These parts are from my own knowledge of the game's files and
  wiki, not from a page read for this note; check exact numbers in the game files before copying them.
