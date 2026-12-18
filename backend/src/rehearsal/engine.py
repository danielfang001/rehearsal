"""The turn loop.

One turn: you act (walk, do something, speak, wait, or follow a suggestion). Then the others play
out in rounds. Each round, every scene where someone perceived something new gets one model call
(all scenes in parallel) and returns a clip. The engine keeps running rounds until a pause rule
hands control back to you:
- someone in your scene speaks to you or waits on you
- someone comes into or leaves your view
- you notice an event (a ping, a notification)
- a minute of game time has passed
- or nothing new is happening anywhere

The model only proposes. This file applies clips and limits every number and place, so a model
can't set someone's mood to -500, teleport someone, or invent a character.
"""

import logging
import math
import random
import re
from concurrent.futures import ThreadPoolExecutor

from rehearsal import catalog, errands, storyteller, uses
from rehearsal.actions import ActionPlan, PlanStep, PlayerAction
from rehearsal.perception import scenes, update_last_seen, visible_people, witnesses, worth_a_call
from rehearsal.scenes import Director, SceneOut
from rehearsal.state import (BREAKS, RELIEF, Beat, ObjectChange, Break, Character, Clip, ClipEffect, Commitment, LogLine, Memory,
                             Moment, Situation, Suggestion, Thought, World, sense)
from rehearsal.world_map import area_of, dist, walkable, hearing, path, resolve

MAX_DELTA = 20
MAX_MINUTES = 24 * 60  # a mood thought lasts at most a day; longer hurts are long-term memories (memories.py)
MEMORY_MINUTES = 240
# how long a hurt stays, by the character's lets_go (library.LETS_GO): bad opinion memories last this many times
# longer. Good ones always last MEMORY_MINUTES, so a grudge-holder isn't also slow to warm up.
HURT_LASTS = {"in minutes": 0.25, "in a few days": 6, "holds on for years": 30}
SECONDS_PER_TILE = 1.0
SECONDS_PER_WORD = 0.4
MAX_ROUNDS = 3
TURN_CAP = 60  # seconds of other people's time before you get control back
MAX_BELIEFS = 6


def clamp(v, lo, hi):
    return max(lo, min(hi, v))


def objects(w: World) -> dict:
    """Every object, on the map or off it (held, inside something), as it is now. Pushed ones are left out: the
    map already moves them along with whoever pushes them."""
    return {f.id: f.model_dump(exclude={"since"}) for f in [*w.room.furniture, *w.things] if not f.carried_by}


def log(w: World, kind: str, text: str, speaker: str | None = None, *, about: list[str] | None = None,
        everyone: bool = False, time: float | None = None, clip: str = "") -> LogLine:
    line = LogLine(turn=w.turn, time=int(w.clock if time is None else time), kind=kind, speaker=speaker, text=text,
                   witnesses=witnesses(w, kind, speaker, about, everyone), clip=clip)
    # what changed since the last line (every change is made just before the line that tells it)
    now = objects(w)
    was = now if w._objects is None else w._objects
    line.changes = [ObjectChange(id=i, before=was.get(i), after=now.get(i))
                    for i in sorted(set(was) | set(now)) if was.get(i) != now.get(i)]
    w._objects = now
    w.log.append(line)
    return line


def walk(w: World, c: Character, where: str, keep_path: bool = False) -> int:
    """Move a character to a named place along a real path. Returns seconds spent walking.
    keep_path: add to this turn's path (several walks in one turn animate one after another)."""
    goal = resolve(w, where, c.id)
    if goal is None or goal == tuple(c.pos):
        return 0
    carried = [f for f in w.room.furniture if f.carried_by == c.id]
    for f in carried:  # what you push doesn't stand in your way
        w.room.furniture.remove(f)
    route = path(w.room, tuple(c.pos), goal)
    if route and len(route) >= 2:
        for f in carried:  # it ends up one tile behind you
            f.x, f.y = route[-2]
    w.room.furniture += carried
    if not route:
        return 0
    c.path = c.path + route[1:] if keep_path and c.path else route
    c.pos = goal
    return int((len(route) - 1) * SECONDS_PER_TILE)


# ---------------------------------------------------------------- your action

def set_door(w: World, spec: str) -> bool:
    door_id, _, state = spec.partition(":")
    door = next((f for f in w.room.furniture if f.id == door_id and catalog.in_wall(f)), None)
    if door and state in (catalog.KINDS[door.kind].states or ("open", "closed")):
        door.state = state
        return True
    return False


