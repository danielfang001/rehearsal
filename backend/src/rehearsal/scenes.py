"""Model calls, one per scene.

A scene is a group of people who can see or hear each other. Each scene gets one call that
returns a clip: a summary, a few timed key moments, and the outcome (mood and opinion changes,
where people end up, what they're doing). In detail mode, used for scenes the player is in, the
call also writes the line-by-line beats. Otherwise the beats are written later, only if someone
expands the clip, and they must match the outcome already stored.

Every person's block in the prompt is marked as known only to them. A scene shares a call
because its members perceive the same conversation; private knowledge still has to stay private.
"""

import json
import logging
import os
import random
import threading
from datetime import datetime
from pathlib import Path
from typing import Protocol

from pydantic import BaseModel

from rehearsal import catalog, llm, uses
from rehearsal.perception import perceive
from rehearsal.state import Beat, Clip, ClipEffect, ClipEnd, ErrandStep, Moment, World
from rehearsal.world_map import SEATS, area_of, where


class SceneErrand(BaseModel):
    """Something a character sets out to do on their own after this clip ("I'll grab us some drinks")."""

    character: str  # id
    goal: str  # "get drinks from the kitchen"
    steps: list[ErrandStep]


class SceneOut(BaseModel):
    summary: str
    duration_seconds: float
    moments: list[Moment]
    effects: list[ClipEffect]
    ends: list[ClipEnd]
    beats: list[Beat]
    player_should_respond: bool
    suggest_label: str
    suggest_move_to: str
    companions: list[str]
    drops_plan: list[str]
    errands: list[SceneErrand] = []
    drops_errand: list[str] = []


class ExpandOut(BaseModel):
    beats: list[Beat]


# What the scene's model writes: the story in words. The planner turns each action into steps (actions.plan_all),
# and that makes the SceneOut the simulator runs.

class DraftBeat(BaseModel):
    at: float
    character: str
    says: str
    action: str
    causes: list[str]


class DraftErrand(BaseModel):
    character: str
    goal: str


class SceneDraft(SceneOut):
    beats: list[DraftBeat]  # type: ignore[assignment]
    errands: list[DraftErrand] = []  # type: ignore[assignment]


class ExpandDraft(BaseModel):
    beats: list[DraftBeat]


class Leak(BaseModel):
    character: str  # id
    line: str  # the line or action, as written
    why: str  # what they couldn't know, and why: "heard nothing of the talk in the kitchen; door was shut"


class LeakOut(BaseModel):
    leaks: list[Leak]


log_ = logging.getLogger(__name__)

# Every leak the check catches is saved here, one JSON line each, so the causes can be found and fixed at the
# source (what the prompt shows, the rules, or the checker itself). Git ignores it: it can hold real people.
LEAKS_DIR = Path(os.environ.get("REHEARSAL_LEAKS") or Path(__file__).resolve().parents[2] / "leaks")
_leak_lock = threading.Lock()  # scenes run in parallel


def save_leaks(w: World, members: list[str], leaks: "list[Leak]", draft: "SceneOut", rewrite: "SceneOut") -> None:
    def lines(o: "SceneOut") -> list[str]:
        return [f"{b.character}: {b.says or '*' + b.action + '*'}" for b in o.beats if b.says or b.action]
    known = {c.id for c in w.characters}
    entry = {
        "at": datetime.now().isoformat(timespec="seconds"), "scenario": w.scenario_id, "turn": w.turn,
        "members": members, "leaks": [l.model_dump() for l in leaks],
        # what each leaking person was shown: the leak is either in here (a bug in what we show) or not (the model)
        "blocks": {l.character: _blocks(w, [l.character]) for l in leaks if l.character in known},
        "draft": lines(draft), "rewrite": lines(rewrite),
        "still_there": [l.line for l in leaks if any(l.line in s for s in lines(rewrite))],
    }
    try:
        LEAKS_DIR.mkdir(parents=True, exist_ok=True)
        with _leak_lock, open(LEAKS_DIR / f"{datetime.now():%Y-%m-%d}.jsonl", "a") as f:
            f.write(json.dumps(entry) + "\n")
    except OSError as e:
        log_.warning("couldn't save leaks: %s", e)

