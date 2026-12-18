"""World state: everything the simulation knows, as plain data that turns into JSON."""

from typing import Literal

from pydantic import BaseModel, Field, PrivateAttr, model_validator
from pydantic.json_schema import SkipJsonSchema

from rehearsal.looks import Looks, fill

MOOD_MIN, MOOD_MAX = 0, 100
BREAKS = [("extreme", 8, 3), ("major", 20, 10), ("minor", 35, 30)]
RELIEF = {"minor": 4, "major": 8, "extreme": 12}  # so breaks don't chain


class Thought(BaseModel):
    """Something affecting a character's mood: 'Interrupted twice: -6, 10 min left'."""

    label: str
    mood: int
    minutes_left: float
    kind: str = ""
    situational: bool = False


class Situation(BaseModel):
    """Something around a person that affects their mood while it's true: "the TV is on" -4 for Mom. The game
    checks it whenever the clock moves, with no model call: the thought is there while it's true and goes when it
    isn't. Every condition given must hold."""

    label: str = Field(description='The thought, as they\'d feel it: "TV blaring during dinner".')
    mood: int = Field(description="How much it changes their mood while true, -10 to 10. Small things -2 to -4 or "
                      "+2 to +4.")
    near: str = Field("", description='An object id or kind within 5 tiles of them, or in their area: "tv", "kettle_2". '
                      'Empty if no object is needed.')
    state: str = Field("", description='With `near`: that object must be in this state, e.g. "on". Empty for any state.')
    person: str = Field("", description="A character id: they must be able to see or hear that person. "
                        "Empty if no one in particular.")
    area: str = Field("", description='They must be in this area: "garden". Empty for anywhere.')
    crowd: int = Field(0, description="At least this many other people must be in their area. 0 for no minimum.")
    alone: bool = Field(False, description="True if they must not be able to see or hear anyone else.")


class Need(BaseModel):
    """Something that runs down over time and gets filled (RimWorld's needs): hunger, tiredness, a smoke. Below
    `low` they feel it (a thought) and their routines for it start."""

    name: str = Field(description='What it is: "hunger".')
    level: float = Field(80, description="Where it starts in this scenario, 0 empty to 100 full: skipped lunch is 30.")
    per_hour: float = Field(10, description="How much it drops each game hour: hunger ~8, a smoker's smoke ~15.")
    low: float = Field(30, description="Below this level they feel it.")
    feeling: str = Field("", description='The thought while it\'s low: "Starving".')
    mood: int = Field(-4, description="How much it changes their mood while it's low: -2 to -8.")
    filled_by: list[str] = Field([],
                                 description='Words in the labels of the uses that fill it: ["Eat", "Drink"].')


class Break(BaseModel):
    """A mental break about to happen: the next scene with this person plays it."""

    tier: Literal["minor", "major", "extreme"]
    since: int


class Memory(BaseModel):
    """Something affecting what one character thinks of another."""

    about: str
    delta: int
    reason: str
    minutes_left: float


# docs/SENSES.md. These names are fixed because the game reads them.
STATS = {
    "hearing": "how far they hear: 0.5 hard of hearing, 0.1 headphones on, 0 deaf, 1.5 sharp ears",
    "sight": "how far they see: 0.5 short-sighted without glasses, 0 blind",
}


class Condition(BaseModel):
    """Something about a person's body or situation that changes a stat: "hard of hearing" {"hearing": 0.5}."""
    label: str = Field(description='Free text: "hard of hearing".')
    effects: dict[str, float] = Field(description="Stat name to multiplier. The stats: "
                                      + "; ".join(f"{k}: {v}" for k, v in STATS.items()) + ".")


