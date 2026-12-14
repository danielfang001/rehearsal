"""Offline tests: mock director only, no model calls."""

import random

import pytest
from fastapi.testclient import TestClient

from rehearsal import actions, server, storyteller
from rehearsal.actions import ActionPlan, PlanStep, PlayerAction
from rehearsal.engine import apply_clip, break_in, break_in_action, check_breaks, make_clip, take_turn, tick
from rehearsal.perception import as_witnessed, perceive, scenes, witnesses
from rehearsal.scenes import MockDirector, SceneOut
from rehearsal.state import Beat, ClipEffect, ClipEnd, Moment, Thought
from rehearsal.world_map import area_of, blocked, hearing, path, perceives, resolve, sees

YOU, MARCUS, PRIYA = (6, 7), (9, 7), (14, 7)


def world():
    return server.load_scenario("resignation")


def say(text):
    return PlayerAction(say=text)


def plan(summary, *steps):
    """steps: (text, move_to, door, minutes)"""
    return ActionPlan(summary=summary, feasible=True, why_not="",
                      steps=[PlanStep(text=t, move_to=m, door=d, minutes=n) for t, m, d, n in steps])


def scene_out(**kw):
    base = dict(summary="s", duration_seconds=20, moments=[Moment(at=5, text="m")], effects=[], ends=[], beats=[],
                player_should_respond=False, suggest_label="", suggest_move_to="", companions=[], drops_plan=[])
    return SceneOut(**(base | kw))


# ---------------------------------------------------------------- map, hearing, vision

def test_paths_go_around_furniture():
    w = world()
    route = path(w.room, YOU, (23, 16))  # your desk -> meeting room
    assert route and route[0] == YOU and route[-1] == (23, 16)
    assert not any(t in blocked(w.room) for t in route)
    assert (18, 15) in route  # through the meeting room door


def test_places_resolve_to_free_tiles():
    w = world()
    assert resolve(w, "near:priya", "you") not in (None, PRIYA)
    assert area_of(w.room, resolve(w, "kitchen", "you")) == "kitchen"
    assert resolve(w, "nowhere", "you") is None


def test_hearing_depends_on_distance_doors_and_walls():
    w = world()
    assert hearing(w, YOU, MARCUS) == "clear"
    assert hearing(w, YOU, PRIYA) == "partial"
    assert hearing(w, YOU, (24, 7)) == "none"
    assert hearing(w, (10, 18), (10, 20)) == "none"  # through the outer wall
    inside, outside = (20, 15), (16, 15)
    assert hearing(w, inside, outside) != "none"
    next(f for f in w.room.furniture if f.id == "meeting_door").state = "closed"
    assert hearing(w, inside, outside) == "none"


def test_vision_walls_block_glass_doesnt():
    w = world()
    assert sees(w.room, YOU, PRIYA)
    assert not sees(w.room, YOU, (14, 21))  # sidewalk, behind the front wall
    assert sees(w.room, (10, 18), (10, 21))  # through the open front door
    assert sees(w.room, (16, 15), (21, 15))  # into the meeting room through glass


# ---------------------------------------------------------------- perception and memory

def test_witnesses_and_fragments():
    w = world()
    w.char("priya").pos = (16, 7)  # 10 tiles: can see you, can't hear you
    wit = witnesses(w, "speech", "you")
    assert wit["marcus"] == "clear" and wit["priya"] == "saw"
    w.char("priya").pos = PRIYA
    from rehearsal.engine import log
    line = log(w, "speech", "I got an offer from another company and I'm taking it", "you")
    assert "you caught" in as_witnessed(w, line, "priya")
    assert "taking it" in as_witnessed(w, line, "marcus")


def test_perception_only_shows_what_they_can_see():
    w = world()
    w.char("marcus").pos = (14, 21)  # out on the sidewalk
    text = perceive(w, w.char("marcus"))
    assert "front sidewalk" in text and "people only cross it" not in text  # sidewalk, not street
    assert "the bench" in text and "Priya" not in text.split("What you've seen")[0]
    assert "Priya (8 tiles away" in perceive(w, w.char("you"))