def step_through(w: World, c: Character) -> None:
    """Someone closed a door while standing in it: move them one tile on, the way they were going."""
    x, y = c.pos
    back = c.path[-2] if len(c.path) >= 2 else None
    options = [(x + dx, y + dy) for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1))]
    if back:
        ahead = (2 * x - back[0], 2 * y - back[1])
        options.sort(key=lambda t: t != ahead)
    for t in options:
        if t != back and walkable(w.room, t) and not any(tuple(o.pos) == t for o in w.characters if o is not c):
            c.path = (c.path or [(x, y)]) + [t]
            c.pos = t
            return


def watchers(w: World) -> set[str]:
    """People who can see the player right now."""
    return visible_people(w, w.player()) & {c.id for c in w.npcs()}


def _fill_from_use(w: World, x, who) -> tuple | None:
    """A step or beat that names a use ("tv12:Turn the TV on") gets where to go and any door from the catalog.
    When the use walks somewhere (to the cooler, onto the sofa), its walk wins: a use done from the wrong spot
    isn't done. The step's own `move_to` then only picks which part: on a seat, the free spot nearest it ("sit next
    to Nani" sits on the sofa beside her). A use that doesn't walk (drinking what you hold) keeps the step's walk.
    Returns the use, looked up now (before a door it opens changes what applies), for uses.apply after the walk.
    Unknown uses are ignored: the free text still happens."""
    if not getattr(x, "use", "") or x.use in uses.OWN:  # go, say and wait need no object: move_to, say, minutes do them
        return None
    if x.use.startswith(uses.HELD):  # a scene's beat or an errand naming what's in hand by kind: the one held now
        bound, _ = uses.bind(w, x.use, who)
        if not bound:
            log_.warning("%s holds no %s for %r", who.id, x.use.split(":")[1], x.use)
            return None
        x.use = bound
    found = uses.find(w, x.use)
    if not found:
        log_.warning("unknown use %r", x.use)
        return None
    p = uses.plan_of(w, x.use, who)
    if p.move_to and not x.door and x.move_to != p.move_to and not x.move_to.startswith(p.move_to + "|"):
        other = next((c for c in w.characters if x.move_to == f"near:{c.id}"), None)
        toward = tuple(other.pos) if other else resolve(w, x.move_to, who.id) if x.move_to else None
        x.move_to = p.move_to + (f"|toward:{toward[0]},{toward[1]}" if toward and p.move_to.startswith("at:") else "")
    if not x.door and p.door:
        x.door = p.door
    return found


def _split_uses(w: World, steps: list[PlanStep]) -> list[PlanStep]:
    """A step naming a whole use with several walks ("make a coffee for Priya": the counter, then Priya)
    becomes one step per walk."""
    out = []
    for s in steps:
        later = uses.later_parts(w, s.use) if s.use and not s.move_to else []
        if not later:
            out.append(s)
            continue
        first = uses.plan_of(w, s.use, w.player())
        out.append(s.model_copy(update={"use": s.use + "#1", "text": first.text, "minutes": first.minutes}))
        out += [PlanStep(text=pl.text, move_to="", door="", through=False, minutes=pl.minutes, use=r) for pl, r in later]
    return out