class Character(BaseModel):
    id: str
    name: str
    role: str
    color: str
    is_player: bool = False
    traits: list[str] = []
    private: str = ""
    base_mood: int = 50
    opinion_base: dict[str, int] = {}
    thoughts: list[Thought] = []
    memories: list[Memory] = []
    pos: tuple[int, int]
    path: list[tuple[int, int]] = []
    status: Literal["present", "left"] = "present"
    action: str = ""
    holding: list[str] = []
    hears: str = ""
    activity: str = ""
    beliefs: list[str] = []
    last_seen: dict[str, str] = {}
    seen_upto: int = 0
    plan: "Commitment | None" = None
    errand: "Errand | None" = None
    routines: "list[Routine]" = []
    bothers: list[Situation] = []
    needs: list[Need] = []
    breaking: Break | None = None
    free_since: int = 0
    looks: Looks | None = None
    profile: str = ""
    about: str = ""
    voice: str = ""
    sayings: list[str] = []
    conditions: list[Condition] = []
    when_upset: str = ""
    unsaid: str = ""
    lets_go: str = ""
    habits: list[str] = []
    today: str = ""
    relationships: list[str] = []
    past: list[str] = []

    @model_validator(mode="after")
    def _fill_looks(self):
        self.looks = fill(self.looks, self.id)
        return self

    @property
    def is_animal(self) -> bool:
        return bool(self.looks and self.looks.is_animal)

    def mood(self) -> int:
        total = self.base_mood + sum(t.mood for t in self.thoughts)
        return max(MOOD_MIN, min(MOOD_MAX, total))

    def opinion(self, of: str) -> int:
        total = self.opinion_base.get(of, 0) + sum(m.delta for m in self.memories if m.about == of)
        return max(-100, min(100, total))



def sense(c: Character | None, stat: str) -> float:
    if c is None:
        return 1.0
    v = 1.0
    for cond in c.conditions:
        v *= cond.effects.get(stat, 1.0)
    return max(0.0, min(3.0, v))

CHECKS = ("holding:<kind or category>", "here:<person id>", "has:<object id>:<kind or category>",
          "state:<object id>:<state>")


class ErrandStep(BaseModel):
    """One step of an errand: go somewhere and/or use something, then spend some minutes on it."""

    text: str = Field(description='What it looks like to others: "goes out to the back step".')
    move_to: str = Field("", description='Where to go first, in the same forms as a plan step: "at:bench", "near:sam", '
                         '"area:kitchen". Empty to stay.')
    use: str = Field("", description='An object use, as in a plan step: "bowl:Take a piece of fruit from {the}". Empty '
                     'for none.')
    door: str = Field("", description='A door to set on the way: "d1:open". Empty for none.')
    minutes: float = Field(0, description="Time spent on the step once there.")
    say: str = Field("", description="A line said on the way, to nobody in particular. Empty for none.")
    take: str = Field("", description="An object (furniture id) to pick up: it goes into their hands and off the map.")
    checks: list[str] = Field([],
                              description="Conditions that must hold before the step, each one of: "
                              + ", ".join(f'"{c}"' for c in CHECKS) + '. E.g. "here:sam". If one fails, they give up the errand.')


class Errand(BaseModel):
    """One small thing someone sets out to do on their own. The simulator carries it out with no model call."""

    goal: str
    steps: list[ErrandStep]
    needs: list[str] = []
    why: str = ""
    step: int = 0
    until: int = 0
    since: int = 0
    step_checked: bool = False
    went_back: list[str] = []


class Routine(BaseModel):
    """Something someone does on their own now and then, on this map: an errand with a when. The builder writes
    these from their habits (character file) and the scenario (at a party, Sam hands out drinks)."""

    what: str
    steps: list[ErrandStep]
    needs: list[str] = []
    every: float = 0
    start: str = ""
    end: str = ""
    at: str = ""
    mood: Literal["", "low", "high"] = ""
    need: str = ""
    last: int = -1


class Commitment(BaseModel):
    """'I'll go out to the bench with you.' They wait for the player, then go together."""

    label: str
    place: str
    since: int


class Furniture(BaseModel):
    id: str
    label: str = ""
    kind: str
    x: int
    y: int
    w: int = 1
    h: int = 1
    state: str = ""
    landmark: str = ""
    spec: str = ""
    spec_n: int = 0
    carried_by: str = ""
    link: str = ""
    since: list = []
    held_by: str = ""
    inside: str = ""
    condition: str = ""  # free words the model writes: "half-eaten", "gone cold" (not a state: the game only shows it)
    filled: bool = False
    contains: dict[str, int] | None = None


class Area(BaseModel):
    """A named part of the map, so positions mean something: 'kitchen', 'meeting room'. Which tiles belong to it
    is in the room's tile grid; x, y, w, h is just the box around them (kept up to date by Room.sync)."""

    name: str
    x: int = 0
    y: int = 0
    w: int = 0
    h: int = 0
    door: str = ""
    desc: str = ""
    floor: str = ""
    outside: bool = False