LEAK_SYSTEM = """You check one scene of a life simulation for leaks. A leak is a character saying or doing something
that uses a specific fact they couldn't know: something said where they couldn't hear it, someone's private
plans, news nobody told them. For each character you get everything they know (their block: what they see,
what they heard and how clearly, their private knowledge, beliefs and memories), then their lines in the draft.

Flag only clear cases. These are NOT leaks: guesses and suspicions that their block makes reasonable ("you've
been weird all week"), reacting to what they can see (someone crying, packed boxes), small talk, things anyone
would know, and asking what's going on. If they heard only fragments, reacting to the fragments is fine.
Return an empty list when there are no leaks. In `why`, refer to people by name, never he/she."""


class Director(Protocol):
    name: str

    def scene(self, w: World, members: list[str], detail: bool, rng: random.Random) -> SceneOut: ...

    def expand(self, w: World, clip: Clip) -> list[Beat]: ...


# ---------------------------------------------------------------- prompts

SYSTEM = """You run the non-player characters in one scene of a realistic simulation of everyday life.
Realism matters more than drama or kindness: real people get defensive, change the subject, miss the point,
remember slights. They also have ordinary days: most of the time nothing big is about to happen.
Nobody knows what the player plans or wants. A character knows only their own block: what they see, what
they've heard, and their private knowledge. If the player walks in, that's a person walking in; don't hint at,
expect, or guess at news unless the character has a concrete reason in their block.

A scene is a group of people who can see or hear each other. You get one block per character,
marked as known ONLY to that character: what they see, what they've heard (exactly as they heard it:
fragments if they were far, nothing if they couldn't hear), their private knowledge, mood and opinions.
A character acts only on their own block. Never let one character use what only another knows.
Sounds: the only sounds are the ones in a block's "You can hear" and what people say and do. Don't mention
music, a TV, traffic or any other sound that isn't listed. "About you" is how a character hears and sees (hard
of hearing, headphones on): play it, and remember their block already shows only what they caught.

Write what happens next in this scene, from now until a natural pause, as a clip:
- `summary`: one plain sentence ("Marcus asks what's going on; Priya keeps typing").
- `duration_seconds`: realistic length (a short exchange 10-30, an argument 30-90, nothing much 5-15).
- `moments`: 1-4 key moments with `at` (seconds from the start of the clip) and a short text.
- `effects`: mood thoughts (kind "thought": delta -20..20, minutes 1-1440, label like "Blindsided by news")
  and opinion changes (kind "opinion": `about` a character id, delta -20..20, label = the reason).
  Give each a unique id: t1, t2... for thoughts, o1, o2... for opinions. Small things +/-2 to 5, big news 10-20.
  How long a thought lasts: a small thing 10-30 minutes, something that stings 1-2 hours, big news the rest of
  the day (up to 1440).
  A thought is how someone feels; an opinion is how they feel about a person. When someone feels differently
  about a person because of what that person did or said to them, add an opinion change about that person too,
  not only a thought: a mild jab -3, embarrassing them in front of others -8, a betrayal or a lie found out -15,
  a kind word or real help +3, standing up for them +8. One moment often gives both: being called sloppy in
  front of the boss is a thought (-6) and an opinion of whoever said it (-5). News that isn't done to them
  (someone else's plans, bad luck) is a thought only.
  Don't add effects for nothing. If a new thought is another case of a thought the character already has
  (another excuse, another interruption), set `repeats` to that thought's exact label: repeats count less each
  time and only 3 of a kind stay. Otherwise `repeats` is "".
- `ends`: one per non-player character in the scene: `move_to` (landmark or area name, "near:<id>", or "" to stay),
  `activity` (what they're doing afterwards, ongoing: "typing the staffing plan"), and 0-2 `new_beliefs`
  (their own short notes on what's going on, from their point of view; can be wrong).
- `beats`: {beats_rule}
- `player_should_respond`: true if someone spoke to the player, asked them something, or is waiting on them.
- If the player proposes going somewhere together, or someone asks the player to come along, and someone agrees:
  `suggest_label` (button text, imperative: "Go out to the bench with Marcus"), `suggest_move_to` (the place),
  `companions` (ids of those who agreed; they wait for the player and go together). Otherwise "", "", [].
  Never move the player: they decide next turn.
- `drops_plan`: ids of characters who give up on something they agreed to (e.g. waited too long).
- `errands`: when a character sets out to do something on their own that takes a few steps or minutes ("I'll
  grab us some drinks", goes to wash up, steps out for a smoke), give it as an errand: `character` and `goal`, in
  plain words, saying what and for whom ("get two beers from the fridge for Marcus and me"). The simulator plans
  and carries it out after the clip, so don't also write it as beats. Usually [].
- `drops_errand`: ids of characters who stop what they were doing on their own (the block says if they're in the
  middle of something) because something more important came up. Usually [].
- Whenever an end has someone change place, set its `move_to` to where they end up. To stand in a doorway use
  at:<door id>; to sit use at:<seat id>. If no listed place fits, don't write the move.
  Describe people where they really are: the blocks say who is sitting on what and where everyone stands.
- Characters have their own lives. Usually 0-1 characters speak. Lines are short, real speech.
  Only talk to someone within ~4 tiles; walk over first otherwise. When nothing is aimed at them, they get on
  with their habits and their day (the block says what those are).
- Speak only as well as this person speaks. Most people don't name their feelings: they hint, joke, go
  practical, change the subject or go quiet. "I feel hurt that you didn't tell me" is rare in real life.
  If the block lists things they really say, use them for flavour, not in every line.
- What someone feels and what they say are often different. A thought can be -12 while they say "that's great,
  sweetie". Effects show the real feeling; lines show what they let out. Respect what they never say out loud.
- An apology or a good explanation softens things a little (+2 to 5). It doesn't cancel the hurt, and people
  often come back to it later. Don't resolve a conflict in one exchange.
- When two people want the same thing (the last apple, the bathroom, the good chair), what happens follows how
  they feel about each other: friends joke or share, people who dislike each other bicker or keep score.
- Breaks: the simulator decides when someone hits their limit. Their block then says BREAKING POINT, and this
  scene shows them breaking, the way THIS person does (their "when upset", their traits). Don't make anyone
  break without it; don't announce it as a rule. Minor: a small, visible crack (goes quiet and starts cleaning,
  snaps at someone, leaves the room for a minute). Major: a real outburst or walking off, and this is when what
  they never say out loud can come out. Extreme: they're done; they leave (the simulator walks them out after
  this scene) and their last words or action show why."""

