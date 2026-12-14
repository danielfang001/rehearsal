"""The character library: one file per character, reused across scenarios.

A character file holds who someone is: name, looks, personality, how they talk, their relationships and what
they remember from past rehearsals. A scenario holds their part in one scene: role, what they want or hide
there, where they start, starting mood and opinions.

A scenario links a person to a character file with "profile": "<id>". When the scenario loads, the file fills
in the person, so editing Mom once changes her in every scenario. The scenario keeps its own copy of name and
looks, so it still works if the file is gone.

The folder is backend/characters/ (git ignores it: these are real people from your life). REHEARSAL_CHARACTERS
moves it, so a test copy of the app never touches yours.
"""

from __future__ import annotations

import json
import os
import re
from datetime import date
from pathlib import Path

from pydantic import BaseModel, ConfigDict

DIR = Path(os.environ.get("REHEARSAL_CHARACTERS") or Path(__file__).resolve().parents[2] / "characters")


class Relationship(BaseModel):
    who: str  # another character's id, or "you" (the player)
    text: str  # "her son; close, but she worries he works too much"


class PastMemory(BaseModel):
    date: str  # "2026-12-13"
    text: str  # in their own words: "You told me you're moving out. I took it badly at first."


class Profile(BaseModel):
    # unknown fields are kept, so a file written by a newer version (with more fields) survives an older one
    model_config = ConfigDict(extra="allow")

    id: str
    name: str
    color: str = ""  # hex, for drawing; empty = the scenario picks one
    looks: dict | None = None  # same parts as looks.Looks; anything left out is made up from the id
    about: str = ""  # who they are: personality, background, what matters to them
    voice: str = ""  # how they talk: "short sentences, dry jokes, calls everyone 'kid'"
    traits: list[str] = []
    relationships: list[Relationship] = []
    memories: list[PastMemory] = []  # what they remember from past rehearsals, oldest first
    updated: str = ""  # date of the last change


def _path(cid: str) -> Path:
    if not re.fullmatch(r"[a-z0-9_]+", cid):
        raise ValueError(f"bad character id {cid!r}: use lowercase letters, digits and _")
    return DIR / f"{cid}.json"


def all_profiles() -> list[Profile]:
    if not DIR.exists():
        return []
    out = []
    for p in sorted(DIR.glob("*.json")):
        try:
            out.append(Profile.model_validate(json.loads(p.read_text())))
        except (ValueError, OSError) as e:
            print(f"character file {p.name} can't be read: {e}")
    return out


def get(cid: str) -> Profile | None:
    try:
        p = _path(cid)
    except ValueError:
        return None
    if not p.exists():
        return None
    return Profile.model_validate(json.loads(p.read_text()))


def save(profile: Profile) -> Profile:
    profile.updated = date.today().isoformat()
    DIR.mkdir(parents=True, exist_ok=True)
    _path(profile.id).write_text(json.dumps(profile.model_dump(exclude_none=True), indent=1))
    return profile


def delete(cid: str) -> bool:
    p = _path(cid)
    if not p.exists():
        return False
    p.unlink()
    return True


def free_id(base: str) -> str:
    """base, or base_2, base_3... whichever has no file yet."""
    base = re.sub(r"[^a-z0-9]+", "_", base.lower()).strip("_")[:40] or "person"
    cid, n = base, 2
    while _path(cid).exists():
        cid, n = f"{base}_{n}", n + 1
    return cid


def from_person(c: dict, cid: str) -> Profile:
    """A new character file from a scenario person: what carries over between scenes. The role, secret, start
    and mood stay in the scenario."""
    return Profile(id=cid, name=c.get("name", cid), color=c.get("color", ""), looks=c.get("looks"),
                   traits=list(c.get("traits", [])))


def apply(d: dict) -> dict:
    """A scenario with every linked person filled in from their character file. Who they are comes from the
    file; their part in this scene (role, private, start, mood, opinions) stays as the scenario says."""
    chars = d.get("characters")
    if not chars or not any(c.get("profile") for c in chars):
        return d
    out = []
    for c in chars:
        p = get(c["profile"]) if c.get("profile") else None
        if p is None:
            out.append(c)
            continue
        c = dict(c)
        c["name"] = p.name or c.get("name", "")
        if p.color:
            c["color"] = p.color
        if p.looks:
            c["looks"] = {**(c.get("looks") or {}), **p.looks}
        # lasting traits first, then anything this scene adds ("tired tonight")
        c["traits"] = p.traits + [t for t in c.get("traits", []) if t not in p.traits]
        c["about"] = p.about
        c["voice"] = p.voice
        c["relationships"] = [f"{r.who}: {r.text}" for r in p.relationships]
        c["past"] = [f"{m.date}: {m.text}" for m in p.memories]
        out.append(c)
    return {**d, "characters": out}
