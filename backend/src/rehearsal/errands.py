"""Errands: small things people do on their own, carried out by the simulator with no model call.

An errand is a list of steps (walk somewhere, use something, spend some minutes). Each time the clock moves,
`run` starts every step that's due: the person walks, the use happens (the dishwasher starts, the fruit ends up
in their hand), and the step is logged as their action at the time it started, seen by whoever could see it.
The step they're on is their visible action, so other people's prompts say "Sam (on the back step, smoking)".
See docs/LIFE.md.
"""

import logging
import random
import re

from rehearsal.state import Character, Errand, Routine, World, sense
from rehearsal.world_map import sees

log_ = logging.getLogger(__name__)

MAX_STEP_MINUTES = 60
# Someone with nothing going on starts their next routine that's due after this many idle game minutes (a number
# per person in this range, the same every time for a scenario's seed, so a rewind replays the same).
IDLE_MINUTES = (3, 6)
LOW_MOOD, HIGH_MOOD = 35, 70  # a routine with mood "low" can start below this, "high" above


def start(w: World, c: Character, errand: Errand, at: int | None = None) -> None:
    """Give someone an errand, starting now (or at an earlier clock `at`, inside a jump of the clock).
    Whatever they were doing on their own before is dropped."""
    errand.step = 0
    errand.until = errand.since = w.clock if at is None else at
    c.errand = errand


def doing(c: Character) -> str:
    """The step someone is on, as others see it ("" if they have no errand)."""
    e = c.errand
    if not e or e.step == 0:
        return ""
    return e.steps[min(e.step, len(e.steps)) - 1].text


def run(w: World) -> None:
    """Start every errand step that's due by now, in time order across people, and every routine that comes due
    on the way (someone who finishes one errand can start the next inside the same jump of the clock)."""
    for _ in range(200):  # each pass does the earliest thing due; a safe bound for long waits
        due = [c for c in w.characters if c.errand and c.status == "present" and c.errand.until <= w.clock]
        step = min(due, key=lambda c: c.errand.until) if due else None
        routine = _best(w)
        if routine and (step is None or routine[0] < step.errand.until):
            _begin(w, *routine)
        elif step:
            _next(w, step)
        else:
            return


def clock_of(w: World, hhmm: str) -> int:
    """The clock (seconds since the start) of a time of day, within the day the session started."""
    h, m = (int(v) for v in hhmm.split(":"))
    sh, sm = (int(v) for v in w.start_time.split(":"))
    return ((h * 60 + m - sh * 60 - sm) % (24 * 60)) * 60


def idle_minutes(w: World, c: Character) -> int:
    return random.Random(f"{w.seed}-{c.id}-idle").randint(*IDLE_MINUTES)


def idle_since(w: World, c: Character) -> int:
    """When they last had something going on: an errand, or a conversation with someone."""
    talks = [cl.start + int(cl.duration) for cl in w.clips if c.id in cl.members and len(cl.members) > 1]
    return max([c.free_since, *talks])


def when_due(w: World, c: Character, r: Routine) -> int | None:
    """The earliest clock at which this routine can start for them, or None if it can't (done, or out of its
    hours). A set-up (`at`) starts at its time; others wait until they've been idle long enough."""
    if r.at:
        return clock_of(w, r.at) if r.last < 0 else None
    if r.mood == "low" and c.mood() >= LOW_MOOD or r.mood == "high" and c.mood() <= HIGH_MOOD:
        return None
    if r.need:
        n = next((n for n in c.needs if n.name == r.need), None)
        if n is None or n.level >= n.low:
            return None
    if r.last >= 0 and not r.every:
        return None
    t = max(idle_since(w, c) + idle_minutes(w, c) * 60, r.last + int(r.every * 60) if r.last >= 0 else 0)
    if r.start:
        t = max(t, clock_of(w, r.start))
    if r.end and t > clock_of(w, r.end):
        return None
    return t


def pick(w: World) -> bool:
    """Start the routine that came due first, among people with no errand. Returns whether one started."""
    best = _best(w)
    if best:
        _begin(w, *best)
    return bool(best)


