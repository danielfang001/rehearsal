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


def place(w: World, name: str):
    """The tile an event happens at: an object's, a landmark's, or the middle of an area. None if unknown."""
    f = next((f for f in w.room.furniture if f.id == name), None)
    if f:
        return (f.x + f.w // 2, f.y + f.h // 2)
    if name in w.room.spots:
        return tuple(w.room.spots[name])
    tiles = [(x, y) for y in range(w.room.height) for x in range(w.room.width) if w.room.cell((x, y)).area == name]
    return min(tiles, key=lambda t: (t[0] - sum(x for x, _ in tiles) / len(tiles)) ** 2 + (t[1] - sum(y for _, y in tiles) / len(tiles)) ** 2) if tiles else None


def fire(w: World, event_id: str) -> None:
    from rehearsal.engine import log, walk

    ev = next(e for e in w.events if e.id == event_id)
    w.fired_events.append(ev.id)
    involved = [c for c in {*ev.thoughts, *ev.moves} if w.char(c).status == "present"]
    at = place(w, ev.at) if ev.at else None
    if at is None:  # no place: the people in it and whoever sees them (or everyone)
        log(w, "event", ev.text, about=involved, everyone=ev.everyone)
    else:  # from a place, noticed by the senses it reaches (docs/SENSES.md)
        from rehearsal.perception import sensed
        from rehearsal.world_map import LOUDNESS, where
        line = log(w, "event", f"{ev.text} (in {where(w.room, at)})")
        line.witnesses = {**sensed(w, at, ev.perceived_by or ["hearing", "seeing"], LOUDNESS[ev.loudness or "talk"]),
                          **{c: "clear" for c in involved}}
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
