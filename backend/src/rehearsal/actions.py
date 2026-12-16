"""What the player can do besides talking.

- PlayerAction: everything you do in one turn (walk somewhere, do something, say something, wait).
- ActionPlan: a concrete version of a "Do" action. Free text like "grab two coffees and bring one
  to Priya" goes to Claude first, which returns a plan (steps, where you end up, how long it
  takes). You see the plan and confirm it before it happens, so nothing surprising occurs.
- menu(): the right-click options for whatever is at a tile (a person, an object, the floor).
"""

import re
from typing import Literal

from pydantic import BaseModel

from rehearsal import catalog, llm, uses
from rehearsal.state import Furniture, ThingCondition, World
from rehearsal.world_map import SEATS, area_of, blocked, dist, nearest_landmark, resolve, seat_at


class PlanStep(BaseModel):
    text: str  # second person, no subject: "close the meeting room door"
    move_to: str  # where to go first: landmark, area, "at:<object id>", "near:<id>", "tile:x,y", or "" to stay
    door: str  # "<door id>:open" / "<door id>:closed", or ""
    through: bool = False  # go through the door in this step (closing it behind you)
    minutes: float  # time for the step itself, not counting the walk
    use: str = ""  # if the step uses an object: "<object id>:<use label>" (from OBJECT USES), else ""
    conditions: list[ThingCondition] = []  # objects whose condition this step changes ("half-eaten", "gone")
    say: str = ""  # what the player says during this step, word for word (they can edit it before it happens), else ""
    checks: list[str] = []  # conditions that must hold before the step (uses.CHECKS): "here:marcus", "has:cooler:beer"
    if_fails: Literal["stop", "skip"] = "stop"  # the step can't happen: drop the rest of the plan, or go on without it
    fixed: str = ""  # set by the game, not the planner: why check_things added a use or condition the plan left out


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
  To do something with or next to a person, go to "near:<their id>". To sit, go to "at:<seat id>"; if someone
  already sits there you get the spot beside them. Pick objects by the area they're in: "the couch" next to
  someone means the seat they're on or near, not another one across the house.
  `door` ("<door id>:open" or "<door id>:closed" if the step opens or closes a door, else ""), `through` (true if
  the player goes through that door in this step, e.g. "step out and close it behind you"), and `minutes`
  (time for the step itself, not counting walking, 0.05 to 30). For a door step leave `move_to` empty: the
  player walks to the door. "All the doors" means one step per door, in a sensible walking order. Only use ids
  from the lists.
  `use`: if the step is one of the OBJECT USES listed, "<object id>:<use label>" exactly as listed (the
  simulator then knows what the player did with what); otherwise "".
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
  `say`: if the action includes speaking ("give her the apple and tell her to eat"), the exact words the player
  says in that step, short and natural, in the player's voice ("You should eat something."). Words the player
  put in quotes are copied exactly. The player sees and can edit this before it happens. Otherwise "".
- Use what the player already holds. Holding an apple, "offer Grandma some fruit" is one step that gives that
  apple (its Give use): don't take another from the bowl. Only take or make one if they don't have it.