class Rect(BaseModel):
    x: int
    y: int
    w: int
    h: int

    def has(self, t: tuple[int, int]) -> bool:
        return self.x <= t[0] < self.x + self.w and self.y <= t[1] < self.y + self.h


class Cell(BaseModel):
    """What one kind of tile is: its floor, which area it belongs to, and whether it's wall."""

    floor: str = ""
    area: str = ""
    wall: bool = False


GROUND = Cell()
_CODES = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789!$%&*+-/<=>?@^_~"


class Floor(BaseModel):
    """A floor above or below the ground floor (docs/FLOORS.md). It's its own block of the tile grid, beside the
    ground floor, the way a plan shows floors side by side; `over` is the ground-floor tile its top-left corner
    sits over. Plain tiles ('.') in its block are open air: nobody walks there. Stairs (furniture with `link`)
    join it to the floor below. The browser shows one floor at a time."""

    name: str
    level: int
    x: int
    y: int
    w: int
    h: int
    over: tuple[int, int]


class Room(BaseModel):
    """The whole lot, as a grid of tiles. `tiles` is one string per row, one character per tile; `key` says what
    each character means ("." is plain grass). Walls are tiles; doors are furniture standing on a wall tile.
    Anything can be painted: any room shape, any floor, any size of map."""

    width: int
    height: int
    tiles: list[str] = []
    key: dict[str, Cell] = {}
    building: Rect | None = None
    outdoors: list[Rect] = []
    furniture: list[Furniture]
    areas: list[Area] = []
    spots: dict[str, tuple[int, int]]
    floors: list[Floor] = []

    @model_validator(mode="after")
    def _grid(self):
        if not self.tiles:
            _bake(self)
        return self

    def cell(self, t: tuple[int, int]) -> Cell:
        x, y = t
        if not (0 <= x < self.width and 0 <= y < self.height):
            return GROUND
        ch = self.tiles[y][x]
        return GROUND if ch == "." else self.key.get(ch, GROUND)

    def floor_at(self, t: tuple[int, int]) -> "Floor | None":
        return next((f for f in self.floors if f.x <= t[0] < f.x + f.w and f.y <= t[1] < f.y + f.h), None)

    def level(self, t: tuple[int, int]) -> int:
        f = self.floor_at(t)
        return f.level if f else 0

    def on_plan(self, t: tuple[int, int]) -> tuple[int, int]:
        f = self.floor_at(t)
        return (t[0] - f.x + f.over[0], t[1] - f.y + f.over[1]) if f else t

    def open_air(self) -> set[tuple[int, int]]:
        return {(x, y) for f in self.floors for y in range(f.y, f.y + f.h) for x in range(f.x, f.x + f.w)
                if 0 <= y < self.height and 0 <= x < self.width and self.tiles[y][x] == "."}

    def wall_tiles(self) -> set[tuple[int, int]]:
        walls = {ch for ch, c in self.key.items() if c.wall}
        return {(x, y) for y, row in enumerate(self.tiles) for x, ch in enumerate(row) if ch in walls}

    def area_tiles(self, name: str) -> list[tuple[int, int]]:
        codes = {ch for ch, c in self.key.items() if c.area == name and not c.wall}
        return [(x, y) for y, row in enumerate(self.tiles) for x, ch in enumerate(row) if ch in codes]

    def area(self, name: str) -> Area | None:
        return next((a for a in self.areas if a.name == name), None)

    def indoors(self, t: tuple[int, int]) -> bool:
        c = self.cell(t)
        if c.wall or not c.area:
            return False
        a = self.area(c.area)
        return not (a and a.outside)

    def paint(self, tiles, floor: str | None = None, area: str | None = None, wall: bool | None = None, sync: bool = True) -> int:
        rows = [list(r) for r in self.tiles]
        codes = {(c.floor, c.area, c.wall): ch for ch, c in self.key.items()}
        n = 0
        for x, y in tiles:
            if not (0 <= x < self.width and 0 <= y < self.height):
                continue
            c = self.cell((x, y))
            new = Cell(floor=c.floor if floor is None else floor, area=c.area if area is None else area,
                       wall=c.wall if wall is None else wall)
            if new.wall:
                new = Cell(floor="", area="", wall=True)
            k = (new.floor, new.area, new.wall)
            ch = "." if new == GROUND else codes.get(k)
            if ch is None:
                ch = next(c for c in _CODES if c not in self.key)
                self.key[ch] = new
                codes[k] = ch
            if rows[y][x] != ch:
                rows[y][x] = ch
                n += 1
        self.tiles = ["".join(r) for r in rows]
        if sync:
            self.sync()
        return n

    def resize(self, west: int = 0, east: int = 0, north: int = 0, south: int = 0) -> None:
        w, h = self.width + west + east, self.height + north + south
        if w < 4 or h < 4 or w > 120 or h > 120:
            raise ValueError(f"the map would be {w}x{h}; it must be between 4x4 and 120x120")
        rows = []
        for y in range(h):
            oy = y - north
            rows.append("".join(self.tiles[oy][x - west] if 0 <= oy < self.height and 0 <= x - west < self.width else "."
                                for x in range(w)))
        self.tiles, self.width, self.height = rows, w, h
        keep = []
        for f in self.furniture:
            f.x, f.y = f.x + west, f.y + north
            if f.x >= 0 and f.y >= 0 and f.x + f.w <= w and f.y + f.h <= h:
                keep.append(f)
        self.furniture = keep
        self.spots = {k: (v[0] + west, v[1] + north) for k, v in self.spots.items()
                      if 0 <= v[0] + west < w and 0 <= v[1] + north < h}
        for f in self.floors:
            f.x, f.y, f.over = f.x + west, f.y + north, (f.over[0] + west, f.over[1] + north)
        self.sync()

    def sync(self) -> None:
        used = set("".join(self.tiles))
        self.key = {ch: c for ch, c in self.key.items() if ch in used}
        boxes: dict[str, list[int]] = {}
        bx: list[int] = []
        for y, row in enumerate(self.tiles):
            for x, ch in enumerate(row):
                c = GROUND if ch == "." else self.key.get(ch, GROUND)
                if c.area and not c.wall:
                    b = boxes.setdefault(c.area, [x, y, x, y])
                    b[0], b[1], b[2], b[3] = min(b[0], x), min(b[1], y), max(b[2], x), max(b[3], y)
        names = {a.name for a in self.areas}
        for name in boxes:
            if name not in names:
                self.areas.append(Area(name=name))
        kept, seen = [], set()
        for a in self.areas:
            if a.name in seen:  # old maps listed an opening as a second piece of the same area
                continue
            seen.add(a.name)
            if a.name == "lawn":
                a.x, a.y, a.w, a.h, a.outside = 0, 0, self.width, self.height, True
                kept.append(a)
            elif a.name in boxes:
                x0, y0, x1, y1 = boxes[a.name]
                a.x, a.y, a.w, a.h = x0, y0, x1 - x0 + 1, y1 - y0 + 1
                kept.append(a)
        # anything that reads the boxes in order finds the most specific one first
        self.areas = sorted(kept, key=lambda a: (a.name == "lawn", a.outside, a.w * a.h))
        for y, row in enumerate(self.tiles):
            for x, ch in enumerate(row):
                c = GROUND if ch == "." else self.key.get(ch, GROUND)
                if self.floors and self.floor_at((x, y)):
                    continue  # the building's box is the ground floor's; other floors are drawn beside it
                if c.wall or (c.area and not getattr(self.area(c.area), "outside", True)):
                    bx = [x, y, x, y] if not bx else [min(bx[0], x), min(bx[1], y), max(bx[2], x), max(bx[3], y)]
        self.building = Rect(x=bx[0], y=bx[1], w=bx[2] - bx[0] + 1, h=bx[3] - bx[1] + 1) if bx else None


