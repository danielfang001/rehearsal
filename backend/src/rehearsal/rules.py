"""The game layer (docs/GAME_FRAMEWORK.md): a job's goals, endings, meters and roles, written as data and checked
against the world. A scenario with a `job` is a game; without one it plays as before.

It only reads and judges the world; it never decides what a person does. Whether Dolores hands over her keycard is
hers to decide, from who she is and what she knows (the scene's model). If people are too easily talked into
things, that's a problem in how they're played, to fix there, not a rule to add here.

Everything a job asks of the world is a condition: a small dict, one block per dict, combined with all / any / not.
Most are read straight from the world; `believes` is judged by a small model choosing yes / no / unsure from what
that person knows (pick.py). Unknown blocks are refused when the job loads (CLAUDE.md, "Reject, don't patch").
Words with `$` are filled in: `$player`, `$self` (the person being measured), and the job's own variables (`$culprit`).
"""

import hashlib
import logging
import random
from concurrent.futures import ThreadPoolExecutor

from pydantic import BaseModel, Field

log_ = logging.getLogger("rehearsal")

BLOCKS = {"all", "any", "not", "holds", "at", "state", "present", "opinion", "time", "believes", "count", "meter",
          "accused", "flag", "inside", "thing_in"}
ACTIONS = {"end", "event", "flag", "state", "routine_at"}  # only what sets the scene or ends the run
PHASES = {"rehearsal", "opening_night", "investigate"}


class Briefing(BaseModel):
    client: str = ""
    goal: str
    know: list[str] = []  # what the player knows going in
    rules: list[str] = []  # how this mode plays, in a line each


class Goal(BaseModel):
    id: str
    text: str
    if_: dict = Field(alias="if")
    optional: bool = False  # for mastery; the job's main goal is not optional


class Ending(BaseModel):
    id: str
    title: str
    text: str = ""
    if_: dict = Field(default_factory=dict, alias="if")  # {} = always (the last, catch-all ending)


class Points(BaseModel):
    if_: dict = Field(alias="if")
    points: int


class Meter(BaseModel):
    name: str  # "suspicion"
    add: list[Points]  # each true condition adds its points, for each person ($self); 0-100


class Trigger(BaseModel):
    """When a condition becomes true: end the run, or a scene event (the alarm rings). Never makes someone act."""
    id: str
    when: dict
    do: dict
    once: bool = True


class Change(BaseModel):
    """One thing the Director may change on opening night, from the list the job gives."""
    id: str
    text: str  # shown after the run: "Hank skipped his smoke break"
    do: dict


class Role(BaseModel):
    """A hidden part drawn when a run starts: the culprit. `from_` lists who can get it."""
    from_: list[str] = Field(alias="from")
    private: str = ""  # added to that person's private notes ("$self" is them)
    routines: list[dict] = []  # added to their routines


class Job(BaseModel):
    id: str
    mode: str  # "heist" or "detective"
    briefing: Briefing
    phases: list[str] = ["rehearsal", "opening_night"]
    rehearsals: int = 5  # rehearsal runs before opening night
    ends_at: str = ""  # "HH:MM": the run ends at this time if nothing else ended it
    simulate_until: str = ""  # "HH:MM": the night is played with the player away until then (detective)
    player_start: str = ""  # where the player is put when the simulation ends: a landmark, area or "at:<id>"
    accuse: bool = False  # people can be accused (detective)
    claims: dict[str, str] = {}  # id -> a short statement someone may believe
    roles: dict[str, Role] = {}
    goals: list[Goal] = []
    endings: list[Ending]
    meters: list[Meter] = []
    triggers: list[Trigger] = []
    director: list[Change] = []  # what may change on opening night
    director_changes: int = 2


class GameState(BaseModel):
    """A run in progress: saved with the world, so rewinding a turn rewinds this too."""
    job: str
    mode: str
    phase: str = "rehearsal"
    run: int = 1  # which rehearsal this is (opening night counts on)
    vars: dict[str, str] = {}  # drawn roles: {"culprit": "theo"}
    flags: list[str] = []
    fired: list[str] = []  # triggers done
    accused: str = ""
    changes: list[str] = []  # the Director's changes in effect
    meters: dict[str, dict[str, int]] = {}  # meter -> person -> value, as of the last check
    goals: dict[str, bool] = {}
    ending: dict | None = None  # {id, title, text, goals: {id: met}, truth: [...]}
    judged: dict[str, str] = {}  # judge answers, by person, claim and what they knew


