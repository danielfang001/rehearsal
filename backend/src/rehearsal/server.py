"""HTTP API for the browser. One rehearsal session at a time.

    uv run uvicorn rehearsal.server:app --reload --port 8000
"""

import json
import os
import traceback
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel

from rehearsal import catalog, drawer, library, memories
from rehearsal import actions, llm
from rehearsal.actions import PlayerAction
from rehearsal.engine import break_in, break_in_action, expand, take_turn
from rehearsal.agent import BuildSession
from rehearsal.looks import Looks, fill
from rehearsal.layout import resolve_scenario
from rehearsal.scenes import Director, LLMDirector, MockDirector
from rehearsal.state import Clip, LogLine, World

ROOT = Path(__file__).resolve().parents[2]
SCENARIOS = ROOT / "scenarios"
# your own scenarios (real people from your life): git ignores this folder.
MINE = Path(os.environ.get("REHEARSAL_MINE") or SCENARIOS / "mine")
SESSIONS = Path(os.environ.get("REHEARSAL_SESSIONS") or ROOT / "sessions")


def scenario_files() -> list[Path]:
    return sorted(SCENARIOS.glob("*.json")) + sorted(MINE.glob("*.json"))
SAVE = SESSIONS / "current.json"


def load_scenario(name: str) -> World:
    path = next((p for p in scenario_files() if p.stem == name), None)
    if path is None:
        raise HTTPException(404, f"no scenario {name}")
    d, problems = resolve_scenario(json.loads(path.read_text()))
    if problems:
        print(f"scenario {name} map problems: {problems}")
    w = World.model_validate(d)
    w.log.append(LogLine(turn=0, kind="system", text=w.premise))
    from rehearsal.errands import drop_bad_routines
    for warning in drop_bad_routines(w):  # an older file's routine that would only pretend to happen
        w.log.append(LogLine(turn=0, kind="system", text=warning))
    return w


backend = llm.choose_backend()


def make_director() -> Director:
    return MockDirector() if backend == "mock" else LLMDirector(backend)


class Session:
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
        del self.history[turn + 1 :]
        self.snaps = {t: rs for t, rs in self.snaps.items() if t <= turn}


app = FastAPI()
director: Director = make_director()
if hasattr(director, "warm_up"):  # claude -p started now, so the first turn doesn't wait for it
    import threading
    threading.Thread(target=director.warm_up, daemon=True).start()
session = Session.load()


def payload() -> dict:
    return {"world": session.world.view(), "turns": len(session.history) - 1, "reactor": director.name, "notice": session.notice}


@app.get("/api/state")
def state():
    return payload()


@app.get("/api/scenarios")
def scenarios():
    out = []
    for path in scenario_files():
        d, _ = resolve_scenario(json.loads(path.read_text()))
        out.append({"id": d["scenario_id"], "title": d["title"], "premise": d["premise"], "goal": d["player_goal"],
                    "mine": path.parent == MINE,
                    "people": [c["name"] for c in d["characters"] if not c.get("is_player")],
                    "places": [a["name"] for a in d["room"]["areas"] if a["name"] not in ("lawn",)],
                    "time": d.get("start_time", ""),
                    "cast": [{"name": c["name"], "role": c.get("role", ""), "color": c.get("color", "#888"),
                              "pos": c.get("pos"), "player": bool(c.get("is_player")),
                              "looks": fill(Looks.model_validate(c["looks"]) if c.get("looks") else None, c["id"]).model_dump()}
                             for c in d["characters"]],
                    "map": _map_preview(d["room"])})
    return out


def _map_preview(room: dict) -> dict:
    from rehearsal.state import Room
    r = Room.model_validate(room)
    return {"width": r.width, "height": r.height, "building": r.building.model_dump() if r.building else None,
            "tiles": r.tiles, "key": {k: c.model_dump() for k, c in r.key.items()},
            "areas": [{"name": a.name, "x": a.x, "y": a.y, "w": a.w, "h": a.h, "floor": a.floor} for a in r.areas],
            "furniture": [{"x": f.x, "y": f.y, "w": f.w, "h": f.h, "kind": f.kind, "state": f.state} for f in r.furniture]}