def _bake(room: "Room") -> None:
    b = room.building
    walls: set[tuple[int, int]] = set()
    if b:
        for x in range(b.x, b.x + b.w):
            walls |= {(x, b.y), (x, b.y + b.h - 1)}
        for y in range(b.y, b.y + b.h):
            walls |= {(b.x, y), (b.x + b.w - 1, y)}
        walls = {t for t in walls if not any(o.has(t) for o in room.outdoors)}
    for f in room.furniture:
        if f.kind == "wall":
            walls |= {(f.x + dx, f.y + dy) for dx in range(f.w) for dy in range(f.h)}
    from rehearsal.catalog import doorways
    doors = doorways(room)
    for a in room.areas:
        cx, cy = a.x + a.w // 2, a.y + a.h // 2
        a.outside = a.name == "lawn" or not (b and b.x < cx < b.x + b.w - 1 and b.y < cy < b.y + b.h - 1)
    room.tiles = ["." * room.width for _ in range(room.height)]
    room.key = {}
    cells: dict[tuple, list] = {}
    for y in range(room.height):
        for x in range(room.width):
            t = (x, y)
            if t in walls or (t in doors and b and b.has(t)):
                cells.setdefault(("", "", True), []).append(t)
                continue
            a = \
                next((a for a in room.areas if a.x <= x < a.x + a.w and a.y <= y < a.y + a.h), None)
            if a is None or a.name == "lawn":
                continue
            cells.setdefault((a.floor, a.name, False), []).append(t)
    room.furniture = [f for f in room.furniture if f.kind != "wall"]
    room.outdoors = []
    for (floor, area, wall), ts in cells.items():
        room.paint(ts, floor=floor, area=area, wall=wall, sync=False)
    room.sync()


