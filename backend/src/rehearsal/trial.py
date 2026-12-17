"""Trying a scenario before anyone plays it: can people do here what the text says they do?"""

from concurrent.futures import ThreadPoolExecutor

from pydantic import BaseModel, Field

from rehearsal import catalog, llm, things, uses
from rehearsal.state import World
from rehearsal.world_map import seat_at


class Named(BaseModel):
    source: str = Field(description='Where the words are: "setting", "area kitchen", "activity mom", "holding nora".')
    words: str = Field(description='The words that name it: "watching football on the TV".')
    thing: str = Field(description='What it is, in a few words: "the TV".')
    object_id: str = Field(description='The object on the map that is it, or "" if none is.')
    state: str = Field(description='The state the words need it in ("on", "open"), from that object\'s STATES, or "".')


class Seated(BaseModel):
    who: str = Field(description="Person id.")
    words: str = Field(description="The words that say they're sitting or lying.")
    on: str = Field(description='The object id they sit or lie on, or "" when it\'s the floor or ground.')


class TextCheck(BaseModel):
    named: list[Named]
    seated: list[Seated]


TEXT_SYSTEM = """You check a scenario for a life simulator against its map. You get the scenario's text (setting,
areas, each person's activity and what they hold) and the list of objects on the map.

`named`: every physical object the text names or clearly needs for what it says is happening: "Mom is basting
the turkey" needs a turkey and an oven; "watching football" needs a TV, on; "waiting with two drinks" needs two
drinks. One entry per object per source. Not people, rooms, walls or floors. For each, the object on the map that
is it (`object_id`, exactly as listed; a thing inside a container or in someone's hands counts), or "" when
nothing on the map is. `state`: the state the text needs it in, only if the object has STATES and the text says
("the TV is on", "the door is shut"); else "".

`seated`: each person the text has sitting or lying at the start, with `on` the object they're on (the sofa, a
chair at the table, the bed), exactly as listed, or "" if it's the floor or the ground or nothing on the map fits.

Don't invent: list only what the text says or needs."""


class Result(BaseModel):
    problems: list[str]
    notes: list[str]
    worked: list[str]

    def text(self) -> str:
        out = [f"PROBLEMS ({len(self.problems)}): " + ("; ".join(self.problems) if self.problems else "none")]
        if self.notes:
            out.append("CHECK: " + "; ".join(self.notes))
        if self.worked:
            out.append("WORKED: " + "; ".join(self.worked))
        return "\n".join(out)


def _states(f) -> str:
    k = catalog.KINDS.get(f.kind)
    return "/".join(k.states) if k and k.states else ""


def text_and_objects(w: World) -> tuple[str, str]:
    text = [f"SETTING: {w.setting}"]
    text += [f"AREA {a.name}: {a.desc}" for a in w.room.areas if a.desc]
    for c in w.characters:
        if c.is_player:
            continue
        held = ", ".join(things.name(t) for t in things.held(w, c)) or "nothing"
        text.append(f"PERSON {c.id} ({c.name}): activity: {c.activity or '(none)'}; holding: {held}")
    objs = [f"{f.id}: {f.label or f.kind} (kind {f.kind}{', STATES ' + _states(f) + ', now ' + uses.state_of(f) if _states(f) else ''}"
            f"{', holds ' + ', '.join(things.name(t) for t in things.inside(w, f)) if things.inside(w, f) else ''})"
            for f in w.room.furniture if f.kind not in ("wall", "glass", "tree")]
    objs += [f"{t.id}: {things.name(t)} (held by {t.held_by})" for t in w.things if t.held_by]
    objs += [f"{t.id}: {things.name(t)} (inside {t.inside})" for t in w.things if t.inside]
    return "\n".join(text), "\n".join(objs)


def check_text(backend: str, w: World) -> tuple[list[str], list[str]]:
    text, objs = text_and_objects(w)
    tc = llm.ask_json(backend, TEXT_SYSTEM, f"THE TEXT:\n{text}\n\nOBJECTS ON THE MAP:\n{objs}", TextCheck)
    ids = {f.id: f for f in w.room.furniture} | {t.id: t for t in w.things}
    problems, found = [], []
    for n in tc.named:
        o = ids.get(n.object_id)
        if o is None:
            problems.append(f"{n.source} says \"{n.words}\", but there's no {n.thing} on the map")
        elif n.state and o in w.room.furniture and uses.state_of(o) != n.state:
            problems.append(f"{n.source} says \"{n.words}\", but {n.object_id} is {uses.state_of(o) or 'in no state'} "
                            f"(the text needs {n.state})")
        else:
            found.append(f"{n.thing} = {n.object_id}")
    for s in tc.seated:
        c = next((c for c in w.characters if c.id == s.who), None)
        o = ids.get(s.on)
        if c is None or not s.on:
            continue
        if o is None:
            problems.append(f"{c.name} is \"{s.words}\", but there's no {s.on} on the map")
        elif tuple(c.pos) not in catalog.tiles(o):
            seat = seat_at(w.room, tuple(c.pos))
            problems.append(f"{c.name} is \"{s.words}\" but starts {'on ' + seat.id if seat else 'standing'} at "
                            f"{list(c.pos)}, not on {s.on}"
                            + (": start them on it (change_person `start` = its id)" if o.kind in catalog.SEATS else
                               f": the game can't start anyone on a {o.kind} yet (PROBLEMS.md \"Nobody can start "
                               "lying in bed\"); start them beside it or rewrite the words"))
    return problems, found


def try_plans(backend: str, w: World, tries: list[str]) -> tuple[list[str], list[str], list[str]]:
    from rehearsal.actions import Ask, plan_all, refusal
    asks = [Ask(item=f"activity {c.id}", who=c.id, words=c.activity)
            for c in w.characters if not c.is_player and c.status == "present" and c.activity.strip()]
    player = w.player()
    asks += [Ask(item=f"try {i + 1}", who=player.id, words=t) for i, t in enumerate(tries) if t.strip()]
    if not asks:
        return [], [], []
    got = plan_all(backend, w, asks)
    problems, notes, worked = [], [], []
    for a in asks:
        p = got[a.item]
        who = "the player" if a.who == player.id else w.char(a.who).name
        what = f"{who}: \"{a.words}\""
        why = refusal(p)
        if why:
            problems.append(f"{what} can't be done here: {why}")
            continue
        used = [s.use.strip() for s in p.steps]
        if all(u in uses.OWN for u in used) and any(u in ("act", "wait") for u in used):
            notes.append(f"{what} was planned only as {'/'.join(dict.fromkeys(used))}: if it names an object "
                         f"(an oven, a phone), it isn't on the map with a use that does it")
        worked.append(f"{what} -> " + " / ".join(f"{s.text} [{s.use}]" for s in p.steps))
    return problems, notes, worked


def run(backend: str, w: World, tries: list[str]) -> Result:
    things.migrate(w)  # containers filled, `holding` words made into objects, as when it's played
    with ThreadPoolExecutor(2) as pool:
        text = pool.submit(check_text, backend, w)
        plans = pool.submit(try_plans, backend, w, tries)
        t_problems, _ = text.result()
        p_problems, notes, worked = plans.result()
    return Result(problems=t_problems + p_problems, notes=notes, worked=worked)