class ActIn(PlayerAction):
    detail: bool = True
    leak_check: bool = False


@app.post("/api/act")
async def act(body: ActIn):
    global director, backend
    if body.say is not None:
        body.say = body.say.strip() or None
    session.notice = ""
    snaps: dict[int, World] = {}
    if hasattr(director, "leak_check"):
        director.leak_check = body.leak_check
        director.leaks_fixed = []
    try:
        new = await run_in_threadpool(take_turn, session.world, director, body, body.detail, snaps)
    except Exception as e:
        # Most likely an expired login. Keep the rehearsal going offline and say so.
        traceback.print_exc()
        director, backend = MockDirector(), "mock"
        session.notice = f"Claude call failed ({type(e).__name__}). Switched to offline mode."
        snaps = {}
        new = take_turn(session.world, director, body, body.detail, snaps)
    drawer.queue(new, backend)
    session.history.append(new)
    session.snaps[new.turn] = snaps
    session.save()
    fixed = getattr(director, "leaks_fixed", [])
    if fixed and not session.notice:
        session.notice = "Leak check rewrote a scene: " + "; ".join(f'"{l.line}" ({l.why})' for l in fixed[:2])
    return payload()


class ClipIn(BaseModel):
    clip: str


@app.post("/api/expand")
async def expand_clip(body: ClipIn):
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


builder: BuildSession | None = None
DRAFT = SESSIONS / "draft.json"  # the draft in progress, so a backend restart doesn't lose it
_persisted = (-1, -1)


def get_builder() -> BuildSession:
    global builder
    if builder is None:
        port = os.environ.get("REHEARSAL_PORT", "8000")
        builder = BuildSession(backend, f"http://127.0.0.1:{port}")
        try:
            saved = json.loads(DRAFT.read_text())
            from rehearsal.agent import Message
            from rehearsal.draft import Draft
            builder.draft = Draft(saved["draft"])
            builder.chat = [Message.model_validate(m) for m in saved["chat"]]
        except Exception:  # nothing saved yet
            pass
    return builder


def persist_draft() -> None:
    global _persisted
    b = get_builder()
    now = (b.draft.version, len(b.chat))
    if now != _persisted:
        DRAFT.parent.mkdir(parents=True, exist_ok=True)
        DRAFT.write_text(json.dumps({"draft": b.draft.data, "chat": [m.model_dump() for m in b.chat]}))
        _persisted = now


def build_state() -> dict:
    persist_draft()
    b = get_builder()
    w, problems = b.draft.world()
    return {"draft": b.draft.data, "version": b.draft.version, "world": w.view() if w else None, "problems": problems,
            "chat": [m.model_dump() for m in b.chat], "steps": [s.model_dump() for s in b.draft.steps[-60:]],
            "running": b.running, "question": b.question, "error": b.error, "can_undo": bool(b.draft.undo_stack),
            "rooms": b.draft.rooms(), "catalog_version": catalog.VERSION[0]}


class TextIn(BaseModel):
    text: str = ""


class ToolIn(BaseModel):
    name: str
    args: dict = {}
    who: str = "you"


class AskIn(BaseModel):
    question: str


class LoadIn(BaseModel):
    scenario: str = ""


@app.get("/api/build")
def build_get():
    return build_state()


@app.post("/api/build/new")
def build_new(body: LoadIn):
    global builder
    old = get_builder()
    old.stop()
    builder = BuildSession(old.backend, old.url)
    DRAFT.unlink(missing_ok=True)
    if body.scenario:
        path = next((p for p in scenario_files() if p.stem == body.scenario), None)
        if path is None:
            raise HTTPException(404, f"no scenario {body.scenario}")
        from rehearsal.draft import Draft
        builder.draft = Draft(json.loads(path.read_text()))
    return build_state()


