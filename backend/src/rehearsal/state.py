"""World state. Everything the simulation knows lives here, as plain data that turns into JSON.

Mood and opinion are never stored directly. They are computed from lists of thoughts and
memories, each with a reason and a timer, like RimWorld. That way you can always see why a
character feels the way they do, and feelings fade on their own.

Time is a game clock in seconds. Every action takes time (a sentence ~15s, making coffee
~2 min), and thoughts and memories fade by game minutes.
"""

from typing import Literal

from pydantic import BaseModel, Field, PrivateAttr, model_validator
from pydantic.json_schema import SkipJsonSchema

from rehearsal.looks import Looks, fill

MOOD_MIN, MOOD_MAX = 0, 100
# RimWorld-style mental breaks: (tier, below this mood, mean game minutes before a break happens down there).
# Lowest first. engine.check_breaks rolls the chance; the scene plays the break from the person's when_upset.
BREAKS = [("extreme", 8, 3), ("major", 20, 10), ("minor", 35, 30)]
RELIEF = {"minor": 4, "major": 8, "extreme": 12}  # "let it out" thought after a break, so breaks don't chain


class Thought(BaseModel):
    """Something affecting a character's mood: 'Interrupted twice: -6, 10 min left'."""

    label: str
    mood: int
    minutes_left: float
    kind: str = ""  # thoughts of the same kind ("another excuse") stack with less effect each time
    situational: bool = False  # true while something around them is true (the TV is on); worked out by code


class Situation(BaseModel):
    """Something around a person that affects their mood while it's true: "the TV is on" -4 for Mom. The builder
    writes these per person; engine.situations checks them whenever the clock moves, with no model call. Every
    condition given must hold."""

    label: str  # the thought, as they'd feel it: "TV blaring during dinner"
    mood: int
    near: str = ""  # an object id or kind within 5 tiles (or in their area): "tv", "kettle_2"
    state: str = ""  # ...and that object is in this state: "on"
    person: str = ""  # this person is around (they see or hear each other): a character id
    area: str = ""  # they're in this area: "garden"
    crowd: int = 0  # at least this many other people in their area
    alone: bool = False  # nobody else can see or hear them


class Need(BaseModel):
    """Something that runs down over time and gets filled (RimWorld's needs): hunger, tiredness, a smoke. Below
    `low` they feel it (a thought) and their routines for it start. The builder writes 1-2 per person."""

    name: str  # "hunger"
    level: float = 80  # 0 empty, 100 full; the scenario's start (skipped lunch: 30)
    per_hour: float = 10  # how much it drops each game hour
    low: float = 30  # below this they feel it
    feeling: str = ""  # the thought while low: "Starving"
    mood: int = -4
    filled_by: list[str] = []  # uses that fill it, by a word in their label: ["Eat", "Drink"]


class Break(BaseModel):
    """A mental break about to happen: the next scene with this person plays it."""

    tier: Literal["minor", "major", "extreme"]
    since: int  # clock


class Memory(BaseModel):
    """Something affecting what one character thinks of another."""

    about: str  # character id
    delta: int
    reason: str
    minutes_left: float


# What a condition can change, and how (docs/SENSES.md). The labels of conditions are free; these names are fixed,
# because the game reads them. Each is a multiplier: 1 is ordinary.
STATS = {
    "hearing": "how far they hear: 0.5 hard of hearing, 0.1 headphones on, 0 deaf, 1.5 sharp ears",
    "sight": "how far they see: 0.5 short-sighted without glasses, 0 blind",
}