ACTION_RULE = """An action is planned and carried out by the simulator from your words, so say plainly what the
  person does, with what, to whom, where: "takes a beer from the cooler and hands it to Marcus", "walks over and
  sits on the big sofa next to Nani", "finishes his apple", "pulls a dinner roll out of his pocket", "closes the
  den door". Only what the simulator can carry out happens; the rest is only words. The beat's own `character`
  does it: someone asking for a coffee doesn't make it, the one making it does. Use what they already hold; don't
  fetch another."""

BEATS_DETAIL = """the clip line by line: each beat has `at` (seconds from start, increasing), `character` (id),
  `says` (speech, or ""), `action` (what they visibly do, or ""), and `causes` (the ids of the effects this beat
  brings about; every effect is caused by exactly one beat).
  """ + ACTION_RULE
BEATS_COARSE = "leave empty ([]). Only the summary, moments and outcome are needed now."

EXPAND_SYSTEM = """You expand a summarized clip from a rehearsal simulator into its line-by-line beats.
The outcome is already decided and other things depend on it: the beats must pass through the key moments
at about their times, and lead to exactly the listed effects and end states. Each beat: `at` (seconds from
the clip start, increasing, within the duration), `character` (id), `says` (short real speech or ""),
`action` (or ""), `causes` (ids of the effects it brings about; each effect exactly once).
""" + ACTION_RULE + """
Characters act only on what they knew; their blocks show it."""


