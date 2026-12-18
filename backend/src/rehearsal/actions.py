"""What people do besides talking: planning free-text actions (docs/PLANS.md) and right-click menus."""

from typing import Literal

from pydantic import BaseModel, Field
from pydantic.json_schema import SkipJsonSchema

from rehearsal import catalog, llm, uses
from rehearsal.state import BringOut, ErrandStep, Furniture, ThingCondition, World
from rehearsal.world_map import SEATS, area_of, blocked, dist, nearest_landmark, resolve, seat_at


class PlanStep(BaseModel):
    text: str = Field(description='Short, second person, no subject: "close the meeting room door".')
    others_see: str = Field("", description='The same step as others see it, third person, no subject: "closes the '
                            'meeting room door".')
    move_to: str = Field(description='Where the person goes first: a landmark or area name, "at:<object id>", '
                         '"near:<character id>", "tile:x,y", or "" to stay. To do something with or next to a person, '
                         'go to "near:<their id>".')
    door: str = Field(description='"<door id>:open" or "<door id>:closed" if the step opens or closes a door, else "". '
                      "On a door step the person walks to the door by themselves: leave `move_to` empty.")
    through: bool = Field(False, description="True if the person ends up on the far side of `door` in this step. It "
                          'doesn\'t open or close the door: `door` does ("step out and close it behind you" is door '
                          '"<door id>:closed" and through true).')
    minutes: float = Field(description="Time for the step itself, not counting the walk: 0.05 to 30.")
    use: str = Field("", description=(
        "The one use the step does. Only what a use does happens, so a step that does two things is two steps. One of:\n"
        '- an OBJECT USE, "<object id>:<use label>" exactly as listed (opening or closing a door is the door\'s own use);\n'
        '- a HELD USE, for something the person holds or will hold by then (taken earlier in the plan), named by kind '
        'or category, never by object id: "held:<kind or category>:<use>". "held:beer:Give {the} to {name}@marcus" '
        'hands Marcus the beer the person holds when that step comes; "held:drink:..." any drink. The game matches it '
        "when the step runs, so it works for a beer taken from the cooler two steps before;\n"
        "- " + uses.OWN_RULE + ";\n"
        "- when the object is here but none of its uses does what the step needs, don't stand in a use that does "
        'something else ("Throw {the} away" isn\'t watering a plant; "Drink {the}", which finishes it, isn\'t drinking '
        "half). Two cases. If only how the thing is changes, in words nothing else acts on (half drunk, a bite taken, "
        'pushed aside, gone cold), that\'s "act" with the change in `conditions`. If the game must act on the change '
        "(something moves, is made, used up or turned into something else, or the object ends up in a state that "
        'changes what it does: on, off, broken, wet, lit, open), write "new:<object id, or the kind of the thing in '
        'hand, or something an earlier step takes out, by its `what`>:<what the step does to it, in a few words>": '
        '"new:plant23:water it with the water in hand" (the water is used up), "new:scrap of paper:write a note on '
        'it". The game then writes that use and plans again; if it can\'t, that step won\'t happen.\n'
        '"act" changes no object except through `conditions`: finding, making, writing, moving or leaving something '
        'is a use or a "new:" step, and something taken out of a drawer or pocket is `brings_out`.'))
    conditions: list[ThingCondition] = Field([], description=(
        "Objects whose condition changes in the step without a use: a bite taken (\"half-eaten\"), the coffee left to "
        'go cold ("gone cold"), half a beer drunk ("half drunk"). Name each by id, or as "held:<kind or category>" for '
        'what the person holds by then ("held:beer"), or "held:<what>" for something an earlier step takes out. A '
        'condition is only remembered and shown: a TV that\'s "broken" as a condition still plays, so a change the '
        'game must act on is a use or a "new:" step, never a condition. Finishing something (eating it up, drinking '
        'it) is its use marked "(finishes it)", not a condition. Usually [].'))
    brings_out: list[BringOut] = Field([], description="Something small the person takes out that no object here "
                                       "holds, one thing each: their phone from their pocket, a pen from a kitchen drawer nobody "
                                       "listed. Only what they'd really have on them or find right there; it's "
                                       "checked, and what they couldn't have goes back to you. Usually [].")
    say: str = Field("", description=(
        'Only for the player\'s "do" item; "" in every other item and in a step with no speaking. When the '
        'player\'s action includes speaking ("give her the apple and tell her to eat"), the exact words they say, short and '
        'natural, in their voice ("You should eat something."); words the player put in quotes are copied exactly. The player can edit them before it '
        "happens."))
    checks: list[str] = Field([], description=(
        "Conditions that must hold when the step comes, checked then. Use them when the words make the step depend "
        'on something ("if Marcus is still out back", "if there\'s beer left", "if the TV\'s on"). Each one of '
        + ", ".join(f'"{c}"' for c in uses.CHECKS) + '. A use already fails by itself when it can\'t happen (an '
        "empty cooler, nothing in hand). Usually []."))
    if_fails: Literal["stop", "skip"] = Field("stop", description=(
        'If the step can\'t happen: "stop" drops the rest of the plan, for when later steps depend on this one (no '
        'beer taken, so nothing to give); "skip" goes on without it, when the rest still makes sense. Usually "stop".'))
    problem: SkipJsonSchema[str] = ""


