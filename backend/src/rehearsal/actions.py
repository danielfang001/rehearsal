"""What the player can do besides talking.

- PlayerAction: everything you do in one turn (walk somewhere, do something, say something, wait).
- ActionPlan: a concrete version of a "Do" action. Free text like "grab two coffees and bring one
  to Priya" goes to Claude first, which returns a plan (steps, where you end up, how long it
  takes). You see the plan and confirm it before it happens, so nothing surprising occurs.
- menu(): the right-click options for whatever is at a tile (a person, an object, the floor).
"""

from typing import Literal

from pydantic import BaseModel
from pydantic.json_schema import SkipJsonSchema

from rehearsal import catalog, llm, uses
from rehearsal.state import Furniture, ThingCondition, World
from rehearsal.world_map import SEATS, area_of, blocked, dist, nearest_landmark, resolve, seat_at


class PlanStep(BaseModel):
    text: str  # second person, no subject: "close the meeting room door"
    move_to: str  # where to go first: landmark, area, "at:<object id>", "near:<id>", "tile:x,y", or "" to stay
    door: str  # "<door id>:open" / "<door id>:closed", or ""
    through: bool = False  # go through the door in this step (closing it behind you)
    minutes: float  # time for the step itself, not counting the walk
    use: str = ""  # the one use the step does: "<object id>:<use label>", "held:<kind>:<use>", or "go" / "say" / "wait"
    conditions: list[ThingCondition] = []  # objects whose condition this step changes ("half-eaten", "gone")
    say: str = ""  # what the player says during this step, word for word (they can edit it before it happens), else ""
    checks: list[str] = []  # conditions that must hold before the step (uses.CHECKS): "here:marcus", "has:cooler:beer"
    if_fails: Literal["stop", "skip"] = "stop"  # the step can't happen: drop the rest of the plan, or go on without it
    problem: SkipJsonSchema[str] = ""  # set by the game, not the planner: what was still wrong after it was sent back


class ActionPlan(BaseModel):
    summary: str  # second person, no subject: "make two coffees and hand one to Priya"
    steps: list[PlanStep]
    feasible: bool
    why_not: str  # if not feasible: why, in one short sentence


class PlayerAction(BaseModel):
    say: str | None = None
    walk_to: tuple[int, int] | None = None
    plan: ActionPlan | None = None
    wait_minutes: float = 0
    follow_suggestion: bool = False  # go along with the suggested move (and whoever agreed to come)
    continue_plan: bool = False  # carry on with the steps left from an action someone interrupted


class MenuItem(BaseModel):
    label: str
    plan: ActionPlan | None = None  # ready to run
    prefill: str | None = None  # or: put this text in the input box
    mode: str = "say"  # for prefill: "say" or "do"


# ---------------------------------------------------------------- planning free-text actions

