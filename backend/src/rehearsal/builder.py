"""The scenario builder: describe a situation, answer a few questions, get a playable scenario.

Four model calls, each small enough to be quick and easy to check:

  questions(text)                 0-5 questions, only about what's missing and changes how it plays
  place(text, answers)            the layout (rooms, doors, furniture) -> built and checked by layout.py
  people(text, answers, draft)    title, premise, setting, people, events -> added to the draft
  change(draft, request)          one change you asked for; returns only the parts that change

A draft is a scenario file (see layout.py): it has a "layout" and characters with "start" places.
The browser keeps the draft and sends it back with each call; nothing is stored here until you save.
"""

import json
import re

from rehearsal.catalog import KINDS
from rehearsal.looks import Looks
from typing import Literal

from pydantic import BaseModel

from rehearsal import llm
from rehearsal.layout import Layout, build, check_map, resolve_scenario

COLORS = ["#e0884f", "#c0504d", "#b36bd4", "#d4a72c", "#58b368", "#4fb3c0", "#d46b9a", "#8a8f5a"]
PLAYER_COLOR = "#4f8cff"
MAX_TOKENS = 12000


# ---------------------------------------------------------------- what the model returns

class QuestionsOut(BaseModel):
    questions: list[str]


class PlaceOut(BaseModel):
    layout: Layout
    assumptions: list[str]  # things it made up that you might want to correct


class Opinion(BaseModel):
    of: str  # character id, or "you"
    value: int


class StartThought(BaseModel):
    label: str
    mood: int
    minutes: float


class Person(BaseModel):
    id: str  # short lowercase, e.g. "priya"
    name: str
    role: str  # in relation to the player: "your manager"
    traits: list[str]
    private: str
    base_mood: int
    opinions: list[Opinion]
    thoughts: list[StartThought]
    activity: str
    start: str  # room name, landmark or furniture id
    voice: str = ""  # how they talk, if the user said
    today: str = ""  # what's going on in their day or week: "tired after a double shift; waiting on a call"
    # the id of a character in the library (LIBRARY in look). Their name, looks, personality, how they talk,
    # relationships and memories come from there; the fields here are their part in this scene.
    profile: str = ""
    # how they look. Set presentation ("masc"/"femme") only when the person's pronouns are clear; leave anything
    # else out and it's made up. Set a detail (hair, beard, glasses, age, skin) when the user describes it.
    looks: Looks | None = None


class EventEffect(BaseModel):
    character: str
    label: str
    mood: int
    minutes: float


class EventMove(BaseModel):
    character: str
    place: str


class Event(BaseModel):
    id: str
    earliest_minute: float
    text: str
    everyone: bool  # without `at`: everyone present notices it
    # where it happens (an object id, landmark or area) and the senses that notice it there: an oven timer is
    # heard ["hearing"], smoke is seen ["seeing"], a smoke alarm both; `loudness` is how far it's heard
    at: str = ""
    perceived_by: list[Literal["hearing", "seeing"]] = []
    loudness: Literal["", "talk", "shout", "alarm"] = ""
    thoughts: list[EventEffect]
    moves: list[EventMove]
    needs: list[str]


class Story(BaseModel):
    title: str  # for you: "Telling Priya you're leaving"
    premise: str  # for you only: the situation and what you plan to do
    setting: str  # what anyone there could know
    player_goal: str
    start_time: str  # HH:MM
    player_role: str
    player_start: str


class PeopleOut(BaseModel):
    story: Story
    people: list[Person]
    events: list[Event]
    assumptions: list[str]


class ChangeOut(BaseModel):
    summary: str  # what changed, one short sentence
    layout: Layout | None  # the whole new layout if the place changed, else null
    story: Story | None  # the new story fields if any changed, else null
    people: list[Person]  # people added or changed (each in full); others stay as they are
    remove_people: list[str]
    events: list[Event] | None  # the whole new event list if events changed, else null


# ---------------------------------------------------------------- prompts