class ActionPlan(BaseModel):
    summary: str = Field(description='Short, second person, no subject: "make two coffees and hand one to Priya".')
    steps: list[PlanStep] = Field(description="In order. [] if not feasible.")
    feasible: bool = Field(description=(
        "False if it's impossible here (no such object, physically absurd). Something no listed use does but the "
        'objects here could is feasible, with a "new:" step for it, or "act" with `conditions` if only how '
        'something is changes. Never stand in "act" or "wait" for something no use does. Unusual or socially '
        "awkward actions are feasible: the point is to see what happens."))
    why_not: str = Field(description="If not feasible: why, in one short sentence.")


class PlayerAction(BaseModel):
    say: str | None = None
    walk_to: tuple[int, int] | None = None
    plan: ActionPlan | None = None
    wait_minutes: float = 0
    follow_suggestion: bool = False
    continue_plan: bool = False


class MenuItem(BaseModel):
    label: str
    plan: ActionPlan | None = None
    prefill: str | None = None
    mode: str = "say"


PLAN_SYSTEM = """You turn what people want to do in a rehearsal simulator into concrete steps the simulator carries out.
The simulator is a realistic place; the player is practicing a real situation. Everyone's actions, the player's
and the other characters', are planned here, the same way.

You get a list of ITEMS TO PLAN. Each has an `item` name, who does it (their id) and their words:
- "do": the player's free-text action. Only physical, realistic actions the player could do here. If the text is
  mostly something to say, plan only the physical part (e.g. "walk over to Priya"): plain speech is sent with
  Say. 1-8 steps.
- "beat N": one moment in a scene the other characters are in, as the scene was written ("finishes his apple",
  "walks over and sits next to Nani"). Usually one step, at most 3; minutes small. Their line is already written:
  leave `say` "" on a beat's steps. Plan only what the words say they do, nothing more.
- "errand N": something a character sets out to do on their own ("get drinks for everyone"). 1-8 steps, with
  `minutes` for each; `say` only for something they'd say on the way.
- "activity <id>": what a character is doing as the scene opens ("fussing over the turkey at the stove"),
  planned like a beat: the moment they're in, with the objects it uses.
- "try N": something the player might try in this place, planned like "do".

Answer `plans`, one per item, `item` exactly as given. Each field's description says how to fill it. Also:
- Only use ids from the lists.
- To sit at a particular spot on a seat (next to someone, at the end of the bench), use the seat's Sit use with
  `move_to` "tile:x,y", a free spot from SEATS.
- Pick objects by the area they're in: "the couch" next to someone means the seat they're on or near, not another
  one across the house.
- "All the doors" means one step per door, in a sensible walking order.
- Use what the person already holds. Holding an apple, "offer Grandma some fruit" is one step that gives that
  apple (its Give use): don't take another from the bowl. Only take or make one if they don't have it."""


class Ask(BaseModel):
    """One thing someone wants to do, to plan: the player's Do, a scene's beat, a character's errand."""
    item: str
    who: str
    words: str


class ItemPlan(ActionPlan):
    item: str = Field(description="The item, as asked.")


class Plans(BaseModel):
    plans: list[ItemPlan]


llm.register(PLAN_SYSTEM, Plans)  # the server starts it ahead of time