def test_scenes_split_by_perception():
    w = world()
    assert sorted(map(sorted, scenes(w))) == [["marcus", "priya", "you"]]
    w.char("marcus").pos, w.char("you").pos = (14, 21), (15, 21)
    groups = sorted(map(sorted, scenes(w)))
    assert ["marcus", "you"] in groups and ["priya"] in groups


# ---------------------------------------------------------------- clips

def test_numbers_from_the_model_are_limited():
    w = world()
    out = scene_out(effects=[
        ClipEffect(id="t1", character="priya", kind="thought", label="x", delta=-500, minutes=9999),
        ClipEffect(id="o1", character="priya", kind="opinion", label="x", delta=-500, about="you"),
        ClipEffect(id="o2", character="ghost", kind="opinion", label="x", delta=5, about="you"),
        ClipEffect(id="o3", character="priya", kind="opinion", label="x", delta=5, about="ghost"),
    ], ends=[ClipEnd(character="priya", move_to="nowhere", activity="typing", new_beliefs=["b"])])
    clip = make_clip(w, ["you", "marcus", "priya"], out, 0, 0)
    apply_clip(w, clip)
    p = w.char("priya")
    assert p.thoughts[-1].mood == -20 and p.thoughts[-1].minutes_left == 240
    assert len(p.memories) == 1 and p.memories[0].delta == -20
    assert tuple(p.pos) == PRIYA and p.activity == "typing" and p.beliefs == ["b"]


def test_folded_clip_is_one_summary_line_seen_by_its_members():
    w = world()
    w.char("marcus").pos, w.char("priya").pos = (24, 4), (25, 4)  # in the kitchen
    clip = make_clip(w, ["marcus", "priya"], scene_out(summary="Marcus and Priya argue about the plan"), 0, 0)
    apply_clip(w, clip)
    line = w.log[-1]
    assert line.kind == "clip" and line.clip == clip.id
    assert line.witnesses["marcus"] == "clear" and line.witnesses["priya"] == "clear"


def test_breaking_in_keeps_only_what_happened_before():
    w = world()
    beats = [
        Beat(at=3, character="marcus", says="So what's going on?", action="", move_to="", causes=["t1"]),
        Beat(at=12, character="marcus", says="You're leaving, aren't you.", action="", move_to="", causes=["t2"]),
    ]
    effects = [ClipEffect(id="t1", character="marcus", kind="thought", label="Curious", delta=2, minutes=10),
               ClipEffect(id="t2", character="marcus", kind="thought", label="Suspects you're leaving", delta=-8, minutes=60)]
    before = w.model_copy(deep=True)
    clip = make_clip(w, ["you", "marcus"], scene_out(effects=effects, beats=beats), 0, 0)
    w.clips.append(clip)
    apply_clip(w, clip)
    assert [t.label for t in w.char("marcus").thoughts][-2:] == ["Curious", "Suspects you're leaving"]
    cut = break_in(before, w, clip.id, 5, clip.beats)
    labels = [t.label for t in cut.char("marcus").thoughts]
    assert "Curious" in labels and "Suspects you're leaving" not in labels
    assert [l.text for l in cut.log if l.kind == "speech"] == ["So what's going on?"]
    assert cut.clips[-1].cut_at == 5 and cut.clock == before.clock + 5


# ---------------------------------------------------------------- turns

def test_turn_advances_clock_and_keeps_old_state():
    w = world()
    w2 = take_turn(w, MockDirector(), say("I'm leaving for a new job."))
    assert w.turn == 0 and w.clock == 0 and len(w.log) == 1
    assert w2.turn == 1 and w2.clock > 0 and w2.clips
    assert w2.char("marcus").hears == "clear"
    assert w2.char("marcus").mood() < w.char("marcus").mood()
    assert w2.pause_reason


def test_nobody_new_means_no_call():
    class Counting(MockDirector):
        calls = 0

        def scene(self, *a, **k):
            Counting.calls += 1
            return super().scene(*a, **k)

    w = world()
    w.char("marcus").pos, w.char("priya").pos = (24, 4), (25, 5)  # kitchen
    w.char("you").pos = (14, 21)  # outside: nobody sees or hears you
    take_turn(w, Counting(), say("Talking to myself."))
    assert Counting.calls == 0