QUESTIONS_SYSTEM = """You help someone set up a rehearsal: a realistic simulation of a moment from their own life
that they want to practice (telling their manager they're quitting, apologizing to a friend...). The people in it
are played by a model and only know what they'd really know.

From their description, ask only the questions whose answers would change how the scene plays and that you
can't reasonably guess: who else is around, what each person already knows or suspects, how a key person usually
reacts, the history between them, where it happens. 0 to 5 short questions, most important first. If the
description already covers it, ask nothing. Plain, friendly wording; one thing per question."""

PLACE_SYSTEM = """You lay out the place for a rehearsal scene, as a simple floor plan that code turns into a tile map.
One tile is about a meter. Write a `layout`:

- `rows`: the building from north (top) to south. Each row has a `height` (3-12 tiles) and `rooms` side by side,
  each with `name` (lowercase, unique: "open office", "kitchen"), `width` (3-20), `desc` (one line on what's
  there and what it's like), `floor` (wood, carpet, tile, concrete, stone, linoleum, marble, dark wood, rug).
  Rooms in a row are separated by a wall; the last room in a row stretches to the widest row unless it has
  `keep_width: true` (the space east of it is then outside ground). `gap_before` (tiles) leaves outside ground
  west of a room, so a room can sit in the middle or east of its row: a kitchen centred under two living rooms is
  one room with `gap_before` and `keep_width`. The building's outer wall follows the rooms, so the house doesn't
  have to be a rectangle. Never add a room the person didn't describe just to fill space.
  Keep the building under 40 wide and 30 tall. A small flat is ~18x12, an office floor ~30x16.
- `doors`: each `between` two room names, or a room and an outside strip (the front door). `id` lowercase like
  "front_door", `label` like "the front door", `state` open or closed. Rooms must be reachable: every room
  needs a door or an opening to a room that has one, and the building needs at least one door to outside.
  Doors only work between rooms that share a wall (same row and next to each other, or rows next to each other
  with overlapping widths).
- `open_between`: pairs of rooms with no wall at all between them (open-plan kitchen and living room).
- `outside`: strips around the building: `side` (north/south/east/west), `name` ("sidewalk", "back yard"),
  `depth` (2-6), `kind` (street, sidewalk, patio, yard, parking), `desc`. Strips on one side stack outward in order.
- `furniture`: `kind` (desk, table, chair, counter, sofa, bed, pet bed, shelf, tv, board, plant, bench, bin,
  window, glass, car, tree), `room` (a room or outside strip name), `place` ("north wall", "south wall", "east wall",
  "west wall", "center", "corner", or "rows" for desks in rows), `count`, `size` [length along the wall, depth]
  or [] for the usual size, `label` ("the coffee machine", "Priya's desk") or "" for plain pieces, `id`
  (lowercase, or ""), `state` (""), `chairs` (chairs beside each piece, for desks and tables), `landmark`
  (a short name for the spot next to it that people can walk to, like "coffee_machine", "your_desk", or "").
  Furnish it like the real place, with what matters to the scene labelled (the player's desk, the manager's
  office door, the couch). Give landmarks to the places people will go.

`assumptions`: short notes on anything you made up that the person might want to correct ("I put Priya's office
next to the kitchen")."""