class Run(BaseModel):
    """A job and one run of it. The server keeps one per saved turn, beside the world, so a rewind rewinds it."""
    job: Job
    state: GameState


# ---------------------------------------------------------------- checking a job when it loads

def problems(job: Job, w) -> list[str]:
    """What's wrong with a job on this world, for whoever wrote it. Empty if it's fine."""
    out: list[str] = []
    people = {c.id for c in w.characters} | {"player", "$player", "$self"} | {f"${r}" for r in job.roles}
    ids = {f.id for f in w.room.furniture} | {t.id for t in w.things}
    areas = {a.name for a in w.room.areas}

    def who_ok(v, where):
        if isinstance(v, str) and v and v not in people and v != "everyone":
            out.append(f"{where}: no person {v!r}")

    def cond(c, where):
        if not isinstance(c, dict) or len(c) != 1:
            out.append(f"{where}: a condition is one block, like {{\"holds\": {{...}}}}; got {c!r}")
            return
        (k, v), = c.items()
        if k not in BLOCKS:
            out.append(f"{where}: {k!r} isn't a condition block ({', '.join(sorted(BLOCKS))})")
            return
        if k in ("all", "any"):
            for i, x in enumerate(v):
                cond(x, f"{where}.{k}[{i}]")
        elif k == "not":
            cond(v, f"{where}.not")
        elif k == "count":
            cond(v.get("where", {}), f"{where}.count")
        elif k == "believes" and v.get("claim") not in job.claims:
            out.append(f"{where}: claim {v.get('claim')!r} isn't in the job's claims")
        elif k == "at":
            for a in ([v["area"]] if isinstance(v.get("area"), str) else v.get("area", [])):
                if a not in areas:
                    out.append(f"{where}: no area {a!r} (areas: {', '.join(sorted(areas))})")
        elif k in ("state", "inside") and (v.get("object") or v.get("in")) not in ids:
            out.append(f"{where}: no object {(v.get('object') or v.get('in'))!r}")
        elif k == "meter" and v.get("name") not in {m.name for m in job.meters}:
            out.append(f"{where}: no meter {v.get('name')!r}")
        if isinstance(v, dict):
            for key in ("who", "of"):
                if key in v:
                    who_ok(v[key], where)

    for g in job.goals:
        cond(g.if_, f"goal {g.id}")
    for e in job.endings:
        if e.if_:
            cond(e.if_, f"ending {e.id}")
    for m in job.meters:
        for i, p in enumerate(m.add):
            cond(p.if_, f"meter {m.name}[{i}]")
    for t in job.triggers:
        cond(t.when, f"trigger {t.id}")
        bad = set(t.do) - ACTIONS
        if bad:
            out.append(f"trigger {t.id}: {', '.join(sorted(bad))} isn't an action ({', '.join(sorted(ACTIONS))})")
    for ch in job.director:
        bad = set(ch.do) - ACTIONS
        if bad:
            out.append(f"director change {ch.id}: {', '.join(sorted(bad))} isn't an action")
    for name, r in job.roles.items():
        for cid in r.from_:
            who_ok(cid, f"role {name}")
    for p in job.phases:
        if p not in PHASES:
            out.append(f"phase {p!r} isn't one of {', '.join(sorted(PHASES))}")
    if not job.endings or job.endings[-1].if_:
        out.append("the last ending must have no `if`, so every run has an ending")
    return out


# ---------------------------------------------------------------- conditions

def _fill(v, w, ctx: dict, r=None):
    if isinstance(v, str) and v.startswith("$"):
        name = v[1:]
        if name in ("player", "you"):
            return w.player().id
        if name in ctx:
            return ctx[name]
        if r is not None and name in r.state.vars:
            return r.state.vars[name]
        return v
    if v in ("player", "you"):
        return w.player().id
    return v


def _clock(hhmm: str) -> int:
    h, m = (int(x) for x in hhmm.split(":"))
    return h * 60 + m


