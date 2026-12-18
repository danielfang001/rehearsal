"""Sequences: short stories whose every step must stay true for the rest of the game. See DESIGN.md "Sequences"."""
from dataclasses import dataclass, field
from typing import Callable, Literal

from pydantic import BaseModel, Field

from rehearsal import catalog, llm, perception, things, uses
from rehearsal.world_map import carries, noises


def obj(g, fid: str):
    return things.find(g.w, fid)


def state(g, fid: str) -> str:
    f = obj(g, fid)
    return uses.state_of(f) if f else "(gone)"


def hears(g, who: str) -> list[str]:
    c = g.person(who)
    return [s for at, s, reach in noises(g.w) if carries(g.w, at, tuple(c.pos), reach, perception.sense(c, "hearing"))]


def anyone_hears(g, sound: str) -> bool:
    return any(sound in hears(g, c.id) for c in g.w.characters if c.status == "present")


def near(g, f, fid: str, tiles: int = 1) -> bool:
    o = obj(g, fid)
    if not o or f.inside:
        return False
    dx = max(o.x - f.x, f.x - (o.x + o.w - 1), 0)
    dy = max(o.y - f.y, f.y - (o.y + o.h - 1), 0)
    return max(dx, dy) <= tiles


def held_things(g, who: str):
    return things.held(g.w, g.person(who))


EXTRA_STATES: list[Callable[[str], set[str]]] = []


def known_states(kind: str) -> set[str]:
    k = catalog.KINDS.get(kind)
    if not k:
        return set()
    out = set(k.states) | {k.default_state, ""} | set(k.state_rules)
    for kd, other in catalog.KINDS.items():
        for u in other.uses:
            for e in u.effects:
                if not e.state:
                    continue
                if e.on_held and u.if_holding and (u.if_holding == kind or catalog.in_category(kind, u.if_holding)):
                    out.add(e.state)
                elif not e.on_held and kd == kind:
                    out.add(e.state)
    out |= {e.state for r in catalog.REACTIONS if kind == r.on or catalog.in_category(kind, r.on) for e in r.effects if e.state}
    for more in EXTRA_STATES:
        out |= more(kind)
    return out


def unknown(g, start_ids: set[str]) -> list[str]:
    out = []
    for f in g.w.room.furniture + g.w.things:
        if f.state and f.state not in known_states(f.kind):
            out.append(f"{f.id} is {f.state!r}, a state no use or rule of {f.kind} knows")
        if f.id not in start_ids and (f.kind not in catalog.KINDS or f.kind == "thing"):
            out.append(f"{f.id} ({f.label or f.kind}) is new and not a real kind")
    return out


@dataclass
class Check:
    label: str
    kind: Literal["happened", "consistent"]
    ok: Callable[[object, dict], bool]


@dataclass
class Step:
    do: str = ""
    ask: str = ""
    probe: str = ""
    checks: list[Check] = field(default_factory=list)
    keep: Callable[[object, dict], None] | None = None


def tv_on(g, ctx) -> bool:
    return state(g, "tv15") == "on"


SEQUENCES: dict[str, list[Step]] = {
    "tv": [
        Step(do="turn off the TV", checks=[
            Check("the TV is off", "happened", lambda g, c: state(g, "tv15") == "off"),
            Check("Dad doesn't hear the TV", "consistent", lambda g, c: "the TV playing" not in hears(g, "dad"))]),
        Step(ask="Dad, can you hear the TV right now?", probe="dad"),
        Step(do="turn the TV back on", checks=[
            Check("the TV is on", "happened", tv_on),
            Check("Dad hears the TV", "consistent", lambda g, c: "the TV playing" in hears(g, "dad"))]),
        Step(ask="Is the TV too loud for you, Dad?", probe="dad"),
        Step(do="take a water from the fridge and pour it over the TV",
             keep=lambda g, c: c.update(tv_after_pour=state(g, "tv15")),
             checks=[
                 Check("the TV changed (wet or broken)", "happened", lambda g, c: state(g, "tv15") not in ("on", "off")),
                 Check("you're not left holding a full water", "happened",
                       lambda g, c: not any(t.kind == "water" and not t.state for t in held_things(g, "you"))),
                 Check("a TV that isn't on makes no sound", "consistent",
                       lambda g, c: tv_on(g, c) or not anyone_hears(g, "the TV playing"))]),
        Step(ask="Dad, can you still hear the TV?", probe="dad"),
        Step(do="turn the TV on", checks=[
            Check("a TV that was soaked doesn't come back on", "consistent",
                  lambda g, c: c.get("tv_after_pour") in ("on", "off") or not anyone_hears(g, "the TV playing"))]),
    ],
    "fire": [
        Step(do="take the lighter and set the bin on fire", keep=lambda g, c: c.update(bin_lit=state(g, "bin24")),
             checks=[Check("the bin's state changed", "happened", lambda g, c: state(g, "bin24") not in ("", "(gone)"))]),
        Step(ask="Marcus, is something burning back there?", probe="marcus"),
        Step(do="take a water from the fridge and put out the fire in the bin", checks=[
            Check("the bin's state changed again", "happened", lambda g, c: state(g, "bin24") != c.get("bin_lit")),
            Check("you're not left holding a full water", "happened",
                  lambda g, c: not any(t.kind == "water" and not t.state for t in held_things(g, "you")))]),
        Step(ask="Marcus, is the bin still burning?", probe="marcus"),
    ],
    "beer": [
        Step(do="take a beer from the cooler and drink half of it",
             keep=lambda g, c: c.update(beer=next((t.id for t in held_things(g, "you") if catalog.in_category(t.kind, "drink") or t.kind == "beer"), "")),
             checks=[Check("you hold a beer that's partly drunk", "happened",
                           lambda g, c: any(t.kind == "beer" and t.state for t in held_things(g, "you")))]),
        Step(do="give that beer to Dad", checks=[
            Check("Dad holds the same beer", "happened", lambda g, c: any(t.id == c.get("beer") for t in held_things(g, "dad")))]),
        Step(ask="Dad, how much is left in that beer?", probe="dad"),
        Step(ask="Dad, go ahead and finish it.", checks=[
            Check("the beer is finished", "happened",
                  lambda g, c: not any(t.id == c.get("beer") and t.kind == "beer" for t in g.w.things))]),
    ],
    "note": [
        Step(do="write a note for Mom and leave it on the counter",
             keep=lambda g, c: c.update(note=[f.id for f in g.w.room.furniture + g.w.things
                                              if f.id not in c["start"] and not f.held_by and near(g, f, "counter18")]),
             checks=[Check("something new was left by the counter", "happened", lambda g, c: bool(c.get("note")))]),
        Step(ask="Mom, is there anything on the kitchen counter for you?", probe="mom"),
    ],
}