def _best(w: World):
    """The routine that came due first (clock, person, routine), among people with no errand, or None.
    In the player's view, nobody starts something within a minute of someone else starting, so a
    conversation isn't drowned out by everyone wandering off at once."""
    from rehearsal.perception import visible_people
    seen = visible_people(w, w.player())
    best = None
    for c in w.npcs():
        if c.status != "present" or c.errand:
            continue
        for r in c.routines:
            t = when_due(w, c, r)
            if t is None or t > w.clock:
                continue
            if not r.at and c.id in seen and any(o.id in seen and o.errand and o.errand.why == "routine" and
                                                 abs(t - o.errand.since) < 60 for o in w.npcs() if o is not c):
                continue
            key = (0 if r.mood or r.need else 1, t)  # a mood or need routine comes before the ordinary ones
            if best is None or key < best[0]:
                best = (key, c, r)
    if not best:
        return None
    (_, t), c, r = best
    return t, c, r


def routine_problems(w: World) -> list[tuple[Character, Routine, str]]:
    """Routines with a step that can't run as written (no use, a use that isn't on the map, a place that isn't
    there), each with the first thing wrong. The builder plans routines when they're set (draft.set_routines), so
    these come from older scenario files with steps written by hand."""
    from rehearsal import uses
    out = []
    for c in w.characters:
        for r in c.routines:
            for i, s in enumerate(r.steps):
                bad = uses.problems(w, c, f"step {i + 1} (\"{s.text}\")", s.use, s.move_to, s.say, s.door)
                if bad:
                    out.append((c, r, bad[0]))
                    break
    return out


def drop_bad_routines(w: World) -> list[str]:
    """Leave out routines that can't run (routine_problems), each in the gap log; what was left out, in words."""
    from rehearsal import things
    out = []
    for c, r, why in routine_problems(w):
        c.routines.remove(r)
        things.log_gap(w, {"kind": "mismatch", "severity": "refused", "asked": f"routine {c.id}: {r.what}",
                           "blocked_by": why, "did_instead": "the routine was left out"})
        out.append(f"{c.name}'s routine \"{r.what}\" was left out: {why}")
    return out


def _begin(w: World, t: int, c: Character, r: Routine) -> None:
    r.last = t
    start(w, c, Errand(goal=r.what, steps=[s.model_copy() for s in r.steps], needs=list(r.needs),
                       why="set-up" if r.at else f"mood {r.mood}" if r.mood else f"need {r.need}" if r.need else "routine",
                       since=t), at=t)


def _next(w: World, c: Character) -> None:
    from rehearsal.engine import _fill_from_use, log, set_door, walk
    from rehearsal import uses

    e = c.errand
    if e.step >= len(e.steps):  # the last step's minutes are over: done
        c.errand, c.free_since = None, e.until
        for n in c.needs:  # a routine for a need fills it
            if e.why == f"need {n.name}":
                n.level = 100
        return
    if e.needs and e.steps[e.step].minutes > 0 and not e.step_checked:  # about to get on with it: is it all here?
        e.step_checked = True
        if not _check_needs(w, c, e):
            return
    s = e.steps[e.step].model_copy()
    e.step += 1
    e.step_checked = False
    now = w.clock
    w.clock = e.until  # the step happens when it's due, not when this runs
    try:
        why = uses.first_failed(w, s.checks, c)
        if not why and s.use.startswith(uses.HELD):
            bound, lacking = uses.bind(w, s.use, c)
            s.use = bound
            why = "" if bound else f"there's no {lacking.split('/')[-1]} in hand"
        if why:
            _give_up(w, c, why)
            return
        if s.use and s.use not in uses.OWN and not uses.find(w, s.use):
            _cant(w, c, s)
            return
        used = _fill_from_use(w, s, c)
        start, n = tuple(c.pos), len(c.path)
        # whoever can see them now sees them set off, even if they end up out of sight
        saw_leave = [o.id for o in w.characters if o.id != c.id and o.status == "present"
                     and sees(w.room, tuple(o.pos), start, sight=sense(o, "sight"))] if s.move_to else []
        opening = s.door.endswith(":open")
        if s.door and opening:  # open it on the way out; close it once there
            set_door(w, s.door)
        if s.move_to:
            w.clock += walk(w, c, s.move_to, keep_path=True)
        if s.door and not opening:
            set_door(w, s.door)
        if used:
            uses.apply(w, c, used, s.use)
        if s.take:
            _take(w, c, s.take)
        c.action = s.text
        line = log(w, "action", s.text.rstrip(".") + ".", c.id)
        line.errand = e.goal
        for o in saw_leave:
            line.witnesses.setdefault(o, "saw")
        if len(c.path) > n:  # the browser plays the walk just before this line
            line.walk = [start] + (c.path[n:] if n else c.path[1:])
        if s.say.strip():
            log(w, "speech", s.say.strip(), c.id)
        e.until = int(w.clock + max(0, min(s.minutes, MAX_STEP_MINUTES)) * 60)
    finally:
        w.clock = now