PEOPLE_SYSTEM = """You write the people and story for a rehearsal scene: a realistic simulation of a moment from
someone's own life that they want to practice. The people are played by a model that sees only what each
person would really know.

Write:
- `story`: `title` (for the player, e.g. "Telling Priya you're leaving"), `premise` (for the player only: the
  situation and what they plan to do), `setting` (what ANYONE there could know: day, time, place, who's around
  doing what; never the player's plan), `player_goal` (what a good outcome looks like), `start_time` (HH:MM),
  `player_role` (e.g. "engineer on Priya's team"), `player_start` (a room name, landmark or furniture id from the
  map below).
- `people`: everyone else present, 1-6 people. `id` short lowercase (first name), `name`, `role` (in relation to
  the player: "your manager"), `traits` (2-4 short ones that shape how they act: "conflict-avoidant", "jokes
  when nervous"), `private` (written to them as "you": what they know, want, fear and their history with the
  player, including any shared history the scene depends on; they must NOT know the player's plan unless the
  person said they do), `base_mood` (30-70), `opinions` (of the player as "you" and of each other, -100..100),
  `thoughts` (0-2 current mood thoughts: label, mood -15..15, minutes), `activity` (what they're doing at the
  start, ongoing: "answering email at her desk"), `start` (room name, landmark or furniture id from the map).
- `events`: 2-4 ordinary things that might happen during the scene (a phone call, someone dropping by, the
  coffee machine breaking), not big drama. `earliest_minute` (2-30), `text` (what happens, as anyone would see
  it), `everyone` (true if everyone present would notice, like an announcement), `thoughts` (mood effects on
  specific people), `moves` (people it sends somewhere: character id and a place from the map), `needs` (ids of
  people who must still be present).
- `assumptions`: short notes on what you made up that the person might want to correct.

Be specific and true to life. Ordinary people with their own day going on, not characters waiting for drama."""

CHANGE_SYSTEM = """You edit a rehearsal scenario. You get the current draft (story, people, events, and the place
as a layout) and one change the person wants. Make that change and nothing else.

Return only what changes: `layout` is the whole new layout if the place changes (keep everything else in it
the same), else null. `story` is all story fields if any change, else null. `people`: only people who are added
or changed, each in full. `remove_people`: ids to remove. `events`: the whole new list if events change, else
null. `summary`: one short sentence saying what you changed.

The layout format: rows of rooms (name, width, desc, floor) from north to south; doors between two rooms or a
room and an outside strip; open_between pairs; outside strips (side, name, depth, kind, desc); furniture (kind,
room, place: north/south/east/west wall, center, corner, rows; count; size; label; id; state; chairs; landmark).
People only know what's in their own private note; never give them the player's plan unless asked."""


# ---------------------------------------------------------------- steps

def questions(backend: str, text: str) -> list[str]:
    if backend == "mock":
        return ["Who else is around?"]
    return llm.ask_json(backend, QUESTIONS_SYSTEM, f"THEIR DESCRIPTION:\n{text}", QuestionsOut).questions[:5]


def _brief(text: str, answers: list[dict]) -> str:
    qa = "\n".join(f"Q: {a.get('q', '')}\nA: {a.get('a', '') or '(skipped: guess something realistic)'}" for a in answers)
    return f"THEIR DESCRIPTION:\n{text}\n\n{qa}".strip()


def place(backend: str, text: str, answers: list[dict]) -> tuple[dict, list[str]]:
    """Returns a draft with only a layout, and the assumptions made."""
    if backend == "mock":
        out = PlaceOut(layout=Layout.model_validate(MOCK_LAYOUT), assumptions=["(offline: a sample office)"])
    else:
        brief = _brief(text, answers)
        out = llm.ask_json(backend, PLACE_SYSTEM, brief, PlaceOut, effort="medium")
        problems = _layout_problems(out.layout)
        if problems:  # one try at fixing it, with the problems spelled out
            fix = f"{brief}\n\nYOUR LAYOUT:\n{out.layout.model_dump_json()}\n\nIT HAS THESE PROBLEMS, fix them:\n- " + "\n- ".join(problems)
            out = llm.ask_json(backend, PLACE_SYSTEM, fix, PlaceOut, effort="medium")
    return {"layout": out.layout.model_dump(), "characters": [], "events": []}, out.assumptions


def _layout_problems(layout: Layout) -> list[str]:
    try:
        room, warnings = build(layout)
    except ValueError as e:
        return [str(e)]
    return warnings + check_map(room)