def run_steps(w: World, clip: Clip, steps: list[PlanStep], known: set[str], checkpoints: bool = True) -> list[PlanStep]:
    """Do the player's steps one by one, moving the clock. Each step is logged with who saw it from
    where the player was at that moment. With checkpoints, stop right after a step that brings the
    player into a new person's view, so they can react. Returns the steps not done yet."""
    p = w.player()
    steps = _split_uses(w, steps)
    for i, step in enumerate(steps):
        why = "that can't be done here" if getattr(step, "problem", "") else uses.first_failed(w, step.checks, p)
        if not why and step.use.startswith(uses.HELD):  # what's in hand is matched now, not when the plan was written
            bound, lacking = uses.bind(w, step.use, p)
            if bound:
                step = step.model_copy(update={"use": bound})
            else:
                why = f"you're not holding {'an' if lacking[:1] in 'aeiou' else 'a'} {lacking.split('/')[-1]}"
        if why:  # it can't happen: say what really happened, then stop or go on as the step says
            text = f"try to {step.text.rstrip('.')}, but {why}"
            p.action = text
            log(w, "action", text + ".", p.id)
            if step.if_fails == "skip":
                continue
            return []
        used = _fill_from_use(w, step, p)
        door = next((f for f in w.room.furniture if catalog.in_wall(f) and f.id == step.door.partition(":")[0]), None)
        if door:  # a door step: go up to the door (stopping on your side of it), whatever move_to says
            spot = min(catalog.tiles(door), key=lambda t: dist(t, tuple(p.pos)))  # its nearest tile (wide doors)
            if dist(spot, tuple(p.pos)) > 1.5:
                route = path(w.room, tuple(p.pos), spot)
                if len(route) >= 2:
                    w.clock += walk(w, p, f"tile:{route[-2][0]},{route[-2][1]}", keep_path=True)
            if step.through:  # walk onto the door tile; closing it below moves you out the far side
                w.clock += walk(w, p, f"tile:{spot[0]},{spot[1]}", keep_path=True)
        elif step.move_to:
            w.clock += walk(w, p, step.move_to, keep_path=True)
        if door:
            set_door(w, step.door)
        if step.use and step.use not in uses.OWN and not used:  # the bowl is empty: you go and find out, instead of "taking an apple" from nothing
            text = errands.missing(w, p, step.use)[0]
            text = re.sub(r"^(reaches|goes)\b", lambda m: {"reaches": "reach", "goes": "go"}[m.group(1)], text)  # "You reach..."
            p.action = text
            log(w, "action", text + ".", p.id)
            if step.if_fails == "skip":
                continue
            return []  # the rest of the plan depended on it
        if used:
            uses.apply(w, p, used, step.use, clock=True)
        _conditions(w, step.conditions, p)
        _bring_out(w, step.brings_out, p)
        p.action = step.text  # what others see you doing
        log(w, "action", step.text.rstrip(".") + ".", p.id)  # seen from the doorway, before you step out
        at = w.clock - clip.start  # the step's beat (and its line) start here, before the time spent talking
        if step.say.strip():  # a line said as part of the step: heard like any Say, from where you are now
            log(w, "speech", step.say.strip(), p.id)
            w.clock += max(3, int(len(step.say.split()) * SECONDS_PER_WORD))
        if door and tuple(p.pos) in catalog.tiles(door):
            step_through(w, p)
        # the beat keeps the exact tile you ended on, so a break-in can replay it
        clip.beats.append(Beat(at=at, character=p.id, says=step.say.strip(), action=step.text,
                               move_to=f"tile:{p.pos[0]},{p.pos[1]}", door=step.door,
                               conditions=step.conditions, causes=[]))
        clip.moments.append(Moment(at=w.clock - clip.start, text=step.text))
        w.clock += int(clamp(step.minutes, 0, 30) * 60)
        clip.duration = w.clock - clip.start
        new = watchers(w) - known
        known |= new
        if checkpoints and new and i < len(steps) - 1:
            return steps[i + 1 :]
    return []


def _bring_out(w: World, items, c) -> None:
    """Something small a person took out that the game didn't know about (their phone, a pen from a drawer): it
    appears in their hands. Checked when the step was planned (actions.plan_problems); a kind it isn't yet is
    drawn in the background (drawer.py)."""
    from rehearsal import things
    for b in items:
        if c is not None and b.what.strip() and not things.find_held(w, c, b.what):
            things.make(w, c, b.what)


def _conditions(w: World, changes, c=None) -> None:
    """Objects whose condition a step or line changed: "half-eaten"; "gone" takes them away."""
    from rehearsal import things
    from rehearsal.uses import HELD, matches
    for ch in changes:
        want = ch.thing.removeprefix(HELD) if ch.thing.startswith(HELD) else ""
        t = (next((x for x in things.held(w, c) if matches(x, want)), None) if c else None) if want else things.find(w, ch.thing)
        if t:
            things.set_condition(w, t, ch.condition)


def apply_player(w: World, act: PlayerAction) -> list[PlanStep]:
    """Do the player's action, moving the clock. Returns plan steps still to do (see run_steps)."""
    p = w.player()
    pending = ActionPlan.model_validate(w.pending_plan) if w.pending_plan else None
    w.pending_plan = None
    if act.follow_suggestion and w.suggestion:
        s = w.suggestion
        w.clock += walk(w, p, s.move_to)
        for cid in s.companions:
            c = w.char(cid)
            if c.status == "present":
                walk(w, c, f"near:{p.id}")
                c.plan, c.activity = None, ""
        log(w, "action", s.label[0].lower() + s.label[1:].rstrip(".") + ".", p.id)
    w.suggestion = None
    plan = pending if act.continue_plan and pending else act.plan
    if act.walk_to and not plan:
        plan = ActionPlan(summary=f"walk over to the {area_of(w.room, tuple(act.walk_to))}", feasible=True, why_not="",
                          steps=[PlanStep(text=f"walk over to the {area_of(w.room, tuple(act.walk_to))}",
                                          move_to=f"tile:{act.walk_to[0]},{act.walk_to[1]}", door="", minutes=0)])
    left: list[PlanStep] = []
    if plan and plan.feasible and plan.steps:
        clip = Clip(id=f"{w.turn}.you", turn=w.turn, round=-1, start=w.clock, duration=0, members=[p.id],
                    summary=plan.summary, moments=[], effects=[], ends=[])
        w.clips.append(clip)
        left = run_steps(w, clip, plan.steps, watchers(w))
        if left:
            w.pending_plan = ActionPlan(summary=plan.summary, steps=left, feasible=True, why_not="").model_dump()
    if act.wait_minutes:
        log(w, "action", f"wait for {act.wait_minutes:g} minute{'s' if act.wait_minutes != 1 else ''}.", p.id)
        w.clock += int(clamp(act.wait_minutes, 0, 60) * 60)
    if act.say:
        log(w, "speech", act.say, p.id)
        w.clock += max(3, int(len(act.say.split()) * SECONDS_PER_WORD))
    if not (act.say or plan or act.wait_minutes or act.walk_to or act.follow_suggestion):
        log(w, "action", "stays silent.", p.id)
        w.clock += 15
    for c in w.npcs():
        c.hears = hearing(w, tuple(p.pos), tuple(c.pos), sense(c, "hearing")) if c.status == "present" else "none"
    return left