class Condition(BaseModel):
    """Something about a person's body or situation that changes a stat: "hard of hearing" {"hearing": 0.5}."""
    label: str  # free text, written by the builder or the user
    effects: dict[str, float]  # stat (from STATS) -> multiplier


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
    holding: list[str] = []  # what's in their hands, in words ("an apple (half-eaten)"); worked out from the
    # objects they hold (World.things) by things.refresh. Text alone (old saves) becomes objects when a world loads.
    hears: str = ""  # how well they heard the player this turn: clear / partial / none
    activity: str = ""  # what they're doing when nothing new happens: "typing the staffing plan"
    beliefs: list[str] = []  # their own short notes about what's going on; can be wrong
    last_seen: dict[str, str] = {}  # character id -> "2:03 PM in the kitchen, making coffee"
    seen_upto: int = 0  # log index: lines before this were already shown to them in a call
    plan: "Commitment | None" = None  # something they agreed to do with the player
    errand: "Errand | None" = None  # what they're doing on their own right now (see errands.py)
    routines: "list[Routine]" = []  # what they do on their own now and then, on this map
    bothers: list[Situation] = []  # what around them changes their mood while it's true (written by the builder)
    needs: list[Need] = []  # what runs down and gets filled: hunger, tiredness, a smoke
    breaking: Break | None = None  # at their limit: the next scene with them plays the break
    free_since: int = 0  # clock when their last errand ended
    looks: Looks | None = None  # face and hair; any part left out is made up from the id (always the same)
    # from their character file in the library (see library.py), when the scenario links one
    profile: str = ""  # the character file's id
    about: str = ""  # who they are
    voice: str = ""  # how they talk
    sayings: list[str] = []  # things they really say, word for word
    conditions: list[Condition] = []  # what changes how they hear and see (STATS)
    when_upset: str = ""  # what they usually do when upset
    unsaid: str = ""  # what they never say out loud
    lets_go: str = ""  # how long a hurt stays: library.LETS_GO
    habits: list[str] = []  # what they do on their own
    today: str = ""  # from the scenario: what's going on in their day or week ("tired after a double shift")
    relationships: list[str] = []  # "you: her son; close, but she worries he works too much"
    past: list[str] = []  # what they remember from the past: "2026-12-13: You told me you're moving out."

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
    """A person's stat: their conditions' multipliers together (1 with none), between 0 and 3."""
    if c is None:
        return 1.0
    v = 1.0
    for cond in c.conditions:
        v *= cond.effects.get(stat, 1.0)
    return max(0.0, min(3.0, v))

class ErrandStep(BaseModel):
    """One step of an errand: go somewhere and/or use something, then spend some minutes on it."""

    text: str  # what it looks like to others: "goes out to the back step"
    move_to: str = ""  # where to go first (same forms as a plan step: "at:bench", "near:sam", "area:kitchen")
    use: str = ""  # an object use, as in a plan step: "bowl:Take a piece of fruit from {the}"
    door: str = ""  # a door to set on the way: "d1:open"
    minutes: float = 0  # time spent on the step once there
    say: str = ""  # a line said on the way (to nobody in particular)
    take: str = ""  # pick up this object (furniture id): it goes into their hands and off the map
    checks: list[str] = []  # conditions that must hold before the step (uses.CHECKS): "here:sam"; if not, they give up


class Errand(BaseModel):
    """One small thing someone sets out to do on their own. The simulator carries it out with no model call."""

    goal: str  # "have a smoke on the back step"
    steps: list[ErrandStep]
    needs: list[str] = []  # things they must hold for it: "a lighter"
    why: str = ""  # where it came from: "routine", "scene", "set-up", "mood"
    step: int = 0  # the next step to start
    until: int = 0  # clock (seconds) when the current step is done and the next can start
    since: int = 0  # clock when it started
    step_checked: bool = False  # the next step's needs were checked already
    went_back: list[str] = []  # needs they already went back for (they don't go twice)


class Routine(BaseModel):
    """Something someone does on their own now and then, on this map: an errand with a when. The builder writes
    these from their habits (character file) and the scenario (at a party, Sam hands out drinks)."""

    what: str  # the errand's goal: "have a smoke on the back step"
    steps: list[ErrandStep]
    needs: list[str] = []
    every: float = 0  # minutes between two goes; 0: once
    start: str = ""  # not before this clock time, "19:30" ("" any time)
    end: str = ""  # not after this clock time
    at: str = ""  # a set-up: start at exactly this clock time, idle or not (for rehearsing a moment)
    mood: Literal["", "low", "high"] = ""  # only when their mood is low (upset) or high: "goes quiet and cleans"
    need: str = ""  # only when this need is low ("hunger"); finishing it fills the need
    last: int = -1  # clock when it last started (-1 never)


class Commitment(BaseModel):
    """'I'll go out to the bench with you.' They wait for the player, then go together."""

    label: str  # "go out to the bench with the player"
    place: str
    since: int  # clock, seconds


class Furniture(BaseModel):
    id: str
    label: str = ""
    kind: str  # desk, chair, counter, board, window, glass, door, plant, tree, bench, bin, car, ...
    x: int
    y: int
    w: int = 1
    h: int = 1
    state: str = ""  # doors: "open" / "closed"
    landmark: str = ""  # a name for the free spot beside it that people can walk to ("coffee_machine")
    spec: str = ""  # old maps only (built from a layout entry); unused by the editor now
    spec_n: int = 0
    carried_by: str = ""  # a person pushing or carrying it: it follows them, one tile behind
    link: str = ""  # stairs: the id of the stairs at the other end (on another floor); walking onto one goes there
    since: list = []  # [state, game second] when it got into this state, for states that end by themselves
    # Off the map (in World.things): in someone's hands, or inside another object. See things.py.
    held_by: str = ""  # a person's id
    inside: str = ""  # a container's id (a bin, the fruit bowl)
    condition: str = ""  # free words the model writes: "half-eaten", "gone cold" (not a state: the game only shows it)
    filled: bool = False  # a container's starting contents were put in (set in play; a scenario's is ignored)
    contains: dict[str, int] | None = None  # what this one starts with, instead of its kind's `contains`: {} = empty