def _thing_area(w, t):
    from rehearsal.world_map import area_of
    if t.held_by:
        c = next((c for c in w.characters if c.id == t.held_by), None)
        return area_of(w.room, tuple(c.pos)) if c else ""
    if t.inside:
        box = next((f for f in [*w.room.furniture, *w.things] if f.id == t.inside), None)
        return _thing_area(w, box) if box else ""
    return area_of(w.room, (t.x, t.y))


def _matches(t, v: dict) -> bool:
    from rehearsal.catalog import in_category
    if "id" in v:
        return t.id == v["id"]
    return t.kind == v.get("kind") or in_category(t.kind, v.get("kind", ""))


def check(r, w, c: dict, ctx: dict | None = None) -> bool:
    """Is this condition true now?"""
    from rehearsal.world_map import area_of
    ctx = ctx or {}
    (k, v), = c.items()
    f = lambda key, default="": _fill(v.get(key, default), w, ctx, r)  # noqa: E731
    if k == "all":
        return all(check(r, w, x, ctx) for x in v)
    if k == "any":
        return any(check(r, w, x, ctx) for x in v)
    if k == "not":
        return not check(r, w, v, ctx)
    if k == "holds":
        who = f("who")
        return any(t.held_by == who and _matches(t, v) for t in w.things)
    if k == "at":
        ch = next((x for x in w.characters if x.id == f("who")), None)
        areas = [v["area"]] if isinstance(v["area"], str) else v["area"]
        return bool(ch) and ch.status == "present" and area_of(w.room, tuple(ch.pos)) in areas
    if k == "state":
        from rehearsal.catalog import state
        o = next((x for x in [*w.room.furniture, *w.things] if x.id == v["object"]), None)
        return bool(o) and state(o) == v["state"]
    if k == "present":
        ch = next((x for x in w.characters if x.id == f("who")), None)
        return bool(ch) and ch.status == "present"
    if k == "opinion":
        ch = next((x for x in w.characters if x.id == f("who")), None)
        n = ch.opinion(f("of", "$player")) if ch else 0
        return ("min" not in v or n >= v["min"]) and ("max" not in v or n <= v["max"])
    if k == "time":
        now = w.minute_of_day()
        return ("after" not in v or now >= _clock(v["after"])) and ("before" not in v or now < _clock(v["before"]))
    if k == "believes":
        return judge(r, w, f("who"), v["claim"]) == "yes"
    if k == "count":
        people = [x for x in w.characters if not x.is_player and x.status == "present"]
        n = sum(check(r, w, v["where"], {**ctx, "self": x.id}) for x in people)
        return ("min" not in v or n >= v["min"]) and ("max" not in v or n <= v["max"])
    if k == "meter":
        n = (r.state.meters.get(v["name"], {}) if r.state else {}).get(f("who"), 0)
        return ("min" not in v or n >= v["min"]) and ("max" not in v or n <= v["max"])
    if k == "accused":
        return bool(r.state) and r.state.accused == f("who")
    if k == "flag":
        return bool(r.state) and v in r.state.flags
    if k == "inside":
        return any(t.inside == v["in"] and _matches(t, v) for t in w.things)
    if k == "thing_in":
        areas = [v["area"]] if isinstance(v["area"], str) else v["area"]
        return any(_matches(t, v) and _thing_area(w, t) in areas for t in w.things)
    raise ValueError(f"unknown condition block {k!r}")


# ---------------------------------------------------------------- the judge: what someone believes

def _evidence(w, c) -> str:
    """What this person knows: their notes, their memories with reasons, and the lines they witnessed."""
    names = {x.id: x.name for x in w.characters}
    lines = [f"{names.get(l.speaker, l.speaker or 'event')}: {l.text}" + (" (only fragments heard)" if l.witnesses.get(c.id) == "partial" else "")
             for l in w.log if c.id in l.witnesses and l.kind in ("speech", "action", "event")][-30:]
    return "\n".join([
        f"PERSON: {c.name}",
        "THEIR OWN NOTES ON WHAT'S GOING ON: " + ("; ".join(c.beliefs) or "none"),
        "MEMORIES: " + ("; ".join(f"{m.reason} (about {names.get(m.about, m.about)})" for m in c.memories) or "none"),
        "WHAT THEY SAW AND HEARD (latest last):", *lines])


