"""The character library: one file per character, reused across scenarios.

A character file holds who someone is: name, looks, personality, how they talk, their relationships and what
they remember from the past. A scenario holds their part in one scene: role, what they want or hide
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

from pydantic import BaseModel, ConfigDict, Field

DIR = Path(os.environ.get("REHEARSAL_CHARACTERS") or Path(__file__).resolve().parents[2] / "characters")


# Each field says how the Characters tab shows it (json_schema_extra "ui"), and the tab builds its form from
# this list (GET /api/characters/fields). A new field here shows up in the editor with no page code:
#   "short" one line · "long" a text box · "lines" a list, one per line · "rows" a list of small records
#   "face" the face editor · "color" a colour picker · "character" pick you or another character
#   "hidden" not shown · "readonly" shown, not editable
#   "choice" one of `options`
def _ui(kind: str, label: str, hint: str = "", options: list[str] | None = None) -> dict:
    extra = {"ui": kind, "label": label, "hint": hint}
    if options:
        extra["options"] = options
    return {"json_schema_extra": extra}


# how long a hurt lasts for them (engine.py stretches their bad opinion memories by this)
LETS_GO = ["", "in minutes", "in a few days", "holds on for years"]


class Relationship(BaseModel):
    who: str = Field("", **_ui("character", "Who", "you, or another character"))
    text: str = Field("", **_ui("long", "How they get on", "her son; close, but she worries he works too much"))


class PastMemory(BaseModel):
    date: str = Field("", **_ui("short", "Date", "2026-12-13"))
    text: str = Field("", **_ui("long", "What they remember", "in their own words"))


class Profile(BaseModel):
    # unknown fields are kept, so a file written by a newer version (with more fields) survives an older one
    model_config = ConfigDict(extra="allow")

    id: str = Field(**_ui("hidden", "Id"))
    name: str = Field(**_ui("short", "Name"))
    looks: dict | None = Field(None, **_ui("face", "Looks", "anything left out is made up"))
    color: str = Field("", **_ui("color", "Colour", "their colour on the map and timeline"))
    about: str = Field("", **_ui("long", "Who they are", "personality, background, what matters to them"))
    voice: str = Field("", **_ui("long", "How they talk", "short sentences, dry jokes, calls everyone 'kid'"))
    sayings: list[str] = Field([], **_ui("lines", "Things they really say", "their actual words, one per line: Did you eat?"))
    traits: list[str] = Field([], **_ui("lines", "Traits", "lasting ones; one per line"))
    when_upset: str = Field("", **_ui("long", "When they're upset", "what they usually do: goes quiet and starts cleaning"))
    unsaid: str = Field("", **_ui("long", "What they never say out loud", "never admits she's lonely; never says no to family"))
    lets_go: str = Field("", **_ui("choice", "Gets over things", "how long a hurt stays with them", LETS_GO))
    habits: list[str] = Field([], **_ui("lines", "Habits", "what they do on their own, one per line, with when and what they need: smokes on the back step after dinner, about every 40 minutes; needs his lighter"))
    relationships: list[Relationship] = Field([], **_ui("rows", "Relationships"))
    memories: list[PastMemory] = Field([], **_ui("rows", "Memories", "what they remember from the past, oldest first"))
    updated: str = Field("", **_ui("readonly", "Last changed"))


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
        c["about"] = p.about or c.get("about", "")
        c["voice"] = p.voice or c.get("voice", "")
        c["sayings"] = p.sayings
        c["when_upset"] = p.when_upset or c.get("when_upset", "")
        c["unsaid"] = p.unsaid or c.get("unsaid", "")
        c["lets_go"] = p.lets_go
        c["habits"] = p.habits
        c["relationships"] = [f"{r.who}: {r.text}" for r in p.relationships]
        c["past"] = [f"{m.date}: {m.text}" for m in p.memories]
        out.append(c)
    return {**d, "characters": out}


def fields() -> list[dict]:
    """The character fields in order, with how to show each: what the Characters tab builds its form from."""
    schema = Profile.model_json_schema()
    defs = schema.get("$defs", {})

    def one(name: str, f: dict) -> dict:
        out = {"name": name, "ui": f.get("ui", "short"), "label": f.get("label", name), "hint": f.get("hint", "")}
        if f.get("options"):
            out["options"] = f["options"]
        ref = (f.get("items") or {}).get("$ref")
        if ref:  # a list of records: its own fields
            sub = defs[ref.split("/")[-1]]["properties"]
            out["fields"] = [one(k, v) for k, v in sub.items()]
        return out

    return [one(k, v) for k, v in schema["properties"].items()]


class Edit(BaseModel):
    """What Claude sends back when asked to change a character: the whole new text fields, plus a reply."""
    name: str
    about: str
    voice: str
    sayings: list[str]
    traits: list[str]
    when_upset: str
    unsaid: str
    lets_go: str  # one of LETS_GO
    habits: list[str]
    relationships: list[Relationship]
    memories: list[PastMemory]
    reply: str  # to the user: what changed, then (if something important is still empty) one question


ASK_SYSTEM = """You edit one character in a rehearsal simulator. The character is a real person from the user's
life, and they'll be played from this file in the user's rehearsals, so it should capture how THIS person
actually behaves, in concrete detail.
You get the character as JSON, the last thing you said to the user (if any), and the user's message. Return the
character's fields with the change made, and keep everything the message doesn't touch exactly as it was.