- `feasible`: false only if it's impossible here (no such object, physically absurd). Then explain in `why_not`.
  Unusual or socially awkward actions are feasible. The point is to see what happens."""


def plan(backend: str, w: World, text: str) -> ActionPlan:
    if backend == "mock":
        return ActionPlan(summary=text, steps=[PlanStep(text=text, move_to="", door="", through=False, minutes=1)], feasible=True, why_not="")
    p = check_plan(w, llm.ask_json(backend, PLAN_SYSTEM, place_description(w) + f'\n\nPLAYER WANTS TO DO: "{text}"', ActionPlan))
    check_things(backend, w, p)
    return p


THINGS_SYSTEM = """You check a player's planned action in a life simulation against what it changes. The game only
knows an object changed if a step says so with `use` (one of the listed uses) or `conditions` ({thing: <object id>,
condition: a few words}); a step with neither is only words, and nothing happens. Find steps whose words do
something to an object that the step doesn't record: "hand Dad his lighter" with no Give use; "put the mug down"
with no Put down use; "finish the beer" with no use marked "(finishes it)"; "take a bite" with no condition.
Something the player holds, or will hold by then (taken earlier in the plan), is named by kind or category, never
by id: "held:<kind or category>:<use>" with a use from HELD USES ("held:lighter:Give {the} to {name}@dad").
For each, give `step` (its number), the `use` that records it (exactly as listed, or ""), the `conditions` to add
([] if none) and `why`, short. Only clear cases: walking, looking, waiting and talking change no object. Usually []."""


class StepFix(BaseModel):
    step: int
    use: str
    conditions: list[ThingCondition]
    why: str  # "hands Dad the lighter, but the step has no Give use"


class StepFixes(BaseModel):
    fixes: list[StepFix]


def check_things(backend: str, w: World, p: ActionPlan) -> list[StepFix]:
    """Steps whose words do something to an object the step doesn't record ("hand Dad his lighter" with no use),
    so the game would only log the words: the same check as a scene's (scenes.check_things), on the plan before it
    runs. Fixes them in `p` where the fix names a real use or object, marks the step (`fixed`, shown in Plan detail
    Full) and logs each to the gap log. Only asked when a step without a use names an object here or handles
    something, so most plans cost nothing."""
    from rehearsal import things
    from rehearsal.scenes import HANDLING
    me = w.player()
    open_steps = [s for s in p.steps if not s.use and not s.conditions and not s.door]
    # any kind the catalog knows, not only what's in the house: "Dad's lighter" may not be an object yet
    names = {n for kd, k in catalog.KINDS.items() if kd != "thing" and k.portable for n in (kd, *k.aliases)}
    names |= {things.bare(t.label) for t in [*w.room.furniture, *w.things] if t.label}
    pattern = re.compile(r"\b(" + "|".join(re.escape(n) for n in sorted(names, key=len, reverse=True)) + r")(e?s)?\b", re.I) if names else None
    if backend == "mock" or not any((pattern and pattern.search(s.text)) or HANDLING.search(s.text) for s in open_steps):
        return []
    held = things.held(w, me)
    lines = [f"{i}. {s.text}" + (f' (says "{s.say}")' if s.say else "")
             + f"  [use: {s.use or '-'}; conditions: {[(c.thing, c.condition) for c in s.conditions] or '-'}]"
             for i, s in enumerate(p.steps)]
    prompt = ("IN THE PLAYER'S HANDS: " + ("; ".join(f"{t.id} ({things.describe(t)})" for t in held) or "nothing")
              + "\nOBJECT USES: " + uses.listing(w, w.room.furniture + held)
              + "\nHELD USES: " + uses.held_listing(w, me)
              + f"\n\nTHE PLAN: {p.summary}\n" + "\n".join(lines))
    fixes = llm.ask_json(backend, THINGS_SYSTEM, prompt, StepFixes).fixes
    good = []
    for f in fixes:
        if not 0 <= f.step < len(p.steps):
            continue
        s = p.steps[f.step]
        added = []
        if f.use and not s.use and (uses.valid_held(w, f.use, me) if f.use.startswith(uses.HELD) else uses.find(w, f.use)):
            s.use = f.use
            added.append(f.use)
        new = [c for c in f.conditions if things.find(w, c.thing) or c.thing.startswith("new:")]
        s.conditions += new
        added += [f"{c.thing}: {c.condition}" for c in new]
        if not added:
            continue
        s.fixed = f.why
        good.append(f)
        things.log_gap(w, {"kind": "mismatch", "severity": "worked around", "asked": f"you: {s.text}",
                           "blocked_by": f.why, "did_instead": "added " + ", ".join(added)})
    return good


WITH = r"(?:next to|beside|join|over to|up to|sit by|sit with)"  # phrases that mean "end up next to them" ("go out back with Theo" doesn't)


def check_plan(w: World, p: ActionPlan) -> ActionPlan:
    """A step done next to someone ("sit next to Alex on the couch") must end up next to them.
    If the place the model picked is far from that person, go to them instead (their seat if they sit)."""
    for s in p.steps:
        if s.door:
            continue
        for c in w.npcs():
            if c.status != "present" or not re.search(rf"{WITH}\s+{re.escape(c.name)}\b", s.text, re.I):
                continue
            goal = resolve(w, s.move_to, w.player().id) if s.move_to else tuple(w.player().pos)
            if goal is None or dist(goal, tuple(c.pos)) > 2:
                seat = seat_at(w.room, tuple(c.pos))
                # on their seat, the spot beside them (a sofa's far end next to someone else isn't "next to")
                s.move_to = (f"at:{seat.id}|toward:{c.pos[0]},{c.pos[1]}" if seat and re.search(r"\bsit", s.text, re.I)
                             else f"near:{c.id}")
            break
    return p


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