def map_summary(draft: dict) -> str:
    """The places in a draft, in words, for the people and change prompts."""
    room = resolve_scenario({**draft, "characters": []})[0]["room"]
    lines = ["ROOMS AND AREAS: " + ", ".join(f"{a['name']} ({a.get('desc', '')})" for a in room["areas"] if a["name"] != "lawn")]
    lines.append("LANDMARKS: " + ", ".join(room["spots"]))
    lines.append("OBJECTS: " + ", ".join(f"{f['id']} ({f.get('label') or f['kind']})" for f in room["furniture"]
                                          if f["kind"] not in ("wall", "chair", "tree") and (f.get("label") or getattr(KINDS.get(f["kind"]), "in_wall", False))))
    return "\n".join(lines)


def people(backend: str, text: str, answers: list[dict], draft: dict) -> tuple[dict, list[str]]:
    """Adds the story, people and events to a draft that has a layout."""
    if backend == "mock":
        out = PeopleOut.model_validate(MOCK_PEOPLE)
    else:
        prompt = f"{_brief(text, answers)}\n\nTHE PLACE:\n{map_summary(draft)}"
        out = llm.ask_json(backend, PEOPLE_SYSTEM, prompt, PeopleOut, effort="medium")
    return _apply_people(draft, out.story, out.people, [], out.events), out.assumptions


def change(backend: str, draft: dict, request: str) -> tuple[dict, str]:
    if backend == "mock":
        return draft, "(offline: no change)"
    prompt = (f"CURRENT DRAFT:\n{json.dumps(_editable(draft), indent=1)}\n\nTHE PLACE AS BUILT:\n{map_summary(draft)}"
              f"\n\nCHANGE THEY WANT:\n{request}")
    out = llm.ask_json(backend, CHANGE_SYSTEM, prompt, ChangeOut, effort="medium")
    new = dict(draft)
    if out.layout is not None:
        new["layout"] = out.layout.model_dump()
        new.pop("room", None)
    new = _apply_people(new, out.story, out.people, out.remove_people, out.events)
    return new, out.summary


def _editable(draft: dict) -> dict:
    """The draft as the model should see it: no tiles, people as written."""
    return {k: v for k, v in draft.items() if k not in ("room", "seed")}


def _apply_people(draft: dict, story: Story | None, people: list[Person], remove: list[str], events: list[Event] | None) -> dict:
    d = dict(draft)
    if story is not None:
        d.update({"title": story.title, "premise": story.premise, "setting": story.setting,
                  "player_goal": story.player_goal, "start_time": _hhmm(story.start_time)})
        d.setdefault("scenario_id", _slug(story.title))
        player = {"id": "you", "name": "You", "role": story.player_role, "color": PLAYER_COLOR, "is_player": True,
                  "start": story.player_start}
        d["characters"] = [player] + [c for c in d.get("characters", []) if not c.get("is_player")]
    chars = [c for c in d.get("characters", []) if c["id"] not in remove]
    by_id = {c["id"]: i for i, c in enumerate(chars)}
    for p in people:
        pid = _slug(p.id) or _slug(p.name)
        old = chars[by_id[pid]] if pid in by_id else None
        c = {"id": pid, "name": p.name, "role": p.role, "color": old["color"] if old else _color(chars),
             "traits": p.traits, "private": p.private, "base_mood": max(0, min(100, p.base_mood)),
             "opinion_base": {o.of: max(-100, min(100, o.value)) for o in p.opinions if o.of != pid},
             "thoughts": [{"label": t.label, "mood": max(-20, min(20, t.mood)), "minutes_left": max(1, t.minutes)} for t in p.thoughts],
             "activity": p.activity, "start": p.start, "voice": p.voice, "today": p.today}
        if p.profile or (old and old.get("profile")):
            c["profile"] = p.profile or old["profile"]
        if p.looks:
            c["looks"] = p.looks.model_dump(exclude_none=True, exclude={"skin_hex", "hair_hex"})
        elif old and old.get("looks"):
            c["looks"] = old["looks"]
        if old is not None:
            chars[by_id[pid]] = c
        else:
            by_id[pid] = len(chars)
            chars.append(c)
    d["characters"] = chars
    if events is not None:
        d["events"] = [{"id": _slug(e.id) or f"event{i}", "earliest_minute": max(1, e.earliest_minute), "text": e.text,
                        "everyone": e.everyone, "needs": e.needs, "at": e.at, "perceived_by": e.perceived_by,
                        "loudness": e.loudness,
                        "thoughts": {t.character: {"label": t.label, "mood": max(-20, min(20, t.mood)), "minutes_left": max(1, t.minutes)} for t in e.thoughts},
                        "moves": {m.character: m.place for m in e.moves}} for i, e in enumerate(events)]
    return d


