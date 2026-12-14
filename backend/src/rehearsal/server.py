"""HTTP API for the browser. One rehearsal session at a time.

    uv run uvicorn rehearsal.server:app --reload --port 8000

Every turn's world state is kept, so rewinding is just going back to an earlier one. The whole
history is saved to sessions/current.json after each change, so a backend restart doesn't lose it.
"""

import json
import traceback
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel

from rehearsal import actions, llm
from rehearsal.actions import PlayerAction
from rehearsal.engine import break_in, break_in_action, expand, take_turn
from rehearsal.scenes import Director, LLMDirector, MockDirector
from rehearsal.state import Clip, LogLine, World

ROOT = Path(__file__).resolve().parents[2]
SCENARIOS = ROOT / "scenarios"
SAVE = ROOT / "sessions" / "current.json"


def load_scenario(name: str) -> World:
    path = SCENARIOS / f"{name}.json"
    if not path.exists():
        raise HTTPException(404, f"no scenario {name}")
    w = World.model_validate(json.loads(path.read_text()))
    w.log.append(LogLine(turn=0, kind="system", text=w.premise))
    return w


backend = llm.choose_backend()


def make_director() -> Director:
    return MockDirector() if backend == "mock" else LLMDirector(backend)


class Session:
    """The history of worlds, one per turn, plus a snapshot before each round of each turn
    (snaps[turn][round]) so the player can break into a clip later."""

    def __init__(self, history: list[World], snaps: dict[int, dict[int, World]] | None = None):
        self.history = history
        self.snaps = snaps or {}
        self.notice = ""

    @classmethod
    def new(cls, scenario: str = "resignation") -> "Session":
        return cls([load_scenario(scenario)])

    @classmethod
    def load(cls) -> "Session":
        try:
            data = json.loads(SAVE.read_text())
            history = [World.model_validate(h) for h in data["history"]]
            # each saved world keeps its own copy of the map, so a game saved before a scenario was
            # edited goes on with the map it started with (Restart picks up the new one)
            snaps = {int(t): {int(r): World.model_validate(w) for r, w in rs.items()} for t, rs in data["snaps"].items()}
            return cls(history, snaps)
        except Exception:  # no save yet, or an old format: start fresh
            return cls.new()

    def save(self) -> None:
        SAVE.parent.mkdir(exist_ok=True)
        snaps = {t: {r: w.model_dump() for r, w in rs.items()} for t, rs in self.snaps.items()}
        SAVE.write_text(json.dumps({"history": [h.model_dump() for h in self.history], "snaps": snaps}))

    @property
    def world(self) -> World:
        return self.history[-1]

    def clip(self, clip_id: str) -> Clip:
        clip = next((c for c in self.world.clips if c.id == clip_id), None)
        if not clip:
            raise HTTPException(404, "no such clip")
        if clip.round >= 0 and clip.round not in self.snaps.get(clip.turn, {}):
            raise HTTPException(409, "this clip can't be opened any more")
        return clip

    def truncate(self, turn: int) -> None:
        """Keep turns up to and including `turn`."""
        del self.history[turn + 1 :]
        self.snaps = {t: rs for t, rs in self.snaps.items() if t <= turn}


app = FastAPI()
director: Director = make_director()
session = Session.load()


def payload() -> dict:
    return {"world": session.world.view(), "turns": len(session.history) - 1, "reactor": director.name, "notice": session.notice}


@app.get("/api/state")
def state():
    return payload()


@app.get("/api/scenarios")
def scenarios():
    """For the start screen: every scenario with what it's about."""
    out = []
    for path in sorted(SCENARIOS.glob("*.json")):
        d = json.loads(path.read_text())
        out.append({"id": d["scenario_id"], "title": d["title"], "premise": d["premise"], "goal": d["player_goal"],
                    "people": [c["name"] for c in d["characters"] if not c.get("is_player")],
                    "places": [a["name"] for a in d["room"]["areas"] if a["name"] not in ("lawn",)]})
    return out


