"""Errands: small things people do on their own, carried out by the simulator with no model call.

An errand is a list of steps (walk somewhere, use something, spend some minutes). Each time the clock moves,
`run` starts every step that's due: the person walks, the use happens (the dishwasher starts, the fruit ends up
in their hand), and the step is logged as their action at the time it started, seen by whoever could see it.
The step they're on is their visible action, so other people's prompts say "Sam (on the back step, smoking)".
See docs/LIFE.md.
"""

import logging
import random

from rehearsal.state import Character, Errand, Routine, World

log_ = logging.getLogger(__name__)

MAX_STEP_MINUTES = 60
# Someone with nothing going on starts their next routine that's due after this many idle game minutes (a number
# per person in this range, the same every time for a scenario's seed, so a rewind replays the same).
IDLE_MINUTES = (3, 6)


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
    for _ in range(200):  # each pass starts the earliest due step; a safe bound for long waits
        due = [c for c in w.characters if c.errand and c.status == "present" and c.errand.until <= w.clock]
        if not due:
            if not pick(w):
                return
            continue
        c = min(due, key=lambda c: c.errand.until)
        _next(w, c)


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
    if r.last >= 0 and not r.every:
        return None
    t = max(idle_since(w, c) + idle_minutes(w, c) * 60, r.last + int(r.every * 60) if r.last >= 0 else 0)
    if r.start:
        t = max(t, clock_of(w, r.start))
    if r.end and t > clock_of(w, r.end):
        return None
    return t


def pick(w: World) -> bool:
    """Start the routine that came due first, among people with no errand. Returns whether one started.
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
                                                 w.clock - o.errand.since < 60 for o in w.npcs() if o is not c):
                continue
            if best is None or t < best[0]:
                best = (t, c, r)
    if not best:
        return False
    t, c, r = best
    r.last = t
    start(w, c, Errand(goal=r.what, steps=[s.model_copy() for s in r.steps], needs=list(r.needs),
                       why="set-up" if r.at else "routine", since=t), at=t)
    return True


def _next(w: World, c: Character) -> None:
    from rehearsal.engine import _fill_from_use, log, set_door, walk
    from rehearsal import uses

    e = c.errand
    if e.step >= len(e.steps):  # the last step's minutes are over: done
        c.errand, c.free_since = None, e.until
        return
    s = e.steps[e.step].model_copy()
    e.step += 1
    now = w.clock
    w.clock = e.until  # the step happens when it's due, not when this runs
    try:
        used = _fill_from_use(w, s, c)
        start, n = tuple(c.pos), len(c.path)
        opening = s.door.endswith(":open")
        if s.door and opening:  # open it on the way out; close it once there
            set_door(w, s.door)
        if s.move_to:
            w.clock += walk(w, c, s.move_to, keep_path=True)
        if s.door and not opening:
            set_door(w, s.door)
        if used:
            uses.apply(w, c, used, s.use)
        c.action = s.text
        line = log(w, "action", s.text.rstrip(".") + ".", c.id)
        if len(c.path) > n:  # the browser plays the walk just before this line
            line.walk = [start] + (c.path[n:] if n else c.path[1:])
        if s.say.strip():
            log(w, "speech", s.say.strip(), c.id)
        e.until = int(w.clock + max(0, min(s.minutes, MAX_STEP_MINUTES)) * 60)
    finally:
        w.clock = now