class Area(BaseModel):
    """A named part of the map, so positions mean something: 'kitchen', 'meeting room'. Which tiles belong to it
    is in the room's tile grid; x, y, w, h is just the box around them (kept up to date by Room.sync)."""

    name: str
    x: int = 0
    y: int = 0
    w: int = 0
    h: int = 0
    door: str = ""  # furniture id of the door that closes this area off, if any
    desc: str = ""  # one line for the model: "two-lane road, a car passes every minute or so"
    floor: str = ""  # hex colour for drawing, e.g. "#d8c4a0" (the usual floor for new tiles of this area)
    outside: bool = False  # a yard, street or sidewalk: not under the roof


class Rect(BaseModel):
    x: int
    y: int
    w: int
    h: int

    def has(self, t: tuple[int, int]) -> bool:
        return self.x <= t[0] < self.x + self.w and self.y <= t[1] < self.y + self.h


class Cell(BaseModel):
    """What one kind of tile is: its floor, which area it belongs to, and whether it's wall."""

    floor: str = ""  # hex colour; "" = grass
    area: str = ""  # area name; "" = open ground (the lawn)
    wall: bool = False


GROUND = Cell()
_CODES = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789!$%&*+-/<=>?@^_~"


class Floor(BaseModel):
    """A floor above or below the ground floor (docs/FLOORS.md). It's its own block of the tile grid, beside the
    ground floor, the way a plan shows floors side by side; `over` is the ground-floor tile its top-left corner
    sits over. Plain tiles ('.') in its block are open air: nobody walks there. Stairs (furniture with `link`)
    join it to the floor below. The browser shows one floor at a time."""

    name: str  # "upstairs", "basement", "second floor"
    level: int  # 1 is the floor above the ground, 2 the one above that, -1 the basement
    x: int
    y: int
    w: int
    h: int
    over: tuple[int, int]  # the ground-floor tile under this block's top-left corner


class Room(BaseModel):
    """The whole lot, as a grid of tiles. `tiles` is one string per row, one character per tile; `key` says what
    each character means ("." is plain grass). Walls are tiles; doors are furniture standing on a wall tile.
    Anything can be painted: any room shape, any floor, any size of map."""

    width: int
    height: int
    tiles: list[str] = []
    key: dict[str, Cell] = {}
    building: Rect | None = None  # the box around the building (walls and indoor floor), for framing the view
    outdoors: list[Rect] = []  # old maps only: read once when turning them into tiles
    furniture: list[Furniture]
    areas: list[Area] = []
    spots: dict[str, tuple[int, int]]  # named landmarks: "coffee_machine", "your_desk"
    floors: list[Floor] = []  # floors above and below the ground floor; everything else is the ground floor

    @model_validator(mode="after")
    def _grid(self):
        if not self.tiles:
            _bake(self)
        return self

    # ------------------------------------------------------------ reading tiles

    def cell(self, t: tuple[int, int]) -> Cell:
        x, y = t
        if not (0 <= x < self.width and 0 <= y < self.height):
            return GROUND
        ch = self.tiles[y][x]
        return GROUND if ch == "." else self.key.get(ch, GROUND)

    def floor_at(self, t: tuple[int, int]) -> "Floor | None":
        """The floor this tile belongs to; None for the ground floor (everything outside the floors' blocks)."""
        return next((f for f in self.floors if f.x <= t[0] < f.x + f.w and f.y <= t[1] < f.y + f.h), None)

    def level(self, t: tuple[int, int]) -> int:
        f = self.floor_at(t)
        return f.level if f else 0

    def on_plan(self, t: tuple[int, int]) -> tuple[int, int]:
        """Where this tile is over (or under) the ground floor: the same spot seen from above."""
        f = self.floor_at(t)
        return (t[0] - f.x + f.over[0], t[1] - f.y + f.over[1]) if f else t

    def open_air(self) -> set[tuple[int, int]]:
        """Plain tiles inside a floor's block: nothing there to stand on."""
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

    # ------------------------------------------------------------ changing tiles

    def paint(self, tiles, floor: str | None = None, area: str | None = None, wall: bool | None = None, sync: bool = True) -> int:
        """Change some tiles. Only the parts given change. Returns how many tiles changed."""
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
                new = Cell(floor="", area="", wall=True)  # a wall belongs to no area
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
        """Grow (or with negative numbers, shrink) the map at its edges. Everything moves with the ground."""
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
        for f in self.floors:  # a floor's block, and the ground it sits over, both move with the ground
            f.x, f.y, f.over = f.x + west, f.y + north, (f.over[0] + west, f.over[1] + north)
        self.sync()

    def sync(self) -> None:
        """After tiles change: drop unused codes, refresh each area's box, and the building's box."""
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
        # rooms first (small before big), then outside areas, the lawn last: anything that reads the boxes in
        # order finds the most specific one first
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
    """Turn an old map (areas as rectangles, the building's edge as wall, wall furniture) into tiles."""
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
    for a in room.areas:  # the old rule: an area inside the building's box is indoors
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
    walk: list[tuple[int, int]] = []  # the route the speaker walked just before this line (the map plays it first)
    errand: str = ""  # the goal of the errand this line was a step of ("" if none)
    # objects that changed since the line before (taken, given, put in the bin, switched on): the map shows each
    # change when its line plays, not all at the start or end of the turn
    changes: list["ObjectChange"] = []