# ---------------------------------------------------------------- clips

def who(w: World, ref: str) -> str:
    """A character id from what the model wrote: the id, their name, or "player" for the player. The model often
    calls the player "player" (the prompt does), and an opinion about an unknown id used to be dropped."""
    if any(c.id == ref for c in w.characters):
        return ref
    r = ref.strip().lower()
    if r in ("player", "the player", "you"):
        return w.player().id
    return next((c.id for c in w.characters if c.name.lower() == r), ref)


def make_clip(w: World, members: list[str], out: SceneOut, rnd: int, index: int) -> Clip:
    """Check what the model returned: only real characters in this scene, numbers in range."""
    npcs = {m for m in members if not w.char(m).is_player}
    ids = {c.id for c in w.characters}
    duration = clamp(out.duration_seconds, 3, 180)
    effects, seen = [], set()
    for e in out.effects:
        if e.character not in npcs or e.id in seen:
            continue
        if e.kind == "opinion":
            e = e.model_copy(update={"about": who(w, e.about)})
        if e.kind == "opinion" and (e.about not in ids or e.about == e.character):
            continue
        seen.add(e.id)
        effects.append(e.model_copy(update={"delta": clamp(e.delta, -MAX_DELTA, MAX_DELTA), "minutes": clamp(e.minutes, 1, MAX_MINUTES)}))
    return Clip(
        id=f"{w.turn}.{rnd}.{index}", turn=w.turn, round=rnd, start=w.clock, duration=duration, members=members,
        summary=out.summary, moments=[m.model_copy(update={"at": clamp(m.at, 0, duration)}) for m in out.moments[:5]],
        effects=effects, ends=[e for e in out.ends if e.character in npcs],
        beats=clean_beats(out.beats, npcs, duration, {e.id for e in effects}),
    )


def clean_beats(beats: list[Beat], npcs: set[str], duration: float, effect_ids: set[str]) -> list[Beat]:
    out, used = [], set()
    for b in sorted(beats, key=lambda b: b.at):
        if b.character not in npcs:
            continue
        causes = [c for c in b.causes if c in effect_ids and c not in used]
        used |= set(causes)
        out.append(b.model_copy(update={"at": clamp(b.at, 0, duration), "causes": causes}))
    return out


STACK_LIMIT = 3  # at most this many thoughts of one kind at once (RimWorld's stack limit)
STACK_FACTOR = 0.75  # each earlier thought of the same kind makes a new one count this much less


def add_thought(c: Character, label: str, mood: int, minutes: float, repeats: str = "") -> None:
    """Add a mood thought. If it repeats an existing one ("another excuse"), it joins that one's kind:
    it counts 0.75x for each earlier one of the kind still active, and only the newest 3 stay."""
    kind = label
    if repeats:
        old = next((t for t in c.thoughts if t.label.strip().lower() == repeats.strip().lower()), None)
        if old:
            kind = old.kind or old.label
            old.kind = kind
    same = [t for t in c.thoughts if (t.kind or t.label) == kind]
    if same and repeats:
        scaled = mood * STACK_FACTOR ** len(same)
        mood = int(round(scaled)) or (1 if mood > 0 else -1)
    while len(same) >= STACK_LIMIT:
        c.thoughts.remove(same.pop(0))
    c.thoughts.append(Thought(label=label, mood=mood, minutes_left=minutes, kind=kind))


# what an animal may "say": its own sounds, nothing with words in it
ANIMAL_SOUND = re.compile(
    r"[\s*.,!?~-]*((wo+f|ar+f|ru+f|bo+rk|ba+rk|yi+p|ya+p|gr+|hu+ff|whi+ne|aw+o+|a+r+o+o+|me+o+w|mi+a+o+w|mr+p|mr+o+w|pu+rr+|"
    r"hi+ss+|chi+rp|twee+t|squa+wk|cheep|cau+|ca+w|coo+|hoo+t|nei+gh|whi+nn+y|mo+o+|ba+a+|qua+ck|oi+nk|squee+k|snort|"
    r"cluck|bleat|mm+|hm+)[\s*.,!?~-]*)+", re.I)