ANIMAL_RULES = """{name} is an ANIMAL ({kind}), not a person. Play {name} as a real animal of that kind:
- never speaks words. `says` is only its own sounds ("Woof!", "Mrrp", a hiss, a whine) or empty; everything
  else is `action` (sniffs, wanders off, watches, flinches, comes closer, eats, settles down)
- doesn't follow what people say. It notices names it knows, tone, movement, food and body language
- wants simple things: food, safety, comfort, play, attention from people it knows. Its thoughts and opinions
  are simple too ("the player smells like the bag of treats", "loud voices", "the stranger is near")
- its role says whose it is. A pet knows its people and the house; an animal that isn't anyone's (a stray, a
  wild animal, someone else's pet) is wary of people it doesn't know and may keep its distance or leave
- it moves on its own, more often than people do, and only where that animal could really go"""
SPECIES_NOTES = {
    "dog": """
- a dog: understands a few words ("walk", "treat", "sit", "outside", its name). Picks up on tension and
  sadness: may go quiet, lean on someone upset, or hide from raised voices. Follows its people around""",
    "cat": """
- a cat: does what it wants. Comes and goes, sits on things that are in use, ignores calls more often than
  not, and leaves when things get loud""",
}


def _blocks(w: World, members: list[str]) -> str:
    # never the title or premise: those say what the player plans, and the characters don't know that
    out = [f"SETTING: {w.setting}" if w.setting else "", f"TIME NOW: {w.time_str()}", ""]
    player = w.player()
    if player.id in members:
        out.append(f"The player ({player.id}) is in this scene. You don't control them.")
    for cid in members:
        c = w.char(cid)
        if c.is_player:
            continue
        out.append(f"=== {c.name} (id {c.id}, {c.role}). ONLY {c.name.upper()} KNOWS THIS BLOCK ===")
        if c.is_animal:
            kind = f"{c.looks.breed} {c.looks.species}".strip() if c.looks.breed else c.looks.species
            out.append(ANIMAL_RULES.format(name=c.name, kind=kind) + SPECIES_NOTES.get(c.looks.species, ""))
        if c.about:
            out.append(f"who they are: {c.about}")
        if c.voice:
            out.append(f"how they talk: {c.voice}")
        if c.sayings:
            out.append("things they really say: " + " | ".join(f'"{s}"' for s in c.sayings))
        out.append(f"traits: {', '.join(c.traits)}")
        if c.habits:
            out.append("habits: " + "; ".join(c.habits))
        if c.today:
            out.append(f"their day: {c.today}")
        if c.relationships:
            out.append("relationships: " + "; ".join(c.relationships))
        if c.past:
            out.append("they remember, from before today: " + " | ".join(c.past[-12:]))
        out.append(f"private: {c.private}")
        th = "; ".join(f"{t.label} ({t.mood:+d}, {'while it lasts' if t.situational else f'{t.minutes_left:.0f} min left'})"
                       for t in c.thoughts) or "none"
        out.append(f"mood {c.mood()}/100 = base {c.base_mood} + thoughts: {th}")
        if c.needs:
            out.append("needs (100 full, 0 empty): " + "; ".join(
                f"{n.name} {n.level:.0f}" + (f" (low: {n.feeling or 'feels it'})" if n.level < n.low else "") for n in c.needs))
        if c.breaking:
            out.append(f"BREAKING POINT ({c.breaking.tier}): {c.name} has hit their limit. In this scene they break, "
                       f"the way they do: {c.when_upset or 'as fits who they are'}."
                       + (f" Maybe now they say what they never say: {c.unsaid}." if c.unsaid and c.breaking.tier != "minor" else ""))
        if c.when_upset:
            out.append(f"when upset, they usually: {c.when_upset}")
        if c.unsaid:
            out.append(f"they never say out loud: {c.unsaid}")
        if c.lets_go:
            out.append(f"gets over a hurt: {c.lets_go}")
        for o in w.characters:
            if o.id == c.id:
                continue
            why = "; ".join(f"{m.reason} ({m.delta:+d})" for m in c.memories if m.about == o.id)
            out.append(f"opinion of {o.id}: {c.opinion(o.id)}{' (' + why + ')' if why else ''}")
        out.append(perceive(w, c))
        # the description again, short, after the long log: models pay less attention to it as the log grows
        remind = [f'says things like "{c.sayings[0]}"' if c.sayings else "", f"talks: {c.voice}" if c.voice else "",
                  f"when upset: {c.when_upset}" if c.when_upset else ""]
        remind = [r for r in remind if r]
        if remind:
            out.append(f"(remember, {c.name}: " + "; ".join(remind) + ")")
        out.append("")
    places = ", ".join(a.name + (f" ({f.name})" if (f := next((f for f in w.room.floors for t in w.room.area_tiles(a.name)[:1]
                                                                  if w.room.floor_at(t) is f), None)) else "")
                       for a in w.room.areas) + "; landmarks: " + ", ".join(
        f"{k} (in {where(w.room, tuple(v))})" for k, v in w.room.spots.items())
    out.append(f"PLACES you can use in move_to: {places}; or near:<character id>")
    out.append("DOORWAYS (stand in one with at:<door id>): " + ", ".join(
        f"{f.id} ({f.label or f.kind}, {uses.state_of(f)}, off the {area_of(w.room, _beside(w, f))})" for f in w.room.furniture if catalog.in_wall(f)))
    out.append("OBJECT USES (<object id> (name, state): use | use. Name one as <object id>:<use>. A use ending in @<person id> is "
                 "done for someone: put their id there. \"(if holding ...)\" is not part of the name, it says when the use "
                 "works): " + uses.listing(w, w.room.furniture + [t for t in w.things if t.held_by]))
    out.append("SEATS (sit with at:<seat id>): " + ", ".join(
        f"{f.id} ({f.label or f.kind}, in the {area_of(w.room, (f.x, f.y))})" for f in w.room.furniture if f.kind in SEATS and f.label) )
    return "\n".join(out)