@app.post("/api/build/say")
def build_say(body: TextIn):
    try:
        get_builder().say(body.text)
    except RuntimeError as e:
        raise HTTPException(409, str(e))
    return build_state()


@app.post("/api/build/answer")
def build_answer(body: TextIn):
    get_builder().answer(body.text)
    return build_state()


@app.post("/api/build/stop")
def build_stop():
    get_builder().stop()
    return build_state()


@app.post("/api/build/undo")
def build_undo():
    get_builder().draft.undo()
    return build_state()


@app.post("/api/build/tool")
def build_tool(body: ToolIn):
    text, ok = get_builder().draft.run(body.name, body.args, body.who)
    persist_draft()
    return {"text": text, "ok": ok}


@app.post("/api/build/ask")
def build_ask(body: AskIn):
    return {"answer": get_builder().ask(body.question)}


@app.get("/api/build/picture")
def build_picture():
    import base64
    from rehearsal.picture import png
    w, _ = get_builder().draft.world()
    if w is None:
        raise HTTPException(400, "there's no place yet")
    return {"png": base64.b64encode(png(w)).decode()}


@app.get("/api/catalog/sheet")
def catalog_sheet():
    import base64
    from rehearsal.picture import sheet_cells, sheet_png
    return {"png": base64.b64encode(sheet_png()).decode(),
            "cells": [{"kind": k, "state": s, "x": x, "y": y, "w": w, "h": h} for k, s, x, y, w, h in sheet_cells()]}


@app.get("/api/build/menu")
def build_menu(id: str):
    w, _ = get_builder().draft.world()
    f = next((f for f in w.room.furniture if f.id == id), None) if w else None
    if f is None:
        return []
    return [i.label if hasattr(i, "label") else i["label"] for i in actions.menu(w, f.x, f.y)]


@app.get("/api/build/object_picture")
def build_object_picture(name: str):
    import base64
    from rehearsal import catalog
    from rehearsal.picture import object_png
    kind = catalog.kind_of(name)
    if kind not in catalog.KINDS:
        raise HTTPException(404, f"no kind of object called {name}")
    return {"png": base64.b64encode(object_png(kind)).decode()}


class ToLibraryIn(BaseModel):
    id: str


@app.post("/api/build/to_library")
def build_to_library(body: ToLibraryIn):
    b = get_builder()
    c = next((c for c in b.draft.data.get("characters", []) if c["id"] == body.id), None)
    if c is None or c.get("is_player"):
        raise HTTPException(404, "no such person (you aren't in the library)")
    if not (c.get("profile") and library.get(c["profile"])):
        pid = library.save(library.from_person(c, library.free_id(c["id"]))).id
        b.draft.run("change_person", {"id": c["id"], "profile": pid}, who="you")
    return {"profile": c["profile"]}


@app.post("/api/build/save")
def build_save():
    global session
    b = get_builder()
    w, problems = b.draft.world()
    if w is None:  # only a scenario that can't be built stops play; the builder has told them about the rest
        raise HTTPException(400, "This scenario can't be played yet: " + "; ".join(problems))
    for c in b.draft.data.get("characters", []):
        if not c.get("is_player") and not (c.get("profile") and library.get(c["profile"])):
            c["profile"] = library.save(library.from_person(c, library.free_id(c["id"]))).id
    data = {k: v for k, v in b.draft.data.items() if v is not None and k != "layout"}
    data["scenario_id"] = data.get("scenario_id") or "my_scenario"
    if (SCENARIOS / f"{data['scenario_id']}.json").exists():  # an edited built-in: yours sits next to it
        data["scenario_id"] += "_mine"
        b.draft.data["scenario_id"] = data["scenario_id"]
    from rehearsal import catalog
    data["catalog"] = catalog.entries_used(w.room)  # so it loads even if those entries are deleted
    if not data["catalog"]:
        data.pop("catalog")
    MINE.mkdir(parents=True, exist_ok=True)
    (MINE / f"{data['scenario_id']}.json").write_text(json.dumps(data, indent=1))
    session = Session.new(data["scenario_id"])
    session.save()
    return payload()