log_ = logging.getLogger("rehearsal")


def _apply_effect(w: World, e: ClipEffect) -> None:
    c = w.char(e.character)
    if c.status != "present":
        return
    if e.kind == "thought":
        add_thought(c, e.label, e.delta, e.minutes, e.repeats)
    else:
        lasts = MEMORY_MINUTES * (HURT_LASTS.get(c.lets_go, 1) if e.delta < 0 else 1)
        c.memories.append(Memory(about=e.about, delta=e.delta, reason=e.label, minutes_left=lasts))


def apply_clip(w: World, clip: Clip, upto: float | None = None) -> None:
    """Make a clip happen. With beats, line by line; with only a summary, as one summary line.
    `upto`: the player broke in at this many seconds; beats after it never happened."""
    full = upto is None or upto >= clip.duration
    done: set[str] = set()
    effects = {e.id: e for e in clip.effects}
    walked: dict[str, list[tuple[int, int]]] = {}  # a move not yet shown: it goes on that person's next line
    if clip.beats:
        for b in clip.beats:
            if upto is not None and b.at > upto:
                break
            c = w.char(b.character)
            if c.status != "present":
                continue
            if b.problem:  # the model couldn't get it right (scenes.refuse): what's said was said, nothing else happens
                b = b.model_copy(update={"use": "", "move_to": "", "door": "", "conditions": [], "brings_out": [], "action": ""})
            used = _fill_from_use(w, b, c)
            if b.use and b.door and b.move_to == f"at:{b.door.partition(':')[0]}":
                # using a door: stop beside it, not in the doorway it's about to close
                d = next(f for f in w.room.furniture if f.id == b.door.partition(":")[0])
                spot = min(catalog.tiles(d), key=lambda t: dist(t, tuple(c.pos)))
                route = path(w.room, tuple(c.pos), spot) if dist(spot, tuple(c.pos)) > 1.5 else []
                b.move_to = f"tile:{route[-2][0]},{route[-2][1]}" if len(route) >= 2 else ""
            t = clip.start + b.at
            if b.move_to:
                start, n = tuple(c.pos), len(c.path)
                if walk(w, c, b.move_to, keep_path=True):
                    walked[c.id] = walked.get(c.id) or [start]
                    walked[c.id] += c.path[n:] if n else c.path[1:]
            if b.door:
                set_door(w, b.door)
            if used:
                def track(do):  # a walk inside a use (the counter, then Priya; mowing a lawn) plays before the line
                    start, n = tuple(c.pos), len(c.path)
                    do()
                    if len(c.path) > n:
                        walked[c.id] = walked.get(c.id) or [start]
                        walked[c.id] += c.path[n:] if n else c.path[1:]
                track(lambda: uses.apply(w, c, used, b.use))
                for pl, r in uses.later_parts(w, b.use):
                    if pl.move_to:
                        track(lambda: walk(w, c, pl.move_to, keep_path=True))
                    nxt = uses.find(w, r)
                    if nxt:
                        track(lambda: uses.apply(w, c, nxt, r))
            _conditions(w, b.conditions, c)
            _bring_out(w, b.brings_out, c)
            n_log = len(w.log)
            if b.action:
                c.action = b.action
                log(w, "action", b.action, c.id, time=t, clip=clip.id)
            if b.says and c.is_animal and not ANIMAL_SOUND.fullmatch(b.says.strip()):
                log_.warning("animal %s spoke: %r", c.id, b.says)  # animals don't talk; keep it as something it does
                log(w, "action", f"makes a noise ({b.says.strip()})" if len(b.says) < 30 else "whines", c.id, time=t, clip=clip.id)
            elif b.says:
                log(w, "speech", b.says, c.id, time=t, clip=clip.id)
            if len(w.log) > n_log and c.id in walked:
                w.log[n_log].walk = walked.pop(c.id)
            for eid in b.causes:
                if eid in effects and eid not in done:
                    _apply_effect(w, effects[eid])
                    done.add(eid)
    elif full:
        log(w, "clip", clip.summary, about=[m for m in clip.members if not w.char(m).is_player], time=clip.start, clip=clip.id)
    if not full:
        return
    for e in clip.effects:
        if e.id not in done:
            _apply_effect(w, e)
    for end in clip.ends:
        c = w.char(end.character)
        if c.status != "present":
            continue
        if end.move_to:
            walk(w, c, end.move_to, keep_path=True)
        c.activity = end.activity
        c.beliefs = (c.beliefs + end.new_beliefs[:2])[-MAX_BELIEFS:]