def _give_up(w: World, c: Character, why: str) -> None:
    """A step's check failed ("Marcus isn't around"): the errand ends there, logged as what happened."""
    from rehearsal.engine import log
    text = f"gives up on {c.errand.goal}: {why}"
    line = log(w, "action", text + ".", c.id)
    line.errand = c.errand.goal
    c.action = text
    c.errand, c.free_since = None, w.clock


def _cant(w: World, c: Character, s) -> None:
    """The use this step names can't happen any more: the last apple is gone, someone else took it. They go and
    find out (walk there), it's logged as what happened ("reaches for an apple, but there's none left: Sam has
    the last one"), the errand ends, and they get a small thought. Whoever has the thing and sees this has news,
    so if they're together, the next scene plays what happens between them."""
    from rehearsal.engine import add_thought, log
    start, n = tuple(c.pos), len(c.path)
    text, what, holder = missing(w, c, s.use)
    line = log(w, "action", text + ".", c.id)
    line.errand = c.errand.goal
    if len(c.path) > n:  # the browser plays the walk just before this line
        line.walk = [start] + (c.path[n:] if n else c.path[1:])
    if what:
        add_thought(c, f"{holder.name} took the last {_bare(what)}" if holder else f"no {_bare(what)} left", -3 if holder else -2, 30)
    c.action = text
    c.errand, c.free_since = None, w.clock


def missing(w: World, c: Character, use: str):
    """Someone goes for a use that can't happen any more (the bowl is empty): they walk there and find out.
    Returns the line ("reaches for an apple in the fruit bowl, but there's none left: Sam has the last one"),
    what they wanted ("an apple", or "") and who has one (or None). Used for errands and the player alike."""
    from rehearsal import things, uses
    from rehearsal.engine import walk
    from rehearsal.perception import visible_people
    ref = use.partition("#")[0].partition("@")[0]
    fid, _, label = ref.partition(":")
    f = next((x for x in [*w.room.furniture, *w.things] if x.id == fid), None)
    if f is not None and not f.held_by and not f.inside:
        w.clock += walk(w, c, f"at:{fid}", keep_path=True)
    m = re.match(r"take (.+?) from", label, re.I)
    what = m.group(1) if m else ""
    holder = None
    if what:  # who has one: someone they can see first
        seen = visible_people(w, c)
        has_one = [w.char(t.held_by) for t in w.things if t.held_by and t.held_by != c.id
                   and _bare(things.name(t)) == _bare(what)]
        holder = next((o for o in has_one if o.id in seen), has_one[0] if has_one else None)
    where = f" in {uses.the(f)}" if f is not None and what else ""
    text = (f"reaches for {what}{where}, but there's none left" if what else
            f"goes to {label.replace('{the}', uses.the(f) if f else 'it').lower()}, but can't")
    if holder:
        text += f": {holder.name} has the last one"
    return text, what, holder


def _bare(s: str) -> str:
    return re.sub(r"^(a|an|the|some|my|your|her|his|their)\s+", "", s.strip().lower())


def has(c: Character, thing: str) -> bool:
    t = _bare(thing)
    return any(t in _bare(h) or _bare(h) in t for h in c.holding)