def _color(chars: list[dict]) -> str:
    used = {c.get("color") for c in chars}
    return next((c for c in COLORS if c not in used), COLORS[len(chars) % len(COLORS)])


def _slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", s.lower()).strip("_")[:40]


def _hhmm(s: str) -> str:
    m = re.match(r"(\d{1,2}):(\d{2})", s)
    return f"{int(m.group(1)) % 24:02d}:{m.group(2)}" if m else "14:00"


def preview(draft: dict) -> tuple[dict | None, list[str]]:
    """The draft as a playable world (for drawing), plus anything wrong with it."""
    try:
        d, problems = resolve_scenario({"scenario_id": "draft", "title": "", "premise": "", "player_goal": "",
                                        "events": [], **draft})
    except ValueError as e:
        return None, [str(e)]
    if not any(c.get("is_player") for c in d["characters"]):
        return {**d, "characters": d["characters"]}, problems
    return d, problems


# ---------------------------------------------------------------- offline samples (tests, mock backend)

MOCK_LAYOUT = {
    "rows": [{"height": 7, "rooms": [{"name": "open office", "width": 14, "desc": "desks in rows", "floor": "carpet"},
                                     {"name": "manager's office", "width": 6, "desc": "one desk, a window", "floor": "carpet"}]},
             {"height": 4, "rooms": [{"name": "kitchen", "width": 6, "desc": "coffee machine", "floor": "tile"},
                                     {"name": "hallway", "width": 14, "desc": "to the front door", "floor": "linoleum"}]}],
    "doors": [{"between": ["open office", "manager's office"], "id": "office_door", "label": "the manager's door", "state": "open"},
              {"between": ["hallway", "sidewalk"], "id": "front_door", "label": "the front door", "state": "open"}],
    "open_between": [["open office", "hallway"], ["kitchen", "hallway"]],
    "outside": [{"side": "south", "name": "sidewalk", "depth": 3, "kind": "sidewalk", "desc": "quiet street"}],
    "furniture": [{"kind": "desk", "room": "open office", "place": "rows", "count": 6, "size": [], "label": "", "id": "",
                   "state": "", "chairs": 1, "landmark": ""},
                  {"kind": "desk", "room": "manager's office", "place": "center", "count": 1, "size": [], "label": "Sam's desk",
                   "id": "sams_desk", "state": "", "chairs": 1, "landmark": "sams_desk"},
                  {"kind": "counter", "room": "kitchen", "place": "north wall", "count": 1, "size": [4, 1],
                   "label": "the coffee machine", "id": "", "state": "", "chairs": 0, "landmark": "coffee_machine"}],
}

MOCK_PEOPLE = {
    "story": {"title": "Asking Sam for a raise", "premise": "You want to ask your manager Sam for a raise.",
              "setting": "A Monday morning in a small office.", "player_goal": "Ask clearly and agree on next steps.",
              "start_time": "09:30", "player_role": "engineer on Sam's team", "player_start": "open office"},
    "people": [{"id": "sam", "name": "Sam", "role": "your manager", "traits": ["busy", "fair"],
                "private": "Budgets are frozen until next quarter.", "base_mood": 55,
                "opinions": [{"of": "you", "value": 30}], "thoughts": [], "activity": "reading email", "start": "sams_desk"}],
    "events": [{"id": "standup", "earliest_minute": 10, "text": "Someone calls out that standup is starting.", "everyone": True,
                "thoughts": [], "moves": [], "needs": []}],
    "assumptions": ["(offline sample)"],
}