@app.get("/api/objects")
def objects_list():
    return {"objects": catalog.listing(), "categories": {k: v.model_dump() for k, v in catalog.CATEGORIES.items()}}


class SortIn(BaseModel):
    category: str


@app.post("/api/objects/{name}/category")
def objects_sort(name: str, body: SortIn):
    try:
        catalog.sort(name, body.category)
    except ValueError as e:
        raise HTTPException(400, str(e))
    return {"ok": True}


@app.get("/api/objects/{name}/icon")
def objects_icon(name: str):
    from fastapi.responses import Response
    from rehearsal.picture import object_icon
    if name not in catalog.KINDS:
        raise HTTPException(404, f"no kind of object called {name}")
    try:
        return Response(object_icon(name), media_type="image/png", headers={"Cache-Control": "no-cache"})
    except ValueError as e:
        raise HTTPException(422, str(e))


@app.get("/api/catalog/version")
def catalog_version():
    return {"version": catalog.VERSION[0]}


@app.get("/api/catalog")
def get_catalog():
    from rehearsal import catalog
    return catalog.for_browser()


@app.get("/api/characters")
def characters_list():
    used: dict[str, list[str]] = {}
    for path in scenario_files():
        try:
            for c in json.loads(path.read_text()).get("characters", []):
                if c.get("profile"):
                    used.setdefault(c["profile"], []).append(path.stem)
        except ValueError:
            pass
    return [{**_with_face(p), "scenarios": used.get(p.id, [])} for p in library.all_profiles()]


@app.get("/api/characters/fields")
def character_fields():
    return library.fields()


class NewCharacter(BaseModel):
    name: str


@app.post("/api/characters")
def character_new(body: NewCharacter):
    p = library.Profile(id=library.free_id(body.name), name=body.name.strip() or "New character")
    return _with_face(library.save(p))


class AskCharacter(BaseModel):
    text: str
    previous: str = ""  # Claude's last reply, so an answer to its question makes sense


@app.post("/api/characters/{cid}/ask")
def character_ask(cid: str, body: AskCharacter):
    p = library.get(cid)
    if p is None:
        raise HTTPException(404, f"no character {cid}")
    try:
        new, reply = library.ask(backend, p, body.text, body.previous)
    except ValueError as e:
        raise HTTPException(400, str(e))
    except Exception as e:
        raise HTTPException(502, f"Claude couldn't do that: {e}")
    return {"character": _with_face(library.save(new)), "reply": reply}


def _with_face(p: library.Profile) -> dict:
    from rehearsal.looks import Looks, fill
    return {**p.model_dump(), "face": fill(Looks.model_validate(p.looks) if p.looks else None, p.id).model_dump()}


@app.get("/api/characters/{cid}")
def character_get(cid: str):
    p = library.get(cid)
    if p is None:
        raise HTTPException(404, f"no character {cid}")
    return _with_face(p)


@app.put("/api/characters/{cid}")
def character_put(cid: str, body: dict):
    try:
        body = {k: v for k, v in body.items() if k not in ("face", "scenarios")}
        p = library.Profile.model_validate({**body, "id": cid})
        return _with_face(library.save(p))
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.delete("/api/characters/{cid}")
def character_delete(cid: str):
    if not library.delete(cid):
        raise HTTPException(404, f"no character {cid}")
    return {"ok": True}


@app.post("/api/memories/propose")
async def memories_propose():
    try:
        return await run_in_threadpool(memories.propose, backend, session.world)
    except Exception as e:
        raise HTTPException(502, f"Claude couldn't write the memories: {e}")


class KeepMemories(BaseModel):
    items: list[memories.Kept]


@app.post("/api/memories/keep")
def memories_keep(body: KeepMemories):
    return {"added": memories.keep(body.items)}
