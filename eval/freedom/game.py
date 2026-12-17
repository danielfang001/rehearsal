"""A game driven from a test: the real engine and the real model, like a player at the keyboard.

    g = Game("thanksgiving")
    g.do("take a beer from the cooler and hand it to Dad")
    assert g.holds("Dad", "beer")

`do` plans the words the way the game's Do box does (one model call), then plays the plan. If someone
interrupts it, it carries on (the green Continue button), up to 3 times. Everything that happened is kept in
`g.notes`, and written to runs/ when the test ends, so a failure can be read.
"""
import json
import os
import re
from pathlib import Path

# our own kinds (fridge, sink, phone...), in place of the user's catalog/mine; set before the catalog loads
os.environ["REHEARSAL_CATALOG_MINE"] = str(Path(__file__).resolve().parent / "catalog")
# the gap log (refused beats and errands) goes to runs/, not backend/gaps; each Game reads what it added
GAPS = Path(__file__).resolve().parent / "runs" / "gaps"
os.environ["REHEARSAL_GAPS"] = str(GAPS)

from rehearsal import actions, engine, llm, things
from rehearsal.actions import ActionPlan, PlayerAction
from rehearsal.layout import resolve_scenario
from rehearsal.scenes import LLMDirector, MockDirector
from rehearsal.state import LogLine, World
from rehearsal.world_map import area_of, dist, seat_at

HERE = Path(__file__).resolve().parent
SCENARIOS = [HERE / "scenarios", HERE.parents[1] / "backend" / "scenarios"]  # ours first, then the game's


