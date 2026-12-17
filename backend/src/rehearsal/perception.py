"""What each person perceives, and who is in a scene with whom.

- witnesses(): when something happens, who heard it (clear or partial) and who only saw it.
  Stored on the log line, so one log serves as everyone's memory.
- perceive(): one person's view right now: where they are, who and what they can see, what they
  remember (only lines they witnessed), their beliefs. This is the text the model gets for them.
- scenes(): groups of people who can see or hear each other. Each group gets its own model call,
  so Priya alone at her desk never "knows" what's said on the sidewalk.
"""

import random

from rehearsal.state import Character, LogLine, World, sense
from rehearsal.world_map import _opaque, area_of, carries, dist, hearing, nearest_landmark, noises, perceives, sees, sitting_on, where

NEAR_OBJECTS = 6  # tiles: objects closer than this are described
MEMORY_LINES = 18


def witnesses(w: World, kind: str, speaker: str | None, about: list[str] | None = None, everyone: bool = False) -> dict[str, str]:
    """Who perceived a line, and how. Speech: hearing level, or 'saw' if they could only see it.
    Actions: anyone who can see the person. Events: the people involved, plus anyone who sees them."""
    present = [c for c in w.characters if c.status == "present"]
    out: dict[str, str] = {}
    if everyone:
        return {c.id: "clear" for c in present}
    opaque = _opaque(w.room)
    sources = [w.char(speaker)] if speaker else [w.char(a) for a in (about or [])]
    for c in present:
        for s in sources:
            if c.id == s.id:
                out[c.id] = "clear"
                continue
            a, b = tuple(s.pos), tuple(c.pos)
            heard = hearing(w, a, b, sense(c, "hearing")) if kind in ("speech", "clip") else "none"
            seen = sees(w.room, b, a, opaque, sense(c, "sight"))
            level = heard if heard != "none" else ("saw" if seen else "")
            if level and (c.id not in out or out[c.id] == "saw"):
                out[c.id] = level
    return out


def sensed(w: World, at: tuple[int, int], senses: list[str], reach: int) -> dict[str, str]:
    """Who notices something happening at a place, by the senses it reaches (an event's `perceived_by`). Hearing:
    'clear' within its reach, 'partial' (muffled) up to half again as far, scaled by each listener's hearing.
    Seeing: 'saw' for anyone who can see the place. The better of the two counts."""
    from rehearsal.world_map import sound_distance
    opaque = _opaque(w.room)
    out: dict[str, str] = {}
    for c in w.characters:
        if c.status != "present":
            continue
        level = ""
        if "hearing" in senses:
            d, ears = sound_distance(w, at, tuple(c.pos)), sense(c, "hearing")
            level = "clear" if d <= reach * ears else "partial" if d <= reach * 1.5 * ears else ""
        if not level and "seeing" in senses and sees(w.room, tuple(c.pos), at, opaque, sense(c, "sight")):
            level = "saw"
        if level:
            out[c.id] = level
    return out


def fragment(text: str, seed: str) -> str:
    """What someone catches from too far away: a couple of short pieces."""
    words = text.split()
    if len(words) <= 3:
        return "…" + words[-1] + "…" if words else "…"
    rng = random.Random(seed)
    pieces = []
    for _ in range(2):
        i = rng.randrange(len(words) - 1)
        pieces.append(" ".join(words[i : i + rng.choice((1, 2, 3))]))
    return "…" + "… ".join(pieces) + "…"


def as_witnessed(w: World, line: LogLine, who: str) -> str | None:
    """A log line the way one person experienced it, or None if they didn't."""
    level = line.witnesses.get(who)
    if not level:
        return None
    t = w.time_str(line.time)
    # never a bare "You": the player is called "You", and a scene is written by one author for several people,
    # so "You wander off" next to "You: hi" read as the same person (Leo's own snack run became the player's)
    sp = w.char(line.speaker) if line.speaker else None
    name = "" if not sp else "the player" if sp.is_player else sp.name
    if line.speaker == who:
        name = f"{name} (you)" if sp and not sp.is_player else "You (the player)"
    if line.kind == "event":
        if level == "partial":  # heard through a wall or a floor: something happened, not the details
            return f"[{t}] (muffled, from elsewhere) {fragment(line.text, f'{line.time}{who}')}"
        return f"[{t}] {line.text}"
    if line.kind == "speech":
        if level == "clear":
            return f'[{t}] {name}: "{line.text}"'
        if level == "partial":
            return f"[{t}] {name} said something; you caught: {fragment(line.text, f'{line.time}{who}')}"
        return f"[{t}] {name} said something you couldn't hear."
    if line.kind == "clip":
        return f"[{t}] {line.text}" if level != "saw" else f"[{t}] You saw: {line.text} (couldn't hear the words)"
    return f"[{t}] {name} {line.text}"


def update_last_seen(w: World) -> None:
    opaque = _opaque(w.room)
    for c in w.characters:
        if c.status != "present":
            continue
        for o in w.characters:
            if o.id != c.id and o.status == "present" and sees(w.room, tuple(c.pos), tuple(o.pos), opaque, sense(c, "sight")):
                doing = o.activity or o.action
                c.last_seen[o.id] = f"{w.time_str()} in {where(w.room, tuple(o.pos))}" + (f", {doing}" if doing else "")


def visible_people(w: World, c: Character) -> set[str]:
    opaque = _opaque(w.room)
    return {o.id for o in w.characters if o.id != c.id and o.status == "present" and sees(w.room, tuple(c.pos), tuple(o.pos), opaque, sense(c, "sight"))}


