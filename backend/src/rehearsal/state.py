"""World state. Everything the simulation knows lives here, as plain data that turns into JSON.

Mood and opinion are never stored directly. They are computed from lists of thoughts and
memories, each with a reason and a timer, like RimWorld. That way you can always see why a
character feels the way they do, and feelings fade on their own.

Time is a game clock in seconds. Every action takes time (a sentence ~15s, making coffee
~2 min), and thoughts and memories fade by game minutes.
"""

from typing import Literal

from pydantic import BaseModel, Field

MOOD_MIN, MOOD_MAX = 0, 100
BREAK_MOOD = 15  # below this a character has had enough and leaves


class Thought(BaseModel):
    """Something affecting a character's mood: 'Interrupted twice: -6, 10 min left'."""

    label: str
    mood: int
    minutes_left: float
    kind: str = ""  # thoughts of the same kind ("another excuse") stack with less effect each time


class Memory(BaseModel):
    """Something affecting what one character thinks of another."""

    about: str  # character id
    delta: int
    reason: str
    minutes_left: float


class Character(BaseModel):
    id: str
    name: str
    role: str
    color: str  # hex, for drawing
    is_player: bool = False
    traits: list[str] = []
    private: str = ""  # what they know or want that others don't
    base_mood: int = 50
    opinion_base: dict[str, int] = {}  # starting opinion of others, -100..100
    thoughts: list[Thought] = []
    memories: list[Memory] = []
    pos: tuple[int, int]
    path: list[tuple[int, int]] = []  # the walk they took this turn, for animation
    status: Literal["present", "left"] = "present"
    action: str = ""  # visible action this turn: "crosses arms"
    hears: str = ""  # how well they heard the player this turn: clear / partial / none
    activity: str = ""  # what they're doing when nothing new happens: "typing the staffing plan"
    beliefs: list[str] = []  # their own short notes about what's going on; can be wrong
    last_seen: dict[str, str] = {}  # character id -> "2:03 PM in the kitchen, making coffee"
    seen_upto: int = 0  # log index: lines before this were already shown to them in a call
    plan: "Commitment | None" = None  # something they agreed to do with the player

    def mood(self) -> int:
        total = self.base_mood + sum(t.mood for t in self.thoughts)
        return max(MOOD_MIN, min(MOOD_MAX, total))

    def opinion(self, of: str) -> int:
        total = self.opinion_base.get(of, 0) + sum(m.delta for m in self.memories if m.about == of)
        return max(-100, min(100, total))


class Commitment(BaseModel):
    """'I'll go out to the bench with you.' They wait for the player, then go together."""

    label: str  # "go out to the bench with the player"
    place: str
    since: int  # clock, seconds


class Furniture(BaseModel):
    id: str
    label: str = ""
    kind: str  # desk, chair, counter, board, window, glass, wall, door, plant, tree, bench, bin, car
    x: int
    y: int
    w: int = 1
    h: int = 1
    state: str = ""  # doors: "open" / "closed"


class Area(BaseModel):
    """A named part of the map, so positions mean something: 'kitchen', 'meeting room'."""

    name: str
    x: int
    y: int
    w: int
    h: int
    door: str = ""  # furniture id of the door that closes this area off, if any
    desc: str = ""  # one line for the model: "two-lane road, a car passes every minute or so"
    floor: str = ""  # hex colour for drawing, e.g. "#d8c4a0"


class Rect(BaseModel):
    x: int
    y: int
    w: int
    h: int


class Room(BaseModel):
    """The whole lot. The building sits inside it; its outer edge is wall except at doors."""

    width: int
    height: int
    building: Rect | None = None
    furniture: list[Furniture]
    areas: list[Area] = []
    spots: dict[str, tuple[int, int]]  # named landmarks: "coffee_machine", "your_desk"


class Suggestion(BaseModel):
    """A move the conversation points to ("Go outside with Marcus"). You decide whether to follow."""

    label: str
    move_to: str
    companions: list[str] = []  # people who agreed to come along