The fields:
- `about`: who they are: background, what matters to them. `voice`: how they talk.
- `sayings`: things they really say, in their own words ("Did you eat?", "Ask your father"). Use the user's exact
  quotes when they give them.
- `traits`: short lasting traits.
- `when_upset`: what they do when upset, a little and a lot ("a bit upset: goes quiet and starts cleaning; really
  upset: leaves the room and calls her sister; brings it up again the next day"). The game uses it to play how
  they break when their mood gets low, so get both levels if you can.
- `unsaid`: what they never say out loud ("never admits she's lonely").
- `lets_go`: how long a hurt stays: "", "in minutes", "in a few days" or "holds on for years".
- `habits`: what they do on their own ("smokes on the back step after dinner").
- `relationships`: who they are to others ("you" is the user). `memories`: things they remember from the past, in
  their own words, oldest first, with a date (YYYY-MM-DD, or a rough one the user gives).

Rules:
- Write plainly, with the user's concrete details. Don't invent facts. Behaviour beats labels: "goes quiet and
  starts cleaning" is better than "avoidant".
- Never guess pronouns or gender from a name.
- If the user's message answers your last question, put the answer in the right field.
- `reply`: one short sentence on what you changed (or "Nothing changed" and why). Then, if any of `sayings`,
  `when_upset`, `unsaid`, `lets_go`, `habits` or `about` is still empty, ask ONE plain question to fill the next
  empty one, `when_upset` first, the way a friend would ask: "What does she do when she's a bit upset with you?
  And when she's really upset?", "What does she always say to you?", "Is there anything she'd never say out loud?", "Does she hold grudges, or let things go?", "What
  does her evening usually look like?". When the user asks to be interviewed, just ask the first question."""


def ask(backend: str, p: Profile, text: str, previous: str = "") -> tuple[Profile, str]:
    """Change a character the way the user asks, with Claude. Returns the new character and Claude's reply."""
    from rehearsal import llm
    if backend == "mock":
        raise ValueError("offline mode can't edit characters by chat; edit the fields instead")
    cur = p.model_dump(include=set(Edit.model_fields) - {"reply"})
    prompt = f"CHARACTER:\n{json.dumps(cur, indent=1)}\n\n" + (f"YOU LAST SAID: {previous}\n\n" if previous else "") + f"USER: {text}"
    e = llm.ask_json(backend, ASK_SYSTEM, prompt, Edit, effort="low")
    if e.lets_go not in LETS_GO:
        e.lets_go = p.lets_go
    new = Profile.model_validate({**p.model_dump(), **e.model_dump(exclude={"reply"})})
    return new, e.reply