def _beside(w: World, door) -> tuple[int, int]:
    """A floor tile next to a door, to say which room it's off."""
    for dx, dy in ((0, 1), (1, 0), (0, -1), (-1, 0)):
        t = (door.x + dx, door.y + dy)
        if area_of(w.room, t) not in ("doorway", "lawn"):
            return t
    return (door.x, door.y)



def find_leaks(backend: str, w: World, out: SceneOut) -> list[Leak]:
    """Lines in a written scene that use something the speaker couldn't know. Only scenes with beats."""
    said: dict[str, list[str]] = {}
    for b in out.beats:
        c = next((x for x in w.characters if x.id == b.character), None)
        if c is None or c.is_player or not (b.says or b.action):
            continue
        said.setdefault(c.id, []).append(f'says "{b.says}"' if b.says else f"does: {b.action}")
    if not said:
        return []
    parts = []
    for cid, lines in said.items():
        parts.append(_blocks(w, [cid]).split("PLACES you can use")[0].strip())
        parts.append(f"--- {w.char(cid).name}'s lines in the draft ---\n" + "\n".join(lines) + "\n")
    return llm.ask_json(backend, LEAK_SYSTEM, "\n\n".join(parts), LeakOut).leaks


BEAT_GAP = 1.5  # seconds between the steps of one beat that the planner split ("takes a beer... hands it over")


