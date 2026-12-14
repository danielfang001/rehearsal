# People who get on with their lives (design)

Status: first version built (all six steps below), December 2026. How it works now: docs/MECHANISMS.md section
15. Covers two items in TODO.md: "characters that act like real people" and "level of detail".

Built differently from this design:
- The library has no separate `routines` field: its existing "Habits" field is where routines start (its hint
  now asks for when and what they need). Routines on a map live in the scenario, written by the builder.
- No random "forgets what they need" setting: a set-up does it on purpose (the lighter left on the counter).
- Idle people don't wait for news to be handled first; only a recent conversation counts as busy. Otherwise
  someone who saw another person walk by would never start anything during a long wait.
- "Around" ring: people meeting get a summary call as before; the saving is that someone alone who only saw
  errands go by gets no call.

## What's wrong today

- People only act when something new reaches them: someone speaks, or an event happens. Two roommates whose talk
  has ended stand still until you come back. Someone alone never does anything.
- What they're doing is one line of text (`activity`: "cooking dinner"). Nothing on the map changes because of it:
  the pot isn't on, nobody walks to the fridge.
- Every action near you costs a model call. Far away, people don't act at all, so there's nothing to save money
  on yet.
- You can script an event ("Jordan's door opens"), but not a small piece of someone's life ("Sam goes out back to
  smoke and has left the lighter in the kitchen").

## The idea: errands

An **errand** is one small thing a person sets out to do, as steps the simulator can carry out by itself:

```
Sam: have a smoke on the back step
  needs: a lighter
  1. go to the back step          (walk)
  2. smoke                        (8 minutes)
  3. come back to the kitchen     (walk)
```

Steps use what the game already has: walking, object uses ("make a coffee", "run the dishwasher"), holding and
giving things, states that end by themselves. **The simulator runs errands with no model call.** People walk,
the dishwasher runs, the coffee ends up in someone's hand, whether you're there or not.

The model is only needed for two things:
1. **Words**, when someone is near you (they talk while making the coffee).
2. **Choosing** an errand, when the choice matters (see below).

### Where errands come from