def test_far_away_people_dont_react_to_words():
    w = world()
    w.char("priya").pos = (24, 7)  # kitchen
    w2 = take_turn(w, MockDirector(), say("I'm leaving for a new job."))
    assert w2.char("priya").hears == "none"
    assert w2.char("priya").mood() == w.char("priya").mood()


class _Inviter(MockDirector):
    def scene(self, w, members, detail, rng):
        if "marcus" not in members or "you" not in members:
            return super().scene(w, members, detail, rng)
        return scene_out(beats=[Beat(at=2, character="marcus", says="Yeah, fine.", action="", move_to="", causes=[])],
                         suggest_label="Go out to the bench with Marcus", suggest_move_to="bench", companions=["marcus"],
                         player_should_respond=True)


def test_words_suggest_a_move_and_companions_wait_then_come_along():
    w0 = world()
    w = take_turn(w0, _Inviter(), say("Want to smoke a cig?"))
    assert tuple(w.player().pos) == YOU  # you haven't moved
    assert w.suggestion.label == "Go out to the bench with Marcus" and w.suggestion.companions == ["marcus"]
    assert w.char("marcus").plan and tuple(w.char("marcus").pos) == MARCUS  # he waits for you
    w = take_turn(w, MockDirector(), PlayerAction(follow_suggestion=True))  # following is a turn of its own
    assert area_of(w.room, tuple(w.player().pos)) == "front sidewalk"
    assert area_of(w.room, tuple(w.char("marcus").pos)) == "front sidewalk" and w.char("marcus").plan is None


def test_player_moves_by_click_or_plan():
    w = take_turn(world(), MockDirector(), PlayerAction(walk_to=(7, 12)))
    assert tuple(w.player().pos) == (7, 12)
    coffee = plan("make a coffee and bring it to Priya", ("make a coffee", "coffee_machine", "", 3), ("bring it to Priya", "near:priya", "", 0.2))
    before = w.clock
    w = take_turn(w, MockDirector(), PlayerAction(plan=coffee))
    assert w.clock - before >= 180


def test_closing_the_door():
    close = plan("close the meeting room door", ("close the meeting room door", "", "meeting_door:closed", 0.1))
    w = take_turn(world(), MockDirector(), PlayerAction(plan=close))
    assert next(f for f in w.room.furniture if f.id == "meeting_door").state == "closed"
    assert area_of(w.room, tuple(w.player().pos)) in ("open office", "doorway", "hallway", "meeting room")  # walked to the door first


def test_every_step_happens_and_is_seen_from_where_you_were():
    w = server.load_scenario("roommates")
    w.char("jordan").pos = (24, 16)
    p = plan("close all the bedroom doors and go out to the patio",
             ("close your bedroom door", "", "door_you:closed", 0.05),
             ("close Sam's door", "", "door_sam:closed", 0.05),
             ("go out to the patio", "patio", "", 0))
    w2 = take_turn(w, MockDirector(), PlayerAction(plan=p))
    doors = {f.id: f.state for f in w2.room.furniture if f.kind == "door"}
    assert doors["door_you"] == doors["door_sam"] == "closed"
    assert area_of(w2.room, tuple(w2.player().pos)) == "patio"
    mine = next(c for c in w2.clips if c.id == "1.you")
    assert [b.action for b in mine.beats] == [s.text for s in p.steps]
    assert mine.beats[0].at < mine.beats[1].at < mine.beats[2].at
    lines = [l for l in w2.log if l.speaker == "you"]
    assert "sam" in lines[0].witnesses and "sam" not in lines[2].witnesses  # Sam saw the first door, not the patio


class _Stopper(MockDirector):
    """Whoever notices the player asks them something."""

    def scene(self, w, members, detail, rng):
        npc = next((m for m in members if not w.char(m).is_player), None)
        if npc and "you" in members:
            return scene_out(beats=[Beat(at=1, character=npc, says="Where are you going?", action="", move_to="", causes=[])],
                             player_should_respond=True)
        return super().scene(w, members, detail, rng)