def carry_out(backend: str, w: World, draft) -> "SceneOut | list[Beat]":
    """The planner turns the scene's actions into steps (actions.plan_all, one call for the whole scene; none if
    nobody does anything). A beat becomes one beat per step, its line and causes on the first; an errand gets its
    steps. What can't be planned stays words only: a beat keeps its line and does nothing (`problem`), an errand
    doesn't start. Each goes in the gap log. A SceneDraft gives a SceneOut, an ExpandDraft its beats."""
    from rehearsal import things
    from rehearsal.actions import Ask, plan_all
    ids = {c.id for c in w.characters}
    asks = [Ask(item=f"beat {i + 1}", who=b.character, words=b.action) for i, b in enumerate(draft.beats)
            if b.action.strip() and b.character in ids]
    errands = getattr(draft, "errands", [])
    asks += [Ask(item=f"errand {i + 1}", who=e.character, words=e.goal) for i, e in enumerate(errands) if e.character in ids]
    plans = plan_all(backend, w, asks) if asks else {}

    def refused(item: str, words: str, why: str, did: str) -> None:
        things.log_gap(w, {"kind": "mismatch", "severity": "refused", "asked": f"{item}: {words}", "blocked_by": why,
                           "did_instead": did})

    beats: list[Beat] = []
    for i, b in enumerate(draft.beats):
        p = plans.get(f"beat {i + 1}")
        line = Beat(at=b.at, character=b.character, says=b.says, action=b.action, move_to="", causes=b.causes,
                    use="say" if b.says.strip() else "act")
        if p is None:
            beats.append(line)
            continue
        ok = [st for st in p.steps if not st.problem] if p.feasible else []
        if not ok:
            why = p.why_not or next((st.problem for st in p.steps if st.problem), "")
            refused(f"beat {i + 1}", f"{b.character}: {b.action}", why, "the beat only says its words")
            beats.append(line.model_copy(update={"problem": why or "couldn't be planned"}))
            continue
        for j, st in enumerate(ok):
            beats.append(Beat(at=b.at + j * BEAT_GAP, character=b.character, says=b.says if j == 0 else "",
                              action=b.action if len(ok) == 1 else st.text, move_to=st.move_to, door=st.door,
                              use=st.use, conditions=st.conditions, causes=b.causes if j == 0 else []))
    if isinstance(draft, ExpandDraft):
        return beats
    planned = []
    for i, e in enumerate(errands):
        p = plans.get(f"errand {i + 1}")
        if p is None or not p.feasible or any(st.problem for st in p.steps) or not p.steps:
            why = (p.why_not or next((st.problem for st in p.steps if st.problem), "")) if p else "not anyone here"
            refused(f"errand {i + 1}", f"{e.character}: {e.goal}", why, "the errand doesn't start")
            continue
        planned.append(SceneErrand(character=e.character, goal=e.goal, steps=[
            ErrandStep(text=st.text, move_to=st.move_to, use=st.use, door=st.door, minutes=st.minutes, say=st.say,
                       checks=st.checks) for st in p.steps]))
    return SceneOut(**draft.model_dump(exclude={"beats", "errands"}), beats=beats, errands=planned)


class LLMDirector:
    def __init__(self, backend: str):
        self.backend = backend
        self.name = {"cli": "claude-code", "api": "claude"}[backend]
        self.leak_check = False  # a setting: check scenes for leaks and rewrite once if any (one more call)
        self.leaks_fixed: list[Leak] = []  # what the check caught since the server last looked

    def warm_up(self) -> None:
        """Start claude for the first turn's calls ahead of time: scenes written line by line and in summary, and
        the Do planner (llm.warm_up)."""
        if self.backend != "cli":
            return
        from rehearsal import pick
        from rehearsal.actions import PLAN_SYSTEM, Plans
        llm.warm_up([(SYSTEM.format(beats_rule=BEATS_DETAIL), SceneDraft, "low"),
                     (SYSTEM.format(beats_rule=BEATS_COARSE), SceneDraft, "low"),
                     (PLAN_SYSTEM, Plans, "low"),
                     (pick.SYSTEM, pick.Picked, "low", "haiku")])

    def scene(self, w: World, members: list[str], detail: bool, rng: random.Random) -> SceneOut:
        system = SYSTEM.format(beats_rule=BEATS_DETAIL if detail else BEATS_COARSE)
        prompt = _blocks(w, members)
        out = self._ask(w, system, prompt)
        if not (self.leak_check and out.beats):
            return out
        leaks = find_leaks(self.backend, w, out)
        if not leaks:
            return out
        log_.warning("leaks, rewriting the scene: %s", leaks)
        self.leaks_fixed += leaks
        note = "\n".join(f'- {w.char(l.character).name if any(c.id == l.character for c in w.characters) else l.character}: '
                         f'"{l.line}": {l.why}' for l in leaks)
        prompt += ("\n\nA DRAFT OF THIS SCENE HAD CHARACTERS USE THINGS THEY COULDN'T KNOW:\n" + note
                   + "\nWrite the scene again. Each character acts only on their own block.")
        rewrite = self._ask(w, system, prompt)
        save_leaks(w, members, leaks, out, rewrite)
        return rewrite

    def _ask(self, w: World, system: str, prompt: str) -> SceneOut:
        """The scene's model writes the story; the planner turns what people do into steps (carry_out)."""
        return carry_out(self.backend, w, llm.ask_json(self.backend, system, prompt, SceneDraft))

    def expand(self, w: World, clip: Clip) -> list[Beat]:
        prompt = (
            _blocks(w, clip.members)
            + f"\n\nCLIP ({clip.duration:.0f} s): {clip.summary}\nKEY MOMENTS:\n"
            + "\n".join(f"  {m.at:.0f}s: {m.text}" for m in clip.moments)
            + "\nEFFECTS (each caused by exactly one beat):\n"
            + "\n".join(f"  {e.id}: {e.character} {e.kind} {e.delta:+d} '{e.label}'{' about ' + e.about if e.about else ''}" for e in clip.effects)
            + "\nEND STATES:\n"
            + "\n".join(f"  {e.character}: ends at '{e.move_to or 'same place'}', then {e.activity}" for e in clip.ends)
        )
        return carry_out(self.backend, w, llm.ask_json(self.backend, EXPAND_SYSTEM, prompt, ExpandDraft))