def has_news(w: World, c: Character, kinds: tuple[str, ...] = ()) -> bool:
    """Did this person perceive anything since their last call (besides their own doings)? With `kinds`, only
    lines of those kinds count ("speech", "event"). Someone at breaking point always has news: their break has to
    play."""
    if c.breaking:
        return True
    return any(c.id in l.witnesses and l.speaker != c.id and (not kinds or l.kind in kinds) for l in w.log[c.seen_upto :])


def worth_a_call(w: World, group: list[str]) -> bool:
    """Level of detail: which scenes get a model call this round. Your own scene, and two or more people
    meeting, whenever there's news. Someone alone, away from you, only when they heard someone or something
    happened (an event); seeing other people go about their errands doesn't need one: their own errand goes on
    without a call."""
    p = w.player()
    npcs = [w.char(m) for m in group if not w.char(m).is_player]
    if p.id in group or len(npcs) > 1:
        return any(has_news(w, c) for c in npcs)
    return any(has_news(w, c, ("speech", "event")) for c in npcs)


def perceive(w: World, c: Character) -> str:
    """Everything one person knows right now, in words. Nothing they couldn't perceive."""
    pos = tuple(c.pos)
    area = area_of(w.room, pos)
    desc = next((a.desc for a in w.room.areas if a.name == area and a.desc), "")
    seat = sitting_on(w, c)
    lines = [f"Where: in {where(w.room, pos)}{' (' + desc + ')' if desc else ''}, "
             + (f"sitting on {seat}." if seat else (f"standing near {nearest_landmark(w.room, pos).replace('_', ' ')}." if nearest_landmark(w.room, pos) else "standing."))]
    if c.holding:
        lines.append("In your hands: " + ", ".join(c.holding))
    if c.errand:
        now = c.errand.steps[c.errand.step - 1].text if c.errand.step else "about to start"
        left = [s.text for s in c.errand.steps[c.errand.step:]]
        lines.append(f"On your own you're in the middle of: {c.errand.goal} (now: {now}"
                     + (f"; then {', then '.join(left)}" if left else "") + "). You carry on with it unless something"
                     " more important comes up.")
    if c.conditions:  # the writer plays them as they are: Nani asks people to repeat themselves
        lines.append("About you: " + "; ".join(x.label for x in c.conditions))
    heard = [f"{sound} ({where(w.room, at)})" for at, sound, reach in noises(w) if carries(w, at, pos, reach, sense(c, "hearing"))]
    # say it when it's quiet too: with nothing listed, the writer used to fill the silence (Dad's music, PROBLEMS.md)
    lines.append("You can hear: " + ("; ".join(heard) if heard else "no TV, music or other sound, only the people here"))

    opaque = _opaque(w.room)
    people = []
    for o in w.characters:
        if o.id == c.id or o.status != "present":
            continue
        if sees(w.room, pos, tuple(o.pos), opaque, sense(c, "sight")):
            doing = ", ".join(x for x in (o.action or o.activity, "holding " + " and ".join(o.holding) if o.holding else "") if x)
            who = "the player" if o.is_player else o.name
            on = sitting_on(w, o)
            people.append(f"{who} ({dist(pos, tuple(o.pos)):.0f} tiles away, in {where(w.room, tuple(o.pos))}"
                          f"{', sitting on ' + on if on else ', standing'}{', ' + doing if doing else ''})")
    lines.append("You can see: " + ("; ".join(people) if people else "nobody"))
    unseen = [f"{'the player' if o.is_player else o.name}: last seen {c.last_seen[o.id]}" for o in w.characters
              if o.id != c.id and o.status == "present" and o.id in c.last_seen and not any(o.name in p or (o.is_player and 'player' in p) for p in people)]
    if unseen:
        lines.append("Out of sight: " + "; ".join(unseen))

    things = sorted(
        ((dist(pos, (f.x + f.w // 2, f.y + f.h // 2)), f) for f in w.room.furniture
         if f.kind not in ("chair", "glass", "wall") and sees(w.room, pos, (f.x + f.w // 2, f.y + f.h // 2), opaque, sense(c, "sight"))),
        key=lambda pair: pair[0],
    )
    near = [f"{f.label or f.kind}{' (' + f.state + ')' if f.state else ''} {d:.0f} tiles" for d, f in things if d <= NEAR_OBJECTS][:8]
    if near:
        lines.append("Nearby: " + "; ".join(near))

    mem = [m for m in (as_witnessed(w, l, c.id) for l in w.log if l.kind != "system") if m][-MEMORY_LINES:]
    lines.append("What you've seen and heard (oldest first):\n" + ("\n".join("  " + m for m in mem) if mem else "  nothing yet"))
    if c.beliefs:
        lines.append("Your own notes on what's going on: " + " | ".join(c.beliefs))
    if c.plan:
        waited = (w.clock - c.plan.since) / 60
        lines.append(f"You agreed to: {c.plan.label}. You've been waiting {waited:.0f} min for the player.")
    return "\n".join(lines)


def scenes(w: World) -> list[list[str]]:
    """Groups of present people connected by seeing or hearing each other."""
    present = [c for c in w.characters if c.status == "present"]
    group = {c.id: c.id for c in present}

    def root(x: str) -> str:
        while group[x] != x:
            x = group[x]
        return x

    for i, a in enumerate(present):
        for b in present[i + 1 :]:
            if (perceives(w, tuple(a.pos), tuple(b.pos), sense(a, "sight"), sense(a, "hearing"))
                    or perceives(w, tuple(b.pos), tuple(a.pos), sense(b, "sight"), sense(b, "hearing"))):
                group[root(a.id)] = root(b.id)
    out: dict[str, list[str]] = {}
    for c in present:
        out.setdefault(root(c.id), []).append(c.id)
    return list(out.values())