1. **Routines** live in two places, and both count:
   - **The character library** (who they are, in every scenario): a new `routines` field, rows of what, when
     and what it needs. From Sam's habit "smokes on the back step after dinner": `after dinner, every ~40
     minutes: have a smoke on the back step, needs a lighter`. Editable in the Characters tab and from "More…"
     in the builder.
   - **The scenario** (tonight): what this evening adds or changes. At a birthday party Sam hands out drinks
     and lights the candles; his smoke break still happens, just less often. The builder writes these from
     the scenario, and you edit them in the person's card.
2. **Scenes**: a scene call can start an errand for someone in it ("I'll grab us some drinks"). That's a new
   field in the scene's answer, like the suggested move is today.
3. **Set-ups** you write on purpose, for the rehearsal (see "Setting moments up").
4. **Idle**: someone with nothing going on and no news picks their next routine that's due. That's a rule, no
   model call. It fixes the frozen scenes. How often: see "How often idle people pick something".
5. **Mood**: what you do to them changes what they do. Their library field "when they're upset" ("goes quiet
   and starts cleaning") becomes errands that start when their mood drops low; a good mood favours sociable
   ones (offering drinks, joining you). So hurting Sam's feelings can send him out back for a smoke, early.

### From a list, or made up?

Both. A person picks from the object uses first, because those are real: they walk there and the state changes.
If nothing fits ("water the plants" with no watering can), the errand can have a made-up step with a place to go
and a time, like a Do step of yours. Each made-up step goes in the gap log, so common ones become real object
uses later (by the builder, or by self-evolution).

## Things going wrong

An errand can say what it **needs** (a lighter, keys, the coffee). The simulator checks when the step comes:

- Sam gets to the back step and isn't holding a lighter.
- Where's the lighter? If it's an object on the map (on the kitchen counter), Sam walks back for it and returns.
  If there isn't one anywhere, Sam gives up the errand, and gets a small thought ("annoyed: no lighter", -3).
- You see it happen, and if you're near, the scene call knows ("you went out for a smoke and forgot the
  lighter"), so Sam might grumble about it.

Nothing is random unless you want it: a scenario setting can add a small chance that someone forgets what an
errand needs, so these moments happen on their own sometimes.

## How often idle people pick something

By game time, not by turns, because one turn of yours can be 15 seconds or 30 minutes. My proposal:

- It's checked whenever game time passes, like the timers that end a dishwasher run.
- Someone is **idle** when they have no errand, no news, and aren't in a conversation. After 3 to 6 idle game
  minutes (a different number per person, fixed by the scenario's seed so a rewind replays the same), they
  start their next routine that's due. If none is due, they stay with their activity and check again later.
- Routines have their own rhythm ("every ~40 minutes", "at 7:45", "after dinner"), so a person doesn't do
  something every 5 minutes just because they're idle.
- In your scene, at most one person starts something per round, so a conversation isn't drowned out by
  everyone wandering off at once. Someone talking to you doesn't start an errand unless the scene says so.

To find the right numbers, play the roommates scenario with only this built and watch: does the flat feel
alive, or busy? The numbers are settings, easy to change.

## "They wouldn't do that"

The ✎ on a line already teaches a character file what the real person would say or do instead. It works the
same way on errands: an errand shows in the log ("Sam goes out back for a smoke"), so ✎ on it lets you say
"Sam quit smoking last year; he'd go for a walk instead". Claude then changes his routines in the library,
not only the one line.

## Setting moments up

For rehearsal, you want control: "make sure Sam is out back when I get home". A **set-up** is an errand with a
time:

```
at 7:45: Sam has a smoke on the back step; the lighter starts on the kitchen counter, not in Sam's hands
```

Set-ups are written in the builder ("have Sam go out for a smoke around quarter to eight and forget his lighter")
and stored with the scenario, next to the events it already has. They replace the simplest scripted events, and
work with the storyteller later: a storyteller would be something that writes set-ups as the run goes.

## Level of detail

Errands are what make level of detail possible: they run everywhere for free, so the only question is **where to
spend model calls**. Three rings, by what each person can perceive of you:

| Ring | Who | What runs |
|------|-----|-----------|
| Near | in your scene (can see or hear you) | errands, plus a scene call with every line, as today |
| Around | on the map, but not in your scene | errands only; a scene call only when two of them meet and talk, written as a summary (a folded clip, like today's) |
| Away | left the map | nothing moves; when they come back, they arrive from wherever their errand says |

Switching rings needs no special step:
- When someone comes into view, they're already mid-errand on the map (walking back in for the lighter), and
  their scene prompt says what they've done while you weren't there, from their errand log and any folded clips.
- When you leave, their errand carries on; they just stop getting line-by-line calls.

This also helps speed: today a turn waits on a call for every scene with news. With rings, only the scene you're
in needs a line-by-line call; scenes around you are summaries or no call at all.

## Build order

1. **Errands, run by the simulator**: the data (goal, steps, needs), running steps as game time passes (walk,
   uses, waits), and showing them: the step someone's on is their visible action. No model call.
2. **Routines and idle picking**: the `routines` field in the library and in the scenario, the builder writing
   them, idle people starting the next one due. Frozen scenes stop.
3. **Needs and going back**: checking what a step needs, fetching it or giving up. Mood starting errands.
4. **Scenes start errands**, errands that meet start a scene, made-up steps go in the gap log, and ✎ on an
   errand changes the routines.
5. **Set-ups** in the builder.
6. **Rings**: who gets line-by-line calls, who gets summaries, who gets none.

Each step is playable on its own. After step 2, the roommates scenario already looks alive with no extra model
calls.

## Open questions

- Decided: when two people's errands meet (Sam's smoke, Jordan taking out the trash), that's a scene call, even
  when you're far away (written as a summary then). The interactions are the best part.
- Decided: routines live in the character library and in the scenario, and both count.
- Decided: mood changes errands (see "Where errands come from"), and ✎ works on errands too.
- Open: the idle numbers above are a first guess, to tune by playing.