class Suggestion(BaseModel):
    """A move the conversation points to ("Go outside with Marcus"). You decide whether to follow."""

    label: str
    move_to: str
    companions: list[str] = []


class LogLine(BaseModel):
    """One thing that happened. Stored once; `witnesses` says who perceived it and how, so each
    person's memory is this log filtered to what they witnessed."""

    turn: int
    time: int = 0
    kind: Literal["speech", "action", "event", "system", "clip"]
    speaker: str | None = None
    text: str
    witnesses: dict[str, str] = {}
    clip: str = ""
    walk: list[tuple[int, int]] = []
    errand: str = ""
    changes: list["ObjectChange"] = []


class ObjectChange(BaseModel):
    """One object before and after a line: None = not there (made, or finished and gone). Both are whole objects,
    so the map can play a turn forward from its start, or work out the start from the end."""
    id: str
    before: dict | None = None
    after: dict | None = None


class Moment(BaseModel):
    at: float = Field(description="Seconds from the start of the clip.")
    text: str = Field(description="A short text.")


class BringOut(BaseModel):
    """Something small a person takes out that no object here holds: their phone from a pocket, a pen from a drawer
    nobody listed. Before it happens, a model judges whether they could; if not, it comes back to you with why."""

    what: str = Field(description='What it is: "a pen", "Mom\'s baster".')
    from_where: str = Field(description='Where it comes from: "her apron pocket", "the kitchen drawer".')


class ThingCondition(BaseModel):
    """How an object is now, in free words, when that changes without a use: a bite taken, the coffee gone cold.
    "gone" means it's finished: eaten up, drunk, used up (it leaves the world)."""

    thing: str = Field(description="Object id.")
    condition: str = Field(description='"half-eaten", "gone cold", "crumpled", "gone".')


class Beat(BaseModel):
    """One line or action inside an expanded clip."""

    at: float
    character: str
    says: str
    action: str
    move_to: str
    door: str = Field("", description='"<door id>:open" or "<door id>:closed", or "".')
    use: str = Field("", description='If they use an object: "<object id>:<use label>" (OBJECT USES in the prompt), '
                     'else "".')
    conditions: list[ThingCondition] = Field([],
                                             description='Objects whose condition changes in this beat ("half-eaten", '
                                             '"gone").')
    brings_out: list[BringOut] = Field([], description="Something small they take out that no object here holds "
                                       "(their phone, a pen from a drawer). It's checked. Usually [].")
    causes: list[str] = Field(description="Ids of the clip's outcome items that this beat brings about.")
    problem: SkipJsonSchema[str] = ""