class Game:
    def __init__(self, scenario: str, seed: int = 0):
        path = next(p for p in (d / f"{scenario}.json" for d in SCENARIOS) if p.exists())
        d, problems = resolve_scenario(json.loads(path.read_text()))
        self.w = World.model_validate(d)
        self.w.seed = (self.w.seed or 0) * 100 + seed
        self.w.log.append(LogLine(turn=0, kind="system", text=self.w.premise))
        things.fill(self.w)
        self.backend = llm.choose_backend()
        self.director = MockDirector() if self.backend == "mock" else LLMDirector(self.backend)
        self.scenario = scenario
        self.notes: list[str] = [f"map: {p}" for p in problems]  # e.g. a piece that didn't fit where asked
        self.plans: list[ActionPlan] = []

    # ------------------------------------------------------------ acting

    def do(self, text: str, detail: bool = False) -> ActionPlan:
        """Plan the words and play the plan. Returns the plan (feasible=False means the game said no)."""
        p = actions.plan(self.backend, self.w, text)
        self.plans.append(p)
        self.notes.append(f"## do: {text}\nplan: {p.summary} (feasible={p.feasible} {p.why_not})")
        for s in p.steps:
            self.notes.append(f"  - {s.text} | move_to={s.move_to} door={s.door} use={s.use} say={s.say!r}")
        if p.feasible and p.steps:
            self._turn(PlayerAction(plan=p), detail)
            for _ in range(3):
                if not self.w.pending_plan:
                    break
                self.notes.append("(interrupted; continuing)")
                self._turn(PlayerAction(continue_plan=True), detail)
        return p

    def say(self, text: str, detail: bool = True) -> None:
        self.notes.append(f"## say: {text}")
        self._turn(PlayerAction(say=text), detail)

    def wait(self, minutes: float, detail: bool = True) -> None:
        self.notes.append(f"## wait {minutes} min")
        self._turn(PlayerAction(wait_minutes=minutes), detail)

    def ask(self, words: str, minutes: float = 3) -> None:
        """Ask someone to do something and give them up to 2 turns: say it, then wait, both line by line (detail),
        so the scenes have beats and the planner turns each person's action into steps."""
        self.say(words, detail=True)
        self.wait(minutes, detail=True)

    def snapshot(self) -> dict:
        """Every object's place, holder, state and condition: to check that nothing changed."""
        return {f.id: (f.kind, f.state, f.condition, f.held_by, f.inside) for f in [*self.w.room.furniture, *self.w.things]}

    def _turn(self, act: PlayerAction, detail: bool) -> None:
        start, clips = len(self.w.log), len(self.w.clips)
        gaps = (GAPS / "gaps.jsonl").stat().st_size if (GAPS / "gaps.jsonl").exists() else 0
        self.w = engine.take_turn(self.w, self.director, act, detail)
        for c in self.w.clips[clips:]:  # what each character's beats did: their use, or why they couldn't
            for b in c.beats:
                if b.character != self.w.player().id and b.action.strip():
                    self.notes.append(f"  beat {self.name(b.character)}: {b.action!r} use={b.use or '-'} move_to={b.move_to or '-'}"
                                      + (f" door={b.door}" if b.door else "") + (f" PROBLEM: {b.problem}" if b.problem else ""))
        if (GAPS / "gaps.jsonl").exists():
            with open(GAPS / "gaps.jsonl") as f:
                f.seek(gaps)
                for line in f:
                    g = json.loads(line)
                    if g.get("severity") == "refused":
                        self.notes.append(f"  REFUSED {g.get('asked')}: {g.get('blocked_by')} ({g.get('did_instead')})")
        for l in self.w.log[start:]:
            if l.kind in ("speech", "action", "event"):
                who = self.name(l.speaker) if l.speaker else ""
                self.notes.append(f"  {self.w.time_str(l.time)} {l.kind} {who}: {l.text}")
        if self.w.pause_reason:
            self.notes.append(f"  (paused: {self.w.pause_reason})")

    # ------------------------------------------------------------ looking

    def person(self, who: str):
        w = who.lower()
        return next(c for c in self.w.characters if c.id == w or c.name.lower() == w or (w == "you" and c.is_player))

    def name(self, cid: str) -> str:
        return next((c.name for c in self.w.characters if c.id == cid), cid)

    def thing(self, fid: str):
        return things.find(self.w, fid)

    def held(self, who: str) -> list[str]:
        """What they hold, in words: ["a beer", "an apple (half-eaten)"]."""
        return [things.describe(t) for t in things.held(self.w, self.person(who))]

    def holds(self, who: str, what: str) -> bool:
        """Whether they hold something of this kind or name ("beer" finds "a beer")."""
        return any(what.lower() in (t.kind + " " + (t.label or "")).lower() for t in things.held(self.w, self.person(who)))

    def inside(self, container: str) -> list[str]:
        return [t.kind for t in self.w.things if t.inside == container]

    def area(self, who: str) -> str:
        return area_of(self.w.room, tuple(self.person(who).pos))

    def seat(self, who: str) -> str:
        s = seat_at(self.w.room, tuple(self.person(who).pos))
        return s.id if s else ""

    def near(self, who: str, fid: str) -> float:
        """Tiles from a person to the closest tile of an object."""
        from rehearsal.catalog import tiles
        return min(dist(tuple(self.person(who).pos), t) for t in tiles(self.thing(fid)))

    def apart(self, a: str, b: str) -> float:
        return dist(tuple(self.person(a).pos), tuple(self.person(b).pos))

    def state(self, fid: str) -> str:
        return self.thing(fid).state

    def minutes(self) -> float:
        return self.w.clock / 60

    def lines(self, kind: str = "", by: str = "") -> list[LogLine]:
        return [l for l in self.w.log if (not kind or l.kind == kind) and (not by or l.speaker == self.person(by).id)]

    def heard(self, who: str, words: str) -> str:
        """How `who` got the player's line containing these words: "clear", "partial", "saw" or "" (not at all)."""
        cid = self.person(who).id
        for l in self.lines("speech", "you"):
            if re.sub(r"\W+", " ", words.lower()).strip() in re.sub(r"\W+", " ", l.text.lower()):
                return l.witnesses.get(cid, "")
        raise AssertionError(f"the player never said {words!r}")

    def report(self) -> str:
        end = [f"## end, {self.w.time_str()} ({self.minutes():.1f} min in)"]
        for c in self.w.characters:
            end.append(f"  {c.name}: {self.area(c.id)}, seat={self.seat(c.id) or '-'}, holds={self.held(c.id)}, {c.status}")
        return "\n".join([f"# {self.scenario}", *self.notes, *end]) + "\n"
