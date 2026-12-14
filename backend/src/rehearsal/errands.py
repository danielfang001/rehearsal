"""Errands: small things people do on their own, carried out by the simulator with no model call.

An errand is a list of steps (walk somewhere, use something, spend some minutes). Each time the clock moves,
`run` starts every step that's due: the person walks, the use happens (the dishwasher starts, the fruit ends up
in their hand), and the step is logged as their action at the time it started, seen by whoever could see it.
The step they're on is their visible action, so other people's prompts say "Sam (on the back step, smoking)".
See docs/LIFE.md.
"""

import logging

from rehearsal.state import Character, Errand, World

log_ = logging.getLogger(__name__)

MAX_STEP_MINUTES = 60


def start(w: World, c: Character, errand: Errand) -> None:
    """Give someone an errand, starting now. Whatever they were doing on their own before is dropped."""
    errand.step, errand.until = 0, w.clock
    c.errand = errand


def doing(c: Character) -> str:
    """The step someone is on, as others see it ("" if they have no errand)."""
    e = c.errand
    if not e or e.step == 0:
        return ""
    return e.steps[min(e.step, len(e.steps)) - 1].text


def run(w: World) -> None:
    """Start every errand step that's due by now, in time order across people."""
    for _ in range(200):  # each pass starts the earliest due step; a safe bound for long waits
        due = [c for c in w.characters if c.errand and c.status == "present" and c.errand.until <= w.clock]
        if not due:
            return
        c = min(due, key=lambda c: c.errand.until)
        _next(w, c)


def _next(w: World, c: Character) -> None:
    from rehearsal.engine import _fill_from_use, log, set_door, walk
    from rehearsal import uses

    e = c.errand
    if e.step >= len(e.steps):  # the last step's minutes are over: done
        c.errand = None
        return
    s = e.steps[e.step].model_copy()
    e.step += 1
    now = w.clock
    w.clock = e.until  # the step happens when it's due, not when this runs
    try:
        used = _fill_from_use(w, s, c)
        start, n = tuple(c.pos), len(c.path)
        if s.move_to:
            w.clock += walk(w, c, s.move_to, keep_path=True)
        if s.door:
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