def plan(backend: str, w: World, text: str) -> ActionPlan:
    if backend == "mock":
        return ActionPlan(summary=text, steps=[PlanStep(text=text, move_to="", door="", through=False, minutes=1, use="wait")],
                          feasible=True, why_not="")
    return plan_all(backend, w, [Ask(item="do", who=w.player().id, words=text)])["do"]


def plan_all(backend: str, w: World, asks: list[Ask], write: bool = True, turned_down: str = "",
             written: list[str] = ()) -> dict[str, ActionPlan]:
    """Problems go back to the planner (docs/PLANS.md; CLAUDE.md, "Reject, don't patch")."""
    prompt = place_description(w) + "\n\nITEMS TO PLAN:\n" + "\n".join(
        f'- item "{a.item}": {w.char(a.who).name} ({a.who}){" (the PLAYER)" if w.char(a.who).is_player else ""}: "{a.words}"'
        for a in asks) + (f"\n\nLAST TIME, THESE NEW USES WERE TURNED DOWN: {turned_down}\nPlan those steps another way "
                          "(\"act\" with `conditions`, or a use that's listed), or leave them out." if turned_down else "") + (
        "\n\nUSES JUST WRITTEN FOR THESE STEPS (name them exactly like this; a held one works on the thing once it's "
        "in hand, taken or taken out in an earlier step):\n" + "\n".join(f"- {x}" for x in written) if written else "")
    judged: dict = {}  # so a retry doesn't ask about the same thing taken out again
    answer, _ = llm.ask_checked(backend, PLAN_SYSTEM, prompt, Plans, lambda p: [x for *_, x in plan_problems(w, asks, p, backend, judged)])
    got = {p.item: p for p in answer.plans}
    for item, i, x in plan_problems(w, asks, answer, backend, judged):
        p = got.get(item)
        if p is None or i is None:
            got[item] = ActionPlan(summary=next(a.words for a in asks if a.item == item), steps=[], feasible=False, why_not=x)
        else:
            p.steps[i].problem = x
    wanted = [(item, st) for item, p in got.items() if p.feasible for st in p.steps if st.use.startswith(uses.NEW) and not st.problem]
    if write and wanted:  # docs/FREEDOM.md
        from rehearsal import writer
        words = [f"{w.char(a.who).name}: {a.words}" for a in asks if any(item == a.item for item, _ in wanted)]
        asked = [st.use[len(uses.NEW):].replace(":", ": ", 1) for _, st in wanted]
        holding = []
        for item, st in wanted:
            steps = got[item].steps
            holding += [f"{b.what} (taken out of {b.from_where}), for: {st.use[len(uses.NEW):]}"
                        for x in steps[:steps.index(st)] for b in x.brings_out if b.what.strip()]
        from rehearsal import catalog
        before = len(catalog.PLAYED_USES)
        added, why_not = writer.write(backend, w, words, asked, holding)
        if added:  # things taken out later aren't on the map, so their new uses aren't listed: name them
            pairs = [(on, u.label) for on, u in catalog.PLAYED_USES[before:]] + [
                tuple(x.removeprefix("existing: ").split(": ", 1)) for x in added if x.startswith("existing: ")]
            refs = [f"{uses.HELD}{on}:{label}" if any(k.portable for t, k in catalog.KINDS.items()
                                                      if t == on or catalog.in_category(t, on)) else f"{on}: {label}"
                    for on, label in pairs]
            return plan_all(backend, w, asks, write=False, written=refs)
        if why_not:
            return plan_all(backend, w, asks, write=False, turned_down="; ".join(asked) + f" (why: {why_not})")
    for p in got.values():
        for st in p.steps:
            if st.use.startswith(uses.NEW) and not st.problem:
                st.problem = "no use does this yet: " + st.use[len(uses.NEW):].partition(":")[2].strip()
    return {a.item: ActionPlan(**got[a.item].model_dump(exclude={"item"})) for a in asks}


class Plausible(BaseModel):
    item: int = Field(description="The number of the thing taken out, as listed.")
    ok: bool = Field(description="True if they could really take it out there.")
    why: str = Field(description="If not: why they couldn't, in one short sentence the planner can act on.")


class Plausibles(BaseModel):
    items: list[Plausible]