# ---------------------------------------------------------------- a turn

def take_turn(world: World, director: Director, act: PlayerAction, detail: bool = True,
              snaps: dict[int, World] | None = None) -> World:
    """`detail`: write scenes the player is in line by line now (otherwise only as summaries).
    `snaps`: filled with the world before each round, so the player can break in later."""
    w = world.model_copy(deep=True)
    w.turn += 1
    w.pause_reason = ""
    w._objects = objects(w)  # this turn's lines say what changed from here
    rng = random.Random(f"{w.seed}-{w.turn}")
    for c in w.characters:
        c.action, c.path, c.hears = errands.doing(c), [], ""
    start = w.clock
    left = apply_player(w, act)
    tick(w, w.clock - start)
    storyteller.maybe_fire(w, rng)
    update_last_seen(w)
    # an action with steps left stopped at a checkpoint: let the people who just noticed react;
    # carry on unless someone speaks to you or you notice something
    for _ in range(4):
        if not left:
            break
        why = run_rounds(w, director, detail, rng, snaps, moving=True)
        if why in ("respond", "event"):
            return finish(w, rng, start)
        w.pending_plan = None
        mine = next(c for c in w.clips if c.id == f"{w.turn}.you")
        t0 = w.clock
        left = run_steps(w, mine, left, watchers(w))
        tick(w, w.clock - t0)
        if left:
            w.pending_plan = ActionPlan(summary=mine.summary, steps=left, feasible=True, why_not="").model_dump()
    run_rounds(w, director, detail, rng, snaps)
    return finish(w, rng, start)


def finish(w: World, rng: random.Random, start: int) -> World:
    check_breaks(w, rng, (w.clock - start) / 60)
    if w.pending_plan:
        n = len(w.pending_plan["steps"])
        w.pause_reason = (w.pause_reason + " " if w.pause_reason else "") + f"Your action stopped with {n} step{'s' if n > 1 else ''} left."
    return w


def run_rounds(w: World, director: Director, detail: bool, rng: random.Random, snaps: dict[int, World] | None,
               moving: bool = False) -> str:
    """Scene rounds until a pause rule fires. Returns why it stopped: respond / view / event / cap / quiet.
    moving: the player is in the middle of an action, so people coming into view doesn't stop it."""
    p = w.player()
    start = w.clock
    in_view = visible_people(w, p)
    for _ in range(MAX_ROUNDS):
        groups = [g for g in scenes(w) if worth_a_call(w, g)]
        if not groups:
            w.pause_reason = w.pause_reason or "Nothing else is happening."
            return "quiet"
        rnd = 1 + max((c.round for c in w.clips if c.turn == w.turn), default=-1)
        if snaps is not None:
            snaps[rnd] = w.model_copy(deep=True)
        with ThreadPoolExecutor(max_workers=len(groups)) as pool:
            outs = list(pool.map(lambda g: director.scene(w, g, detail and p.id in g, rng), groups))
        log_before = len(w.log)
        longest = 0.0
        respond = []
        for i, (g, out) in enumerate(zip(groups, outs)):
            clip = make_clip(w, g, out, rnd, i)
            w.clips.append(clip)
            apply_clip(w, clip)
            for m in g:
                w.char(m).seen_upto = len(w.log)
            if p.id in g:
                suggest(w, g, out)
                if out.player_should_respond:
                    respond.append(clip)
            for cid in out.drops_plan:
                if cid in g and not w.char(cid).is_player:
                    w.char(cid).plan = None
            errands.from_scene(w, g, out, clip)
            for m in g:
                broke(w, w.char(m))
            longest = max(longest, clip.duration)
        w.clock += int(longest)
        tick(w, longest)
        storyteller.maybe_fire(w, rng)
        update_last_seen(w)

        # pause rules
        now_view = visible_people(w, p)
        noticed = [l for l in w.log[log_before:] if l.kind == "event" and p.id in l.witnesses]
        if respond:
            w.pause_reason = "Your turn: " + respond[0].summary
            return "respond"
        if noticed:
            w.pause_reason = noticed[0].text
            return "event"
        if moving:
            return "view"
        if now_view != in_view:
            came = [w.char(c).name for c in now_view - in_view]
            went = [w.char(c).name for c in in_view - now_view]
            w.pause_reason = (f"{', '.join(came)} came into view. " if came else "") + (f"{', '.join(went)} went out of view." if went else "")
            return "view"
        if w.clock - start >= TURN_CAP:
            w.pause_reason = "A minute has passed."
            return "cap"
    w.pause_reason = "Paused."
    return "cap"