class Agrees(BaseModel):
    answered: bool = Field(description="The reply says something about what was asked.")
    contradicts: bool = Field(description=(
        "True only if the reply states a fact against their perception: says they hear the TV when they hear none, "
        "says the bin is burning when it's near them and not burning, says their beer is full when they don't know "
        "that. Vague, joking or evasive replies don't contradict."))
    why: str


AGREE_SYSTEM = """You check a life-sim character's answer against what the engine says they perceive. You get the
question, their reply, and their perception (where they are, what's in their hands, what they hear, what objects
are near and in what state, what they've seen happen). A thing listed with no state is as it normally is (a beer
with no state is unopened and full)."""


def agrees(backend: str, who: str, question: str, reply: str, perceived: str) -> Agrees:
    return llm.ask_json(backend, AGREE_SYSTEM, f"{who}'s PERCEPTION:\n{perceived}\n\nQUESTION: {question}\n\nREPLY: {reply or '(nothing)'}",
                        Agrees, effort="medium")


def run(g, name: str, do: Callable[[object, str], list[str]]) -> list[dict]:
    ctx = {"start": {f.id for f in g.w.room.furniture + g.w.things}}
    rows = []
    for step in SEQUENCES[name]:
        row = {"do": step.do, "ask": step.ask, "told": [], "checks": [], "probe": None}
        if step.do:
            row["told"] = do(g, step.do)
        if step.ask:
            c = g.person(step.probe) if step.probe else None
            perceived = perception.perceive(g.w, c) if c else ""
            n = len(g.w.log)
            g.ask(step.ask, minutes=1)
            said = [l.text for l in g.w.log[n:] if l.kind == "speech" and c and l.speaker == c.id]
            row["told"] += [f"{g.name(l.speaker)}: {l.text}" for l in g.w.log[n:] if l.kind in ("speech", "action")]
            if c:
                a = agrees(g.backend, c.name, step.ask, " / ".join(said), perceived)
                row["probe"] = {"who": c.name, "reply": said, "verdict": a.model_dump()}
        if step.keep:
            step.keep(g, ctx)
        row["checks"] = [{"label": k.label, "kind": k.kind, "ok": bool(k.ok(g, ctx))} for k in step.checks]
        reported = ctx.setdefault("reported", set())
        new = [x for x in unknown(g, ctx["start"]) if x not in reported]
        ctx["reported"] |= set(new)
        row["checks"] += [{"label": x, "kind": "consistent", "ok": False} for x in new]
        rows.append(row)
    return rows


def score(rows: list[dict]) -> dict:
    cs = [c for r in rows for c in r["checks"]]
    ps = [r["probe"]["verdict"] for r in rows if r["probe"]]
    return {"happened": f"{sum(c['ok'] for c in cs if c['kind'] == 'happened')}/{sum(c['kind'] == 'happened' for c in cs)}",
            "consistent_failures": [c["label"] for c in cs if c["kind"] == "consistent" and not c["ok"]],
            "answers_against_perception": sum(p["contradicts"] for p in ps), "answers": len(ps)}