PLAUSIBLE_SYSTEM = """You check a life sim. A person in it takes something out that the game doesn't list anywhere.
Decide, for each one, whether they could really take it out right here, right now, from where it says: their own
things on them (phone, keys, wallet, a tissue), and what a home keeps where they are (a pen in a kitchen drawer, a
baster in the kitchen of the one cooking) are fine. Not: something too big to carry, something that wouldn't be
there (a dish towel in the backyard), something the scene says isn't there, or a thing that's really the action
itself (pulling out "a written note"). You get what the person perceives."""


def where_step(w: World, who: str, steps: list[PlanStep], i: int) -> tuple[int, int]:
    from rehearsal.world_map import resolve
    for st in reversed(steps[:i + 1]):
        if st.move_to and (t := resolve(w, st.move_to, who)):
            return t
        fid = st.use.partition(":")[0]
        f = next((x for x in w.room.furniture if x.id == fid), None)
        if f:
            return f.x, f.y
    return tuple(w.char(who).pos)


def bring_out_problems(backend: str, w: World, items: list[tuple[str, str, tuple[int, int], BringOut]], seen: dict) -> dict[str, str]:
    from rehearsal.perception import perceive
    ask = [(k, who, at, b) for k, who, at, b in items if (who, at, b.what, b.from_where) not in seen]
    if ask and backend != "mock":
        def there(who, at):
            return perceive(w, w.char(who).model_copy(update={"pos": [at[0], at[1]]}))
        lines = [f"{i}. {w.char(who).name} takes out {b.what!r} from {b.from_where!r}. Where they are by then, they perceive:\n"
                 f"{there(who, at)}" for i, (_, who, at, b) in enumerate(ask)]
        got = llm.ask_json(backend, PLAUSIBLE_SYSTEM, f"PREMISE: {w.premise}\n\n" + "\n\n".join(lines), Plausibles)
        answers = {p.item: p for p in got.items}
        for i, (_, who, at, b) in enumerate(ask):
            p = answers.get(i)
            seen[(who, at, b.what, b.from_where)] = "" if p is None or p.ok else p.why
    return {k: seen.get((who, at, b.what, b.from_where), "") for k, who, at, b in items}


class ActJudged(BaseModel):
    item: int
    changes_object: bool = Field(description="the words change an object in a way its conditions and brings_out "
                                             "don't already say")
    why: str = Field(description="if so: what changes, in one short sentence")


class ActsJudged(BaseModel):
    items: list[ActJudged]


ACT_SYSTEM = """You check a life sim's planner. "act" steps are things people do with their own bodies that change
no object: nod, laugh, stretch, cross their arms, look at something, sip from what they hold. A step may also say
how an object now is (`conditions`: "half drunk") or what the person takes out (`brings_out`): those are fine.
For each step, decide whether its words change an object in a way that isn't already in its conditions or
brings_out: something found, made, written, moved, left somewhere, given, eaten or drunk (partly or all), broken,
turned on. Only what the words say happens in this step."""


def act_problems(backend: str, items: list[tuple[str, str, PlanStep]], seen: dict) -> dict[str, str]:
    def key(name, st):
        return ("act", name, st.text, tuple((c.thing, c.condition) for c in st.conditions), tuple((b.what, b.from_where) for b in st.brings_out))
    ask = [(k, name, st) for k, name, st in items if key(name, st) not in seen]
    if ask and backend != "mock":
        lines = [f"{i}. {name}: {st.text!r}; conditions: {[(c.thing, c.condition) for c in st.conditions] or 'none'}; "
                 f"brings_out: {[b.what for b in st.brings_out] or 'none'}" for i, (_, name, st) in enumerate(ask)]
        got = llm.ask_json(backend, ACT_SYSTEM, "\n".join(lines), ActsJudged)
        answers = {a.item: a for a in got.items}
        for i, (_, name, st) in enumerate(ask):
            a = answers.get(i)
            seen[key(name, st)] = (a.why or "it changes an object") if a and a.changes_object else ""
    return {k: seen.get(key(name, st), "") for k, name, st in items}


def held_ref(thing: str, coming: set[str] = frozenset()) -> bool:
    # taken earlier in the same plan, it has no id yet when the plan is written
    from rehearsal import catalog, things
    want = thing.removeprefix(uses.HELD) if thing.startswith(uses.HELD) else ""
    return bool(want) and (want in catalog.KINDS or any(catalog.in_category(k, want) for k in catalog.KINDS)
                           or things.bare(want) in coming)


