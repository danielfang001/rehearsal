"""Long-term memories: when you end a rehearsal, Claude writes what each person would remember of it, in their own
words. You keep, edit or drop each one; the kept ones go into the person's character file (library.py), and the
next scenario with them puts them in their prompt ("they remember, from before today").

Only people linked to a character file can keep memories (the example scenarios' people aren't in the library).
Each person remembers only what they witnessed: the log filtered the same way their prompt is (perception.py).

A rehearsal is practice. Something kept here is treated as having happened, so the review screen says to keep only
what they should remember next time.
"""

from __future__ import annotations

from datetime import date

from pydantic import BaseModel

from rehearsal import library
from rehearsal.perception import as_witnessed
from rehearsal.state import World

MAX_LINES = 80  # of each person's witnessed log, the most recent


class PersonMemories(BaseModel):
    character: str  # the character id in this scenario
    memories: list[str]  # 0-3, first person, one or two sentences each


class MemoriesOut(BaseModel):
    people: list[PersonMemories]


SYSTEM = """A scene from a social simulator has just ended. For each person listed, write what they will remember of
it later: 0 to 3 memories, each one or two sentences, in the first person, in their own way of talking.
- Only what they saw or heard. Their block lists exactly that; don't add anything from other people's blocks.
- What stuck with them and how they felt about it, the way people actually remember: the moment that mattered,
  a line that hurt or landed, a guess about why. Not a summary of everything that happened.
- "you" means the player. Use other people's names.
- If nothing worth remembering happened to them, give an empty list.
- Plain words. No therapy language ("I felt validated"), no lessons learned, no wrap-up."""


def _linked(w: World) -> list:
    return [c for c in w.characters if not c.is_player and c.profile and library.get(c.profile)]


def _block(w: World, c) -> str:
    seen = [_mine(w, l, c) for l in w.log if l.kind != "system"]
    seen = [s for s in seen if s][-MAX_LINES:]
    player = w.player()
    was, now = c.opinion_base.get(player.id, 0), c.opinion(player.id)
    why = "; ".join(f"{m.reason} ({m.delta:+d})" for m in c.memories if m.about == player.id)
    out = [f"=== {c.name} (id {c.id}, {c.role}) ===",
           f"who they are: {c.about}" if c.about else "",
           f"how they talk: {c.voice}" if c.voice else "",
           f"they already remember (don't repeat): {' | '.join(c.past[-6:])}" if c.past else "",
           f"opinion of you went from {was} to {now}" + (f" because: {why}" if why else ""),
           f"their own notes on what's going on: {'; '.join(c.beliefs)}" if c.beliefs else "",
           "what they saw and heard:", *(seen or ["(nothing)"]), ""]
    return "\n".join(x for x in out if x)


def _mine(w: World, line, c) -> str | None:
    """A log line as this person witnessed it. Their own lines say "Me (Sam)", because "you" here means the player
    (the in-game prompt calls them "You", which made Claude write their own actions as the player's)."""
    s = as_witnessed(w, line, c.id)
    if s and line.speaker == c.id:
        s = s.replace("] You", f"] Me ({c.name})", 1)
    return s


def propose(backend: str, w: World) -> dict:
    """Memories for each linked person, for you to review. Also lists who can't keep any, and why."""
    people = _linked(w)
    skipped = [{"name": c.name, "why": "not in the character library"}
               for c in w.characters if not c.is_player and c not in people]
    if not people:
        return {"people": [], "skipped": skipped}
    if backend == "mock":
        out = _offline(w, people)
    else:
        from rehearsal import llm
        prompt = f"SETTING: {w.setting}\n\n" + "\n".join(_block(w, c) for c in people)
        got = llm.ask_json(backend, SYSTEM, prompt, MemoriesOut, effort="low")
        out = {p.character: p.memories[:3] for p in got.people}
    return {"people": [{"character": c.id, "profile": c.profile, "name": c.name, "color": c.color,
                        "looks": c.looks.model_dump() if c.looks else None, "memories": out.get(c.id, [])}
                       for c in people], "skipped": skipped}


def _offline(w: World, people: list) -> dict[str, list[str]]:
    """Offline mode: the last thing the player said that each person heard clearly."""
    out: dict[str, list[str]] = {}
    player = w.player().id
    for c in people:
        said = [l.text for l in w.log if l.kind == "speech" and l.speaker == player and l.witnesses.get(c.id) == "clear"]
        out[c.id] = [f'You said "{said[-1]}" to me.'] if said else []
    return out


class Kept(BaseModel):
    profile: str
    text: str


def keep(items: list[Kept], day: str = "") -> int:
    """Add the kept memories to the character files, dated today. Returns how many were added."""
    day = day or date.today().isoformat()
    n = 0
    for pid in {i.profile for i in items}:
        p = library.get(pid)
        if p is None:
            continue
        new = [library.PastMemory(date=day, text=i.text.strip()) for i in items if i.profile == pid and i.text.strip()]
        p.memories = p.memories + new
        library.save(p)
        n += len(new)
    return n