def test_being_noticed_stops_your_action_and_you_can_continue():
    w = world()
    w.char("marcus").pos, w.char("priya").pos = (24, 4), (25, 5)  # both in the kitchen, out of sight
    w.char("you").pos = (6, 18)
    p = plan("get a coffee then go to the meeting room",
             ("walk to the kitchen", "kitchen", "", 0),
             ("make a coffee", "coffee_machine", "", 2),
             ("go to the meeting room", "meeting room", "", 0))
    w2 = take_turn(w, _Stopper(), PlayerAction(plan=p))
    assert area_of(w2.room, tuple(w2.player().pos)) == "kitchen"  # stopped where they saw you
    assert w2.pending_plan and len(w2.pending_plan["steps"]) == 2
    assert "Where are you going?" in [l.text for l in w2.log]
    w3 = take_turn(w2, MockDirector(), PlayerAction(continue_plan=True))
    assert area_of(w3.room, tuple(w3.player().pos)) == "meeting room" and not w3.pending_plan


def test_closing_a_door_you_stand_in_puts_you_on_the_far_side():
    w = server.load_scenario("roommates")
    p = plan("leave", ("open the front door", "", "door_front:open", 0.05), ("step out and close it behind you", "", "door_front:closed", 0.05))
    p.steps[1].through = True
    w2 = take_turn(w, MockDirector(), PlayerAction(plan=p))
    assert tuple(w2.player().pos) != (26, 8) and area_of(w2.room, tuple(w2.player().pos)) == "stairwell"
    assert not perceives(w2, tuple(w2.player().pos), tuple(w2.char("sam").pos))


def test_big_area_means_the_part_that_is_really_that_area():
    w = server.load_scenario("roommates")
    w.player().pos = (25, 8)  # in the kitchen next to the front door
    t = resolve(w, "lawn", "you")
    assert area_of(w.room, t) == "lawn"


def test_breaking_into_your_own_action():
    w = server.load_scenario("roommates")
    p = plan("close two doors", ("close your door", "", "door_you:closed", 0.5), ("close Sam's door", "", "door_sam:closed", 0.5))
    done = take_turn(w, MockDirector(), PlayerAction(plan=p))
    first = next(c for c in done.clips if c.id == "1.you").beats[0].at
    cut = break_in_action(w, done, first + 1)
    doors = {f.id: f.state for f in cut.room.furniture if f.kind == "door"}
    assert doors["door_you"] == "closed" and doors["door_sam"] == "open"


def test_mood_thoughts_fade_and_low_mood_walks_out():
    w = world()
    assert w.char("priya").mood() == 55 - 8 + 4
    w.char("priya").thoughts = [Thought(label="x", mood=-10, minutes_left=2)]
    tick(w, 121)
    assert w.char("priya").thoughts == []
    w.char("marcus").thoughts.append(Thought(label="Crushed", mood=-60, minutes_left=50))
    check_breaks(w)
    assert w.char("marcus").status == "left"
    w.clock = 60 * 60
    w.fired_events = ["slack_ping", "priya_coffee"]
    storyteller.maybe_fire(w, random.Random(0))
    assert "linkedin" in w.fired_events and not any("LinkedIn" in l.text for l in w.log)


def test_everything_on_the_map_has_a_menu():
    w = world()
    for x in range(w.room.width):
        for y in range(w.room.height):
            if (x, y) != tuple(w.player().pos):
                assert actions.menu(w, x, y), (x, y)
    assert "Have a smoke" in [m.label for m in actions.menu(w, 13, 20)]
    assert "Make a coffee for Priya" in [m.label for m in actions.menu(w, 21, 4)]


# ---------------------------------------------------------------- API

@pytest.fixture
def client(monkeypatch, tmp_path):
    monkeypatch.setattr(server, "director", MockDirector())
    monkeypatch.setattr(server, "backend", "mock")
    monkeypatch.setattr(server, "SAVE", tmp_path / "current.json")
    c = TestClient(server.app)
    c.post("/api/reset", json={})
    return c


def test_api_act_rewind_and_save(client, tmp_path):
    for body in [{"say": "Hi Priya, got a minute?"}, {}, {"walk_to": [12, 11]}]:
        r = client.post("/api/act", json=body).json()
    assert r["turns"] == 3 and r["reactor"] == "mock" and r["world"]["clock"] > 30
    loaded = server.Session.load()
    assert loaded.world.turn == 3 and loaded.snaps  # survives a restart
    r = client.post("/api/rewind", json={"turn": 1}).json()
    assert r["turns"] == 1 and r["world"]["turn"] == 1