def suggest(w: World, members: list[str], out: SceneOut) -> None:
    """A move the conversation points to becomes a button; following it is your next action."""
    p = w.player()
    if not out.suggest_move_to:
        return
    goal = resolve(w, out.suggest_move_to, p.id)
    if not goal or (area_of(w.room, goal) == area_of(w.room, tuple(p.pos)) and dist(goal, tuple(p.pos)) <= 4):
        return
    companions = [c for c in out.companions if c in members and not w.char(c).is_player]
    label = out.suggest_label.strip() or f"Go to the {area_of(w.room, goal)}"
    for cid in companions:
        w.char(cid).plan = Commitment(label=label.lower() + " (with the player)", place=out.suggest_move_to, since=w.clock)
    w.suggestion = Suggestion(label=label, move_to=out.suggest_move_to, companions=companions)


# ---------------------------------------------------------------- breaking in

def break_in(before_round: World, finished: World, clip_id: str, at: float, beats: list[Beat]) -> World:
    """The player breaks into a clip at `at` seconds. Start from the world before that round,
    replay the target clip's beats up to `at`, keep other clips of the round that ended by then,
    and drop the rest. The result replaces the finished turn: a new branch."""
    w = before_round.model_copy(deep=True)
    target = next(c for c in finished.clips if c.id == clip_id)
    for clip in [c for c in finished.clips if c.turn == target.turn and c.round == target.round]:
        clip = clip.model_copy(deep=True)
        if clip.id == clip_id:
            clip.beats, clip.cut_at = beats, at
            w.clips.append(clip)
            apply_clip(w, clip, upto=at)
        elif clip.duration <= at:
            w.clips.append(clip)
            apply_clip(w, clip)
        else:
            continue
        for m in clip.members:
            w.char(m).seen_upto = len(w.log)
    w.clock = before_round.clock + int(at)
    tick(w, at)
    update_last_seen(w)
    w.suggestion = None
    w.pause_reason = "You broke in."
    return w


def break_in_action(prev: World, finished: World, at: float) -> World:
    """Break into your own action at `at` seconds: from the turn before, redo your steps up to that
    moment, and stop. Reactions that happened in between are dropped with the rest."""
    target = next(c for c in finished.clips if c.id == f"{finished.turn}.you")
    w = prev.model_copy(deep=True)
    w.turn = finished.turn
    for c in w.characters:
        c.action, c.path, c.hears = "", [], ""
    w.suggestion, w.pending_plan = None, None
    clip = Clip(id=target.id, turn=w.turn, round=-1, start=w.clock, duration=0, members=target.members,
                summary=target.summary, moments=[], effects=[], ends=[])
    w.clips.append(clip)
    for b in target.beats:
        if b.at > at:
            break
        used = uses.find(w, b.use) if b.use else None  # before the door changes what applies
        run_steps(w, clip, [PlanStep(text=b.action, move_to=b.move_to, door="", minutes=0)], set(), checkpoints=False)
        if b.door:
            set_door(w, b.door)
        who = next((c for c in w.characters if c.id == b.character), None)
        if used and who:
            uses.apply(w, who, used, b.use)
        clip.beats[-1].door = b.door
    w.clock = max(w.clock, clip.start + int(at))
    clip.duration, clip.cut_at = target.duration, at
    tick(w, w.clock - clip.start)
    update_last_seen(w)
    w.pause_reason = "You broke in."
    return w


def tick(w: World, seconds: float) -> None:
    """Thoughts and memories fade with game time, needs run down, and states that end by themselves end (the
    dishwasher's run)."""
    timers(w)
    for c in w.npcs():
        for n in c.needs:
            n.level = max(0.0, n.level - n.per_hour * seconds / 3600)
    errands.run(w)
    mins = seconds / 60
    for c in w.characters:
        for t in c.thoughts:
            t.minutes_left -= mins
        for m in c.memories:
            m.minutes_left -= mins
        c.thoughts = [t for t in c.thoughts if t.situational or t.minutes_left > 0]
        c.memories = [m for m in c.memories if m.minutes_left > 0]
    situations(w)


def holds(w: World, c: Character, s: Situation) -> bool:
    """Is everything this situation asks for true for this person right now?"""
    from rehearsal.world_map import perceives
    pos = tuple(c.pos)
    here = area_of(w.room, pos)
    if s.area and here != s.area:
        return False
    others = [o for o in w.characters if o.id != c.id and o.status == "present"]
    if s.person:
        o = next((o for o in others if o.id == s.person), None)
        if not o or not perceives(w, pos, tuple(o.pos), sense(c, "sight"), sense(c, "hearing")):
            return False
    if s.crowd and sum(area_of(w.room, tuple(o.pos)) == here for o in others) < s.crowd:
        return False
    if s.alone and any(perceives(w, pos, tuple(o.pos), sense(c, "sight"), sense(c, "hearing")) for o in others):
        return False
    if s.near:
        # on the same floor only: floors are drawn side by side, so a raw tile distance could put someone
        # upstairs "near" the TV downstairs (docs/FLOORS.md)
        r = w.room
        found = [f for f in r.furniture if s.near in (f.id, f.kind) and r.level((f.x, f.y)) == r.level(pos)
                 and (dist(r.on_plan(pos), r.on_plan((f.x, f.y))) <= 5 or area_of(r, (f.x, f.y)) == here)]
        if s.state:
            found = [f for f in found if catalog.state(f) == s.state]
        if not found:
            return False
    return True