class ClipEffect(BaseModel):
    id: str = Field(description='Unique: t1, t2... for thoughts, o1, o2... for opinions. Beats point at these.')
    character: str
    kind: Literal["thought", "opinion"]
    label: str = Field(description='The thought\'s label ("Blindsided by news"), or the reason for an opinion change.')
    delta: int = Field(description="Mood change for a thought, opinion change for an opinion. -20 to 20: small things "
                       "+/-2 to 5, big news 10 to 20.")
    minutes: float = Field(0, description="Thoughts only: how long it lasts, 1 to 1440. A small thing 10-30, something "
                           "that stings 60-120, big news the rest of the day (up to 1440).")
    about: str = Field("", description="Opinions only: the character id the opinion is about.")
    repeats: str = Field("", description="Thoughts only: if this is another case of a thought the character already "
                         "has (another excuse, another interruption), that thought's exact label; repeats count less "
                         "each time and only 3 of a kind stay. Otherwise \"\".")


class ClipEnd(BaseModel):
    character: str
    move_to: str = Field(description='Where they end up: a landmark or area name, "near:<character id>", '
                         '"at:<door id>" to stand in a doorway, "at:<seat id>" to sit, or "" to stay.')
    activity: str = Field(description='What they\'re doing afterwards, ongoing: "typing the staffing plan".')
    new_beliefs: list[str] = Field(description="0-2 of their own short notes on what's going on, from their point of "
                                   "view; can be wrong.")


class Clip(BaseModel):
    """A stretch of time for one scene (people who can see or hear each other), stored as a
    summary, a few timed key moments, and the outcome. The line-by-line beats are generated only
    when someone expands the clip, and they have to match the outcome."""

    id: str
    turn: int
    round: int
    start: int
    duration: float
    members: list[str]
    summary: str
    moments: list[Moment]
    effects: list[ClipEffect]
    ends: list[ClipEnd]
    beats: list[Beat] = []
    cut_at: float | None = None


class StoryEvent(BaseModel):
    """A complication the storyteller can drop in."""

    id: str
    earliest_minute: float
    text: str
    thoughts: dict[str, Thought] = {}
    moves: dict[str, str] = {}
    returns: list[str] = []
    everyone: bool = False
    at: str = ""
    perceived_by: list[Literal["hearing", "seeing"]] = []
    loudness: Literal["", "talk", "shout", "alarm"] = ""
    needs: list[str] = []


class World(BaseModel):
    _objects: dict | None = PrivateAttr(default=None)
    scenario_id: str
    title: str
    premise: str
    player_goal: str
    setting: str = ""
    start_time: str = "14:00"
    seed: int = 0
    turn: int = 0
    clock: int = 0
    fired: list[str] = []
    room: Room
    things: list[Furniture] = []
    characters: list[Character]
    events: list[StoryEvent] = []
    fired_events: list[str] = []
    suggestion: Suggestion | None = None
    clips: list[Clip] = []
    pending_plan: dict | None = None
    pause_reason: str = ""
    log: list[LogLine] = Field(default_factory=list)

    @model_validator(mode="after")
    def _things_in_hands(self):
        from rehearsal import things
        things.set_up(self)
        return self

    def char(self, cid: str) -> Character:
        return next(c for c in self.characters if c.id == cid)

    def player(self) -> Character:
        return next(c for c in self.characters if c.is_player)

    def npcs(self) -> list[Character]:
        return [c for c in self.characters if not c.is_player]

    def minutes(self) -> float:
        return self.clock / 60

    def minute_of_day(self, at: int | None = None) -> int:
        h, m = (int(v) for v in self.start_time.split(":"))
        return (h * 60 + m + (self.clock if at is None else at) // 60) % (24 * 60)

    def time_str(self, at: int | None = None) -> str:
        h, m = (int(v) for v in self.start_time.split(":"))
        total = h * 60 + m + (self.clock if at is None else at) // 60
        hh, mm = divmod(total, 60)
        return f"{(hh - 1) % 12 + 1}:{mm:02d} {'AM' if hh % 24 < 12 else 'PM'}"

    def view(self) -> dict:
        from rehearsal.world_map import area_of

        data = self.model_dump(exclude={"events"})
        data["time"] = self.time_str()
        for c, out in zip(self.characters, data["characters"]):
            out["mood_now"] = c.mood()
            out["opinions"] = {o.id: c.opinion(o.id) for o in self.characters if o.id != c.id}
            out["area"] = area_of(self.room, tuple(c.pos))
        return data


Character.model_rebuild()