def judge(r, w, who: str, claim: str) -> str:
    """yes / no / unsure: does this person believe the claim, from what they know? Kept per what they knew, so the
    same question costs one call."""
    from rehearsal.pick import pick
    c = next((x for x in w.characters if x.id == who), None)
    if c is None or not r.job:
        return "unsure"
    ev = _evidence(w, c)
    key = f"{who}|{claim}|{hashlib.sha1(ev.encode()).hexdigest()[:12]}"
    if r.state and key in r.state.judged:
        return r.state.judged[key]
    text = r.job.claims[claim].replace("the player", w.player().name if w.player().name else "the player")
    a = pick(f'Does {c.name} believe this right now: "{text}"? Judge only from what they know, below. Answer "yes" only '
             'if what they know clearly points to it, "no" if it points against it, otherwise "unsure".',
             ev, {"yes": "", "no": "", "unsure": ""}) or "unsure"
    if r.state:
        r.state.judged[key] = a
    return a


# ---------------------------------------------------------------- meters, triggers, endings

def measure(r, w) -> None:
    """Every meter, for every person present (judged in parallel: `believes` may ask a model)."""
    if not r.job or not r.state:
        return
    people = [c for c in w.characters if not c.is_player and c.status == "present"]
    for m in r.job.meters:
        def one(c, m=m):
            return c.id, max(0, min(100, sum(p.points for p in m.add if check(r, w, p.if_, {"self": c.id}))))
        with ThreadPoolExecutor(max(1, len(people))) as ex:
            r.state.meters[m.name] = dict(ex.map(one, people))


def act(r, w, do: dict) -> None:
    """One trigger's or Director change's action."""
    from rehearsal import storyteller
    from rehearsal.state import StoryEvent
    (k, v), = do.items()
    if k == "end":
        end(r, w)
    elif k == "flag":
        if v not in r.state.flags:
            r.state.flags.append(v)
    elif k == "event":
        ev = StoryEvent(id=f"rule_{len(w.events)}_{w.turn}", earliest_minute=0, **v)
        w.events.append(ev)
        storyteller.fire(w, ev.id)
    elif k == "state":
        o = next((x for x in w.room.furniture if x.id == v["object"]), None)
        if o:
            o.state = v["state"]
    elif k == "routine_at":
        c = w.char(_fill(v["who"], w, {}, r))
        if v["index"] < len(c.routines):
            c.routines[v["index"]].at = v["at"]


def _backend() -> str:
    from rehearsal import llm
    return llm.choose_backend()


def after(r, w) -> None:
    """After every turn: meters, triggers, the clock's end, goals. Sets the ending when the run is over."""
    if not r.job or not r.state or r.state.ending:
        return
    measure(r, w)
    for t in r.job.triggers:
        if t.once and t.id in r.state.fired:
            continue
        if check(r, w, t.when):
            if t.id not in r.state.fired:
                r.state.fired.append(t.id)
            act(r, w, t.do)
            if r.state.ending:
                return
    r.state.goals = {g.id: check(r, w, g.if_) for g in r.job.goals}
    if r.job.ends_at and w.minute_of_day() >= _clock(r.job.ends_at):
        end(r, w)


def end(r, w) -> None:
    """The run is over: the first ending that's true, the goals met, and what really happened."""
    if r.state.ending:
        return
    r.state.goals = {g.id: check(r, w, g.if_) for g in r.job.goals}
    e = next(e for e in r.job.endings if not e.if_ or check(r, w, e.if_))
    names = {c.id: c.name for c in w.characters}
    r.state.ending = {"id": e.id, "title": e.title, "text": _say(r, w, e.text), "goals": r.state.goals,
                     "vars": {k: names.get(v, v) for k, v in r.state.vars.items()},
                     "changes": [ch.text for ch in r.job.director if ch.id in r.state.changes]}


def _say(r, w, text: str) -> str:
    names = {c.id: c.name for c in w.characters}
    for k, v in (r.state.vars if r.state else {}).items():
        text = text.replace(f"${k}", names.get(v, v))
    return text


def accuse(r, w, who: str) -> None:
    r.state.accused = who
    end(r, w)


# ---------------------------------------------------------------- starting a run