def test_api_expand_and_break_in(client):
    r = client.post("/api/act", json={"say": "Marcus, I'm leaving for a new job.", "detail": False}).json()
    clip = r["world"]["clips"][0]
    assert clip["beats"] == []
    r = client.post("/api/expand", json={"clip": clip["id"]}).json()
    assert r["world"]["clips"][0]["beats"]
    r = client.post("/api/breakin", json={"clip": clip["id"], "at": 0}).json()
    assert r["turns"] == 1 and r["world"]["pause_reason"] == "You broke in."


def test_api_plan_and_menu(client):
    p = client.post("/api/plan", json={"text": "water the plant"}).json()
    assert p["feasible"] and p["summary"] == "water the plant" and p["steps"][0]["text"] == "water the plant"
    assert client.get("/api/menu", params={"x": 14, "y": 7}).json()[0]["label"] == "Walk over to Priya"


def test_every_door_can_be_reached_from_both_sides():
    from rehearsal.world_map import walkable
    for sid in [p.stem for p in server.SCENARIOS.glob("*.json")]:
        w = server.load_scenario(sid)
        for d in (f for f in w.room.furniture if f.kind == "door"):
            free = [t for t in ((d.x + 1, d.y), (d.x - 1, d.y), (d.x, d.y + 1), (d.x, d.y - 1)) if walkable(w.room, t)]
            assert len(free) >= 2, f"{sid}: {d.id} is blocked on one side"


def test_you_can_sit_on_a_sofa_next_to_someone():
    from rehearsal.world_map import seat_at
    w = server.load_scenario("party")
    couch = next(f for f in w.room.furniture if f.id == "sofa21")
    w.char("alex").pos = (couch.x + 2, couch.y)
    w.player().pos = (27, 18)
    p = plan("sit next to Alex on the couch", ("sit next to Alex on the couch", "at:sofa21", "", 0.1))
    w2 = take_turn(w, MockDirector(), PlayerAction(plan=p))
    me = tuple(w2.player().pos)
    assert seat_at(w2.room, me) and seat_at(w2.room, me).id == "sofa21"
    assert abs(me[0] - (couch.x + 2)) == 1
    from rehearsal.perception import perceive
    assert "sitting on the den couch" in perceive(w2, w2.char("alex"))


def test_planner_check_sends_you_to_the_person_not_another_sofa():
    from rehearsal.actions import check_plan
    w = server.load_scenario("party")
    w.char("alex").pos = (28, 18)
    w.player().pos = (27, 17)
    p = check_plan(w, plan("sit next to Alex on the couch", ("sit next to Alex on the couch", "big_sofa", "", 0.1)))
    assert p.steps[0].move_to == "near:alex"
    q = check_plan(w, plan("go out back with Theo", ("go out to the backyard with Theo", "backyard", "", 0)))
    assert q.steps[0].move_to == "backyard"


def test_repeated_thoughts_count_less_and_stack_to_three():
    from rehearsal.engine import add_thought
    c = world().char("marcus")
    c.thoughts = []
    add_thought(c, "Still making excuses", -6, 30)
    add_thought(c, "Another excuse", -6, 30, repeats="Still making excuses")
    add_thought(c, "Excuse dressed up as kindness", -6, 30, repeats="Another excuse")
    add_thought(c, "Yet another excuse", -6, 30, repeats="Still making excuses")
    add_thought(c, "Something else", -6, 30)
    moods = [t.mood for t in c.thoughts]
    assert len(c.thoughts) == 4 and "Still making excuses" not in [t.label for t in c.thoughts]
    assert moods[:3] == [-4, -3, -3]  # 6 * .75, 6 * .75^2, 6 * .75^2 (two left when the cap drops the oldest)
    assert moods[3] == -6


def test_characters_never_see_the_premise_or_title():
    from rehearsal.scenes import _blocks
    for sid in [p.stem for p in server.SCENARIOS.glob("*.json")]:
        w = server.load_scenario(sid)
        text = _blocks(w, [c.id for c in w.characters])
        assert w.premise not in text and w.title not in text and w.setting in text