class ActIn(PlayerAction):
    detail: bool = True  # play scenes you're in line by line (otherwise as folded summaries)


@app.post("/api/act")
async def act(body: ActIn):
    global director, backend
    if body.say is not None:
        body.say = body.say.strip() or None
    session.notice = ""
    snaps: dict[int, World] = {}
    try:
        new = await run_in_threadpool(take_turn, session.world, director, body, body.detail, snaps)
    except Exception as e:
        # Most likely an expired login. Keep the rehearsal going offline and say so.
        traceback.print_exc()
        director, backend = MockDirector(), "mock"
        session.notice = f"Claude call failed ({type(e).__name__}). Switched to offline mode."
        snaps = {}
        new = take_turn(session.world, director, body, body.detail, snaps)
    session.history.append(new)
    session.snaps[new.turn] = snaps
    session.save()
    return payload()


class ClipIn(BaseModel):
    clip: str


@app.post("/api/expand")
async def expand_clip(body: ClipIn):
    """Write a folded clip line by line. Nothing changes in the world; the lines are just shown."""
    clip = session.clip(body.clip)
    if not clip.beats:
        try:
            beats = await run_in_threadpool(expand, director, session.snaps[clip.turn][clip.round], clip)
        except Exception as e:
            traceback.print_exc()
            raise HTTPException(502, f"Couldn't expand that ({type(e).__name__}).")
        for w in session.history:  # every later turn carries a copy of this clip
            for c in w.clips:
                if c.id == clip.id:
                    c.beats = beats
        session.save()
    return payload()


class BreakIn(BaseModel):
    clip: str
    at: float


@app.post("/api/breakin")
async def breakin(body: BreakIn):
    """Stop a clip at `at` seconds and take over from there. Later turns are dropped."""
    clip = session.clip(body.clip)
    if clip.round < 0:  # your own action
        new = break_in_action(session.history[clip.turn - 1], session.history[clip.turn], body.at)
        session.truncate(clip.turn - 1)
        session.history.append(new)
        session.snaps[clip.turn] = {}
        session.notice = f"You broke into your own action at {new.time_str()}."
        session.save()
        return payload()
    before = session.snaps[clip.turn][clip.round]
    beats = clip.beats
    if not beats:
        try:
            beats = await run_in_threadpool(expand, director, before, clip)
        except Exception as e:
            traceback.print_exc()
            raise HTTPException(502, f"Couldn't open that clip ({type(e).__name__}).")
    new = break_in(before, session.history[clip.turn], clip.id, body.at, beats)
    keep = {r: w for r, w in session.snaps.get(clip.turn, {}).items() if r <= clip.round}  # still valid
    session.truncate(clip.turn - 1)
    session.history.append(new)
    session.snaps[clip.turn] = keep
    session.notice = f"You broke in at {new.time_str()}. What happens next is up to you."
    session.save()
    return payload()


class PlanIn(BaseModel):
    text: str


@app.post("/api/plan")
async def plan(body: PlanIn):
    """Turn a free-text action into a concrete plan, for the player to confirm before it happens."""
    try:
        return await run_in_threadpool(actions.plan, backend, session.world, body.text)
    except Exception as e:
        traceback.print_exc()
        raise HTTPException(502, f"Couldn't plan that ({type(e).__name__}).")


@app.get("/api/menu")
def menu(x: int, y: int):
    return actions.menu(session.world, x, y)


class RewindIn(BaseModel):
    turn: int


@app.post("/api/rewind")
def rewind(body: RewindIn):
    if not 0 <= body.turn < len(session.history):
        raise HTTPException(400, "no such turn")
    session.truncate(body.turn)
    session.notice = f"Rewound to turn {body.turn}. Try something different."
    session.save()
    return payload()


class ResetIn(BaseModel):
    scenario: str = "resignation"


@app.post("/api/reset")
def reset(body: ResetIn):
    global session
    session = Session.new(body.scenario)
    session.save()
    return payload()