def situations(w: World) -> None:
    """Mood from what's around them: each person's `bothers` that hold right now are thoughts; the rest go.
    No model call. Runs whenever the clock moves (tick)."""
    for c in w.npcs():
        c.thoughts = [t for t in c.thoughts if not t.situational]
        if c.status != "present":
            continue
        for n in c.needs:
            if n.level < n.low:
                c.thoughts.append(Thought(label=n.feeling or f"needs {n.name}", mood=max(-MAX_DELTA, min(MAX_DELTA, n.mood)),
                                          minutes_left=0, situational=True))
        for s in c.bothers:
            if holds(w, c, s):
                c.thoughts.append(Thought(label=s.label, mood=max(-MAX_DELTA, min(MAX_DELTA, s.mood)), minutes_left=0,
                                          situational=True))


def fill_needs(c: Character, label: str) -> None:
    """A use whose label has one of a need's words ("Eat the apple" for hunger) fills that need."""
    words = set(re.findall(r"[a-z]+", label.lower()))
    for n in c.needs:
        if any(f.lower() in words for f in n.filled_by):
            n.level = 100


def check_breaks(w: World, rng: random.Random, minutes: float) -> None:
    """RimWorld's mental breaks. Below a tier's mood, a break comes by chance: the longer they stay down there,
    the likelier (a mean time per tier, in game minutes). The next scene with them plays it (`breaking`)."""
    for c in w.npcs():
        if c.status != "present" or c.breaking or c.is_animal or minutes <= 0:
            continue
        tier = next(((t, mtb) for t, below, mtb in BREAKS if c.mood() < below), None)
        if tier and rng.random() < 1 - math.exp(-minutes / tier[1]):
            c.breaking = Break(tier=tier[0], since=w.clock)
            log_.info("%s breaks (%s) at mood %s", c.id, tier[0], c.mood())


def broke(w: World, c: Character) -> None:
    """After a scene that played someone's break: some relief, so breaks don't chain. At the extreme they're done
    and walk out, as before tiers existed."""
    b = c.breaking
    if not b or c.status != "present":
        return
    c.breaking = None
    c.thoughts.append(Thought(label="Let it out", mood=RELIEF[b.tier], minutes_left=90))
    if b.tier == "extreme":
        walk(w, c, "exit")
        log(w, "event", f"{c.name} has had enough and walks out.", about=[c.id])
        c.status = "left"
        c.action = "walks out"


def expand(director: Director, before_round: World, clip: Clip) -> list[Beat]:
    """Write a folded clip line by line, from the world as it was when the clip started."""
    npcs = {m for m in clip.members if not before_round.char(m).is_player}
    return clean_beats(director.expand(before_round, clip), npcs, clip.duration, {e.id for e in clip.effects})


def timers(w: World) -> None:
    """States with an `after` rule move on once their minutes are up: a running dishwasher becomes clean. A state
    set without a time (by the builder, or at the start) counts from the first time this sees it. People who see
    the object, or are near enough to hear it, notice the `say` line."""
    from rehearsal import catalog
    from rehearsal.world_map import _opaque, carries, sees
    for f in w.room.furniture:
        for _ in range(10):  # a few states in a row can end in one jump of the clock
            r = catalog.KINDS[f.kind].state_rules.get(catalog.state(f)) if f.kind in catalog.KINDS else None
            if not r or not r.after:
                break
            if not f.since or f.since[0] != catalog.state(f):
                f.since = [catalog.state(f), w.clock]
            due = f.since[1] + r.after.minutes * 60
            if due > w.clock:
                break
            f.state, f.since = r.after.to, [r.after.to, due]
            if r.after.say:
                opaque, at = _opaque(w.room), (f.x, f.y)
                seen = {c.id: "saw" for c in w.characters if c.status == "present" and sees(w.room, tuple(c.pos), at, opaque, sense(c, "sight"))}
                heard = {c.id: "clear" for c in w.characters if c.status == "present" and carries(w, at, tuple(c.pos), 6, sense(c, "hearing"))}
                w.log.append(LogLine(turn=w.turn, time=int(due), kind="event", speaker=None, text=r.after.say,
                                     witnesses={**seen, **heard}))