class ObjectChange(BaseModel):
    """One object before and after a line: None = not there (made, or finished and gone). Both are whole objects,
    so the map can play a turn forward from its start, or work out the start from the end."""
    id: str
    before: dict | None = None
    after: dict | None = None


class Moment(BaseModel):
    at: float  # seconds from the start of the clip
    text: str


class BringOut(BaseModel):
    """Something small a person takes out that no object here holds: their phone from a pocket, a pen from a drawer
    nobody listed. Checked before it happens (actions.plan_problems): a model judges whether they could."""
    what: str  # "a pen", "Mom's baster"
    from_where: str  # "her apron pocket", "the kitchen drawer"


class ThingCondition(BaseModel):
    """How an object is now, in free words, when that changes without a use: a bite taken, the coffee gone cold.
    "gone" means it's finished: eaten up, drunk, used up (it leaves the world)."""

    thing: str  # object id
    condition: str  # "half-eaten", "gone cold", "crumpled", "gone"


class Beat(BaseModel):
    """One line or action inside an expanded clip."""

    at: float
    character: str
    says: str
    action: str
    move_to: str
    door: str = ""  # "<door id>:open" / "<door id>:closed", or ""
    use: str = ""  # if they use an object: "<object id>:<use label>" (OBJECT USES in the prompt), else ""
    conditions: list[ThingCondition] = []  # objects whose condition changes in this beat ("half-eaten", "gone")
    brings_out: list[BringOut] = []  # something new they take out, checked (BringOut)
    causes: list[str]  # ids of the clip's outcome items that this beat brings about
    problem: SkipJsonSchema[str] = ""  # set by the game: what the model still got wrong; the beat only says its words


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
    everyone: bool = False  # everyone present notices it (a notification on every screen); ignored with `at`
    at: str = ""  # where it happens: an object id, landmark or area ("stove", "kitchen"); "" = around the people in it
    perceived_by: list[Literal["hearing", "seeing"]] = []  # the senses that notice it, from `at`
    loudness: Literal["", "talk", "shout", "alarm"] = ""  # for hearing: how far it carries (world_map.LOUDNESS)
    needs: list[str] = []  # skip the event if any of these characters has left


class World(BaseModel):
    # every object as it was at the last log line (engine.log): what the next line changed is the difference
    _objects: dict | None = PrivateAttr(default=None)
    scenario_id: str
    title: str
    premise: str  # for the player only: the situation, including what they plan to do
    player_goal: str
    setting: str = ""  # what anyone there could know: time, place, who's around doing what. Characters get this, never the premise
    start_time: str = "14:00"  # clock time at the start, HH:MM
    seed: int = 0
    turn: int = 0
    clock: int = 0  # seconds since start
    fired: list[str] = []  # reactions that already happened, once per object (reactions.react)
    room: Room
    things: list[Furniture] = []  # objects off the map: in someone's hands or inside another object
    characters: list[Character]
    events: list[StoryEvent] = []
    fired_events: list[str] = []
    suggestion: Suggestion | None = None
    clips: list[Clip] = []
    pending_plan: dict | None = None  # steps left of an action someone interrupted (an ActionPlan)
    pause_reason: str = ""  # why the engine handed control back to the player
    log: list[LogLine] = Field(default_factory=list)

    @model_validator(mode="after")
    def _things_in_hands(self):
        """Fill containers and make `holding` words ("a coffee") real objects (things.set_up)."""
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