PLAN_SYSTEM = """You turn a player's free-text action in a rehearsal simulator into concrete steps.
The simulator is a realistic place; the player is practicing a real situation.

Rules:
- Only physical, realistic actions the player could do here. If the text is mostly something to say, plan
  only the physical part (e.g. "walk over to Priya"): plain speech is sent with Say.
- `summary`: second person without a subject, short: "close the doors and head outside".
- `steps`: 1-8 steps in order. Each step: `text` (short, "close the meeting room door"), `move_to` (where the
  player goes first: a landmark or area name, "at:<object id>", "near:<character id>", or "" to stay),
  To do something with or next to a person, go to "near:<their id>". To sit at a particular spot on a seat
  (next to someone, at the end of the bench), use the seat's Sit use with `move_to` "tile:x,y", a free spot from
  SEATS. Pick objects by the area they're in: "the couch" next to someone means the seat they're on or near, not
  another one across the house.
  `door` ("<door id>:open" or "<door id>:closed" if the step opens or closes a door, else ""), `through` (true if
  the player goes through that door in this step, e.g. "step out and close it behind you"), and `minutes`
  (time for the step itself, not counting walking, 0.05 to 30). For a door step leave `move_to` empty: the
  player walks to the door. "All the doors" means one step per door, in a sensible walking order. Only use ids
  from the lists.
  `use`: every step does exactly one use, and only what a use does happens. One of the OBJECT USES,
  "<object id>:<use label>" exactly as listed (opening or closing a door is the door's own use); a HELD USE (below);
  or one of your own: "go" (walk to `move_to`), "say" (only talk: the words in `say`), "wait" (let `minutes` pass:
  watch, listen, think). A step that does two things is two steps. If what the player wants needs a use that isn't
  listed, the plan isn't feasible.
  Something the player holds, or will hold by then (taken earlier in the plan), is named by kind or category,
  never by object id: "held:<kind or category>:<use>" with a use from HELD USES. "held:beer:Give {the} to
  {name}@marcus" hands Marcus the beer the player holds when that step comes; "held:drink:..." any drink. The
  game matches it when the step runs, so it works for a beer taken from the cooler two steps before.
  `checks`: conditions that must hold when the step comes, checked then, usually []. Use them when the player's
  words make the step depend on something ("if Marcus is still out back", "if there's beer left", "if the TV's
  on"): "here:<person id>", "has:<object id>:<kind or category>", "holding:<kind or category>",
  "state:<object id>:<state>". A use already fails by itself when it can't happen (an empty cooler, nothing in hand).
  `if_fails`: "stop" if later steps depend on this one (no beer taken, so nothing to give); "skip" if the rest
  still makes sense without it. Usually "stop".
  `conditions`: objects whose condition changes in the step without a listed use, each {thing: <object id>,
  condition: a few words}: a bite taken ("half-eaten"), the coffee left to go cold ("gone cold"). Finishing
  something (eating it up, drinking it) is its use marked "(finishes it)", not a condition. Usually [].
  `say`: any step can have words said during it. If the action includes speaking ("give her the apple and tell her to eat"), the exact words the player
  says in that step, short and natural, in the player's voice ("You should eat something."). Words the player
  put in quotes are copied exactly. The player sees and can edit this before it happens. Otherwise "".
- Use what the player already holds. Holding an apple, "offer Grandma some fruit" is one step that gives that
  apple (its Give use): don't take another from the bowl. Only take or make one if they don't have it.
- `feasible`: false only if it's impossible here (no such object, physically absurd). Then explain in `why_not`.
  Unusual or socially awkward actions are feasible. The point is to see what happens."""


def plan(backend: str, w: World, text: str) -> ActionPlan:
    """The planner writes the plan; each problem (a step with no use, a use that isn't there) goes back to it to fix,
    in the same conversation (CLAUDE.md, "Reject, don't patch"). What's still wrong after 3 answers is marked on
    its step (`problem`), shown to the player, and the step won't run."""
    if backend == "mock":
        return ActionPlan(summary=text, steps=[PlanStep(text=text, move_to="", door="", through=False, minutes=1, use="wait")],
                          feasible=True, why_not="")
    prompt = place_description(w) + f'\n\nPLAYER WANTS TO DO: "{text}"'
    p, _ = llm.ask_checked(backend, PLAN_SYSTEM, prompt, ActionPlan, lambda a: [x for _, x in step_problems(w, a)])
    for i, x in step_problems(w, p):
        if i is None:
            p.feasible, p.why_not = False, x
        else:
            p.steps[i].problem = x
    return p


def step_problems(w: World, p: ActionPlan) -> list[tuple[int | None, str]]:
    """What's wrong with a plan, each with its step's index (None for the whole plan), in words for the planner."""
    if not p.feasible:
        return []
    if not p.steps:
        return [(None, "a feasible plan needs at least one step")]
    me = w.player()
    doors = {f.id for f in w.room.furniture if catalog.in_wall(f)}
    out: list[tuple[int | None, str]] = []
    for i, s in enumerate(p.steps):
        name = f'step {i + 1} ("{s.text}")'
        u = s.use.strip()
        if not u:
            out.append((i, f"{name} names no use. Every step does exactly one: one of the OBJECT USES, a HELD USE, "
                           "or go / say / wait."))
        elif u == "go" and not s.move_to:
            out.append((i, f'{name} is "go" but has no move_to.'))
        elif u == "say" and not s.say.strip():
            out.append((i, f'{name} is "say" but `say` is empty: write the words.'))
        elif u.startswith(uses.HELD) and not uses.valid_held(w, u, me):
            out.append((i, f"{name}: {u!r} isn't one of the HELD USES."))
        elif u not in uses.OWN and not u.startswith(uses.HELD) and not uses.known(w, u):
            out.append((i, f"{name}: {u!r} isn't one of the OBJECT USES."))
        if s.move_to and resolve(w, s.move_to, me.id) is None:
            out.append((i, f"{name}: move_to {s.move_to!r} isn't a place here, or has no free spot."))
        if s.door and s.door.partition(":")[0] not in doors:
            out.append((i, f"{name}: door {s.door!r} isn't one of the DOORS."))
    return out