# ---------------------------------------------------------------- offline mock

RULES = [
    (("leave", "leaving", "quit", "resign", "new job", "offer", "two weeks"), -12, -6, "Blindsided by news"),
    (("sorry", "apologize", "my fault"), 2, 4, "Got an apology"),
    (("thank", "appreciate", "grateful", "learned a lot"), 4, 6, "Felt appreciated"),
    (("stupid", "whatever", "shut up", "ridiculous", "your fault"), -10, -15, "Insulted"),
]
FILLER = ["Sure, go on.", "Hm.", "Okay...", "Right.", "Is that it?"]


class MockDirector:
    """Keyword rules and canned lines, so the UI and engine work without a model."""

    name = "mock"

    def scene(self, w: World, members: list[str], detail: bool, rng: random.Random) -> SceneOut:
        player = w.player()
        heard = [l for l in w.log if l.speaker == player.id and l.kind == "speech"]
        last = heard[-1] if heard else None
        npcs = [w.char(m) for m in members if not w.char(m).is_player]
        effects, beats, ends = [], [], []
        speaker = None
        for c in npcs:
            fresh = last and last.witnesses.get(c.id) == "clear" and w.log.index(last) >= c.seen_upto
            if fresh:
                speaker = speaker or c
                for words, mood, op, label in RULES:
                    if any(word in last.text.lower() for word in words):
                        effects.append(ClipEffect(id=f"t{len(effects)}", character=c.id, kind="thought", label=label, delta=mood, minutes=30))
                        effects.append(ClipEffect(id=f"o{len(effects)}", character=c.id, kind="opinion", label=label.lower(), delta=op, about=player.id))
            ends.append(ClipEnd(character=c.id, move_to="", activity=c.activity or "working", new_beliefs=[]))
        if speaker:
            beats = [Beat(at=2, character=speaker.id, says=rng.choice(FILLER), action="", move_to="", causes=[e.id for e in effects])]
        summary = f"{speaker.name} answers the player briefly" if speaker else "Everyone carries on with what they were doing"
        return SceneOut(
            summary=summary, duration_seconds=8 if speaker else 5,
            moments=[Moment(at=2, text=summary)], effects=effects, ends=ends,
            beats=beats if detail else [], player_should_respond=bool(speaker),
            suggest_label="", suggest_move_to="", companions=[], drops_plan=[],
        )

    def expand(self, w: World, clip: Clip) -> list[Beat]:
        who = next((m for m in clip.members if not w.char(m).is_player), clip.members[0])
        beats = [Beat(at=m.at, character=who, says="", action=m.text, move_to="", causes=[]) for m in clip.moments]
        if beats:
            beats[-1].causes = [e.id for e in clip.effects]
        return beats