def coming_before(steps: list[PlanStep], i: int) -> set[str]:
    from rehearsal.things import bare
    return {bare(b.what) for st in steps[:i] for b in st.brings_out if b.what.strip()}


def plan_problems(w: World, asks: list[Ask], answer: Plans, backend: str = "", judged: dict | None = None) -> list[tuple[str, int | None, str]]:
    wanted = {a.item: a for a in asks}
    out: list[tuple[str, int | None, str]] = []
    seen = set()
    acts: list[tuple[str, str, PlanStep]] = []  # judged in one model call at the end
    for p in answer.plans:
        if p.item not in wanted:
            out.append((p.item, None, f'there is no item "{p.item}": plan only the items listed.'))
            continue
        if p.item in seen:
            out.append((p.item, None, f'item "{p.item}" is planned twice.'))
            continue
        seen.add(p.item)
        if not p.feasible:
            continue
        if not p.steps:
            out.append((p.item, None, f'item "{p.item}" is feasible but has no steps.'))
        who = w.char(wanted[p.item].who)
        if not who.is_player:  # the log and the others read it as what they do
            out += [(p.item, i, f'item "{p.item}" step {i + 1} ("{st.text}") has no others_see.')
                    for i, st in enumerate(p.steps) if not st.others_see.strip()]
        out += [(p.item, i, x) for i, st in enumerate(p.steps)
                for x in uses.problems(w, who, f'item "{p.item}" step {i + 1} ("{st.text}")', st.use, st.move_to, st.say,
                                       st.door, coming_before(p.steps, i))]
        ids = {f.id for f in [*w.room.furniture, *w.things]}
        for i, st in enumerate(p.steps):
            name = f'item "{p.item}" step {i + 1} ("{st.text}")'
            out += [(p.item, i, f"{name}: condition on {ch.thing!r}, which isn't an object here. Conditions are only for "
                                "listed objects; to take out something new, use brings_out.")
                    for ch in st.conditions if ch.thing not in ids and not held_ref(ch.thing, coming_before(p.steps, i))]
            out += [(p.item, i, f"{name}: brings_out needs both what it is and where it comes from.")
                    for b in st.brings_out if not b.what.strip() or not b.from_where.strip()]
            if backend:
                at = where_step(w, who.id, p.steps, i)
                items = [(f"{p.item}#{i}#{j}", who.id, at, b) for j, b in enumerate(st.brings_out) if b.what.strip() and b.from_where.strip()]
                for k, why in bring_out_problems(backend, w, items, judged if judged is not None else {}).items():
                    if why:
                        b = items[[x[0] for x in items].index(k)][3]
                        out.append((p.item, i, f"{name}: {w.char(who.id).name} can't take out {b.what!r} from {b.from_where!r}: "
                                                f"{why} Do it another way, or say it can't be done."))
                if st.use == "act":
                    acts.append((f"{p.item}#{i}", w.char(who.id).name, st))
    if backend and acts:
        for k, why in act_problems(backend, acts, judged if judged is not None else {}).items():
            if why:
                item, _, i = k.rpartition("#")
                out.append((item, int(i), f'step {int(i) + 1} is "act" but changes an object: {why} "act" changes no '
                                          "object: use a listed use or a \"new:\" step for it, `conditions` for how a thing "
                                          "now is, or `brings_out` for something taken out."))
    out += [(item, None, f'item "{item}" has no plan.') for item in wanted if item not in seen]
    return out


def refusal(p: ActionPlan) -> str:
    if not p.feasible:
        return p.why_not or "not feasible"
    if not p.steps:
        return "no steps"
    return next((st.problem for st in p.steps if st.problem), "")


def errand_steps(p: ActionPlan) -> list[ErrandStep]:
    return [ErrandStep(text=st.others_see or st.text, move_to=st.move_to, use=st.use, door=st.door, minutes=st.minutes, say=st.say,
                       checks=st.checks) for st in p.steps]