def place_description(w: World) -> str:
    lines = [f"TIME: {w.time_str()}", "AREAS: " + ", ".join(a.name for a in w.room.areas)]
    lines.append("LANDMARKS: " + ", ".join(f"{k} (in the {area_of(w.room, tuple(v))})" for k, v in w.room.spots.items()))
    doors = [f"{f.id} ({f.label or f.kind}, {uses.state_of(f)}, in/near the {area_of(w.room, (f.x, f.y))})" for f in w.room.furniture if catalog.in_wall(f)]
    lines.append("DOORS: " + ", ".join(doors))
    things = [f"{f.id} ({f.label or f.kind}, in the {area_of(w.room, (f.x + f.w // 2, f.y + f.h // 2))}{', a seat' if f.kind in SEATS else ''})"
              for f in w.room.furniture if f.kind not in ("wall", "glass", "tree") and not catalog.in_wall(f)]
    lines.append("OBJECTS: " + ", ".join(things))
    lines.append("OBJECT USES (<object id> (name, state): use | use. Name one as <object id>:<use>. A use ending in @<person id> is "
                 "done for someone: put their id there. \"(if holding ...)\" is not part of the name, it says when the use "
                 "works): " + uses.listing(w, w.room.furniture + [t for t in w.things if t.held_by]))
    lines.append("HELD USES (what each kind here can be used for once the player holds it, with its category; name one "
                 "as held:<kind or category>:<use>): " + uses.held_listing(w, w.player()))
    seats = []
    for f in w.room.furniture:
        if f.kind not in SEATS:
            continue
        spots = []
        for t in sorted(catalog.tiles(f), key=lambda t: (t[1], t[0])):
            who = next((c for c in w.characters if c.status == "present" and tuple(c.pos) == t), None)
            if who:
                spots.append(f"{t[0]},{t[1]} {who.name}")
                continue
            beside = [c.name for c in w.characters if c.status == "present" and 0 < dist(tuple(c.pos), t) <= 1.5]
            spots.append(f"{t[0]},{t[1]} free" + (f" beside {' and '.join(beside)}" if beside else ""))
        seats.append(f"{f.id} ({f.label or f.kind}): " + "; ".join(spots))
    if seats:
        lines.append("SEATS (each spot by tile; to sit on one, the seat's Sit use with move_to \"tile:x,y\"): " + " | ".join(seats))
    p = w.player()
    lines.append("PEOPLE:")
    for c in w.characters:
        if c.status != "present":
            lines.append(f"- {c.id} ({c.name}): has left")
            continue
        seat = seat_at(w.room, tuple(c.pos))
        where = f"in the {area_of(w.room, tuple(c.pos))}, " + (f"sitting on {seat.label or seat.kind} ({seat.id})" if seat else f"near {nearest_landmark(w.room, tuple(c.pos))}")
        far = "" if c.is_player else f", {dist(tuple(c.pos), tuple(p.pos)):.0f} tiles from the player"
        hands = f", holding {' and '.join(c.holding)}" if c.holding else ", holding nothing"
        lines.append(f"- {c.id} ({c.name}{', the PLAYER' if c.is_player else ''}): {where}{far}{hands}")
    return "\n".join(lines)


# ---------------------------------------------------------------- right-click menus

def _plan(summary: str, move_to: str, minutes: float, door: str = "", use: str = "") -> ActionPlan:
    """A one-step plan, for menu items."""
    return ActionPlan(summary=summary, steps=[PlanStep(text=summary, move_to=move_to, door=door, through=False,
                                                       minutes=minutes, use=use)], feasible=True, why_not="")


