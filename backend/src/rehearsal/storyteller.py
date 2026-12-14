"""Rule-based storyteller: drops a scripted complication into the scene now and then.

Rules: at most one event per turn, never before its earliest_minute on the game clock, a 35%
chance each turn once allowed, and a certain fire 5 game minutes after that, so every event
eventually happens. Later this is the part to replace with a smarter director.
"""

import random

from rehearsal.state import World

CHANCE = 0.35
FORCE_AFTER_MINUTES = 5


def maybe_fire(w: World, rng: random.Random) -> None:
    for ev in w.events:
        if ev.id in w.fired_events or w.minutes() < ev.earliest_minute:
            continue
        if any(w.char(cid).status != "present" for cid in ev.needs):
            w.fired_events.append(ev.id)  # can't happen any more; move on to the next one
            continue
        overdue = w.minutes() >= ev.earliest_minute + FORCE_AFTER_MINUTES
        if overdue or rng.random() < CHANCE:
            fire(w, ev.id)
        return  # events fire in order, one at a time


def fire(w: World, event_id: str) -> None:
    from rehearsal.engine import log, walk

    ev = next(e for e in w.events if e.id == event_id)
    w.fired_events.append(ev.id)
    involved = [c for c in {*ev.thoughts, *ev.moves} if w.char(c).status == "present"]
    log(w, "event", ev.text, about=involved, everyone=ev.everyone)
    for cid in ev.returns:
        w.char(cid).status = "present"
    for cid, thought in ev.thoughts.items():
        c = w.char(cid)
        if c.status == "present":
            c.thoughts.append(thought.model_copy())
    for cid, where in ev.moves.items():
        c = w.char(cid)
        if c.status == "present":
            walk(w, c, where)