def place_description(w: World) -> str:
    lines = [f"TIME: {w.time_str()}", "AREAS: " + ", ".join(a.name for a in w.room.areas)]
    lines.append("LANDMARKS: " + ", ".join(f"{k} (in the {area_of(w.room, tuple(v))})" for k, v in w.room.spots.items()))
    doors = [f"{f.id} ({f.label or f.kind}, {uses.state_of(f)}, in/near the {area_of(w.room, (f.x, f.y))})" for f in w.room.furniture if catalog.in_wall(f)]
    lines.append("DOORS: " + ", ".join(doors))
    things = [f"{f.id} ({f.label or f.kind}, in the {area_of(w.room, (f.x + f.w // 2, f.y + f.h // 2))}{', a seat' if f.kind in SEATS else ''})"
              for f in w.room.furniture if f.kind not in ("wall", "glass", "tree") and not catalog.in_wall(f)]
    lines.append("OBJECTS: " + ", ".join(things))
    lines.append("OBJECT USES (<object id> (name, state): use | use. Name one as <object id>:<use>. A use ending in @<person id> is "
                 "done for someone: put their id there. \"(if holding ...)\" and \"(when <state>)\" are not part of the name: "
                 "they say when the use works, so a \"(when open)\" use needs an earlier step that opens it): " + uses.listing(w, w.room.furniture + [t for t in w.things if t.held_by]))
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
        where = f"in the {area_of(w.room, tuple(c.pos))}, " + (f"sitting on {seat.label or seat.kind} ({seat.id})" if seat else f"near {nearest_landmark(w.room, tuple(c.pos)) or 'nothing in particular'}")
        far = "" if c.is_player else f", {dist(tuple(c.pos), tuple(p.pos)):.0f} tiles from the player"
        hands = f", holding {' and '.join(c.holding)}" if c.holding else ", holding nothing"
        lines.append(f"- {c.id} ({c.name}{', the PLAYER' if c.is_player else ''}): {where}{far}{hands}")
    return "\n".join(lines)


def _plan(summary: str, move_to: str, minutes: float, door: str = "", use: str = "") -> ActionPlan:
    return ActionPlan(summary=summary, steps=[PlanStep(text=summary, move_to=move_to, door=door, through=False,
                                                       minutes=minutes, use=use)], feasible=True, why_not="")


def menu(w: World, x: int, y: int) -> list[MenuItem]:
    tile = f"tile:{x},{y}"
    p = w.player()
    person = next((c for c in w.characters if tuple(c.pos) == (x, y) and c.status == "present"), None)
    if person and person.is_player:
        from rehearsal import things
        held = [i for t in things.held(w, p) for i in _use_items(w, t, x, y)]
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
    if (x, y) in blocked(w.room):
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
    the = uses.the(thing)
    here = f"tile:{x},{y}"
    return _use_items(w, thing, x, y) + [
        MenuItem(label=f"Walk over to {the}", plan=_plan(f"walk over to {the}", here, 0.05)),
        MenuItem(label=f"Do something with {the}…", prefill=f"{the}: ", mode="do")]


def _use_items(w: World, thing: Furniture, x: int, y: int) -> list[MenuItem]:
    here = f"tile:{x},{y}"
    people = [c for c in w.npcs() if c.status == "present"]
    items: list[MenuItem] = []
    me = w.player()
    for u in uses.uses_of(thing, me, w):
        item = uses.held(u, me, w)
        if u.prefill:
            items.append(MenuItem(label=uses.fill(u.label, thing, item=item), prefill=uses.fill(u.prefill, thing, item=item), mode="do"))
            continue
        for c in (people if u.for_each_person else [None]):
            ps = uses.plans(thing, u, here, (c.id, c.name) if c else None, item)
            r = uses.ref(thing, u, c.id if c else "")
            if len(ps) == 1:
                plan = _plan(ps[0].text, ps[0].move_to, ps[0].minutes, ps[0].door, r)
            else:
                plan = ActionPlan(summary=uses.plan(thing, u, here, (c.id, c.name) if c else None, item).text, feasible=True,
                                  why_not="", steps=[PlanStep(text=p.text, move_to=p.move_to, door=p.door, through=False,
                                                              minutes=p.minutes, use=f"{r}#{n + 1}") for n, p in enumerate(ps)])
            items.append(MenuItem(label=uses.fill(u.label, thing, c.name if c else "", item), plan=plan))
    return items