def start(job: Job, w, phase: str = "", run: int = 1, changes: list[str] | None = None) -> "Run":
    """Begin a run of a job on a fresh world: draw the roles, apply the Director's changes, set the phase."""
    r = Run(job=job, state=GameState(job=job.id, mode=job.mode, phase=phase or job.phases[0], run=run,
                                     changes=changes or []))
    rng = random.Random((w.seed or 0) * 1000 + run)
    from rehearsal.state import Routine
    for name, role in job.roles.items():
        cid = rng.choice(role.from_)
        r.state.vars[name] = cid
        c = w.char(cid)
        if role.private:
            c.private = (c.private + "\n" if c.private else "") + role.private.replace("$self", c.name)
        for x in role.routines:
            c.routines.append(Routine.model_validate(_fill_all(x, w, {"self": cid})))
    for ch in job.director:
        if ch.id in r.state.changes:
            act(r, w, ch.do)
    return r


def _fill_all(v, w, ctx):
    if isinstance(v, dict):
        return {k: _fill_all(x, w, ctx) for k, x in v.items()}
    if isinstance(v, list):
        return [_fill_all(x, w, ctx) for x in v]
    if isinstance(v, str) and "$" in v:
        for name in ("self", *ctx):
            if f"${name}" in v and name in ctx:
                v = v.replace(f"${name}", ctx[name])
        return v
    return v


def choose_changes(job: Job, story: str, rng: random.Random) -> list[str]:
    """The Director picks opening night's changes from the job's list, aimed at how the rehearsals were won. With no
    model, by chance."""
    from rehearsal.pick import pick
    left = {ch.id: ch.text for ch in job.director}
    out: list[str] = []
    for _ in range(min(job.director_changes, len(left))):
        c = pick("You direct a heist rehearsal. Opening night must not be the same as the rehearsals: pick the change "
                 "that would most upset the way the player has been winning.", story, left)
        if not c:
            c = rng.choice(sorted(left))
        out.append(c)
        left.pop(c, None)
    return out


def minds_hidden(r) -> bool:
    return bool(r) and bool(r.state) and r.state.phase in ("opening_night", "investigate")


def rewind_allowed(r) -> bool:
    return not r or r.state.phase == "rehearsal"


# ---------------------------------------------------------------- what the page gets

MIND = ("thoughts", "memories", "beliefs", "private", "opinion_base", "base_mood", "breaking", "needs", "errand",
        "plan", "unsaid", "opinions")


def view(r: "Run | None", w, data: dict) -> dict:
    """The world as the browser gets it (World.view()), with the game added; on opening night and in a case, people's
    minds and what the player didn't witness are taken out."""
    if r is None:
        return data
    data["game"] = game_view(r, w)
    if minds_hidden(r):
        me = w.player().id
        for c, out in zip(w.characters, data["characters"]):
            if c.is_player:
                continue
            for k in MIND:
                out.pop(k, None)
            out["mood_now"] = None
        data["log"] = [l for l in data["log"] if me in l["witnesses"] or l["kind"] == "system"]
        data["clips"] = [{**cl, "effects": [], "ends": [], "summary": "", "beats": [], "moments": []}
                         for cl in data["clips"] if me in cl["members"]]
    return data


def game_view(r: "Run", w) -> dict:
    """The game as the player may see it: the briefing, goals, phase, meters, and the ending once it's over."""
    j, g = r.job, r.state
    names = {c.id: c.name for c in w.characters}
    out = {"job": j.id, "mode": j.mode, "phase": g.phase, "run": g.run, "rehearsals": j.rehearsals, "phases": j.phases,
           "briefing": j.briefing.model_dump(), "accuse": j.accuse and g.phase == "investigate", "ends_at": j.ends_at,
           "goals": [{"id": x.id, "text": x.text, "optional": x.optional, "met": g.goals.get(x.id, False)} for x in j.goals],
           "meters": {m: {names.get(k, k): v for k, v in per.items()} for m, per in g.meters.items()},
           "meters_by_id": g.meters, "accused": g.accused, "ending": None}
    if g.ending:
        me = w.player().id
        out["ending"] = {**g.ending, "truth": [
            {"time": w.time_str(l.time), "who": names.get(l.speaker, ""), "text": l.text, "saw": me in l.witnesses}
            for l in w.log if l.kind in ("action", "speech", "event")]}
    return out