def menu(w: World, x: int, y: int) -> list[MenuItem]:
    tile = f"tile:{x},{y}"
    p = w.player()
    person = next((c for c in w.characters if tuple(c.pos) == (x, y) and c.status == "present"), None)
    if person and person.is_player:
        from rehearsal import things
        held = [i for t in things.held(w, p) for i in _use_items(w, t, x, y)]  # what you can do with what you hold
        return held + [
            MenuItem(label="Wait 1 minute", plan=_plan("wait for a minute", "", 1)),
            MenuItem(label="Wait 5 minutes", plan=_plan("wait for five minutes", "", 5)),
            MenuItem(label="Do something…", prefill="", mode="do"),
        ]
    if person:
        n = person.name
        return [
            MenuItem(label=f"Walk over to {n}", plan=_plan(f"walk over to {n}", f"near:{person.id}", 0.1)),
            MenuItem(label=f"Talk to {n}…", prefill=f"{n}, ", mode="say"),
            MenuItem(label=f"Ask {n} for a private word", prefill=f"Hey {n}, do you have a minute? Could we talk somewhere quieter?", mode="say"),
            MenuItem(label=f"Do something with {n}…", prefill=f"{n}: ", mode="do"),
        ]
    if not (0 <= x < w.room.width and 0 <= y < w.room.height):
        return []
    here = [f for f in w.room.furniture if f.x <= x < f.x + f.w and f.y <= y < f.y + f.h]
    from rehearsal.catalog import KINDS
    thing = next((f for f in here if KINDS.get(f.kind) and KINDS[f.kind].on_top), here[0] if here else None)  # the mug, not the table
    if thing:
        return _thing_menu(w, thing, x, y)
    if (x, y) in blocked(w.room):  # a bare wall
        return [MenuItem(label="Walk over here", plan=_plan("walk over to the wall", tile, 0.05)),
                MenuItem(label="Do something here…", prefill="", mode="do")]
    if (x, y) == tuple(p.pos):
        return []
    area = area_of(w.room, (x, y))
    items = [
        MenuItem(label="Walk here", plan=_plan(f"walk to the {area}", tile, 0.05)),
        MenuItem(label="Walk here and wait a minute", plan=_plan("walk over and wait for a minute", tile, 1)),
    ]
    if area == "street":
        items.append(MenuItem(label="Leave for the day", plan=_plan("head off down the street", tile, 1)))
    return items


def _thing_menu(w: World, thing: Furniture, x: int, y: int) -> list[MenuItem]:
    """An object's menu: its uses from the catalog, then walking over and doing something else with it."""
    the = uses.the(thing)
    here = f"tile:{x},{y}"
    return _use_items(w, thing, x, y) + [
        MenuItem(label=f"Walk over to {the}", plan=_plan(f"walk over to {the}", here, 0.05)),
        MenuItem(label=f"Do something with {the}…", prefill=f"{the}: ", mode="do")]


def _use_items(w: World, thing: Furniture, x: int, y: int) -> list[MenuItem]:
    """One menu item per use of this object you can do (one per person for uses done for someone)."""
    here = f"tile:{x},{y}"
    people = [c for c in w.npcs() if c.status == "present"]
    items: list[MenuItem] = []
    me = w.player()
    for u in uses.uses_of(thing, me, w):
        item = uses.held(u, me)
        if u.prefill:
            items.append(MenuItem(label=uses.fill(u.label, thing, item=item), prefill=uses.fill(u.prefill, thing, item=item), mode="do"))
            continue
        for c in (people if u.for_each_person else [None]):
            ps = uses.plans(thing, u, here, (c.id, c.name) if c else None, item)
            r = uses.ref(thing, u, c.id if c else "")
            if len(ps) == 1:
                plan = _plan(ps[0].text, ps[0].move_to, ps[0].minutes, ps[0].door, r)
            else:  # one step per walk: the counter, then Priya
                plan = ActionPlan(summary=uses.plan(thing, u, here, (c.id, c.name) if c else None, item).text, feasible=True,
                                  why_not="", steps=[PlanStep(text=p.text, move_to=p.move_to, door=p.door, through=False,
                                                              minutes=p.minutes, use=f"{r}#{n + 1}") for n, p in enumerate(ps)])
            items.append(MenuItem(label=uses.fill(u.label, thing, c.name if c else "", item), plan=plan))
    return items