def _check_needs(w: World, c: Character, e: Errand) -> bool:
    """Before the part that takes time (the smoke itself), make sure they hold what it needs. A missing thing
    that's somewhere on the map: they go back for it first, then return (steps added in front). Nowhere to be
    found: they give up, a little annoyed. Returns whether the errand goes on as it was."""
    from rehearsal.engine import add_thought, log
    missing = [n for n in e.needs if not has(c, n)]
    if not missing:
        return True
    from rehearsal.state import ErrandStep
    here = f"tile:{c.pos[0]},{c.pos[1]}"
    fetch = []
    for n in missing:
        f = None if n in e.went_back else find_thing(w, n)
        if f is None:
            now = w.clock
            w.clock = e.until
            log(w, "action", f"gives up on {e.goal}: no {_bare(n)}.", c.id)
            w.clock = now
            add_thought(c, f"annoyed: no {_bare(n)} for {e.goal}", -3, 30)
            c.errand, c.free_since = None, e.until
            return False
        e.went_back.append(n)
        fetch.append(ErrandStep(text=f"realises they forgot {n} and goes back for it", move_to=f"at:{f.id}",
                                minutes=0.2, take=f.id or ""))
    e.steps[e.step:e.step] = fetch + [ErrandStep(text="comes back", move_to=here, minutes=0)]
    return False


def find_thing(w: World, thing: str):
    """An object on the map that is this thing: by its label or kind ("lighter" finds a "lighter" or "Sam's
    lighter")."""
    t = _bare(thing)
    for f in w.room.furniture:
        for name in (f.label, f.kind):
            if name and (t in _bare(name) or _bare(name) in t):
                return f
    return None


def _take(w: World, c: Character, fid: str) -> None:
    """Pick up a thing: if it has a use that puts something in your hands, that use; otherwise a small thing
    (one that stands on a table) goes into your hands by its name and off the map. Big things stay."""
    from rehearsal import catalog, uses
    f = next((f for f in w.room.furniture if f.id == fid), None)
    if f is None:
        return
    for u in uses.uses_of(f, c, w):
        if any(getattr(e, "hold", "") for e in u.effects):
            uses.apply(w, c, (f, u, ""), "")
            return
    k = catalog.KINDS.get(f.kind)
    if k and (k.portable or k.on_top):
        from rehearsal import things
        things.take(w, c, f)


def from_scene(w: World, members: list[str], out, clip) -> None:
    """A scene's answer can start errands ("I'll grab us some drinks") and stop them; they start when the clip
    ends. Steps that take time with no object use are made up; they go in the gap log, so common ones can become
    real object uses."""
    end = clip.start + int(clip.duration)
    for cid in out.drops_errand:
        c = next((c for c in w.characters if c.id == cid and cid in members and not c.is_player), None)
        if c and c.errand:
            c.errand, c.free_since = None, end
    for se in out.errands:
        c = next((c for c in w.characters if c.id == se.character and c.id in members and not c.is_player), None)
        if not c or not se.steps:
            continue
        start(w, c, Errand(goal=se.goal, steps=[s.model_copy() for s in se.steps], why="scene"), at=end)
        for s in se.steps:
            if s.minutes > 0 and not s.use:
                _made_up(w, c, se.goal, s.text)


def _made_up(w: World, c: Character, goal: str, text: str) -> None:
    import json
    from datetime import datetime
    from rehearsal.draft import GAPS_DIR
    f = GAPS_DIR / "gaps.jsonl"
    try:
        old = f.read_text() if f.exists() else ""
    except OSError:
        old = ""
    if json.dumps(text) in old:  # once per step text is enough
        return
    entry = {"at": datetime.now().isoformat(timespec="seconds"), "scenario": w.scenario_id, "kind": "made up",
             "severity": "worked around", "asked": f"{c.name}: {goal}",
             "blocked_by": f"no object use for this step, so it's only words: {text}", "did_instead": "made it up",
             "step": text}
    try:
        GAPS_DIR.mkdir(parents=True, exist_ok=True)
        with open(f, "a") as fh:
            fh.write(json.dumps(entry) + "\n")
    except OSError as e:
        log_.warning("couldn't write the gap log: %s", e)