class LogLine(BaseModel):
    """One thing that happened. Stored once; `witnesses` says who perceived it and how, so each
    person's memory is this log filtered to what they witnessed."""

    turn: int
    time: int = 0  # game clock, seconds
    kind: Literal["speech", "action", "event", "system", "clip"]
    speaker: str | None = None  # character id
    text: str
    witnesses: dict[str, str] = {}  # character id -> "clear" | "partial" (heard) | "saw"
    clip: str = ""  # the clip this line belongs to, if any


class Moment(BaseModel):
    at: float  # seconds from the start of the clip
    text: str


class Beat(BaseModel):
    """One line or action inside an expanded clip."""

    at: float
    character: str
    says: str
    action: str
    move_to: str
    door: str = ""  # "<door id>:open" / "<door id>:closed", or ""
    causes: list[str]  # ids of the clip's outcome items that this beat brings about


class ClipEffect(BaseModel):
    id: str  # "t1", "o2": beats point at these
    character: str
    kind: Literal["thought", "opinion"]
    label: str  # thought label, or the reason for an opinion change
    delta: int  # mood change for a thought, opinion change for an opinion
    minutes: float = 0  # thoughts only
    about: str = ""  # opinions only
    repeats: str = ""  # thoughts only: label of an existing thought this is another case of


class ClipEnd(BaseModel):
    character: str
    move_to: str
    activity: str
    new_beliefs: list[str]


class Clip(BaseModel):
    """A stretch of time for one scene (people who can see or hear each other), stored as a
    summary, a few timed key moments, and the outcome. The line-by-line beats are generated only
    when someone expands the clip, and they have to match the outcome."""

    id: str
    turn: int
    round: int
    start: int  # clock, seconds
    duration: float
    members: list[str]
    summary: str
    moments: list[Moment]
    effects: list[ClipEffect]
    ends: list[ClipEnd]
    beats: list[Beat] = []  # empty until expanded
    cut_at: float | None = None  # the player broke in here; nothing after it happened


class StoryEvent(BaseModel):
    """A complication the storyteller can drop in."""

    id: str
    earliest_minute: float
    text: str
    thoughts: dict[str, Thought] = {}  # character id -> thought it causes
    moves: dict[str, str] = {}  # character id -> place ("coffee_machine", "near:you")
    returns: list[str] = []  # characters who come back
    everyone: bool = False  # everyone present notices it (a notification on every screen)
    needs: list[str] = []  # skip the event if any of these characters has left


class World(BaseModel):
    scenario_id: str
    title: str
    premise: str  # for the player only: the situation, including what they plan to do
    player_goal: str
    setting: str = ""  # what anyone there could know: time, place, who's around doing what. Characters get this, never the premise
    start_time: str = "14:00"  # clock time at the start, HH:MM
    seed: int = 0
    turn: int = 0
    clock: int = 0  # seconds since start
    room: Room
    characters: list[Character]
    events: list[StoryEvent] = []
    fired_events: list[str] = []
    suggestion: Suggestion | None = None
    clips: list[Clip] = []
    pending_plan: dict | None = None  # steps left of an action someone interrupted (an ActionPlan)
    pause_reason: str = ""  # why the engine handed control back to the player
    log: list[LogLine] = Field(default_factory=list)

    def char(self, cid: str) -> Character:
        return next(c for c in self.characters if c.id == cid)

    def player(self) -> Character:
        return next(c for c in self.characters if c.is_player)

    def npcs(self) -> list[Character]:
        return [c for c in self.characters if not c.is_player]

    def minutes(self) -> float:
        return self.clock / 60

    def time_str(self, at: int | None = None) -> str:
        h, m = (int(v) for v in self.start_time.split(":"))
        total = h * 60 + m + (self.clock if at is None else at) // 60
        hh, mm = divmod(total, 60)
        return f"{(hh - 1) % 12 + 1}:{mm:02d} {'AM' if hh % 24 < 12 else 'PM'}"

    def view(self) -> dict:
        """What the browser gets: the state plus computed mood, opinions and clock."""
        from rehearsal.world_map import area_of

        data = self.model_dump(exclude={"events"})
        data["time"] = self.time_str()
        for c, out in zip(self.characters, data["characters"]):
            out["mood_now"] = c.mood()
            out["opinions"] = {o.id: c.opinion(o.id) for o in self.characters if o.id != c.id}
            out["area"] = area_of(self.room, tuple(c.pos))
        return data


Character.model_rebuild()
