"""Offline tests: mock director only, no model calls."""
import json

import random

import pytest
from fastapi.testclient import TestClient

from rehearsal import actions, server, storyteller
from rehearsal.actions import ActionPlan, PlanStep, PlayerAction
from rehearsal.engine import (apply_clip, break_in, break_in_action, broke, check_breaks, make_clip, situations,
                              take_turn, tick)
from rehearsal.perception import as_witnessed, perceive, scenes, witnesses
from rehearsal.scenes import MockDirector, SceneOut
from rehearsal.state import Beat, ClipEffect, ClipEnd, Moment, Situation, Thought, World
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


def hold(w, c, *what):
    from rehearsal import things
    for t in things.held(w, c):
        things.gone(w, t)
    for x in what:
        things.make(w, c, x)


def scene_out(**kw):
    base = dict(summary="s", duration_seconds=20, moments=[Moment(at=5, text="m")], effects=[], ends=[], beats=[],
                player_should_respond=False, suggest_label="", suggest_move_to="", companions=[], drops_plan=[])
    return SceneOut(**(base | kw))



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
    assert p.thoughts[-1].mood == -20 and p.thoughts[-1].minutes_left == 24 * 60
    assert len(p.memories) == 1 and p.memories[0].delta == -20
    assert tuple(p.pos) == PRIYA and p.activity == "typing" and p.beliefs == ["b"]



def test_opinion_about_the_player_by_any_name_is_kept():
    """The model may call the player "player" or by name; the opinion is about "you"."""
    w = world()
    out = scene_out(effects=[
        ClipEffect(id="o1", character="priya", kind="opinion", label="called me out", delta=-5, about="player"),
        ClipEffect(id="o2", character="marcus", kind="opinion", label="backed me up", delta=4, about="Priya"),
    ])
    apply_clip(w, make_clip(w, ["you", "marcus", "priya"], out, 0, 0))
    assert [(m.about, m.delta) for m in w.char("priya").memories] == [("you", -5)]
    assert [(m.about, m.delta) for m in w.char("marcus").memories] == [("priya", 4)]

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


def test_a_walk_goes_on_the_line_that_follows_it():
    """The map plays each line after the walk before it."""
    w = world()
    m = w.char("marcus")
    start = tuple(m.pos)
    beats = [
        Beat(at=2, character="marcus", says="", action="", move_to="near:you", causes=[]),
        Beat(at=5, character="marcus", says="Got a minute?", action="", move_to="", causes=[]),
    ]
    clip = make_clip(w, ["you", "marcus"], scene_out(beats=beats), 0, 0)
    w.clips.append(clip)
    apply_clip(w, clip)
    line = next(l for l in w.log if l.text == "Got a minute?")
    assert line.walk and tuple(line.walk[0]) == start and tuple(line.walk[-1]) == tuple(m.pos) != start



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
    check_breaks(w, random.Random(0), 60)  # an hour at the bottom: an extreme break is all but certain
    assert w.char("marcus").breaking.tier == "extreme"
    broke(w, w.char("marcus"))
    assert w.char("marcus").status == "left" and w.char("marcus").breaking is None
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
    for sid in [p.stem for p in server.scenario_files()]:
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
    for sid in [p.stem for p in server.scenario_files()]:
        w = server.load_scenario(sid)
        text = _blocks(w, [c.id for c in w.characters])
        assert w.premise not in text and w.title not in text and w.setting in text



OFFICE_LAYOUT = {
    "rows": [
        {"height": 8, "rooms": [{"name": "open office", "width": 16, "floor": "carpet"},
                                {"name": "meeting room", "width": 6, "floor": "carpet"}]},
        {"height": 5, "rooms": [{"name": "kitchen", "width": 8, "floor": "tile"}, {"name": "hallway", "width": 14}]},
    ],
    "doors": [{"between": ["open office", "meeting room"], "id": "meeting_door", "state": "closed"},
              {"between": ["hallway", "sidewalk"], "id": "front_door"},
              {"between": ["kitchen", "hallway"], "id": "kitchen_door"}],
    "open_between": [["open office", "hallway"]],
    "outside": [{"side": "south", "name": "sidewalk", "depth": 3, "kind": "sidewalk"}],
    "furniture": [{"kind": "desk", "room": "open office", "place": "rows", "count": 8, "chairs": 1},
                  {"kind": "table", "room": "meeting room", "place": "center", "size": [3, 2], "chairs": 3},
                  {"kind": "counter", "room": "kitchen", "place": "north wall", "size": [5, 1], "landmark": "coffee_machine"}],
}


def test_every_scenario_map_passes_the_checks():
    from rehearsal.layout import resolve_scenario
    for path in server.scenario_files():
        _, problems = resolve_scenario(json.loads(path.read_text()))
        assert problems == [], f"{path.stem}: {problems}"


def test_a_layout_becomes_a_working_map():
    from rehearsal.layout import Layout, build, check_map
    room, warnings = build(Layout.model_validate(OFFICE_LAYOUT))
    assert warnings == [] and check_map(room) == []
    assert sum(f.kind == "desk" for f in room.furniture) == 9  # 8 desks and the meeting table
    assert {"meeting_door", "front_door", "kitchen_door"} <= {f.id for f in room.furniture if f.kind == "door"}
    assert area_of(room, tuple(room.spots["coffee_machine"])) == "kitchen"


def test_a_scenario_with_only_a_layout_loads_and_plays(tmp_path, monkeypatch):
    d = {"scenario_id": "office_test", "title": "t", "premise": "p", "setting": "an office", "player_goal": "g",
         "start_time": "10:00", "layout": OFFICE_LAYOUT, "events": [],
         "characters": [{"id": "you", "name": "You", "role": "you", "color": "#4f8cff", "is_player": True, "start": "hallway"},
                        {"id": "sam", "name": "Sam", "role": "boss", "color": "#e0884f", "start": "coffee_machine"}]}
    (tmp_path / "office_test.json").write_text(json.dumps(d))
    monkeypatch.setattr(server, "SCENARIOS", tmp_path)
    monkeypatch.setattr(server, "MINE", tmp_path / "mine")
    w = server.load_scenario("office_test")
    assert area_of(w.room, tuple(w.char("sam").pos)) == "kitchen"
    w2 = take_turn(w, MockDirector(), say("Morning, Sam."))
    assert w2.turn == 1


def test_the_checks_catch_a_blocked_door():
    from rehearsal.layout import Layout, build, check_map
    room, _ = build(Layout.model_validate(OFFICE_LAYOUT))
    door = next(f for f in room.furniture if f.id == "kitchen_door")
    from rehearsal.state import Furniture
    room.furniture.append(Furniture(id="box", kind="shelf", x=door.x - 1, y=door.y))
    assert any("kitchen_door" in p or "blocked" in p for p in check_map(room))



def test_edit_operations_check_their_input_and_undo():
    from rehearsal.builder import MOCK_LAYOUT, MOCK_PEOPLE
    from rehearsal.draft import Draft
    d = Draft()
    assert d.run("set_layout", MOCK_LAYOUT)[1]
    assert d.run("set_story", MOCK_PEOPLE["story"])[1]
    assert d.run("set_person", MOCK_PEOPLE["people"][0])[1]
    w, problems = d.world()
    assert problems == [] and {c.id for c in w.characters} == {"you", "sam"}
    before = d.data
    text, ok = d.run("add_door", {"between": ["kitchen", "street that isn't there"]})
    assert not ok and d.data == before  # a failed edit changes nothing
    desk = next(f for f in d.room().furniture if f.id == "sams_desk")
    assert d.run("change_furniture", {"id": "sams_desk", "tile": [desk.x + 1, desk.y - 1]})[1]
    d.undo()
    assert next(f for f in d.room().furniture if f.id == "sams_desk").x == desk.x
    assert "no person" in d.run("view_from", {"person": "nobody"})[0]
    assert "manager's office" in d.run("view_from", {"person": "sam"})[0]


def test_the_builder_offline_builds_and_saves_a_playable_scenario(client, tmp_path, monkeypatch):
    import time
    monkeypatch.setattr(server, "MINE", tmp_path)
    monkeypatch.setattr(server, "builder", None)
    monkeypatch.setattr(server, "DRAFT", tmp_path / "draft.json")
    client.post("/api/build/new", json={})
    client.post("/api/build/say", json={"text": "asking my manager for a raise"})
    for _ in range(100):
        s = client.get("/api/build").json()
        if not s["running"]:
            break
        time.sleep(0.02)
    assert s["world"] and s["problems"] == [] and s["steps"]
    p = client.post("/api/build/save").json()
    assert p["world"]["scenario_id"] == "asking_sam_for_a_raise" and (tmp_path / "asking_sam_for_a_raise.json").exists()
    assert any(c["id"] == "sam" for c in p["world"]["characters"])


def test_creative_mode_paints_any_shape():
    from rehearsal.draft import Draft
    from rehearsal.world_map import area_of, blocked, inside, path
    d = Draft()
    assert d.run("resize_map", {"east": 20, "south": 14})[1] is False  # no map yet
    d.data["room"] = {"width": 4, "height": 4, "tiles": ["...."] * 4, "furniture": [], "spots": {}}
    assert d.run("resize_map", {"east": 20, "south": 14})[1]
    assert d.room().width == 24 and d.room().height == 18
    assert d.run("draw_room", {"name": "living room", "rect": [2, 2, 10, 5]})[1]
    assert d.run("draw_room", {"name": "living room", "rect": [2, 7, 4, 4]})[1]
    assert d.run("draw_room", {"name": "kitchen", "rect": [7, 8, 5, 3], "floor": "tile"})[1]
    room = d.room()
    assert area_of(room, (3, 9)) == "living room" and area_of(room, (8, 9)) == "kitchen"
    assert (6, 9) in blocked(room) and (4, 7) not in blocked(room)  # a wall between them; the L has no inner wall
    assert d.run("add_door", {"between": ["living room", "kitchen"]})[1]
    assert d.run("add_door", {"between": ["living room", "lawn"], "id": "front_door", "state": "open"})[1]
    room = d.room()
    assert path(room, (3, 3), (9, 9)) and path(room, (9, 9), (20, 15))
    assert inside(room, (3, 3)) and not inside(room, (20, 15))
    assert d.run("paint", {"tiles": [[6, 8]], "wall": False, "area": "kitchen", "floor": "tile"})[1]
    assert (6, 8) not in blocked(d.room())
    assert d.run("paint", {"tiles": [[6, 8]], "wall": True})[1]
    assert (6, 8) in blocked(d.room())
    assert d.run("place_furniture", {"kind": "sofa", "tile": [3, 3], "landmark": "couch"})[1]
    assert not d.run("place_furniture", {"kind": "plant", "tile": [6, 9]})[1]  # a wall
    assert d.run("place_furniture", {"kind": "table", "room": "kitchen", "chairs": 2})[1]
    assert d.run("change_furniture", {"id": "sofa", "turn": True})[1]
    sofa = next(f for f in d.room().furniture if f.id == "sofa")
    assert (sofa.w, sofa.h) == (1, 3) and "couch" in d.room().spots
    assert d.run("change_furniture", {"id": "sofa", "remove": True})[1]
    assert "couch" not in d.room().spots
    assert d.run("change_area", {"name": "kitchen", "new_name": "galley"})[1]
    assert area_of(d.room(), (8, 9)) == "galley"
    assert d.run("resize_map", {"west": 3})[1]
    assert area_of(d.room(), (11, 9)) == "galley"
    n = len(d.undo_stack)
    d.undo()
    assert len(d.undo_stack) == n - 1 and area_of(d.room(), (8, 9)) == "galley"


def test_old_maps_and_layouts_turn_into_tiles():
    from rehearsal.draft import Draft
    from rehearsal.builder import MOCK_LAYOUT
    d = Draft({"title": "x", "layout": MOCK_LAYOUT, "characters": []})
    assert "layout" not in d.data and d.room().tiles
    w = world()  # an old scenario file: rooms as rectangles
    assert w.room.tiles and not any(f.kind == "wall" for f in w.room.furniture)
    assert {a.name: a.outside for a in w.room.areas}["street"] is True


def test_every_person_gets_a_face_that_stays_the_same():
    from rehearsal.looks import Looks, fill
    a, b = fill(None, "sam"), fill(None, "sam")
    assert a == b and a.hair and a.skin_hex.startswith("#")
    assert fill(None, "x").beard == ""  # no beard unless presentation is "masc"
    c = fill(Looks(hair="bun"), "sam")
    assert c.hair == "bun" and c.skin == a.skin and c.hair_color == a.hair_color
    for s in ["cafe", "party", "resignation", "roommates"]:
        w = server.load_scenario(s)
        assert all(ch.looks and ch.looks.hair for ch in w.characters)


def test_animals_never_speak_words():
    from rehearsal.looks import Looks, fill
    from rehearsal.scenes import _blocks
    w = world()
    m = w.char("marcus")
    m.looks = fill(Looks(species="dog", breed="golden retriever"), "marcus")
    assert m.is_animal and m.looks.hair_hex == "#d9a043" and m.looks.size == "large"
    assert "is an ANIMAL (golden retriever dog)" in _blocks(w, ["you", "marcus"])
    beats = [Beat(at=1, character="marcus", says="Woof! Woof!", action="", move_to="", causes=[]),
             Beat(at=2, character="marcus", says="I missed you", action="", move_to="", causes=[])]
    clip = make_clip(w, ["you", "marcus"], scene_out(beats=beats), 0, 0)
    apply_clip(w, clip)
    assert [l.text for l in w.log if l.kind == "speech" and l.speaker == "marcus"] == ["Woof! Woof!"]
    assert any(l.kind == "action" and "I missed you" in l.text for l in w.log)
    assert fill(Looks(species="axolotl"), "a").hair_hex.startswith("#")


def test_a_room_can_sit_in_the_middle_of_its_row_and_pieces_stay_on_their_wall():
    from rehearsal.layout import Layout, build, check_map
    L = Layout(rows=[{"height": 6, "rooms": [{"name": "living room", "width": 20}]},
                     {"height": 5, "rooms": [{"name": "kitchen", "width": 8, "gap_before": 6, "keep_width": True}]}],
               doors=[{"between": ["living room", "kitchen"]}, {"between": ["kitchen", "yard"], "id": "back_door"}],
               outside=[{"side": "south", "name": "yard", "depth": 3, "kind": "yard"}],
               furniture=[{"kind": "counter", "room": "kitchen", "place": "south wall", "id": "counter"}])
    room, warnings = build(L)
    k = next(a for a in room.areas if a.name == "kitchen")
    living = next(a for a in room.areas if a.name == "living room")
    assert k.x == living.x + 6 and k.w == 8
    c = next(f for f in room.furniture if f.id == "counter")
    assert c.y + c.h == k.y + k.h  # still on the south wall, moved along it past the back door
    assert not check_map(room) and not warnings
    from rehearsal.world_map import blocked
    west = (living.x + 1, k.y + 2)
    assert room.cell(west).area == "" and not room.cell(west).wall and west not in blocked(room)
    assert (k.x - 1, k.y + 2) in blocked(room)  # the kitchen still has its own wall


def test_starting_on_a_sofa_sits_on_it():
    """A start naming the sofa, or its landmark, puts people on the sofa."""
    from rehearsal.layout import start_tile
    from rehearsal.state import Furniture, Room
    room = Room(width=12, height=8, furniture=[], spots={})
    room.paint([(x, y) for x in range(12) for y in range(8)], floor="#c8a882", area="den")
    room.furniture.append(Furniture(id="couch", kind="sofa", x=4, y=3, w=3, h=1, landmark="couch"))
    room.spots["couch"] = [5, 4]
    taken: set = set()
    a = start_tile(room, "couch", taken); taken.add(a)
    b = start_tile(room, "couch", taken)
    assert a == (4, 3) and b == (5, 3)
    assert start_tile(room, "tile:6,3", set()) == (6, 3)


def test_a_library_character_fills_in_who_they_are_in_every_scenario():
    """Who someone is comes from their character file; their part in the scene stays with the scenario."""
    from rehearsal import library
    from rehearsal.scenes import _blocks
    library.save(library.Profile(id="mom", name="Linda", looks={"hair": "bun", "glasses": True},
                                 about="retired nurse, practical", voice="short sentences", traits=["warm"],
                                 relationships=[library.Relationship(who="you", text="her son")],
                                 memories=[library.PastMemory(date="2026-12-13", text="You said you're moving out.")]))
    d = json.loads((server.SCENARIOS / "roommates.json").read_text())
    sam = next(c for c in d["characters"] if c["id"] == "sam")
    sam["profile"] = "mom"
    w = server.World.model_validate(_scenario(d))
    c = w.char("sam")
    assert c.name == "Linda" and c.looks.hair == "bun" and c.looks.glasses
    assert c.traits[0] == "warm" and "proud" in c.traits  # lasting traits first, then the scene's own
    assert c.role == sam["role"] and c.private == sam["private"]  # the scene part is untouched
    prompt = _blocks(w, ["sam"])
    assert "retired nurse" in prompt and "short sentences" in prompt and "her son" in prompt and "moving out" in prompt
    # the scenario keeps its own copy
    library.delete("mom")
    assert server.World.model_validate(_scenario(d)).char("sam").name == "Sam"


def _scenario(d):
    from rehearsal.layout import resolve_scenario
    return resolve_scenario(d)[0]


def test_the_builder_saves_people_to_the_library_and_reuses_them(client, tmp_path, monkeypatch):
    import time
    from rehearsal import library
    from rehearsal.draft import Draft
    from rehearsal.builder import MOCK_LAYOUT, MOCK_PEOPLE
    d = Draft()
    d.run("set_layout", MOCK_LAYOUT)
    d.run("set_story", MOCK_PEOPLE["story"])
    d.run("set_person", MOCK_PEOPLE["people"][0])
    text, ok = d.run("save_to_library", {"person": "sam", "about": "your manager for six years", "voice": "dry"})
    assert ok and library.get("sam").about == "your manager for six years"
    assert next(c for c in d.data["characters"] if c["id"] == "sam")["profile"] == "sam"
    assert "LIBRARY" in d.run("look", {})[0] and "sam: Sam" in d.run("look", {})[0]
    d.run("change_person", {"id": "sam", "looks": {"glasses": True}})
    assert library.get("sam").looks["glasses"] is True
    monkeypatch.setattr(server, "MINE", tmp_path)
    monkeypatch.setattr(server, "builder", None)
    monkeypatch.setattr(server, "DRAFT", tmp_path / "draft.json")
    client.post("/api/build/new", json={})
    client.post("/api/build/say", json={"text": "asking my manager for a raise"})
    for _ in range(100):
        if not client.get("/api/build").json()["running"]:
            break
        time.sleep(0.02)
    client.post("/api/build/save")
    lib = client.get("/api/characters").json()
    assert lib and all(p["scenarios"] for p in lib if p["id"] != "sam")
    linked = lib[-1]["id"]
    assert client.put(f"/api/characters/{linked}", json={**lib[-1], "about": "new"}).json()["about"] == "new"
    assert client.delete(f"/api/characters/{linked}").json()["ok"]
    assert client.get(f"/api/characters/{linked}").status_code == 404


def test_the_characters_tab_api(client):
    """The form's field list follows the character model, new ids are free, and the face comes filled in."""
    fields = client.get("/api/characters/fields").json()
    by = {f["name"]: f for f in fields}
    assert by["about"]["ui"] == "long" and by["looks"]["ui"] == "face" and by["id"]["ui"] == "hidden"
    assert [s["name"] for s in by["relationships"]["fields"]] == ["who", "text"]
    a = client.post("/api/characters", json={"name": "Grandma"}).json()
    b = client.post("/api/characters", json={"name": "Grandma"}).json()
    assert (a["id"], b["id"]) == ("grandma", "grandma_2") and a["face"]["skin_hex"]
    r = client.put("/api/characters/grandma", json={**a, "hobbies": "bridge"}).json()
    assert r["hobbies"] == "bridge"
    from rehearsal import library
    assert "face" not in json.loads((library.DIR / "grandma.json").read_text())
    assert client.post("/api/characters/grandma/ask", json={"text": "make her deaf"}).status_code == 400


def test_schemas_sent_to_claude_drop_display_hints_but_keep_fields_named_label():
    from rehearsal import library
    from rehearsal.llm import strict_schema
    text = json.dumps(strict_schema(library.Edit))
    assert '"ui"' not in text and '"hint"' not in text
    from rehearsal.builder import StartThought
    assert "label" in strict_schema(StartThought)["properties"]


def test_ending_a_rehearsal_proposes_memories_and_keeps_the_ones_you_choose(client, tmp_path, monkeypatch):
    """Only people with a character file can keep memories; each remembers only what they heard."""
    from rehearsal import library
    library.save(library.Profile(id="sam_file", name="Sam"))
    d = json.loads((server.SCENARIOS / "roommates.json").read_text())
    next(c for c in d["characters"] if c["id"] == "sam")["profile"] = "sam_file"
    monkeypatch.setattr(server, "MINE", tmp_path)
    (tmp_path / "linked_test.json").write_text(json.dumps({**d, "scenario_id": "linked_test"}))
    from rehearsal.state import LogLine
    client.post("/api/reset", json={"scenario": "linked_test"})
    w = server.session.world
    sam = w.char("sam")
    w.log.append(LogLine(turn=1, time=w.clock, kind="speech", speaker="you", text="I'm moving out in March.",
                                witnesses={"sam": "clear"}))
    p = client.post("/api/memories/propose").json()
    assert [x["character"] for x in p["people"]] == ["sam"] and p["people"][0]["memories"]
    assert "March" in p["people"][0]["memories"][0]
    assert any(s["name"] == "Jordan" for s in p["skipped"])  # no character file
    r = client.post("/api/memories/keep", json={"items": [{"profile": "sam_file", "text": "You told me about March."},
                                                          {"profile": "sam_file", "text": "  "}]}).json()
    assert r["added"] == 1 and library.get("sam_file").memories[0].text == "You told me about March."
    from rehearsal.scenes import _blocks
    client.post("/api/reset", json={"scenario": "linked_test"})
    assert "You told me about March." in _blocks(server.session.world, ["sam"])


def test_memory_prompt_marks_their_own_lines_as_theirs():
    """'you' in a memory means the player, so a person's own lines can't be shown as 'You ...'."""
    from rehearsal.memories import _block
    from rehearsal.state import LogLine
    w = server.load_scenario("roommates")
    w.log.append(LogLine(turn=1, time=w.clock, kind="speech", speaker="sam", text="Made too much pasta.", witnesses={"sam": "clear"}))
    b = _block(w, w.char("sam"))
    assert 'Me (Sam): "Made too much pasta."' in b and 'You: "Made too much' not in b


def test_how_a_person_really_behaves_reaches_the_prompt_and_the_engine():
    """Sayings, habits and their day reach the scene prompt; a grudge-holder's bad memories last longer."""
    from rehearsal import library
    from rehearsal.engine import MEMORY_MINUTES, _apply_effect
    from rehearsal.scenes import _blocks
    from rehearsal.state import ClipEffect
    library.save(library.Profile(id="mom", name="Mom", voice="short, practical", sayings=["Did you eat?"],
                                 when_upset="goes quiet and starts cleaning", unsaid="that she's lonely",
                                 lets_go="holds on for years", habits=["waters the plants at six"]))
    d = json.loads((server.SCENARIOS / "roommates.json").read_text())
    sam = next(c for c in d["characters"] if c["id"] == "sam")
    sam.update(profile="mom", today="tired after a double shift")
    w = server.World.model_validate(_scenario(d))
    b = _blocks(w, ["sam"])
    for bit in ['"Did you eat?"', "goes quiet and starts cleaning", "never say out loud: that she's lonely",
                "waters the plants at six", "their day: tired after a double shift", "holds on for years"]:
        assert bit in b, bit
    assert b.index("(remember, Mom:") > b.index("waters the plants")  # the reminder comes after the log
    c = w.char("sam")
    _apply_effect(w, ClipEffect(id="o1", kind="opinion", character="sam", about="you", delta=-8, label="lied"))
    _apply_effect(w, ClipEffect(id="o2", kind="opinion", character="sam", about="you", delta=5, label="apologised"))
    hurt, warm = c.memories[-2], c.memories[-1]
    assert hurt.minutes_left == MEMORY_MINUTES * 30 and warm.minutes_left == MEMORY_MINUTES
    by = {f["name"]: f for f in library.fields()}
    assert by["lets_go"]["ui"] == "choice" and "holds on for years" in by["lets_go"]["options"]


def test_leak_check_rewrites_a_scene_once_when_someone_knows_too_much(monkeypatch):
    """A scene with a leak is written again once, with a note; with the setting off, there's no extra call."""
    from rehearsal import llm, scenes
    w = world()
    leaky = scene_out(beats=[Beat(at=1, character="marcus", says="So you're leaving for that new job?", action="", move_to="", causes=[], use="say")])
    clean = scene_out(beats=[Beat(at=1, character="marcus", says="Hey. What's up?", action="", move_to="", causes=[], use="say")])
    calls = []

    def fake(backend, system, prompt, schema, effort="low"):
        calls.append((schema.__name__, prompt))
        if schema is scenes.LeakOut:
            return scenes.LeakOut(leaks=[scenes.Leak(character="marcus", line="So you're leaving for that new job?",
                                                    why="nobody told him about the job")])
        return leaky if len([c for c in calls if c[0] == "SceneDraft"]) == 1 else clean

    monkeypatch.setattr(llm, "ask_json", fake)
    d = scenes.LLMDirector("api")
    import random as r
    said = lambda o: [b.says for b in o.beats]
    assert said(d.scene(w, ["you", "marcus"], True, r.Random(1))) == said(leaky) and len(calls) == 1  # off: no check
    calls.clear()
    d.leak_check = True
    out = d.scene(w, ["you", "marcus"], True, r.Random(1))
    assert said(out) == said(clean) and [c[0] for c in calls] == ["SceneDraft", "LeakOut", "SceneDraft"]
    assert "nobody told him about the job" in calls[2][1] and "Marcus's lines in the draft" in calls[1][1]
    assert d.leaks_fixed[0].character == "marcus"
    # saved with what Marcus was shown, so the cause can be found later
    saved = [json.loads(x) for f in scenes.LEAKS_DIR.glob("*.jsonl") for x in f.read_text().splitlines()]
    assert len(saved) == 1 and saved[0]["leaks"][0]["why"] == "nobody told him about the job"
    assert "ONLY MARCUS KNOWS" in saved[0]["blocks"]["marcus"] and saved[0]["still_there"] == []


def test_builder_reports_gaps_and_only_general_fixes():
    """A proposed fix needs two other uses, or it's refused."""
    from rehearsal import draft
    d = draft.Draft()
    base = {"asked": "let me mow the lawn", "blocked_by": "no way to change tiles as someone walks",
            "did_instead": "left the lawn as is", "severity": "blocked"}
    _, ok = d.run("report_gap", {**base, "fix": "add a mow_lawn effect"})
    assert not ok
    _, ok = d.run("report_gap", {**base, "fix": "a cover effect: walk every tile of an area, running effects on each",
                                 "other_uses": ["vacuuming a room", "raking leaves"]})
    assert ok
    _, ok = d.run("report_gap", base)  # no fix is fine
    assert ok
    lines = [json.loads(x) for x in (draft.GAPS_DIR / "gaps.jsonl").read_text().splitlines()]
    reported = [x for x in lines if x["kind"] == "reported"]
    assert len(reported) == 2 and reported[0]["other_uses"] == ["vacuuming a room", "raking leaves"] and reported[1]["fix"] == ""
    # the builder's failed calls are logged too; yours by hand aren't
    errors = [x for x in lines if x["kind"] == "tool error"]
    assert len(errors) == 1 and errors[0]["tool"] == "report_gap" and "two other" in errors[0]["error"]
    d.run("make_tile", {"name": "grass", "entry": {"color": "#00ff00"}}, who="you")
    assert len((draft.GAPS_DIR / "gaps.jsonl").read_text().splitlines()) == len(lines)


def test_catalog_drives_walking_sight_and_names():
    """Object kinds come from backend/catalog/base.json; a bad look is refused."""
    import pytest
    from rehearsal import catalog
    from rehearsal.catalog import Kind
    assert {"sofa", "door", "double door"} <= set(catalog.KINDS) and catalog.kind_of("Couch") == "sofa" and catalog.kind_of("rocket") == "rocket"
    assert "sofa" in catalog.BLOCKING and "sofa" in catalog.SEATS and "chair" not in catalog.BLOCKING
    assert "window" in catalog.SEE_THROUGH and "shelf" not in catalog.SEE_THROUGH
    Kind.model_validate({"look": [{"rect": [0, 0, "w-4", "floor(h/2)"], "fill": "#ffffff"}]})
    for bad in [{"rect": [0, 0, "w-4", "__import__('os')"], "fill": "#fff"},  # not a formula
                {"rect": [0, 0, "w", "h"]},  # no colour
                {"circle": [1, 2], "fill": "#fff"},  # wrong count
                {"rect": [0, 0, "w", "h"], "circle": [1, 2, 3], "fill": "#fff"}]:  # two shapes
        with pytest.raises(ValueError):
            Kind.model_validate({"look": [bad]})


def test_a_beat_that_names_a_use_walks_there_and_does_it():
    """A beat naming a use walks beside the object and does it; the menu lists the same uses."""
    from rehearsal import uses
    from rehearsal.actions import menu
    w = server.load_scenario("roommates")
    door = next(f for f in w.room.furniture if f.kind == "door")
    door.state = "closed"
    assert [u.label for u in uses.uses_of(door)] == ["Open {the}"]
    assert any(m.label.startswith("Open ") and m.plan.steps[0].use == f"{door.id}:Open {{the}}" for m in menu(w, door.x, door.y))
    sofa = next(f for f in w.room.furniture if f.kind == "sofa")
    beats = [Beat(at=1, character="sam", says="", action="gets up to open the door", move_to="", use=f"{door.id}:Open {{the}}", causes=[]),
             Beat(at=9, character="jordan", says="", action="flops onto the sofa", move_to="", use=f"{sofa.id}:Sit on {{the}}", causes=[])]
    clip = make_clip(w, ["you", "sam", "jordan"], scene_out(beats=beats), 0, 0)
    w.clips.append(clip)
    apply_clip(w, clip)
    sam, jordan = w.char("sam"), w.char("jordan")
    d = next(f for f in w.room.furniture if f.id == door.id)
    assert d.state == "open" and abs(sam.pos[0] - d.x) + abs(sam.pos[1] - d.y) == 1  # beside it, not in it
    assert sofa.x <= jordan.pos[0] < sofa.x + sofa.w and sofa.y <= jordan.pos[1] < sofa.y + sofa.h


def test_a_double_door_is_two_doorway_tiles_that_open_and_close_together():
    """A double door is two doorway tiles; closed, it blocks sight; its menu works from either tile."""
    from rehearsal import catalog
    from rehearsal.actions import menu
    from rehearsal.draft import Draft
    from rehearsal.world_map import _opaque, area_of, blocked, path
    d = Draft(json.loads((server.SCENARIOS / "roommates.json").read_text()))
    msg, ok = d.run("add_door", {"between": ["your room", "living room"], "kind": "double door"})
    assert ok, msg
    w, _ = d.world()
    dd = next(f for f in w.room.furniture if f.kind == "double door")
    assert (dd.w, dd.h) == (2, 1) and dd.state == "closed" and dd.id != "door_outside"
    tiles = catalog.tiles(dd)
    assert all(area_of(w.room, t) == "doorway" for t in tiles) and not tiles & blocked(w.room)
    assert tiles <= _opaque(w.room)  # closed: you can't see through it
    for t in tiles:
        assert any(m.label.startswith("Open ") for m in menu(w, *t))
    dd.state = "open"
    assert not tiles & _opaque(w.room)
    above, below = (dd.x, dd.y - 1), (dd.x + 1, dd.y + 1)
    assert set(path(w.room, above, below)) & tiles  # the short way is through it


def test_uses_change_state_and_what_people_hold():
    """State decides which uses show; uses put things in hands; a use needing something held drops it."""
    from rehearsal import uses
    from rehearsal.actions import menu
    from rehearsal.perception import perceive
    w = server.load_scenario("roommates")
    tv = next(f for f in w.room.furniture if f.kind == "tv")
    assert [u.label for u in uses.uses_of(tv)] == ["Turn the TV on"]
    clip = make_clip(w, ["you", "sam"], scene_out(beats=[
        Beat(at=1, character="sam", says="", action="turns the TV on", move_to="", use=f"{tv.id}:Turn the TV on", causes=[])]), 0, 0)
    w.clips.append(clip)
    apply_clip(w, clip)
    assert tv.state == "on" and [u.label for u in uses.uses_of(tv)] == ["Turn the TV off"]

    w = server.load_scenario("resignation")
    me, other = w.player(), next(c for c in w.characters if not c.is_player)
    coffee = next(f for f in w.room.furniture if f.id == "coffee")
    bin_ = next(f for f in w.room.furniture if f.id == "ashtray")
    assert not any(m.label.startswith("Throw away") for m in menu(w, bin_.x, bin_.y))  # empty hands
    assert uses.run(w, me, "coffee:Make yourself a coffee") and me.holding == ["a coffee"]
    r = f"coffee:Make a coffee for {{name}}@{other.id}"
    assert not uses.run(w, me, r + "#1") and uses.run(w, me, r + "#2") and other.holding == ["a coffee"]
    other.pos = list(me.pos)
    other.pos[0] += 1
    assert "holding a coffee" in perceive(w, other)
    labels = [m.label for m in menu(w, bin_.x, bin_.y)]
    assert "Throw away a coffee" in labels
    assert uses.run(w, me, "ashtray:Throw away {held}") and me.holding == []
    assert not uses.run(w, me, "ashtray:Throw away {held}")  # nothing left to throw away
    w2 = server.load_scenario("resignation")
    assert uses.find(w2, "coffee:Make a coffee for Marcus@marcus")  # the name filled in, as the model writes it


def test_a_use_with_two_walks_is_two_steps():
    """One menu step per walk; a beat naming the whole use walks both legs before its line shows."""
    from rehearsal.actions import menu
    w = server.load_scenario("resignation")
    coffee = next(f for f in w.room.furniture if f.id == "coffee")
    m = next(m for m in menu(w, coffee.x, coffee.y) if m.label == "Make a coffee for Marcus")
    assert [s.move_to.split(":")[0] for s in m.plan.steps] == ["tile", "near"]
    assert [s.use[-2:] for s in m.plan.steps] == ["#1", "#2"]
    priya, marcus = w.char("priya"), w.char("marcus")
    hold(w, marcus)
    clip = make_clip(w, ["you", "priya", "marcus"], scene_out(beats=[
        Beat(at=1, character="priya", says="Here, you look like you need it.", action="",
             move_to="", use="coffee:Make a coffee for {name}@marcus", causes=[])]), 0, 0)
    w.clips.append(clip)
    apply_clip(w, clip)
    line = next(l for l in w.log if l.speaker == "priya" and l.text.startswith("Here"))
    assert any(abs(x - coffee.x) + abs(y - coffee.y) <= 2 for x, y in line.walk)  # went by the counter
    assert abs(priya.pos[0] - marcus.pos[0]) + abs(priya.pos[1] - marcus.pos[1]) <= 2  # ended by Marcus
    assert marcus.holding == ["a coffee"]


def test_a_use_can_change_the_floor_under_you():
    """A `tile` effect changes the floor under the person, only from the kind it names, and it's saved."""
    from rehearsal import catalog, uses
    from rehearsal.catalog import Use, tile_kind
    w = server.load_scenario("roommates")
    me = w.player()
    outside = next((x, y) for y in range(w.room.height) for x in range(w.room.width)
                   if not w.room.cell((x, y)).area and (x, y) not in catalog.doorways(w.room))
    me.pos = outside
    assert tile_kind(w.room.cell(outside).floor) == "grass" and tile_kind("#c9a27a") == "wood"
    tree = next(f for f in w.room.furniture if f.kind == "tree")
    mow = Use(label="Mow here", effects=[{"tile": {"to": "cut grass", "only": "grass"}}])
    assert uses.apply(w, me, (tree, mow, ""))
    assert w.room.cell(outside).floor == "cut grass" and w.room.cell(outside).area == ""
    w2 = World.model_validate_json(w.model_dump_json())  # saved and loaded: still cut
    assert tile_kind(w2.room.cell(outside).floor) == "cut grass"
    sofa = next(f for f in w.room.furniture if f.kind == "sofa")
    me.pos = (sofa.x, sofa.y + 1)
    assert not uses.apply(w, me, (tree, mow, ""))  # indoors there's no grass to cut


MOWER = {
    "size": [1, 1], "color": "#b8423b", "solid": True, "see_through": True,
    "states": ["off", "running"], "default_state": "off",
    "uses": [{"label": "Mow the lawn", "say": "mow the lawn", "if_state": "off", "effects": [
        {"go": "here"}, {"take_along": True}, {"state": "running"},
        {"noise": {"sound": "a lawn mower roaring", "reach": 12}},
        {"cover": {"radius": 2, "minutes_per_tile": 0.1, "each_tile": [{"tile": {"to": "cut grass", "only": "grass"}}]}},
        {"state": "off"}, {"take_along": False}]}],
}


def test_mowing_walks_the_lawn_cuts_the_grass_and_pushes_the_mower(monkeypatch):
    """`cover` walks every free grass tile nearby; `take_along` pulls the mower one tile behind."""
    from rehearsal import catalog
    from rehearsal.state import Furniture
    from rehearsal.world_map import blocked
    monkeypatch.setitem(catalog.KINDS, "lawn mower", catalog.Kind.model_validate(MOWER))
    w = server.load_scenario("roommates")
    b = w.room.building
    spot = (b.x + 3, b.y + b.h + 3)  # out on the lawn, below the building
    assert not w.room.cell(spot).area and spot not in blocked(w.room)
    w.room.furniture.append(Furniture(id="mower", kind="lawn mower", x=spot[0], y=spot[1]))
    sam = w.char("sam")
    clip = make_clip(w, ["you", "sam"], scene_out(beats=[
        Beat(at=1, character="sam", says="Somebody had to do it.", action="", move_to="", use="mower:Mow the lawn", causes=[])]), 0, 0)
    w.clips.append(clip)
    apply_clip(w, clip)
    mower = next(f for f in w.room.furniture if f.id == "mower")
    cut = [(x, y) for y in range(w.room.height) for x in range(w.room.width) if w.room.cell((x, y)).floor == "cut grass"]
    assert len(cut) >= 12  # a 5x5 patch, less the map edge and a tree
    assert all(abs(x - sam.pos[0]) <= 4 and abs(y - sam.pos[1]) <= 4 for x, y in cut)
    assert mower.state == "off" and not mower.carried_by and (mower.x, mower.y) != spot  # pushed, then let go
    assert abs(mower.x - sam.pos[0]) + abs(mower.y - sam.pos[1]) == 1  # left right behind Sam
    line = next(l for l in w.log if l.speaker == "sam" and l.text.startswith("Somebody"))
    assert len(line.walk) >= 12 and set(cut) <= set(map(tuple, line.walk))  # the map plays every tile walked


def test_noise_is_heard_nearby_and_covers_talk(monkeypatch):
    """A use's noise is heard within reach; a noisy object (the TV on) makes talk near it carry less."""
    from rehearsal import catalog, uses
    from rehearsal.perception import perceive
    from rehearsal.state import Furniture
    from rehearsal.world_map import hearing
    monkeypatch.setitem(catalog.KINDS, "lawn mower", catalog.Kind.model_validate(MOWER))
    w = server.load_scenario("roommates")
    b = w.room.building
    w.room.furniture.append(Furniture(id="mower", kind="lawn mower", x=b.x + 3, y=b.y + b.h + 2))
    sam = w.char("sam")
    uses.run(w, sam, "mower:Mow the lawn")
    sound = next(l for l in w.log if l.text.startswith("Sound: a lawn mower"))
    assert "sam" in sound.witnesses

    w = server.load_scenario("roommates")
    tv = next(f for f in w.room.furniture if f.kind == "tv")
    me, sam = w.player(), w.char("sam")
    me.pos, sam.pos = (tv.x, tv.y + 1), (tv.x + 3, tv.y + 1)
    before = hearing(w, tuple(sam.pos), tuple(me.pos))
    assert "You can hear: no TV, music or other sound" in perceive(w, me)  # quiet is said, not left blank
    tv.state = "on"
    assert "You can hear: the TV playing" in perceive(w, me)
    after = hearing(w, tuple(sam.pos), tuple(me.pos))
    assert (before, after) == ("clear", "partial")


def test_the_workshop_makes_new_objects_and_floors():
    """New objects and floors save to catalog/mine/, reload after a restart, and a scenario keeps a copy."""
    from rehearsal import catalog
    from rehearsal.draft import Draft
    from rehearsal.layout import resolve_scenario
    from rehearsal.picture import object_png
    d = Draft(json.loads((server.SCENARIOS / "roommates.json").read_text()))
    assert "the name sofa is built in" in d.run("make_object", {"name": "sofa", "category": "furniture/seating", "entry": {"color": "#ffffff"}})[0]
    out, ok = d.run("show_entry", {"name": "toaster"})  # not made yet: an answer, not a failure for the gap log
    assert ok and out.endswith("Yours: none yet")
    bad = {**MOWER, "look": [{"rect": [0, 0, 4, 4], "fill": "#000000"}], "uses": [{**MOWER["uses"][0], "effects": [{"tile": {"to": "moss"}}]}]}
    msg, ok = d.run("make_object", {"name": "mossifier", "category": "tools/yard", "entry": bad})
    assert not ok and "make_tile" in msg and not list(catalog.MINE.glob("*.json"))
    msg, ok = d.run("make_object", {"name": "blob", "category": "other", "new_category": "test blobs", "entry": {"color": "#ffffff", "look": [{"rect": [0, 0, "w/0", 4], "fill": "#000000"}]}})
    assert not ok and "zero" in msg and "blob" not in catalog.KINDS
    assert d.run("make_tile", {"name": "Short Grass", "entry": {"color": "#7a9650", "stripe": "#889f5c"}})[1]
    mower = {**MOWER, "look": [{"rrect": [6, 10, "w-12", "h-18"], "r": 5, "fill": "#d23c32"}],
             "uses": [{**MOWER["uses"][0], "effects": [
                 {"go": "here"}, {"take_along": True},
                 {"cover": {"radius": 2, "each_tile": [{"tile": {"to": "short grass", "only": "grass"}}]}},
                 {"take_along": False}]}]}
    msg, ok = d.run("make_object", {"name": "Lawn Mower", "category": "tools/yard", "entry": mower})
    assert ok and "Mow the lawn" in msg, msg
    assert {p.name for p in catalog.MINE.glob("*.json")} == {"short_grass.json", "lawn_mower.json"}
    assert object_png("lawn mower")[:4] == b"\x89PNG" and "lawn mower" in catalog.BLOCKING
    assert catalog.LETTERS["lawn mower"] not in {v for n, v in catalog.LETTERS.items() if n != "lawn mower"}
    shown = json.loads(d.run("show_entry", {"name": "Lawn Mower"})[0])
    assert shown["uses"][0]["label"] == "Mow the lawn" and shown["solid"] is True
    b = d.room().building
    msg, ok = d.run("place_furniture", {"kind": "lawn mower", "tile": [b.x + 3, b.y + b.h + 2], "id": "mower"})
    assert ok, msg
    catalog.reload()
    assert "lawn mower" in catalog.KINDS and "short grass" in catalog.TILES
    saved = {**d.data, "catalog": catalog.entries_used(d.room())}
    assert set(saved["catalog"]["objects"]) == {"lawn mower"} and set(saved["catalog"]["tiles"]) == {"short grass"}
    for p in catalog.MINE.glob("*.json"):
        p.unlink()
    catalog.reload()
    assert "lawn mower" not in catalog.KINDS
    resolve_scenario(saved)
    assert "lawn mower" in catalog.KINDS and "short grass" in catalog.TILES


def test_saving_an_edited_built_in_scenario_keeps_both(client, tmp_path, monkeypatch):
    """Save and play on an edited built-in scenario saves <name>_mine; the original stays."""
    monkeypatch.setattr(server, "MINE", tmp_path)
    monkeypatch.setattr(server, "builder", None)
    monkeypatch.setattr(server, "DRAFT", tmp_path / "draft.json")
    client.post("/api/build/new", json={"scenario": "roommates"})
    b = client.get("/api/build").json()["world"]["room"]["building"]
    client.post("/api/build/tool", json={"name": "place_furniture", "args": {"kind": "bench", "tile": [b["x"] + 3, b["y"] + b["h"] + 2], "id": "newbench"}})
    p = client.post("/api/build/save").json()
    assert p["world"]["scenario_id"] == "roommates_mine" and (tmp_path / "roommates_mine.json").exists()
    assert any(f["id"] == "newbench" for f in p["world"]["room"]["furniture"])


def test_short_colours_are_spelled_out_so_both_drawings_agree():
    """#222 means #222222; anything that isn't a colour is refused."""
    from rehearsal import catalog
    k = catalog.Kind.model_validate({"color": "#ABC", "look": [{"rect": [0, 0, 4, 4], "fill": "#222", "stroke": "#f00"},
                                                               {"rect": [0, 0, 4, 4], "fill": "floor"}]})
    assert k.color == "#aabbcc" and k.look[0].fill == "#222222" and k.look[0].stroke == "#ff0000" and k.look[1].fill == "floor"
    for bad in ("red", "#12", "222222"):
        with pytest.raises(ValueError):
            catalog.Kind.model_validate({"look": [{"rect": [0, 0, 4, 4], "fill": bad}]})


def test_a_use_can_depend_on_whether_you_push_the_thing():
    """if_carried: "Push" only while you aren't pushing it, "Let go" only while you are."""
    from rehearsal import catalog, uses
    from rehearsal.state import Furniture
    cart = {"size": [1, 1], "solid": True, "uses": [
        {"label": "Push {the}", "if_carried": False, "effects": [{"go": "here"}, {"take_along": True}]},
        {"label": "Let go of {the}", "if_carried": True, "effects": [{"take_along": False}]}]}
    catalog.add_entries({"cart": cart})
    w = server.load_scenario("roommates")
    me, sam = w.player(), w.char("sam")
    f = Furniture(id="cart", kind="cart", x=1, y=1)
    w.room.furniture.append(f)
    assert [u.label for u in uses.uses_of(f, me)] == ["Push {the}"]
    uses.run(w, me, "cart:Push {the}")
    assert f.carried_by == me.id and [u.label for u in uses.uses_of(f, me)] == ["Let go of {the}"]
    assert [u.label for u in uses.uses_of(f, sam)] == ["Push {the}"]  # Sam isn't pushing it
    uses.run(w, me, "cart:Let go of {the}")
    assert not f.carried_by


def test_the_map_picture_draws_every_object():
    """A kind with states but one look (the TV) is still drawn."""
    import io
    from PIL import Image
    from rehearsal.picture import PX, png
    w = server.load_scenario("roommates")
    img = Image.open(io.BytesIO(png(w))).convert("RGB")
    for f in w.room.furniture:
        if f.kind in ("tv", "sofa", "desk"):
            px = [img.getpixel((x, y)) for x in range(f.x * PX, (f.x + f.w) * PX) for y in range(f.y * PX, (f.y + f.h) * PX)]
            assert len(set(px)) > 4, f.kind  # something drawn there, not one flat floor colour


def test_the_builder_cant_place_an_object_the_catalog_doesnt_have():
    """place_furniture refuses an unknown kind; one already on the map (an old save) is listed in look's problems."""
    from rehearsal import draft
    d = draft.Draft()
    d.data = json.loads(json.dumps(server.load_scenario("roommates").model_dump(mode="json")))
    out, ok = d.run("place_furniture", {"kind": "jacuzzi", "tile": [5, 5]})
    assert not ok and "no kind of object called jacuzzi" in out
    d.data["room"]["furniture"].append({"id": "jacuzzi", "kind": "jacuzzi", "x": 5, "y": 5})
    assert "isn't in the catalog" in d.run("look", {})[0]


def test_the_builder_shows_an_objects_menu(monkeypatch):
    """GET /api/build/menu: what right-clicking the object would offer in play, for the panel in the builder."""
    from fastapi.testclient import TestClient
    from rehearsal.draft import Draft
    b = server.get_builder()
    monkeypatch.setattr(b, "draft", Draft())
    b.draft.data = json.loads(json.dumps(server.load_scenario("roommates").model_dump(mode="json")))
    tv = next(f for f in b.draft.room().furniture if f.kind == "tv")
    labels = TestClient(server.app).get(f"/api/build/menu?id={tv.id}").json()
    assert "Turn the TV on" in labels, labels
    assert TestClient(server.app).get("/api/build/menu?id=nothing").json() == []


def test_the_builder_can_put_a_person_in_the_library_early(monkeypatch):
    """POST /api/build/to_library links a draft person to a new file; asking again changes nothing."""
    from fastapi.testclient import TestClient
    from rehearsal import library
    from rehearsal.draft import Draft
    b = server.get_builder()
    monkeypatch.setattr(b, "draft", Draft())
    b.draft.data = json.loads(json.dumps(server.load_scenario("roommates").model_dump(mode="json")))
    for c in b.draft.data["characters"]:
        c.pop("profile", None)
    c = TestClient(server.app)
    pid = c.post("/api/build/to_library", json={"id": "sam"}).json()["profile"]
    assert library.get(pid) and next(x for x in b.draft.data["characters"] if x["id"] == "sam")["profile"] == pid
    assert c.post("/api/build/to_library", json={"id": "sam"}).json()["profile"] == pid
    assert c.post("/api/build/to_library", json={"id": "you"}).status_code == 404


def test_a_state_can_end_by_itself():
    """after: a running dishwasher is clean 60 game minutes later, by itself; whoever can see it notices."""
    from rehearsal import catalog, engine, uses
    from rehearsal.state import Furniture
    catalog.add_entries({"dishwasher": {"size": [1, 1], "solid": True, "states": ["dirty", "running", "clean"],
        "state_rules": {"running": {"after": {"minutes": 60, "to": "clean", "say": "The dishwasher beeps: it's done."}}},
        "uses": [{"label": "Run {the}", "if_state": "dirty", "effects": [{"go": "here"}, {"state": "running"}]}]}})
    w = server.load_scenario("roommates")
    for c in w.npcs():
        c.routines = []  # only the dishwasher's line, please
    me = w.player()
    f = Furniture(id="dw", kind="dishwasher", x=me.pos[0] + 2, y=me.pos[1], state="dirty")
    w.room.furniture.append(f)
    uses.run(w, me, "dw:Run {the}")
    assert f.state == "running"
    started = w.clock
    w.clock += 30 * 60; engine.tick(w, 30 * 60)
    assert f.state == "running"
    w.clock += 45 * 60; engine.tick(w, 45 * 60)  # it ends inside this jump: logged at the minute it ended
    assert f.state == "clean"
    line = w.log[-1]
    assert line.text.startswith("The dishwasher beeps") and line.time == started + 3600 and me.id in line.witnesses
    with pytest.raises(ValueError):  # a state it moves to must be one of its states
        catalog.Kind.model_validate({"states": ["a"], "state_rules": {"a": {"after": {"minutes": 5, "to": "b"}}}})


def test_small_things_can_stand_on_a_table():
    """on_top kinds share a surface's tile and move with it; not on a sofa, half off a desk, or on another bowl."""
    from rehearsal import actions, catalog, draft
    from rehearsal.layout import ascii_map
    catalog.add_entries({"candy bowl": {"size": [1, 1], "on_top": True, "letter": "@",
        "look": [{"ellipse": ["T/2", "T/2", 30, 20], "fill": "#ffffff"}],
        "uses": [{"label": "Take a piece of fruit from {the}", "effects": [{"go": "here"}, {"hold": "an apple"}]}]}})
    d = draft.Draft()
    d.data = json.loads(json.dumps(server.load_scenario("roommates").model_dump(mode="json")))
    desk = next(f for f in d.room().furniture if f.kind == "desk")
    sofa = next(f for f in d.room().furniture if f.kind == "sofa")
    assert d.run("place_furniture", {"kind": "candy bowl", "tile": [desk.x, desk.y], "id": "bowl"})[1]
    assert not d.run("place_furniture", {"kind": "candy bowl", "tile": [desk.x, desk.y]})[1]  # one bowl there already
    assert not d.run("place_furniture", {"kind": "candy bowl", "tile": [sofa.x, sofa.y]})[1]  # a sofa isn't a surface
    assert not d.run("place_furniture", {"kind": "desk", "tile": [desk.x, desk.y]})[1]  # nor does a desk go on a desk
    with pytest.raises(ValueError):
        catalog.Kind.model_validate({"on_top": True, "solid": True})
    w, _ = d.world()
    assert ascii_map(w.room).splitlines()[desk.y][desk.x] == "@"
    assert actions.menu(w, desk.x, desk.y)[0].label == "Take a piece of fruit from the candy bowl"
    room = d.room()
    for x in range(1, room.width - 3):
        for y in range(1, room.height - 1):
            if d.run("change_furniture", {"id": desk.id, "tile": [x, y]})[1]:
                break
        else:
            continue
        break
    bowl = next(f for f in d.room().furniture if f.id == "bowl")
    moved = next(f for f in d.room().furniture if f.id == desk.id)
    assert (bowl.x, bowl.y) == (moved.x, moved.y) != (desk.x, desk.y)
    d.run("change_furniture", {"id": desk.id, "remove": True})
    assert not any(f.id == "bowl" for f in d.room().furniture)


def test_you_can_hand_over_what_you_hold():
    """A held thing's Give use walks you over and hands it over; the planner sees what everyone holds."""
    from rehearsal import actions, engine, things
    from rehearsal.actions import ActionPlan, PlanStep, PlayerAction
    w = server.load_scenario("roommates")
    me, sam = w.player(), w.char("sam")
    hold(w, me, "an apple")
    apple = things.held(w, me)[0]
    desc = actions.place_description(w)
    assert "holding an apple" in desc and f"{apple.id} (the apple, in the player's hands): " in desc
    step = PlanStep(text="give Sam the fruit", move_to="", door="", minutes=0.1, use=f"{apple.id}:Give {{the}} to {{name}}@sam")
    engine.apply_player(w, PlayerAction(plan=ActionPlan(summary="give Sam the apple", steps=[step], feasible=True, why_not="")))
    assert me.holding == [] and sam.holding == ["an apple"]

    step = PlanStep(text="wave at Sam", move_to="", door="", minutes=0.05, say="Thanks for dinner!")
    n = len(w.log)
    engine.apply_player(w, PlayerAction(plan=ActionPlan(summary="wave", steps=[step], feasible=True, why_not="")))
    said = [l for l in w.log[n:] if l.kind == "speech"]
    assert [l.text for l in said] == ["Thanks for dinner!"] and said[0].speaker == me.id and "sam" in said[0].witnesses
    beat = next(b for c in w.clips for b in c.beats if b.says == "Thanks for dinner!")
    clip = next(c for c in w.clips if beat in c.beats)
    assert clip.start + beat.at == said[0].time  # the beat and its log line agree on when it was said


def test_errands_run_by_themselves():
    """Errand steps run as game time passes, with no model call, each logged when it started."""
    from rehearsal import catalog, engine, errands
    from rehearsal.perception import perceive
    from rehearsal.state import Errand, ErrandStep, Furniture
    catalog.add_entries({"kettle": {"size": [1, 1], "solid": True, "states": ["cold", "boiling"],
        "state_rules": {"boiling": {"after": {"minutes": 3, "to": "cold"}}},
        "uses": [{"label": "Boil {the}", "if_state": "cold", "effects": [{"go": "here"}, {"state": "boiling"}]}]}})
    w = server.load_scenario("roommates")
    for c in w.npcs():
        c.routines = []
    me, sam = w.player(), w.char("sam")
    k = Furniture(id="kettle", kind="kettle", x=me.pos[0] + 2, y=me.pos[1], state="cold")
    w.room.furniture.append(k)
    t0 = w.clock
    errands.start(w, sam, Errand(goal="make tea", why="routine", steps=[
        ErrandStep(text="puts the kettle on", use="kettle:Boil {the}", minutes=4),
        ErrandStep(text="drinks the tea", minutes=10)]))
    n = len(w.log)
    w.clock += 60; tick(w, 60)
    assert k.state == "boiling" and errands.doing(sam) == "puts the kettle on"
    first = w.log[n]
    assert first.speaker == "sam" and first.text == "puts the kettle on." and first.time > t0  # after the walk
    assert first.walk and first.walk[-1] == tuple(sam.pos) and me.id in first.witnesses
    assert "in the middle of: make tea (now: puts the kettle on; then drinks the tea)" in perceive(w, sam)
    w.clock += 30 * 60; tick(w, 30 * 60)  # both steps end inside this jump
    assert [l.text for l in w.log[n:] if l.speaker == "sam"] == ["puts the kettle on.", "drinks the tea."]
    assert sam.errand is None and k.state == "cold"
    errands.start(w, sam, Errand(goal="read", steps=[ErrandStep(text="reads on the sofa", minutes=20)]))
    w.clock += 1; tick(w, 1)
    w = take_turn(w, MockDirector(), say("hi"))
    assert w.char("sam").errand.goal == "read" and errands.doing(w.char("sam")) == "reads on the sofa"


def test_idle_people_start_their_routines():
    """A due routine starts after a few idle minutes, repeats, keeps to its hours; a set-up starts on time."""
    from rehearsal import errands, draft
    from rehearsal.state import ErrandStep, Routine
    w = server.load_scenario("roommates")
    sam, jordan = w.char("sam"), w.char("jordan")
    for c in w.npcs():
        c.routines = []
    sam.routines = [Routine(what="stretch", every=20, steps=[ErrandStep(text="stretches", minutes=2)])]
    lim = errands.idle_minutes(w, sam)
    assert 3 <= lim <= 6
    w.clock += 60 * 60; tick(w, 60 * 60)  # an hour of waiting: first after the idle minutes, then every 20
    starts = [l.time for l in w.log if l.speaker == "sam" and l.text == "stretches."]
    assert starts[0] >= lim * 60
    assert len(starts) == 3 and starts[1] - starts[0] == 20 * 60
    w2 = server.load_scenario("roommates")
    for c in w2.npcs():
        c.routines = []
    h, m = (int(v) for v in w2.start_time.split(":"))
    later = f"{(h + (m + 30) // 60) % 24:02d}:{(m + 30) % 60:02d}"
    w2.char("jordan").routines = [Routine(what="water the plant", start=later, steps=[ErrandStep(text="waters the plant")])]
    w2.clock += 20 * 60; tick(w2, 20 * 60)
    assert not any(l.speaker == "jordan" for l in w2.log)
    w2.clock += 20 * 60; tick(w2, 20 * 60)
    assert [l.time for l in w2.log if l.speaker == "jordan"] == [30 * 60]
    w3 = server.load_scenario("roommates")
    for c in w3.npcs():
        c.routines = []
    w3.char("jordan").routines = [Routine(what="take out the trash", at=later, steps=[ErrandStep(text="takes out the trash")])]
    w3.clock += 31 * 60; tick(w3, 31 * 60)
    assert [l.time for l in w3.log if l.speaker == "jordan"] == [30 * 60]
    d = draft.Draft()
    d.data = json.loads(json.dumps(server.load_scenario("roommates").model_dump(mode="json")))
    assert d.run("change_person", {"id": "sam", "holding": ["a lighter"]})[1]
    assert d.world()[0].char("sam").holding == ["a lighter"] and "holding a lighter" in d.run("look", {})[0]
    assert d.run("change_person", {"id": "sam", "clear": ["holding"]})[1] and not d.world()[0].char("sam").holding


def test_an_errand_goes_back_for_what_it_needs():
    """An errand missing what it needs goes back for it, or gives up; a "low" routine runs only when upset."""
    from rehearsal import catalog, errands
    from rehearsal.state import Errand, ErrandStep, Furniture, Routine, Thought
    catalog.add_entries({"lighter": {"size": [1, 1], "on_top": True, "letter": "!"}})
    w = server.load_scenario("roommates")
    for c in w.npcs():
        c.routines = []
    sam = w.char("sam")
    counter = next(f for f in w.room.furniture if f.kind == "counter")
    w.room.furniture.append(Furniture(id="lighter1", kind="lighter", x=counter.x, y=counter.y))
    smoke = lambda: Errand(goal="have a smoke on the patio", needs=["a lighter"], steps=[
        ErrandStep(text="goes out to the patio", move_to="area:patio"),
        ErrandStep(text="smokes", minutes=8),
        ErrandStep(text="comes back in", move_to="at:" + counter.id)])
    errands.start(w, sam, smoke())
    w.clock += 30 * 60; tick(w, 30 * 60)
    did = [l.text for l in w.log if l.speaker == "sam"]
    assert did == ["goes out to the patio.", "realises they forgot a lighter and goes back for it.", "comes back.",
                   "smokes.", "comes back in."]
    assert errands.has(sam, "lighter") and not any(f.id == "lighter1" for f in w.room.furniture)
    hold(w, sam)
    errands.start(w, sam, smoke())
    w.clock += 10 * 60; tick(w, 10 * 60)
    assert w.log[-1].text == "gives up on have a smoke on the patio: no lighter." and sam.errand is None
    assert any("no lighter" in t.label for t in sam.thoughts)
    sam.routines = [Routine(what="stretch", every=5, steps=[ErrandStep(text="stretches", minutes=1)]),
                    Routine(what="clean when upset", mood="low", every=30, steps=[ErrandStep(text="wipes the counter hard", minutes=2)])]
    w.clock += 20 * 60; tick(w, 20 * 60)
    assert not any(l.text == "wipes the counter hard." for l in w.log)
    sam.thoughts.append(Thought(label="hurt", mood=-60, minutes_left=120))
    n = len(w.log)
    w.clock += 10 * 60; tick(w, 10 * 60)
    assert [l.text for l in w.log[n:] if l.speaker == "sam"][0] == "wipes the counter hard."


def test_scenes_start_and_stop_errands():
    """A scene can start or stop errands; a made-up step is gap-logged once; seeing an errand is news."""
    from rehearsal import draft, errands
    from rehearsal.perception import has_news
    from rehearsal.scenes import SceneErrand
    from rehearsal.state import Errand, ErrandStep
    w = server.load_scenario("roommates")
    for c in w.npcs():
        c.routines = []
    sam, jordan = w.char("sam"), w.char("jordan")
    counter = next(f for f in w.room.furniture if f.kind == "counter")
    errands.start(w, jordan, Errand(goal="play", steps=[ErrandStep(text="plays", minutes=30)]))
    out = scene_out(errands=[SceneErrand(character="sam", goal="get drinks", steps=[
        ErrandStep(text="gets two beers from the fridge", move_to="at:" + counter.id, minutes=1)])],
        drops_errand=["jordan"])
    clip = make_clip(w, ["you", "sam", "jordan"], out, 0, 0)
    w.clips.append(clip)
    apply_clip(w, clip)
    errands.from_scene(w, ["you", "sam", "jordan"], out, clip)
    assert jordan.errand is None and sam.errand.why == "scene"
    w.clock += 120; tick(w, 120)
    line = next(l for l in w.log if l.speaker == "sam")
    assert line.text == "gets two beers from the fridge." and line.time >= clip.start + 20 and line.errand == "get drinks"
    gaps = (draft.GAPS_DIR / "gaps.jsonl").read_text().splitlines()
    assert len(gaps) == 1 and json.loads(gaps[0])["kind"] == "made up"
    errands.from_scene(w, ["you", "sam"], out, clip)  # the same made-up step again: logged once
    assert len((draft.GAPS_DIR / "gaps.jsonl").read_text().splitlines()) == 1
    jordan.seen_upto = len(w.log)
    errands.start(w, sam, Errand(goal="knock", steps=[ErrandStep(text="knocks on Jordan's door", move_to="near:jordan")]))
    w.clock += 60; tick(w, 60)
    assert has_news(w, jordan)


def test_level_of_detail_who_gets_a_call():
    """Alone and away from you, someone gets a call for speech or an event, not for seeing an errand go by."""
    from rehearsal.engine import log
    from rehearsal.perception import worth_a_call
    w = server.load_scenario("roommates")
    jordan = w.char("jordan")
    jordan.seen_upto = len(w.log)
    assert not worth_a_call(w, ["jordan"])
    log(w, "action", "walks past.", "sam", about=["jordan"])
    w.log[-1].witnesses = {"jordan": "saw"}
    assert not worth_a_call(w, ["jordan"])  # alone, only saw an action
    assert worth_a_call(w, ["sam", "jordan"])  # two people meeting
    log(w, "speech", "Jordan? You in there?", "sam")
    w.log[-1].witnesses = {"jordan": "clear"}
    assert worth_a_call(w, ["jordan"])  # heard someone


def test_errands_happen_in_time_order_across_people():
    """One person's routine that comes due between another's errand steps is logged between them."""
    from rehearsal import errands
    from rehearsal.state import ErrandStep, Routine
    w = server.load_scenario("roommates")
    sam, jordan = w.char("sam"), w.char("jordan")
    for c in w.npcs():
        c.routines = []
    jordan.routines = [Routine(what="a", steps=[ErrandStep(text="a1", minutes=10), ErrandStep(text="a2", minutes=1)])]
    sam.routines = [Routine(what="b", steps=[ErrandStep(text="b1", minutes=1)])]
    w.clock += 40 * 60; tick(w, 40 * 60)
    times = [l.time for l in w.log if l.speaker in ("sam", "jordan")]
    assert times == sorted(times) and len(times) == 3


def test_finishing_something_empties_your_hands():
    """A condition can change bite by bite; "gone" takes the thing out of their hands."""
    from rehearsal import things
    from rehearsal.state import ThingCondition
    w = server.load_scenario("roommates")
    sam, me = w.char("sam"), w.player()
    hold(w, sam, "a piece of fruit")
    fruit = things.held(w, sam)[0].id
    out = scene_out(beats=[Beat(at=1, character="sam", says="", action="takes a bite", move_to="", door="",
                                conditions=[ThingCondition(thing=fruit, condition="half-eaten")], causes=[]),
                           Beat(at=5, character="sam", says="All gone.", action="finishes the fruit", move_to="",
                                door="", conditions=[ThingCondition(thing=fruit, condition="gone")], causes=[])])
    clip = make_clip(w, ["you", "sam"], out, 0, 0)
    apply_clip(w, clip, upto=2)  # a break-in after the first bite
    assert sam.holding == ["a piece of fruit (half-eaten)"]
    apply_clip(w, clip)
    assert sam.holding == []
    hold(w, me, "a coffee")
    cup = things.held(w, me)[0].id
    w = take_turn(w, MockDirector(), PlayerAction(plan=ActionPlan(summary="drink", feasible=True, why_not="", steps=[
        PlanStep(text="drink the coffee", move_to="", door="", minutes=1,
                 conditions=[ThingCondition(thing=cup, condition="gone")])])))
    assert w.player().holding == []


def test_things_in_hands_are_objects():
    """Held things are objects with their own uses; a third thing puts the oldest down; old saves convert."""
    from rehearsal import catalog, things, uses
    from rehearsal.actions import menu
    from rehearsal.state import Furniture, World
    catalog.add_entries({
        "apple": {"size": [1, 1], "on_top": True, "portable": True,
                  "uses": [{"label": "Eat {the}", "effects": [{"becomes": "apple core"}]}]},
        "apple core": {"size": [1, 1], "on_top": True, "portable": True}})
    w = server.load_scenario("roommates")
    for c in w.npcs():
        c.routines = []
    me, sam = w.player(), w.char("sam")
    desk = next(f for f in w.room.furniture if f.kind == "desk")
    w.room.furniture.append(Furniture(id="desk_apple", kind="apple", x=desk.x, y=desk.y))
    labels = [m.label for m in menu(w, desk.x, desk.y)]
    assert "Take the apple" in labels and "Eat the apple" in labels  # (a use of the apple, there on the desk)
    uses.run(w, me, "desk_apple:Take {the}")
    assert me.holding == ["an apple"] and not any(f.id == "desk_apple" for f in w.room.furniture)
    assert not uses.uses_of(things.find(w, "desk_apple"), sam)  # it's in your hands, not Sam's
    mine = [m.label for m in menu(w, *me.pos)]
    assert {"Eat the apple", "Put the apple down", "Give the apple to Sam", "Throw the apple away"} <= set(mine)
    things.set_condition(w, things.find(w, "desk_apple"), "half-eaten")
    assert me.holding == ["an apple (half-eaten)"]
    uses.run(w, me, "desk_apple:Eat {the}")
    assert me.holding == ["an apple core"]
    core = things.held(w, me)[0]
    uses.run(w, me, f"{core.id}:Put {{the}} down")
    assert not me.holding and core in w.room.furniture and max(abs(core.x - me.pos[0]), abs(core.y - me.pos[1])) <= 1
    for x in ("a mug", "a book", "a phone"):
        things.make(w, me, x)
    assert me.holding == ["a book", "a phone"] and any(f.label == "mug" for f in w.room.furniture)
    d = w.model_dump()
    d["things"] = []
    d["characters"][0]["holding"] = ["a coffee"]
    w2 = World.model_validate(d)
    assert [t.label for t in w2.things if t.held_by == w2.characters[0].id] == ["coffee"]


def test_a_fruit_bowl_holds_real_fruit():
    """A new fruit bowl holds 7 real fruit; the menu offers one of each kind still inside."""
    from rehearsal import things, uses
    from rehearsal.actions import menu
    from rehearsal.state import Furniture, World
    w = server.load_scenario("roommates")
    me = w.player()
    desk = next(f for f in w.room.furniture if f.kind == "desk")
    w.room.furniture.append(Furniture(id="bowl", kind="fruit bowl", x=desk.x, y=desk.y))
    w.room.furniture.append(Furniture(id="bin1", kind="bin", x=me.pos[0], y=me.pos[1] + 1))
    w = World.model_validate(w.model_dump())  # as when a scenario loads
    me, bowl = w.player(), things.find(w, "bowl")
    assert things.contents(w, bowl) == "3 apples, 2 oranges, 2 bananas"
    assert "bowl (the fruit bowl, 3 apples, 2 oranges, 2 bananas)" in uses.listing(w, [bowl])
    for _ in range(3):
        uses.run(w, me, "bowl:Take an apple from {the}")
        held = things.held(w, me)
        if len(held) == 2:  # both hands full: eat one, bin the core
            uses.run(w, me, f"{held[0].id}:Eat {{the}}")
            uses.run(w, me, f"{held[0].id}:Throw {{the}} away")
    labels = [m.label for m in menu(w, bowl.x, bowl.y)]
    assert "Take an orange from the fruit bowl" in labels and "Take an apple from the fruit bowl" not in labels
    assert things.contents(w, bowl) == "2 oranges, 2 bananas"
    assert [t.kind for t in w.things if t.inside == "bin1"] == ["apple core", "apple core"]
    w2 = World.model_validate(w.model_dump())  # loading again doesn't refill it
    assert things.contents(w2, things.find(w2, "bowl")) == "2 oranges, 2 bananas"


def test_the_builder_makes_containers_and_what_goes_in_them():
    """make_object takes portable and contains; a container's kinds must exist first; look lists contents."""
    from rehearsal import draft
    d = draft.Draft()
    d.data = json.loads(json.dumps(server.load_scenario("roommates").model_dump(mode="json")))
    box = {"size": [1, 1], "on_top": True, "contains": {"chocolate": 6}, "look": [{"rect": [8, 14, 32, 20], "fill": "#6b3e26"}]}
    msg, ok = d.run("make_object", {"name": "chocolate box", "category": "containers", "entry": box})[:2]
    assert not ok and "make what goes in it first (chocolate)" in msg
    assert d.run("make_object", {"name": "chocolate", "category": "food/snacks", "entry": {"size": [1, 1], "on_top": True, "portable": True,
        "uses": [{"label": "Eat {the}", "effects": [{"finish": ""}]}], "look": [{"circle": [24, 24, 5], "fill": "#4a2c1a"}]}})[1]
    assert d.run("make_object", {"name": "chocolate box", "category": "containers", "entry": box})[1]
    desk = next(f for f in d.room().furniture if f.kind == "desk")
    assert d.run("place_furniture", {"kind": "chocolate box", "tile": [desk.x, desk.y], "id": "choc"})[1]
    assert "choc: chocolate box at" in d.run("look", {})[0] and "holding 6 chocolates" in d.run("look", {})[0]


def test_what_people_do_in_a_scene_is_planned_like_the_players_do(monkeypatch):
    """Scene actions go through the player's planner, in one call; an unplannable beat keeps only its line."""
    from rehearsal import actions, scenes, things
    from rehearsal.actions import ActionPlan
    w = server.load_scenario("roommates")
    sam = w.char("sam")
    hold(w, sam, "an apple")
    apple = things.held(w, sam)[0]
    draft = scenes.SceneDraft(**scene_out().model_dump(exclude={"beats", "errands"}), beats=[
        scenes.DraftBeat(at=1, character="sam", says="Done.", action="finishes his apple", causes=[]),
        scenes.DraftBeat(at=3, character="sam", says="", action="juggles three knives", causes=[]),
        scenes.DraftBeat(at=5, character="sam", says="Anyway.", action="", causes=[])],
        errands=[scenes.DraftErrand(character="sam", goal="go wash up in the bathroom")])
    asked = []

    def fake_plan_all(backend, w_, asks):
        asked.append([(a.item, a.who, a.words) for a in asks])
        return {"beat 1": ActionPlan(summary="", feasible=True, why_not="", steps=[_step("eat the apple", f"{apple.id}:Eat {{the}}")]),
                "beat 2": ActionPlan(summary="", feasible=False, why_not="no use juggles knives", steps=[]),
                "errand 1": ActionPlan(summary="", feasible=True, why_not="", steps=[_step("go to the bathroom", "go")])}
    monkeypatch.setattr(actions, "plan_all", fake_plan_all)
    out = scenes.carry_out("cli", w, draft)
    assert asked == [[("beat 1", "sam", "finishes his apple"), ("beat 2", "sam", "juggles three knives"),
                      ("errand 1", "sam", "go wash up in the bathroom")]]  # one call; the line-only beat isn't asked
    assert out.beats[0].use == f"{apple.id}:Eat {{the}}" and out.beats[0].says == "Done."
    assert out.beats[1].problem and out.beats[2].use == "say"
    assert out.errands[0].steps[0].use == "go"
    apply_clip(w, make_clip(w, ["you", "sam"], out, 0, 0))
    assert sam.holding == ["an apple core"]  # eaten: the planner's use did it
    assert not any("juggles" in l.text for l in w.log)  # refused: only words, and there were none


def test_the_planners_answer_is_checked_for_every_item():
    """Every item planned once, every step one use that exists; problems name the item and step."""
    from rehearsal import actions
    from rehearsal.actions import Ask, ItemPlan, Plans
    w = server.load_scenario("thanksgiving")
    asks = [Ask(item="beat 1", who="leo", words="grabs a beer"), Ask(item="errand 1", who="mom", words="check the oven")]
    answer = Plans(plans=[ItemPlan(item="beat 1", summary="", feasible=True, why_not="", steps=[_step("grab a beer")]),
                          ItemPlan(item="beat 9", summary="", feasible=True, why_not="", steps=[])])
    probs = [x for *_, x in actions.plan_problems(w, asks, answer)]
    assert any('"beat 1" step 1' in x and "names no use" in x for x in probs)
    assert any('no item "beat 9"' in x for x in probs) and any('"errand 1" has no plan' in x for x in probs)


def test_a_thing_someone_brings_out_appears_in_their_hands(monkeypatch):
    """Leo whips out a dinner roll nothing on the map was (brings_out); eating it later takes it away."""
    from rehearsal import llm, scenes, things
    from rehearsal.state import BringOut, ThingCondition
    w = server.load_scenario("thanksgiving")
    leo = w.char("leo")
    out = scene_out(beats=[Beat(at=1, character="leo", says="", action="whips a dinner roll behind his back", move_to="",
                                door="", causes=[], use="act",
                                brings_out=[BringOut(what="a dinner roll", from_where="the bread basket")])])
    apply_clip(w, make_clip(w, ["you", "leo"], out, 0, 0))
    roll = things.find_held(w, leo, "dinner roll")
    assert roll and leo.holding
    eat = scene_out(beats=[Beat(at=1, character="leo", says="", action="stuffs the rest in his mouth", move_to="", door="",
                                causes=[], conditions=[ThingCondition(thing=roll.id, condition="gone")])])
    apply_clip(w, make_clip(w, ["you", "leo"], eat, 0, 0))
    assert not things.held(w, leo)

def two_floors():
    """A ground floor (living room) and an upstairs (bedroom) drawn beside it, joined by stairs."""
    from rehearsal.state import Area, Cell, Character, Floor, Furniture, Room, World
    rows = []
    for y in range(8):
        row = ""
        for x in range(20):
            inner_g = 1 <= x <= 7 and 1 <= y <= 6
            inner_u = 11 <= x <= 17 and 1 <= y <= 6
            edge_g = 0 <= x <= 8 and 0 <= y <= 7 and not inner_g
            edge_u = 10 <= x <= 18 and 0 <= y <= 7 and not inner_u
            row += "L" if inner_g else "B" if inner_u else "#" if (edge_g or edge_u) else "."
        rows.append(row)
    room = Room(width=20, height=8, tiles=rows,
                key={"L": Cell(area="living room", floor="#c9a27a"), "B": Cell(area="bedroom", floor="#9aa3b5"),
                     "#": Cell(wall=True)},
                areas=[Area(name="living room", x=1, y=1, w=7, h=6), Area(name="bedroom", x=11, y=1, w=7, h=6)],
                furniture=[Furniture(id="stairs_down", kind="stairs", x=7, y=1, h=2, link="stairs_up"),
                           Furniture(id="stairs_up", kind="stairs", x=17, y=1, h=2, link="stairs_down"),
                           Furniture(id="bed", kind="bed", x=12, y=4, w=2, h=2)],
                spots={"sofa": (2, 5), "bed": (12, 3)},
                floors=[Floor(name="upstairs", level=1, x=10, y=0, w=10, h=8, over=(0, 0))])
    people = [Character(id="you", name="You", role="player", color="#4f8fe0", is_player=True, pos=(2, 5)),
              Character(id="kid", name="Kid", role="kid", color="#e0884f", pos=(12, 6))]
    return World(scenario_id="t", title="t", premise="", setting="", player_goal="", room=room, characters=people,
                 start_time="18:00")


def test_two_floors_stairs_sight_and_hearing():
    """Stairs join floors; nobody sees through a floor; talk through it is fragments at best, from close by."""
    from rehearsal import world_map
    from rehearsal.perception import perceive
    w = two_floors()
    r = w.room
    route = world_map.path(r, (2, 5), (12, 3))
    assert route and (7, 1) in route and (17, 1) in route  # up the stairs
    assert route.index((17, 1)) == route.index((7, 1)) + 1  # straight from the bottom step to the top one
    assert not world_map.walkable(r, (19, 3)) and world_map.walkable(r, (9, 3)) and r.level((12, 3)) == 1 and r.on_plan((12, 3)) == (2, 3)
    assert not world_map.sees(r, (2, 5), (12, 5))  # the bedroom is right above, but there's a floor between
    assert world_map.hearing(w, (2, 6), (12, 6)) == "partial"  # right below: fragments
    assert world_map.hearing(w, (7, 6), (11, 1)) == "none"  # far across and through the floor
    assert "Where: in the bedroom (upstairs)" in perceive(w, w.char("kid"))
    assert "You can see: nobody" in perceive(w, w.char("kid"))


def test_the_builder_adds_floors_and_stairs():
    """add_floor reserves a block beside the map; add_stairs puts joined stairs at the same spot on both floors."""
    from rehearsal import draft, world_map
    d = draft.Draft()
    d.data = json.loads(json.dumps(server.load_scenario("roommates").model_dump(mode="json")))
    room = d.room()
    b = room.building
    msg, ok = d.run("add_floor", {"name": "upstairs", "level": 1})[:2]
    assert ok, msg
    up = d.room().floors[0]
    assert (up.w, up.h, up.over) == (b.w, b.h, (b.x, b.y)) and up.x >= room.width
    assert d.room().building == room.building  # the frame stays on the ground floor
    msg, ok = d.run("draw_room", {"name": "attic bedroom", "rect": [up.x + 1, up.y + 1, 8, 5]})[:2]
    assert ok, msg
    r0 = d.room()
    ground = next(t for t in r0.area_tiles("living room") if t[0] - b.x + up.x in range(up.x + 2, up.x + 8)
                  and t[1] in range(up.y + 1, up.y + 4) and all(world_map.walkable(r0, (t[0], t[1] + i)) for i in range(2)))
    msg, ok = d.run("add_stairs", {"at": list(ground), "to": "upstairs"})[:2]
    assert ok, msg
    r = d.room()
    top = next(f for f in r.furniture if f.kind == "stairs" and r.floor_at((f.x, f.y)))
    assert r.on_plan((top.x, top.y)) == ground  # right above
    assert world_map.path(r, ground, (top.x + 1, top.y + 1))
    look = d.run("look", {})[0]
    assert "FLOORS" in look and "upstairs (level 1)" in look and "goes to" in look and "Map problems" not in look


def test_nobody_mixes_up_their_own_lines_with_the_players():
    """The player is 'the player' and a person's own lines are '<name> (you)'; leaving on an errand is seen."""
    from rehearsal import errands, perception
    from rehearsal.engine import log as engine_log
    from rehearsal.state import Errand, ErrandStep
    w = server.load_scenario("thanksgiving")
    for c in w.npcs():
        c.routines = []
    leo, me = w.char("leo"), w.player()
    me.pos = (leo.pos[0] + 1, leo.pos[1])
    mine = engine_log(w, "speech", "hey", "you")
    leo.errand = Errand(goal="sneak a snack", steps=[ErrandStep(text="wanders into the kitchen", move_to="at:counter17")],
                        until=w.clock)
    w.clock += 60
    errands.run(w)
    went = next(l for l in w.log if l.errand == "sneak a snack")
    assert went.witnesses.get("you") == "saw"  # you saw him leave your room
    seen_by_leo = [perception.as_witnessed(w, l, "leo") for l in (mine, went)]
    assert seen_by_leo[0].endswith('the player: "hey"') and "Leo (you) wanders" in seen_by_leo[1]
    assert "You (the player)" in perception.as_witnessed(w, mine, "you")


def test_things_brought_out_get_drawn_in_the_background(monkeypatch):
    """An undrawable held thing gets a model-drawn catalog entry, with one retry; the mock backend draws nothing."""
    from rehearsal import catalog, drawer, llm, things
    w = server.load_scenario("thanksgiving")
    leo = w.char("leo")
    things.make(w, leo, "a dinner roll")
    try:
        _draw_a_roll(monkeypatch, w, leo)
    finally:
        catalog.KINDS.pop("dinner roll", None)


def _draw_a_roll(monkeypatch, w, leo):
    from rehearsal import catalog, drawer, llm, things
    assert drawer.unknown(w) == ["dinner roll"]
    drawer.queue(w, "mock")
    assert "dinner roll" not in catalog.KINDS  # offline: stays a lump
    prompts = []
    good = {"category": "food/baked", "color": "#d9a95b", "portable": True, "look": [{"ellipse": ["T/2", "T/2", 22, 16], "fill": "#d9a95b"}],
            "uses": [{"label": "Eat", "say": "eat the roll", "effects": [{"finish": ""}]}]}

    def fake(backend, system, prompt, model, effort="low"):
        prompts.append(prompt)
        if len(prompts) == 1:
            return drawer.Drawn(entry='{"look": [{"line": [0, 0, 1]}]}')  # can't be drawn
        return drawer.Drawn(entry=json.dumps({"dinner roll": good}))  # wrapped in its name, as the model does
    monkeypatch.setattr(llm, "ask_json", fake)
    assert drawer.draw("cli", "dinner roll")
    assert len(prompts) == 2 and "last try failed" in prompts[1] and "make_object" not in prompts[0]
    assert catalog.KINDS["dinner roll"].made_in_play and (catalog.MINE / "dinner_roll.json").exists()
    drawer.settle(w)
    roll = things.held(w, leo)[0]
    assert roll.kind == "dinner roll" and drawer.unknown(w) == []


def test_a_thing_that_is_already_in_the_catalog_is_not_drawn_again(monkeypatch):
    """A thing the model says is a catalog kind becomes that kind's alias, with no new entry."""
    from rehearsal import catalog, drawer, llm, things
    old = catalog.KINDS["beer"]
    seen = []
    monkeypatch.setattr(llm, "ask_json", lambda b, system, p, m, effort="low": seen.append(system) or drawer.Drawn(same_as="beer"))
    from rehearsal import pick
    monkeypatch.setattr(pick, "pick", lambda q, words, options, backend=None: "beer" if "beer" in options and words == "a cold beer" else "")
    w = server.load_scenario("thanksgiving")
    assert things.kind_for("a cold beer") == ("beer", "cold beer")  # the small model says it's a beer: no drawing
    assert things.kind_for("beer") == ("beer", "")  # a kind's own name needs no model
    things.make(w, w.char("leo"), "a brewski")
    try:
        assert drawer.unknown(w) == ["brewski"] and drawer.draw("cli", "brewski")
        assert "beer" in seen[0].split("CARRIED THINGS IN THE CATALOG:")[1]
        drawer.settle(w)
        assert things.held(w, w.char("leo"))[0].kind == "beer" and "brewski" not in catalog.KINDS
        catalog.reload()  # a restart keeps it
        assert "brewski" in catalog.KINDS["beer"].aliases
    finally:
        catalog.KINDS["beer"] = old


def test_every_kind_has_a_category_and_other_is_logged():
    """A new entry must name a real category; "other" goes in the gap log; a lost category loads as "other"."""
    from rehearsal import catalog, draft
    assert all(k.category in catalog.CATEGORIES for k in catalog.CATALOG.objects.values())
    assert catalog.CATALOG.objects["apple"].category == "consumable/food/fruit" and "other" in catalog.CATEGORIES
    with pytest.raises(ValueError, match="no category"):
        catalog.check_entry("croissant", kind={"category": "pastry", "look": [{"rect": [0, 0, 4, 4], "fill": "#000000"}]})
    try:
        look = {"look": [{"circle": ["T/2", "T/2", 6], "fill": "#888888"}]}
        with pytest.raises(ValueError, match="give it a home category"):
            catalog.check_entry("gizmo", kind=look)
        with pytest.raises(ValueError, match="new_category"):
            catalog.check_entry("gizmo", kind={**look, "category": "other"})
        k = catalog.check_entry("gizmo", kind={**look, "category": "other"}, new_category="gadgets")
        catalog.save_entry("gizmo", k, "gadgets")
        gap = json.loads((draft.GAPS_DIR / "gaps.jsonl").read_text().splitlines()[-1])
        assert gap["kind"] == "uncategorized" and "gizmo" in gap["asked"] and gap["wanted"] == "gadgets"
        assert json.loads((catalog.MINE / "gizmo.json").read_text())["objects"]["gizmo"]["category"] == "other"
        catalog.add_entries({"widget": {"category": "gone/away", "look": []}})
        assert catalog.KINDS["widget"].category == "other"
    finally:
        catalog.KINDS.pop("gizmo", None), catalog.KINDS.pop("widget", None)


def test_the_objects_tab_lists_kinds_and_sorts_them(tmp_path):
    """Moving a built-in kind to another category is kept in catalog/mine/_sorted.json."""
    from fastapi.testclient import TestClient
    from rehearsal import catalog
    client = TestClient(server.app)
    d = client.get("/api/objects").json()
    apple = next(o for o in d["objects"] if o["name"] == "apple")
    assert apple["category"] == "consumable/food/fruit" and apple["source"] == "built in" and "Eat {the}" in apple["uses"]
    assert "carried" in apple["traits"] and d["categories"]["consumable/food/fruit"]["label"] and apple["finishes"] == {"Eat {the}": "apple core"}
    try:
        assert client.post("/api/objects/apple/category", json={"category": "food/snacks"}).status_code == 200  # an old path still works
        assert client.post("/api/objects/apple/category", json={"category": "nope"}).status_code == 400
        catalog.reload()
        assert catalog.KINDS["apple"].category == "consumable/food/snacks"
    finally:
        (catalog.MINE / "_sorted.json").unlink(missing_ok=True)
        catalog.reload()
    assert catalog.KINDS["apple"].category == "consumable/food/fruit"


def test_a_category_gives_its_kinds_defaults():
    """Kinds get their categories' defaults, their own fields win, and the saved file has only what was written."""
    from rehearsal import catalog
    try:
        eat = [{"label": "Eat {the}", "effects": [{"wait": 2}, {"finish": ""}]}]
        raw = catalog.check_entry("croissant", kind={"category": "food/baked", "uses": eat, "look": [{"circle": ["T/2", "T/2", 8], "fill": "#d9a95b"}]})
        catalog.save_entry("croissant", raw)
        k = catalog.KINDS["croissant"]
        assert k.portable and k.on_top and [u.label for u in k.uses] == ["Eat {the}"]
        saved = json.loads((catalog.MINE / "croissant.json").read_text())["objects"]["croissant"]
        assert "portable" not in saved and "consumable" not in saved
        assert [u.label for u in catalog.KINDS["orange"].uses] == ["Peel and eat {the}"]
        fake = catalog.check_entry("fake apple", kind={"category": "food/fruit", "uses": eat, "portable": False,
                                                       "look": [{"circle": ["T/2", "T/2", 8], "fill": "#cc0000"}]})
        assert not catalog.resolve(fake).portable
        tab = next(o for o in catalog.listing() if o["name"] == "croissant")
        assert set(tab["from_category"]) == {"consumable", "portable", "on_top"}  # from consumable and food
    finally:
        catalog.KINDS.pop("croissant", None), catalog.RAW.pop("croissant", None)
def test_breaks_come_by_chance_and_tier():
    """Below 35 a minor break comes on average after 30 game minutes; a turn of 1 minute rarely brings one."""
    hits = 0
    for seed in range(200):
        w = world()
        c = w.char("priya")
        c.thoughts.append(Thought(label="Blindsided", mood=-20, minutes_left=600))  # 55 + 4 - 8 - 20 = 31: minor
        check_breaks(w, random.Random(seed), 1)
        hits += c.breaking is not None
        assert c.breaking is None or c.breaking.tier == "minor"
    assert 2 <= hits <= 15  # about 1 - e^(-1/30) = 3%


def test_a_break_plays_in_the_next_scene_then_brings_relief():
    w = world()
    c = w.char("priya")
    c.when_upset = "goes quiet and reorganises her desk"
    c.thoughts.append(Thought(label="Blindsided", mood=-20, minutes_left=600))
    from rehearsal.state import Break
    c.breaking = Break(tier="minor", since=0)
    from rehearsal.scenes import _blocks
    block = _blocks(w, ["you", "marcus", "priya"])
    assert "BREAKING POINT (minor)" in block and "reorganises her desk" in block
    w = take_turn(w, MockDirector(), PlayerAction())  # nothing new happened, but her break makes the scene run
    p = w.char("priya")
    assert p.breaking is None and any(t.label == "Let it out" for t in p.thoughts) and p.status == "present"


def test_mood_from_surroundings_comes_and_goes():
    w = world()
    marcus = w.char("marcus")
    marcus.bothers = [Situation(label="Priya's right there", mood=-3, person="priya"),
                      Situation(label="Coffee smell", mood=2, near="coffee"),
                      Situation(label="Packed kitchen", mood=-2, area="kitchen", crowd=2)]
    situations(w)
    labels = {t.label for t in marcus.thoughts if t.situational}
    assert "Priya's right there" in labels and "Packed kitchen" not in labels
    near_coffee = "Coffee smell" in labels
    w.char("priya").status = "left"
    tick(w, 60)
    labels = {t.label for t in marcus.thoughts if t.situational}
    assert "Priya's right there" not in labels and ("Coffee smell" in labels) == near_coffee
    assert len([t for t in marcus.thoughts if t.label == "Coffee smell"]) <= 1  # recomputed, never piled up


def test_builder_sets_what_bothers_people_and_asks_how_they_get_upset():
    from rehearsal import draft
    d = draft.Draft()
    d.data = json.loads(json.dumps(server.load_scenario("roommates").model_dump(mode="json")))
    for c in d.data["characters"]:
        c.pop("when_upset", None)
        c.pop("profile", None)
    look = d.run("look", {})[0]
    assert "nobody knows what" in look and "Sam" in look.split("nobody knows what")[1]
    assert d.run("change_person", {"id": "sam", "when_upset": "a bit: stirs harder; a lot: leaves the room"})[1]
    w = d.world()[0]
    assert w.char("sam").when_upset.startswith("a bit")
    msg, good = d.run("set_bothers", {"person": "sam", "bothers": [{"label": "x", "mood": -3, "area": "nowhere"}]})[:2]
    assert not good and "no area" in msg
    msg, good = d.run("set_bothers", {"person": "sam", "bothers": [{"label": "Jordan's around", "mood": -3, "person": "jordan"}]})[:2]
    assert good and "mood while person jordan: Jordan's around (-3)" in d.run("look", {})[0]
    assert d.world()[0].char("sam").bothers[0].person == "jordan"


def _one_apple_left():
    """Roommates with a fruit bowl that has one apple, both roommates off to grab it at 10 and 11 minutes."""
    from rehearsal import things
    from rehearsal.state import ErrandStep, Furniture, Routine, World
    w = server.load_scenario("roommates")
    desk = next(f for f in w.room.furniture if f.kind == "desk")
    w.room.furniture.append(Furniture(id="bowl", kind="fruit bowl", x=desk.x, y=desk.y))
    w = World.model_validate(w.model_dump())
    for t in [t for t in w.things if t.inside == "bowl"][1:]:
        things.gone(w, t)
    for cid, at in (("sam", 10), ("jordan", 11)):
        c = w.char(cid)
        c.errand = None
        h, m = (int(v) for v in w.start_time.split(":"))
        c.routines = [Routine(what="grab an apple", at=f"{(h + (m + at) // 60) % 24:02d}:{(m + at) % 60:02d}",
                              steps=[ErrandStep(text="takes an apple from the fruit bowl", use="bowl:Take an apple from {the}")])]
    return w


def test_the_second_one_to_the_last_apple_finds_it_gone():
    w = _one_apple_left()
    w.clock += 15 * 60
    tick(w, 15 * 60)
    assert w.char("sam").holding == ["an apple"] and w.char("jordan").holding == []
    line = next(l for l in w.log if l.speaker == "jordan")
    assert line.text == "reaches for an apple in the fruit bowl, but there's none left: Sam has the last one."
    assert any(t.label == "Sam took the last apple" for t in w.char("jordan").thoughts)
    assert w.char("jordan").errand is None
    # both at the bowl: Sam saw it, so both have news
    from rehearsal.perception import has_news
    assert "sam" in line.witnesses and has_news(w, w.char("sam"))


def test_needs_run_down_start_their_routine_and_get_filled():
    from rehearsal import things, uses
    from rehearsal.state import ErrandStep, Need, Routine
    w = server.load_scenario("roommates")
    sam = w.char("sam")
    sam.errand, sam.routines = None, [Routine(what="have a smoke", need="smoke", every=1,
                                              steps=[ErrandStep(text="goes out for a smoke", minutes=5)])]
    sam.needs = [Need(name="smoke", level=40, per_hour=15, low=30, feeling="Needs a smoke", mood=-3),
                 Need(name="hunger", level=90, per_hour=5, feeling="Hungry", filled_by=["Eat"])]
    w.clock += 30 * 60
    tick(w, 30 * 60)  # 40 - 7.5: not low yet
    assert not any(l.speaker == "sam" for l in w.log)
    assert not any(t.label == "Needs a smoke" for t in sam.thoughts)
    w.clock += 30 * 60
    tick(w, 30 * 60)  # 25: low, so the routine starts
    assert any("goes out for a smoke" in l.text for l in w.log if l.speaker == "sam")
    w.clock += 10 * 60
    tick(w, 10 * 60)  # the smoke is done: full again, and the feeling is gone
    smoke = next(n for n in sam.needs if n.name == "smoke")
    assert smoke.level > 95 and not any(t.label == "Needs a smoke" for t in sam.thoughts)
    hunger = next(n for n in sam.needs if n.name == "hunger")
    hunger.level = 10
    tick(w, 1)
    assert any(t.label == "Hungry" and t.situational for t in sam.thoughts)
    apple = things.make(w, sam, "apple")
    uses.run(w, sam, f"{apple.id}:Eat {{the}}")
    assert hunger.level == 100


def test_builder_sets_needs():
    from rehearsal import draft
    d = draft.Draft()
    d.data = json.loads(json.dumps(server.load_scenario("roommates").model_dump(mode="json")))
    msg, good = d.run("set_needs", {"person": "sam", "needs": [{"name": "hunger", "level": 30, "per_hour": 8,
                                                               "feeling": "Starving", "filled_by": ["Eat"]}]})[:2]
    assert good, msg
    assert "need hunger: starts 30, -8/h, low below 30 (Starving)" in d.run("look", {})[0]
    assert d.world()[0].char("sam").needs[0].level == 30


def test_mood_from_a_nearby_object_needs_the_same_floor():
    """Floors are drawn side by side, so "near the TV" must not count across floors."""
    from rehearsal.engine import holds
    from rehearsal.state import Furniture, Situation
    w = two_floors()
    w.room.furniture.append(Furniture(id="tv", kind="tv", x=7, y=4))
    kid = w.char("kid")
    s = Situation(label="TV noise", mood=-3, near="tv")
    kid.pos = (11, 4)  # upstairs, 4 raw tiles from the TV
    assert w.room.level(tuple(kid.pos)) == 1 and not holds(w, kid, s)
    kid.pos = (5, 4)  # downstairs by the TV
    assert holds(w, kid, s)


def test_a_hand_written_layout_says_what_a_container_holds():
    """Freedom maps are layouts: their fridge lists its own contents; the model's layout schema doesn't offer it."""
    from rehearsal import things
    from rehearsal.layout import Layout, build
    from rehearsal.state import World
    lay = json.loads(json.dumps(OFFICE_LAYOUT))
    lay["furniture"].append({"kind": "fridge", "room": "kitchen", "place": "center", "id": "fridge",
                             "contains": {"water": 3}})
    room, _ = build(Layout.model_validate(lay))
    fridge = next(f for f in room.furniture if f.id == "fridge")
    assert fridge.contains == {"water": 3}
    w = World(scenario_id="t", title="t", premise="", setting="", player_goal="", room=room, characters=[])
    things.set_up(w)
    assert [o.kind for o in things.inside(w, fridge)] == ["water"] * 3
    assert "contains" not in json.dumps(Layout.model_json_schema())


def test_containers_start_with_their_kind_or_their_own_contents():
    """A scenario's own contents win over the kind's; a "filled" mark counts in saves, not in scenarios."""
    from rehearsal import draft, things
    from rehearsal.layout import resolve_scenario
    from rehearsal.state import World
    w = server.load_scenario("thanksgiving")
    bowl = next(f for f in w.room.furniture if f.id == "fruit_bowl")
    cooler = next(f for f in w.room.furniture if f.id == "cooler")
    assert len(things.inside(w, bowl)) == 7 and len(things.inside(w, cooler)) == 6
    marked = w.room.model_dump(mode="json")  # filled is now true on both
    d, _ = resolve_scenario({"title": "t", "characters": [], "room": marked})
    assert not any(f.get("filled") for f in d["room"]["furniture"])
    dr = draft.Draft()
    dr.data = json.loads(json.dumps(server.load_scenario("thanksgiving").model_dump(mode="json", exclude={"things"})))
    for f in dr.data["room"]["furniture"]:
        f.pop("filled", None)
    msg, good = dr.run("change_furniture", {"id": "fruit_bowl", "contains": {}})[:2]
    assert good and "starts with nothing" in msg, msg
    msg, good = dr.run("change_furniture", {"id": "cooler", "contains": {"beer": 1}})[:2]
    assert good and "1 beer" in msg, msg
    w = World.model_validate(resolve_scenario(dr.data)[0])
    assert things.inside(w, next(f for f in w.room.furniture if f.id == "fruit_bowl")) == []
    assert len(things.inside(w, next(f for f in w.room.furniture if f.id == "cooler"))) == 1
    assert not dr.run("change_furniture", {"id": "tv15", "contains": {"beer": 1}})[1]
    assert not dr.run("change_furniture", {"id": "cooler", "contains": {"moonshine": 1}})[1]
    for t in things.inside(w, next(f for f in w.room.furniture if f.id == "cooler")):
        things.gone(w, t)
    w2 = World.model_validate(w.model_dump())
    assert things.inside(w2, next(f for f in w2.room.furniture if f.id == "cooler")) == []


def test_the_player_finds_the_bowl_empty_instead_of_taking_nothing():
    """Taking from an empty bowl logs that none is left, and who has one."""
    from rehearsal import things
    from rehearsal.engine import run_steps
    from rehearsal.state import Clip
    w = _one_apple_left()
    last = next(t for t in w.things if t.inside == "bowl")
    things.take(w, w.char("sam"), last)
    step = PlanStep(text="take an apple from the fruit bowl", move_to="", door="", minutes=0, use="bowl:Take an apple from {the}")
    clip = Clip(id="t", turn=w.turn, round=-1, start=w.clock, duration=0, members=["you"], summary="", moments=[], effects=[], ends=[])
    run_steps(w, clip, [step], set(), checkpoints=False)
    line = [l for l in w.log if l.speaker == "you"][-1]
    assert line.text == "reach for an apple in the fruit bowl, but there's none left: Sam has the last one."  # "You reach..."
    assert w.player().holding == []


def _thanksgiving_steps(*steps):
    from rehearsal.engine import run_steps
    from rehearsal.state import Clip
    w = server.load_scenario("thanksgiving")
    clip = Clip(id="t", turn=w.turn, round=-1, start=w.clock, duration=0, members=["you"], summary="", moments=[], effects=[], ends=[])
    left = run_steps(w, clip, list(steps), set(), checkpoints=False)
    return w, left


def _step(text, use="", if_fails="stop"):
    return PlanStep(text=text, move_to="", door="", minutes=0, use=use, if_fails=if_fails)


def test_a_beer_taken_earlier_in_the_plan_is_handed_over():
    """The give step names the beer by kind; it's matched when it runs (docs/PLANS.md)."""
    w, left = _thanksgiving_steps(_step("take a beer from the cooler", "cooler:Take a beer from {the}"),
                                  _step("hand the beer to Marcus", "held:beer:Give {the} to {name}@marcus"))
    assert w.player().holding == [] and w.char("marcus").holding.count("a beer") == 2 and left == []


def test_a_category_matches_what_is_held():
    w, _ = _thanksgiving_steps(_step("take a beer from the cooler", "cooler:Take a beer from {the}"),
                               _step("give Marcus the drink", "held:drink:Give {the} to {name}@marcus"))
    assert w.player().holding == []


def test_nothing_in_hand_fails_honestly_and_stops_the_plan():
    w, _ = _thanksgiving_steps(_step("hand the beer to Marcus", "held:beer:Give {the} to {name}@marcus"),
                               _step("say hi to Nani", "", "stop"))
    mine = [l.text for l in w.log if l.speaker == "you"]
    assert mine == ["try to hand the beer to Marcus, but you're not holding a beer."]


def test_a_step_marked_skip_lets_the_plan_go_on():
    w, _ = _thanksgiving_steps(_step("hand the beer to Marcus", "held:beer:Give {the} to {name}@marcus", "skip"),
                               _step("wave at Nani"))
    assert [l.text for l in w.log if l.speaker == "you"][-1] == "wave at Nani."


def test_an_empty_container_stops_the_plan():
    from rehearsal import things
    w = server.load_scenario("thanksgiving")
    cooler = next(f for f in w.room.furniture if f.id == "cooler")
    for t in things.inside(w, cooler):
        things.gone(w, t)
    from rehearsal.engine import run_steps
    from rehearsal.state import Clip
    clip = Clip(id="t", turn=w.turn, round=-1, start=w.clock, duration=0, members=["you"], summary="", moments=[], effects=[], ends=[])
    run_steps(w, clip, [_step("take a beer from the cooler", "cooler:Take a beer from {the}"),
                        _step("hand the beer to Marcus", "held:beer:Give {the} to {name}@marcus")], set(), checkpoints=False)
    mine = [l.text for l in w.log if l.speaker == "you"]
    assert len(mine) == 1 and "none left" in mine[0]


def test_the_planner_is_shown_what_held_things_can_do():
    from rehearsal.actions import place_description
    d = place_description(server.load_scenario("thanksgiving"))
    line = next(l for l in d.splitlines() if l.startswith("HELD USES"))
    assert "beer (consumable/drink" in line and "Give {the} to {name}@<person id>" in line


def test_a_check_that_fails_stops_the_plan_with_the_reason():
    """"Hand Marcus a beer if he's still out back": the step checks he's here when it comes."""
    from rehearsal import uses
    w = server.load_scenario("thanksgiving")
    w.char("marcus").status = "left"
    from rehearsal.engine import run_steps
    from rehearsal.state import Clip
    clip = Clip(id="t", turn=w.turn, round=-1, start=w.clock, duration=0, members=["you"], summary="", moments=[], effects=[], ends=[])
    s = _step("hand Marcus a beer", "held:beer:Give {the} to {name}@marcus")
    s.checks = ["here:marcus"]
    run_steps(w, clip, [s, _step("wave")], set(), checkpoints=False)
    assert [l.text for l in w.log if l.speaker == "you"] == ["try to hand Marcus a beer, but Marcus isn't around."]
    w = server.load_scenario("thanksgiving")
    me = w.player()
    assert uses.check(w, "has:cooler:beer") == "" and uses.check(w, "has:cooler:drink") == ""
    assert uses.check(w, "has:fruit_bowl:beer") == "there's no beer in the fruit bowl"
    assert uses.check(w, "holding:beer", me) == "there's no beer in hand"
    assert uses.check(w, "holding:drink", w.char("marcus")) == ""
    assert uses.check(w, "state:tv15:on") == "" and uses.check(w, "state:tv15:off") == "the TV is on"


def test_errands_bind_what_is_in_hand_and_give_up_on_a_failed_check():
    """Errands use the player's plan rules: held:<kind> is matched at run time, a failed check ends the errand."""
    from rehearsal.state import ErrandStep, Routine
    w = server.load_scenario("thanksgiving")
    for c in w.characters:
        c.routines, c.errand = [], None
    h, m = (int(v) for v in w.start_time.split(":"))
    soon = f"{h:02d}:{m + 1:02d}"
    w.char("marcus").routines = [Routine(what="have another beer", at=soon, steps=[
        ErrandStep(text="takes a beer from the cooler", use="cooler:Take a beer from {the}"),
        ErrandStep(text="cracks it open and drinks", use="held:beer:Drink {the}", minutes=1)])]
    w.char("nani").routines = [Routine(what="scold Dad", at=soon, steps=[
        ErrandStep(text="goes to find Dad", move_to="near:dad", checks=["here:dad"])])]
    w.char("dad").status = "left"
    w.clock += 10 * 60
    tick(w, 10 * 60)
    marcus = w.char("marcus").holding
    assert "a beer" in marcus and any("empty bottle" in h for h in marcus), marcus
    assert [l.text for l in w.log if l.speaker == "nani"] == ["gives up on scold Dad: Dad isn't around."]


def test_a_scene_beat_naming_what_is_in_hand_gets_the_one_held_now():
    from rehearsal.engine import _fill_from_use
    from rehearsal.state import ErrandStep
    w = server.load_scenario("thanksgiving")
    b = ErrandStep(text="drinks", use="held:beer:Drink {the}")
    held = next(t for t in w.things if t.held_by == "marcus")
    assert _fill_from_use(w, b, w.char("marcus")) and b.use == f"{held.id}:Drink {{the}}"
    nothing = ErrandStep(text="drinks", use="held:beer:Drink {the}")
    assert _fill_from_use(w, nothing, w.char("nani")) is None


def test_the_builder_writes_routines_in_words_and_the_planner_makes_their_steps(monkeypatch):
    """set_routines takes words and the planner makes the steps; one it can't plan sets nothing."""
    from rehearsal import actions, draft
    from rehearsal.actions import ActionPlan
    d = draft.Draft()
    d.data = json.loads(json.dumps(server.load_scenario("roommates").model_dump(mode="json")))
    for c in d.data["characters"]:
        c["routines"] = []
    d.backend = "cli"
    asked = []

    def fake_plan_all(backend, w, asks):
        asked.append([(a.item, a.who, a.words) for a in asks])
        return {a.item: ActionPlan(summary="", feasible=False, why_not="there's no oven", steps=[]) if "turkey" in a.words
                else ActionPlan(summary="", feasible=True, why_not="", steps=[_step("stretches", "act")]) for a in asks}
    monkeypatch.setattr(actions, "plan_all", fake_plan_all)
    msg, good = d.run("set_routines", {"person": "sam", "routines": [{"what": "stretches by the window", "every": 20}]})[:2]
    assert good, msg
    assert asked == [[("errand 1", "sam", "stretches by the window")]]
    sam = next(c for c in d.data["characters"] if c["id"] == "sam")
    assert sam["routines"][0]["steps"][0]["use"] == "act" and sam["routines"][0]["every"] == 20
    assert "routine: stretches by the window (every 20 min): stretches" in d.run("look", {})[0]
    msg, good = d.run("set_routines", {"person": "sam", "routines": [{"what": "stretches"}, {"what": "bastes the turkey"}]})[:2]
    assert not good and "there's no oven" in msg and "Nothing was set" in msg
    assert next(c for c in d.data["characters"] if c["id"] == "sam")["routines"][0]["what"] == "stretches by the window"
    d.backend = "mock"
    assert not d.run("set_routines", {"person": "sam", "routines": [{"what": "stretches"}]})[1]


def test_a_routine_written_by_hand_that_cant_run_is_left_out_with_a_warning():
    """A loaded routine with a step that names no use is left out with a warning; in the builder it's a problem."""
    from rehearsal import draft
    from rehearsal.state import ErrandStep, Routine
    from rehearsal.errands import drop_bad_routines, routine_problems
    w = server.load_scenario("roommates")
    sam = w.char("sam")
    sam.routines = [Routine(what="stir the pasta", steps=[ErrandStep(text="stirs the pasta", move_to="")]),
                    Routine(what="stretch", steps=[ErrandStep(text="stretches", use="act", minutes=1)])]
    assert [r.what for _, r, _ in routine_problems(w)] == ["stir the pasta"]
    assert drop_bad_routines(w) == ['Sam\'s routine "stir the pasta" was left out: step 1 ("stirs the pasta") names no use. '
                                    'Every one does exactly one: one of the OBJECT USES, a HELD USE, or go / say / wait / act.']
    assert [r.what for r in sam.routines] == ["stretch"]
    d = draft.Draft(json.loads(json.dumps(w.model_dump(mode="json"))))
    d.data["characters"][[c["id"] for c in d.data["characters"]].index("sam")]["routines"].append(
        {"what": "stir the pasta", "steps": [{"text": "stirs the pasta"}]})
    assert any("stir the pasta" in p for p in d.world()[1])


# Senses: see docs/SENSES.md

def test_a_condition_scales_hearing_and_sight():
    """A hearing or sight condition scales what someone hears or sees; conditions multiply."""
    from rehearsal.perception import visible_people, witnesses
    from rehearsal.state import Condition, sense
    from rehearsal.world_map import hearing
    w = server.load_scenario("thanksgiving")
    nani, dad, me = w.char("nani"), w.char("dad"), w.player()
    next(f for f in w.room.furniture if f.id == "tv15").state = ""  # the TV off: only distance counts here
    assert sense(nani, "hearing") == 0.5 and sense(dad, "hearing") == 1.0
    me.pos, dad.pos, nani.pos = [10, 6], [14, 6], [10, 10]  # both 4 tiles away, open floor
    assert hearing(w, tuple(me.pos), tuple(dad.pos)) == "clear"
    assert hearing(w, tuple(me.pos), tuple(nani.pos), sense(nani, "hearing")) == "partial"
    heard = witnesses(w, "speech", me.id)
    assert heard["dad"] == "clear" and heard["nani"] == "partial"
    nani.conditions.append(Condition(label="headphones on", effects={"hearing": 0.2}))
    assert sense(nani, "hearing") == 0.1
    seen_before = "dad" in visible_people(w, nani)
    nani.conditions = [Condition(label="blind", effects={"sight": 0})]
    assert seen_before and "dad" not in visible_people(w, nani)


def test_the_builder_sets_conditions_only_with_stats_the_game_knows():
    from rehearsal import draft
    d = draft.Draft()
    d.data = json.loads(json.dumps(server.load_scenario("thanksgiving").model_dump(mode="json")))
    msg, good = d.run("change_person", {"id": "dad", "conditions": [{"label": "earbuds in", "effects": {"hearing": 0.3}}]})[:2]
    assert good, msg
    assert next(c for c in d.data["characters"] if c["id"] == "dad")["conditions"][0]["effects"] == {"hearing": 0.3}
    msg, good = d.run("change_person", {"id": "dad", "conditions": [{"label": "fast", "effects": {"speed": 2}}]})[:2]
    assert not good and "no stat speed" in msg


def test_an_event_is_noticed_from_its_place_by_its_senses():
    """An event at a place is noticed from there, by its senses; the scene writer is told where."""
    from rehearsal import storyteller
    from rehearsal.state import StoryEvent
    w = server.load_scenario("thanksgiving")
    storyteller.fire(w, "timer")
    line = w.log[-1]
    assert line.text.endswith("(in the kitchen)")
    assert line.witnesses["mom"] == "clear" and line.witnesses["priya"] == "clear"
    assert line.witnesses["you"] == "partial" and line.witnesses["leo"] == "partial"  # next room; upstairs
    assert "marcus" not in line.witnesses
    from rehearsal.perception import as_witnessed
    assert "(muffled, from elsewhere)" in as_witnessed(w, line, "leo")
    w.events.append(StoryEvent(id="smoke", earliest_minute=1, text="Smoke curls out of the oven.", at="stove",
                               perceived_by=["seeing"]))
    storyteller.fire(w, "smoke")
    seen = w.log[-1].witnesses
    assert set(seen) == {"mom", "priya", "biscuit"} and all(v == "saw" for v in seen.values())


def test_an_event_without_a_place_keeps_the_old_rule():
    from rehearsal import storyteller
    from rehearsal.state import StoryEvent
    w = server.load_scenario("thanksgiving")
    w.events.append(StoryEvent(id="call", earliest_minute=1, text="Mom's phone rings.", thoughts={"mom": {"label": "Who now?", "mood": -1, "minutes_left": 5}}))
    storyteller.fire(w, "call")
    line = w.log[-1]
    assert line.text == "Mom's phone rings." and line.witnesses["mom"] == "clear"
    w.events.append(StoryEvent(id="all", earliest_minute=1, text="The power flickers.", everyone=True))
    storyteller.fire(w, "all")
    assert len(w.log[-1].witnesses) == sum(c.status == "present" for c in w.characters)


def test_the_scene_writer_is_told_when_it_is_quiet_and_who_hears_less():
    """The scene writer always gets what can be heard (quiet included), a rule not to add sounds, and conditions."""
    from rehearsal.perception import perceive
    from rehearsal.scenes import SYSTEM
    w = server.load_scenario("thanksgiving")
    assert "You can hear: the TV playing" in perceive(w, w.char("dad"))  # the football is on
    next(f for f in w.room.furniture if f.id == "tv15").state = ""
    assert "You can hear: no TV, music or other sound" in perceive(w, w.char("dad"))
    assert "About you: hard of hearing" in perceive(w, w.char("nani"))
    assert "Don't mention\nmusic" in SYSTEM or "Don't mention music" in SYSTEM


def test_walls_and_floors_both_add_distance_to_a_sound():
    """A wall and a floor each add a fixed distance to a sound."""
    from rehearsal.world_map import THROUGH_WALL, dist, sound_distance
    w = server.load_scenario("thanksgiving")
    stove, me = (26, 7), (12, 6)
    assert sound_distance(w, stove, me) == dist(stove, me) + THROUGH_WALL


# Categories: see docs/CATEGORIES.md

def test_categories_of_any_depth_pass_down_defaults_and_requirements():
    """Defaults and requirements pass down categories of any depth (consumable -> drink -> alcohol)."""
    from rehearsal import catalog
    assert catalog.ancestors("consumable/drink/alcohol") == ["consumable", "consumable/drink", "consumable/drink/alcohol"]
    beer = catalog.KINDS["beer"]
    assert beer.consumable and beer.portable and catalog.leftover(catalog.finishing(beer)[0]) == "empty bottle"
    assert catalog.in_category("beer", "drink") and catalog.in_category("beer", "consumable")
    assert not catalog.in_category("empty bottle", "consumable")  # what's left isn't consumable: it's trash
    look = [{"rect": [0, 0, 4, 4], "fill": "#000000"}]
    drink = lambda left: [{"label": "Drink {the}", "effects": [{"wait": 2}, {"finish": left}]}]
    with pytest.raises(ValueError, match="needs finish"):
        catalog.check_entry("cider", kind={"category": "consumable/drink/alcohol", "look": look,
                                           "uses": [{"label": "Sip {the}", "effects": [{"wait": 1}]}]})
    with pytest.raises(ValueError, match="needs look"):
        catalog.check_entry("cider", kind={"category": "consumable/drink/alcohol", "uses": drink("")})
    with pytest.raises(ValueError, match="isn't a kind yet"):
        catalog.check_entry("cider", kind={"category": "consumable/drink/alcohol", "uses": drink("cider can"), "look": look})
    assert catalog.check_entry("cider", kind={"category": "consumable/drink/alcohol", "uses": drink(""), "look": look})


def test_a_kind_takes_attributes_from_every_category_it_is_in():
    """A kind gets attributes from its `also` categories too; its home category wins where they disagree."""
    from rehearsal import catalog
    look = [{"rect": [0, 0, 4, 4], "fill": "#000000"}]
    with pytest.raises(ValueError, match="needs finish"):
        catalog.check_entry("candle", kind={"category": "lighting", "also": ["consumable"], "look": look})
    burn = [{"label": "Let {the} burn down", "effects": [{"wait": 60}, {"finish": ""}]}]
    k = catalog.resolve(catalog.check_entry("candle", kind={"category": "lighting", "also": ["consumable"], "uses": burn, "look": look}))
    assert k.consumable and k.category == "lighting"
    assert catalog.chain("lighting", ["consumable"]) == ["consumable", "lighting"]  # home last: it wins


def test_old_category_paths_still_work():
    """An old path like "food/fruit" lands in consumable/food/fruit."""
    from rehearsal import catalog
    assert catalog.current("food/fruit") == "consumable/food/fruit" and catalog.current("drink") == "consumable/drink"
    assert catalog.current("furniture/seating") == "furniture/seating"
    k = catalog.check_entry("plum", kind={"category": "food/fruit", "look": [{"rect": [0, 0, 4, 4], "fill": "#000000"}],
                                          "uses": [{"label": "Eat {the}", "effects": [{"finish": ""}]}]})
    assert k.category == "consumable/food/fruit"


def test_old_entries_with_leaves_on_the_kind_still_finish_right():
    """Old entries with `leaves` on the kind and {"finish": true} or {"gone": true} still finish right."""
    from rehearsal import catalog
    look = [{"rect": [0, 0, 4, 4], "fill": "#000000"}]
    try:
        catalog.add_entries({"cola": {"category": "consumable/drink/soft", "leaves": "empty bottle", "look": look,
                                      "uses": [{"label": "Drink {the}", "effects": [{"finish": True}]}]},
                             "pear": {"category": "food/fruit", "leaves": "apple core", "look": look,
                                      "uses": [{"label": "Eat {the}", "effects": [{"gone": True}]}]}})
        assert catalog.leftover(catalog.finishing(catalog.KINDS["cola"])[0]) == "empty bottle"
        assert catalog.leftover(catalog.finishing(catalog.KINDS["pear"])[0]) == "apple core"
    finally:
        for n in ("cola", "pear"):
            catalog.KINDS.pop(n, None), catalog.RAW.pop(n, None)


def test_finishing_is_one_path_and_leaves_what_the_use_says():
    """Finishing leaves what the use says; non-consumables can't be finished; an undrawn thing just goes."""
    from rehearsal import things
    from rehearsal.engine import _conditions
    from rehearsal.state import ThingCondition
    w = server.load_scenario("thanksgiving")
    marcus = w.char("marcus")
    beer = things.held(w, marcus)[0]
    _conditions(w, [ThingCondition(thing=beer.id, condition="a few sips taken")], marcus)
    assert marcus.holding == ["a beer (a few sips taken)"]
    _conditions(w, [ThingCondition(thing=beer.id, condition="gone")], marcus)
    assert marcus.holding == ["an empty bottle"]
    assert not things.finish(w, things.held(w, marcus)[0], "") and marcus.holding == ["an empty bottle"]
    sofa = next(f for f in w.room.furniture if f.kind == "sofa")
    assert not things.finish(w, sofa, "") and sofa in w.room.furniture
    roll = things.make(w, w.char("leo"), "a dinner roll")
    roll.kind, roll.label = "thing", "dinner roll"  # a stand-in, not drawn yet
    assert things.finish(w, roll, "") and w.char("leo").holding == []


def test_which_uses_finish_a_thing_is_its_authors_choice():
    """Only a use marked finish finishes a thing; a scene's "gone" needs one; finish on a non-consumable is refused."""
    from rehearsal import catalog, things, uses
    from rehearsal.engine import _conditions
    from rehearsal.state import ThingCondition
    look = [{"rect": [0, 0, 4, 4], "fill": "#000000"}]
    soda = {"category": "consumable/drink/soft", "look": look, "uses": [
        {"label": "Roll {the} on the floor", "effects": [{"wait": 0.1}]},
        {"label": "Drink {the}", "effects": [{"wait": 2}, {"finish": "empty bottle"}]},
        {"label": "Shake and spray {the}", "effects": [{"wait": 1}, {"finish": ""}]}]}
    try:
        catalog.add_entries({"soda": soda})
        w = server.load_scenario("thanksgiving")
        me = w.player()
        can = things.make(w, me, "a soda")
        uses.apply(w, me, uses.find(w, f"{can.id}:Roll {{the}} on the floor"), f"{can.id}:Roll {{the}} on the floor")
        assert me.holding == ["a soda"]
        uses.apply(w, me, uses.find(w, f"{can.id}:Drink {{the}}"), f"{can.id}:Drink {{the}}")
        assert me.holding == ["an empty bottle"]
        menu = uses.listing(w, [things.make(w, me, "a soda")])
        assert "(finishes it, leaves empty bottle)" in menu and "(finishes it, nothing left)" in menu
        can2 = things.held(w, me)[-1]  # another use leaves something else: nothing
        uses.apply(w, me, uses.find(w, f"{can2.id}:Shake and spray {{the}}"), f"{can2.id}:Shake and spray {{the}}")
        assert me.holding == ["an empty bottle"]
        catalog.add_entries({"marble": {"category": "consumable/food/snacks", "look": look,
                                        "uses": [{"label": "Roll {the}", "effects": [{"wait": 0.1}]}]}})
        m = things.make(w, me, "a marble")
        _conditions(w, [ThingCondition(thing=m.id, condition="gone")], me)
        assert "a marble" in me.holding
    finally:
        for n in ("soda", "marble"):
            catalog.KINDS.pop(n, None)
            catalog.RAW.pop(n, None)
    with pytest.raises(ValueError, match="isn't consumable"):
        catalog.check_entry("pillow", kind={"category": "furniture", "look": look,
                                            "uses": [{"label": "Eat {the}", "effects": [{"finish": True}]}]})
    roll = catalog.KINDS.get("dinner roll")  # yours, written with "gone": read as finishing
    if roll:
        assert catalog.finishing(roll)


def test_each_line_says_which_objects_it_changed():
    """Each line carries its object changes, so the map shows a beer taken and given in one turn."""
    from rehearsal.actions import ActionPlan
    w = server.load_scenario("thanksgiving")
    p = ActionPlan(summary="grab a beer and hand it to Marcus", feasible=True, why_not="", steps=[
        _step("take a beer from the cooler", "cooler:Take a beer from {the}"),
        _step("hand the beer to Marcus", "held:beer:Give {the} to {name}@marcus")])
    w2 = take_turn(w, MockDirector(), PlayerAction(plan=p))
    mine = [l for l in w2.log if l.turn == w2.turn and l.speaker == "you"]
    take, give = mine[0], mine[1]
    got = [c for c in take.changes if c.after and c.after["held_by"] == "you"]
    assert len(got) == 1 and got[0].before["inside"] == "cooler"
    beer = got[0].id
    handed = [c for c in give.changes if c.id == beer]
    assert handed and handed[0].before["held_by"] == "you" and handed[0].after["held_by"] == "marcus"
    assert not any(c.id == beer for l in w2.log if l.turn == w2.turn and l not in (take, give) for c in l.changes)


def test_a_plan_with_a_step_that_does_nothing_goes_back_to_the_planner(monkeypatch):
    """Planner problems go back in the same conversation; still wrong after 3 tries, the step is marked and skipped."""
    from rehearsal import actions, llm
    from rehearsal.actions import ActionPlan
    w = server.load_scenario("thanksgiving")
    bad = ActionPlan(summary="bring Dad his lighter", feasible=True, why_not="", steps=[
        _step("hand Dad his lighter"), _step("juggle it", "held:lighter:Juggle {the}"), _step("go there", "go")])
    good = ActionPlan(summary="hand Dad a beer", feasible=True, why_not="", steps=[
        _step("take a beer from the cooler", "cooler:Take a beer from {the}"),
        _step("hand it to Dad", "held:beer:Give {the} to {name}@dad"),
        _step("tell him it's cold", "say"), _step("watch the game", "wait")])
    good.steps[2].say = "It's cold."
    asks = [actions.Ask(item="do", who="you", words="bring Dad his lighter")]
    wrap = lambda p: actions.Plans(plans=[actions.ItemPlan(item="do", **p.model_dump())])
    check = lambda a: [x for *_, x in actions.plan_problems(w, asks, a)]
    problems = check(wrap(bad))
    assert len(problems) == 3 and "names no use" in problems[0] and "HELD USES" in problems[1] and "move_to" in problems[2]
    assert check(wrap(good)) == []

    sent = []
    answers = iter([wrap(bad), wrap(good)])
    out = llm.converse(lambda t: (sent.append(t), next(answers))[1], "PROMPT", check, 3)
    assert out[1] == [] and sent[0] == "PROMPT" and "names no use" in sent[1]  # sent back once, then fixed

    def stubborn(backend, system, prompt, schema, check, effort="low", tries=3):
        return wrap(bad), check(wrap(bad))
    monkeypatch.setattr(llm, "ask_checked", stubborn)
    p = actions.plan("cli", w, "bring Dad his lighter")
    assert p.steps[0].problem and p.steps[1].problem and not p.steps[0].use  # nothing filled in
    w2, left = _thanksgiving_steps(*p.steps)
    assert not any("hand Dad his lighter." == l.text for l in w2.log)  # it didn't "happen"
    assert any("can't be done here" in l.text for l in w2.log)


def test_a_use_that_walks_goes_where_the_use_says():
    """The use's walk wins (onto the sofa); the step's target picks the seat beside Nani."""
    from rehearsal.world_map import dist
    step = _step("sit down on the sofa next to Nani", "sofa14:Sit on {the}")
    step.move_to = "near:nani"
    w, left = _thanksgiving_steps(step)
    me, nani = w.player(), w.char("nani")
    sofa = next(f for f in w.room.furniture if f.id == "sofa14")
    assert sofa.y == me.pos[1] and sofa.x <= me.pos[0] < sofa.x + sofa.w, me.pos  # on the sofa
    assert dist(tuple(me.pos), tuple(nani.pos)) <= 1, (me.pos, nani.pos)  # beside her


def test_what_you_hold_can_go_back_in_a_container():
    """"Put the beer back in the cooler": anything held can go into any container here (not only the bin)."""
    from rehearsal import things
    w, left = _thanksgiving_steps(_step("take a beer from the cooler", "cooler:Take a beer from {the}"),
                                  _step("put the beer back in the cooler", "held:beer:Put {the} in the beer cooler"))
    assert w.player().holding == [] and len(things.inside(w, things.find(w, "cooler"))) == 6 and left == []


def test_the_planner_sees_which_seat_spots_are_beside_whom():
    """SEATS lists who each seat is beside; a Sit use with move_to "tile:x,y" sits you there."""
    from rehearsal import actions
    from rehearsal.world_map import dist
    w = server.load_scenario("thanksgiving")
    seats = next(l for l in actions.place_description(w).splitlines() if l.startswith("SEATS"))
    assert "6,7 free beside Nani; 7,7 Nani;" in seats
    step = _step("sit on the big sofa next to Nani", "sofa14:Sit on {the}")
    step.move_to = "tile:6,7"
    w2, left = _thanksgiving_steps(step)
    assert tuple(w2.player().pos) == (6, 7) and dist(tuple(w2.player().pos), tuple(w2.char("nani").pos)) <= 1


def test_the_planner_sees_uses_of_other_states_so_a_plan_can_open_then_close():
    """A scene is planned before any of it runs, so Mom can open the oven in one beat and close it in the next."""
    from rehearsal import uses
    w = server.load_scenario("thanksgiving")
    oven = next(f for f in w.room.furniture if f.kind == "oven")
    assert uses.state_of(oven) == "closed"
    line = next(l for l in actions.place_description(w).splitlines() if l.startswith("OBJECT USES"))
    mine = next(p for p in line.split("; ") if p.startswith(oven.id + " "))
    assert "Open {the}" in mine and "Close {the} (when open)" in mine and "Open {the} (when" not in mine


def test_a_use_can_need_any_thing_of_a_category_in_hand():
    """`if_holding` "consumable/drink" is any drink."""
    from rehearsal import things, uses
    from rehearsal.catalog import Effect, Use
    w = server.load_scenario("thanksgiving")
    me = w.player()
    u = Use(label="Pour {held} out", if_holding="consumable/drink", effects=[Effect(wait=0.1)])
    assert uses.held(u, me, w) == ""
    things.take(w, me, next(t for t in w.things if t.kind == "water"))
    assert uses.held(u, me, w) == "a water"
    assert uses.held(u.model_copy(update={"if_holding": "consumable/food"}), me, w) == ""


def test_a_block_can_act_on_the_thing_in_hand():
    """Pouring a drink on the TV wets the TV and, with `on_held`, empties the drink."""
    from rehearsal import catalog, things, uses
    from rehearsal.catalog import Effect, Use
    w = server.load_scenario("thanksgiving")
    me = w.player()
    tv = next(f for f in w.room.furniture if f.kind == "tv")
    water = next(t for t in w.things if t.kind == "water")
    things.take(w, me, water)
    u = Use(label="Pour {held} on {the}", if_holding="consumable/drink",
            effects=[Effect(state="wet"), Effect(finish="", on_held=True)])
    uses.apply(w, me, (tv, u, ""))
    assert tv.state == "wet" and water not in w.things and not things.held(w, me)
    with pytest.raises(ValueError, match="on_held needs if_holding"):
        Use(label="Pour", effects=[Effect(finish="", on_held=True)])
    assert catalog.Kind(states=["on", "off"], uses=[u.model_copy(update={"effects": [Effect(state="empty", on_held=True)]})])


def test_a_step_no_use_does_yet_is_asked_for_and_doesnt_run(monkeypatch):
    """A "new:" step on a real object passes the check, but is marked and doesn't run while no use does it."""
    from rehearsal.actions import Ask, ItemPlan, Plans, PlanStep, plan_all, plan_problems
    w = server.load_scenario("thanksgiving")
    me = w.player()
    plant = next(f for f in w.room.furniture if f.kind == "plant")
    bad = PlanStep(text="water the plant", move_to="", door="", minutes=0.5, use="new:plant99:water it")
    good = bad.model_copy(update={"use": f"new:{plant.id}:water it with the water in hand"})
    asks = [Ask(item="do", who=me.id, words="water the plant")]
    plans = Plans(plans=[ItemPlan(item="do", summary="", feasible=True, why_not="", steps=[bad])])
    assert [x for *_, x in plan_problems(w, asks, plans)] == [
        'item "do" step 1 ("water the plant"): \'new:plant99:water it\': \'plant99\' isn\'t an object id, a kind, or something an earlier step takes out.']
    plans.plans[0].steps = [good]
    assert plan_problems(w, asks, plans) == []
    from rehearsal import llm, writer
    monkeypatch.setattr(llm, "ask_checked", lambda *a, **k: (plans, []))
    monkeypatch.setattr(writer, "ON", False)
    p = plan_all("cli", w, asks)["do"]
    assert p.steps[0].problem == "no use does this yet: water it with the water in hand"


def test_conditions_are_for_objects_here_and_things_taken_out_are_judged(monkeypatch):
    """A condition is only for an object here. Something taken out is judged by a model, once, where the step
    happens; a no goes back to the planner with the reason."""
    from rehearsal import llm
    from rehearsal.actions import Ask, ItemPlan, Plans, PlanStep, Plausible, Plausibles, plan_problems
    from rehearsal.state import BringOut, ThingCondition
    w = server.load_scenario("thanksgiving")
    me = w.player()
    asks = [Ask(item="do", who=me.id, words="write Mom a note")]

    def plan(**k):
        st = PlanStep(text="write a note", move_to="", door="", minutes=1, use="wait", **k)
        return Plans(plans=[ItemPlan(item="do", summary="", feasible=True, why_not="", steps=[st])])

    got = plan_problems(w, asks, plan(conditions=[ThingCondition(thing="new:a pen", condition="in hand")]))
    assert ["isn't an object here" in x for *_, x in got] == [True]
    asked = []
    monkeypatch.setattr(llm, "ask_json", lambda *a, **k: asked.append(a[2]) or Plausibles(items=[Plausible(item=0, ok=False, why="There's no paper in the living room.")]))
    judged = {}
    pen = plan(brings_out=[BringOut(what="a sheet of paper", from_where="your pocket")])
    kitchen = pen.model_copy(deep=True)
    kitchen.plans[0].steps[0].move_to = "kitchen"
    from rehearsal.actions import where_step
    from rehearsal.world_map import area_of
    assert area_of(w.room, where_step(w, me.id, kitchen.plans[0].steps, 0)) == "kitchen"
    assert plan_problems(w, asks, pen) == []  # no backend, so no model call
    got = plan_problems(w, asks, pen, "cli", judged)
    assert [x for *_, x in got] == ['item "do" step 1 ("write a note"): You can\'t take out \'a sheet of paper\' from '
                                    "'your pocket': There's no paper in the living room. Do it another way, or say it can't be done."]
    plan_problems(w, asks, pen, "cli", judged)
    assert len(asked) == 1


def test_a_person_knows_the_state_of_what_they_hold():
    """Dad holding a half-drunk beer knows it's half full."""
    from rehearsal import perception, things
    w = server.load_scenario("thanksgiving")
    dad = w.char("dad")
    beer = next(t for t in w.things if t.kind == "beer" and not t.held_by)
    things.take(w, dad, beer)
    beer.state = "half full"
    things.refresh(w)
    assert dad.holding == ["a beer (half full)"]
    assert "In your hands: a beer (half full)" in perception.perceive(w, dad)


def _rules(**k):
    from rehearsal.writer import Rules
    return Rules(**{"possible": True, "why_not": "", "missing_block": "", "kinds": [], "uses": [], "reactions": [], "existing": [], **k})


def test_the_writer_turns_down_a_use_that_makes_something_from_nothing():
    """A note needs paper used up; kinds must exist; a reaction only changes the one that reacts."""
    from rehearsal.writer import BlockDraft as B, ReactionDraft, UseDraft, problems
    note = UseDraft(on="furniture/surfaces", label="Write a note on {the}", for_each_person=False, if_state="",
                    if_holding="", blocks=[B(block="go", value="here", on_held=False), B(block="add", value="apple", on_held=False)])
    assert any("comes from nothing" in x for x in problems(_rules(uses=[note])))
    paper = note.model_copy(update={"if_holding": "consumable", "blocks": [*note.blocks, B(block="finish", value="", on_held=True)]})
    assert problems(_rules(uses=[paper])) == []
    ghost = note.model_copy(update={"blocks": [B(block="becomes", value="ghost", on_held=False)]})
    assert any("isn't a kind" in x for x in problems(_rules(uses=[ghost])))
    r = ReactionDraft(label="x", on="electronics", when_state="wet", near="", near_state="", radius=1,
                      blocks=[B(block="take", value="true", on_held=False)])
    assert any("isn't allowed in a reaction" in x for x in problems(_rules(reactions=[r])))


def test_the_writer_sends_back_a_use_that_changes_nothing_the_game_acts_on():
    """Only waiting, a noise, or a state nothing reads is a condition (the planner's), not a use: "Nudge the trash
    out of sight", "Click the remote, but nothing happens". A state counts once a use or reaction reads it, here or
    in the same answer."""
    from rehearsal.writer import BlockDraft as B, ReactionDraft, UseDraft, problems
    def u(label, *blocks, on="trash"):
        return UseDraft(on=on, label=label, for_each_person=False, if_state="", if_holding="",
                        blocks=[B(block=b, value=v, on_held=False) for b, v in blocks])
    nudge = u("Nudge {the} aside", ("go", "here"), ("state", "pushed out of sight"))
    click = u("Click at {the}", ("wait", "1"), ("noise", "click"), on="tv")
    for x in (nudge, click):
        assert any("changes nothing the game acts on" in p for p in problems(_rules(uses=[x])))
    wet = u("Splash {the}", ("go", "here"), ("state", "wet"), on="electronics")
    assert any("nothing reads" in p for p in problems(_rules(uses=[wet])))
    short = ReactionDraft(label="wet electronics short out", on="electronics", when_state="wet", near="", near_state="",
                          radius=1, blocks=[B(block="state", value="broken", on_held=False)])
    assert problems(_rules(uses=[wet], reactions=[short])) == []  # read by the reaction written with it


def test_the_writer_sends_back_a_use_the_kind_already_has():
    """"Drink the rest of {the}" only when half full finishes the beer and leaves an empty bottle: that's beer's own
    Drink again, whatever state it's offered in. Compared by what the effects change, not by the words."""
    from rehearsal import catalog
    from rehearsal.writer import BlockDraft as B, UseDraft, problems
    drink = next(u for u in catalog.KINDS["beer"].uses if catalog.leftover(u) is not None)
    rest = UseDraft(on="beer", label="Drink the rest of {the}", for_each_person=False, if_state="half full", if_holding="",
                    blocks=[B(block="wait", value="3", on_held=False), B(block="finish", value=catalog.leftover(drink), on_held=False)])
    assert any(f"beer: {drink.label}" in p for p in problems(_rules(uses=[rest])))


def test_an_act_step_that_changes_an_object_goes_back_to_the_planner(monkeypatch):
    """"Write a quick note for Mom" as "act" makes something, which "act" can't: a model says so and the step goes
    back. A nod doesn't, and an act step that writes the change in `conditions` is fine."""
    from rehearsal import llm
    from rehearsal.actions import ActJudged, ActsJudged, Ask, ItemPlan, Plans, PlanStep, plan_problems
    w = server.load_scenario("thanksgiving")
    me = w.player()
    steps = [PlanStep(text="nod at Dad", move_to="", door="", minutes=1, use="act"),
             PlanStep(text="write a quick note for Mom", move_to="", door="", minutes=1, use="act")]
    plans = Plans(plans=[ItemPlan(item="do", summary="note", feasible=True, why_not="", steps=steps)])
    asked = []

    def judge(backend, system, prompt, schema, **k):
        asked.append(prompt)
        return ActsJudged(items=[ActJudged(item=0, changes_object=False, why=""),
                                 ActJudged(item=1, changes_object=True, why="a note is made")])
    monkeypatch.setattr(llm, "ask_json", judge)
    judged: dict = {}
    got = plan_problems(w, [Ask(item="do", who=me.id, words="write Mom a note")], plans, "cli", judged)
    assert [(i, "a note is made" in x) for _, i, x in got] == [(1, True)]
    plan_problems(w, [Ask(item="do", who=me.id, words="write Mom a note")], plans, "cli", judged)
    assert len(asked) == 1  # the planner's next try doesn't ask again


def test_a_condition_can_name_the_thing_in_hand_by_kind():
    """Take a beer, then drink half: the beer has no id when the plan is written, so the condition names it like a
    held use does ("held:beer"); it lands on the beer in their hand."""
    from rehearsal import engine, things
    from rehearsal.actions import Ask, ItemPlan, Plans, PlanStep, plan_problems
    from rehearsal.state import ThingCondition
    w = server.load_scenario("thanksgiving")
    me = w.player()
    half = ThingCondition(thing="held:beer", condition="half drunk")
    st = PlanStep(text="drink half the beer", move_to="", door="", minutes=1, use="wait", conditions=[half])
    plans = Plans(plans=[ItemPlan(item="do", summary="", feasible=True, why_not="", steps=[st])])
    assert plan_problems(w, [Ask(item="do", who=me.id, words="drink half")], plans) == []
    bad = st.model_copy(update={"conditions": [ThingCondition(thing="held:ghost", condition="x")]})
    assert plan_problems(w, [Ask(item="do", who=me.id, words="x")], Plans(plans=[plans.plans[0].model_copy(update={"steps": [bad]})]))
    beer = next(t for t in w.things if t.kind == "beer")
    things.take(w, me, beer)
    engine._conditions(w, [half], me)
    assert beer.condition == "half drunk"


def test_a_plan_can_use_what_an_earlier_step_takes_out():
    """Take out a scrap of paper, then write a note on it: the paper isn't an object or a kind when the plan is
    written, but a later step may name it (in `new:` and in conditions). Only later steps: not the same one."""
    from rehearsal.actions import Ask, ItemPlan, Plans, PlanStep, plan_problems
    from rehearsal.state import BringOut, ThingCondition
    w = server.load_scenario("thanksgiving")
    me = w.player()
    out = PlanStep(text="take out paper", move_to="", door="", minutes=1, use="wait",
                   brings_out=[BringOut(what="a scrap of paper", from_where="the kitchen drawer")])
    write = PlanStep(text="write a note on it", move_to="", door="", minutes=1, use="new:scrap of paper:write a note on it")
    fold = PlanStep(text="fold it", move_to="", door="", minutes=1, use="wait",
                    conditions=[ThingCondition(thing="held:scrap of paper", condition="folded")])
    asks = [Ask(item="do", who=me.id, words="write Mom a note")]
    def plan(*steps):
        return Plans(plans=[ItemPlan(item="do", summary="", feasible=True, why_not="", steps=list(steps))])
    assert plan_problems(w, asks, plan(out, write, fold)) == []
    assert len(plan_problems(w, asks, plan(write, out, fold))) == 1  # writing before taking it out


def test_the_writer_can_point_to_a_use_that_is_already_there(monkeypatch):
    """Paper someone will take out already has "Write a note on {the}" (written in another scene): the writer says
    so, and the planner plans again told that use, as a held use, since the paper isn't on the map yet."""
    from rehearsal import catalog, llm
    from rehearsal.actions import Ask, ItemPlan, Plans, PlanStep, plan_all
    from rehearsal.state import BringOut
    from rehearsal.writer import BlockDraft as B, UseDraft, problems, save
    save(_rules(kinds=[__import__("rehearsal.writer", fromlist=["KindDraft"]).KindDraft(name="scrap of paper", category="other", portable=True)],
                uses=[UseDraft(on="scrap of paper", label="Write a note on {the}", for_each_person=False, if_state="",
                               if_holding="", blocks=[B(block="becomes", value="water", on_held=False)])]))
    assert problems(_rules(existing=["scrap of paper: Write on it"]))  # not a use it has
    assert problems(_rules(existing=["scrap of paper: Write a note on {the}"])) == []
    w = server.load_scenario("thanksgiving")
    me = w.player()
    out = PlanStep(text="take out paper", move_to="", door="", minutes=1, use="wait",
                   brings_out=[BringOut(what="scrap of paper", from_where="the kitchen drawer")])
    def answer(use):
        st = PlanStep(text="write a note", move_to="", door="", minutes=1, use=use)
        return Plans(plans=[ItemPlan(item="do", summary="", feasible=True, why_not="", steps=[out, st])])
    prompts = []
    answers = [answer("new:scrap of paper:write a note on it"), _rules(existing=["scrap of paper: Write a note on {the}"]),
               answer("held:scrap of paper:Write a note on {the}")]
    monkeypatch.setattr(llm, "ask_checked", lambda b, s, p, schema, check, **k: (prompts.append(p), answers.pop(0))[1:] + ([],))
    p = plan_all("cli", w, [Ask(item="do", who=me.id, words="write Mom a note")])["do"]
    assert "held:scrap of paper:Write a note on {the}" in prompts[-1] and not p.steps[1].problem


def test_a_condition_that_means_a_new_state_becomes_that_state(monkeypatch):
    """A rule now reads "cold" on drinks: water "gone cold" (a condition a scene wrote) gets the state, so the
    rule works on it; water "half drunk" stays as it was. The model decides by meaning, not by the words."""
    from rehearsal import pick, things
    from rehearsal.writer import BlockDraft as B, UseDraft, move_conditions, newly_read
    w = server.load_scenario("thanksgiving")
    me = w.player()
    a, b = things.make(w, me, "water"), things.make(w, me, "water")
    a.condition, b.condition = "gone cold", "half drunk"
    asked = []
    monkeypatch.setattr(pick, "pick", lambda q, words, options, backend=None: asked.append(words) or ("cold" if words == "gone cold" else ""))
    reheat = UseDraft(on="consumable/drink", label="Reheat {the}", for_each_person=False, if_state="cold", if_holding="",
                      blocks=[B(block="state", value="hot", on_held=False)])
    moved = move_conditions("cli", w, newly_read(_rules(uses=[reheat])))
    assert (a.state, a.condition) == ("cold", "") and (b.state, b.condition) == ("", "half drunk")
    assert sorted(asked) == ["gone cold", "half drunk"] and len(moved) == 1


def test_a_use_written_during_play_is_kept_and_works_for_every_kind_in_its_category():
    """Every electronics kind gets "Pour {held} on {the}" and keeps it after a reload; the reaction runs after it."""
    from rehearsal import catalog, things, uses
    from rehearsal.writer import BlockDraft as B, ReactionDraft, UseDraft, save
    pour = UseDraft(on="electronics", label="Pour {held} on {the}", for_each_person=False, if_state="",
                    if_holding="consumable/drink", blocks=[B(block="go", value="here", on_held=False),
                                                           B(block="state", value="wet", on_held=False),
                                                           B(block="finish", value="", on_held=True)])
    short = ReactionDraft(label="wet electronics short out", on="electronics", when_state="wet", near="", near_state="",
                          radius=1, blocks=[B(block="state", value="broken", on_held=False)])
    save(_rules(uses=[pour], reactions=[short]))
    catalog.reload()
    assert any(u.label == "Pour {held} on {the}" for u in catalog.KINDS["tv"].uses)
    assert "wet" in catalog.KINDS["tv"].states and any(u.label == "Pour {held} on {the}" for u in catalog.KINDS["laptop"].uses)
    w = server.load_scenario("thanksgiving")
    me, tv = w.player(), next(f for f in w.room.furniture if f.kind == "tv")
    water = next(t for t in w.things if t.kind == "water")
    things.take(w, me, water)
    uses.apply(w, me, uses.find(w, f"{tv.id}:Pour {{held}} on {{the}}"))
    assert tv.state == "broken" and water not in w.things
    assert any("short out" in l.text for l in w.log)
    from rehearsal.reactions import react
    tv.state = "wet"
    react(w, me)
    assert tv.state == "wet"


def test_a_step_no_use_does_gets_its_use_written_and_planned_again(monkeypatch):
    """A "new:" step gets its use written, and the planner plans again with it."""
    from rehearsal import llm
    from rehearsal.actions import Ask, ItemPlan, Plans, PlanStep, plan_all
    from rehearsal.writer import BlockDraft as B, Rules, UseDraft
    w = server.load_scenario("thanksgiving")
    me = w.player()

    def answer(use):
        st = PlanStep(text="water the plant", move_to="", door="", minutes=1, use=use)
        return Plans(plans=[ItemPlan(item="do", summary="water the plant", feasible=True, why_not="", steps=[st])])

    water = UseDraft(on="plant", label="Water {the}", for_each_person=False, if_state="", if_holding="",
                     blocks=[B(block="go", value="here", on_held=False), B(block="state", value="watered", on_held=False)])
    answers = [answer("new:plant16:water it"), _rules(uses=[water]), answer("plant16:Water {the}")]
    monkeypatch.setattr(llm, "ask_checked", lambda b, s, p, schema, check, **k: (answers.pop(0), []))
    p = plan_all("cli", w, [Ask(item="do", who=me.id, words="water the plant")])["do"]
    assert p.steps[0].use == "plant16:Water {the}" and not p.steps[0].problem and not answers


def test_a_new_use_turned_down_goes_back_to_the_planner_with_the_reason(monkeypatch):
    """The planner asks for "drink half of it"; the writer says it's a condition, not a use. The planner hears why
    and plans again: "act" with the beer's condition."""
    from rehearsal import llm
    from rehearsal.actions import Ask, ItemPlan, Plans, PlanStep, plan_all
    from rehearsal.state import ThingCondition
    w = server.load_scenario("thanksgiving")
    me = w.player()
    beer = next(t for t in w.things if t.kind == "beer")

    def answer(use, conditions=()):
        st = PlanStep(text="drink half the beer", move_to="", door="", minutes=1, use=use, conditions=list(conditions))
        return Plans(plans=[ItemPlan(item="do", summary="drink half", feasible=True, why_not="", steps=[st])])

    prompts = []
    answers = [answer(f"new:{beer.id}:drink half of it"), _rules(possible=False, why_not="a condition: half drunk"),
               answer("act", [ThingCondition(thing=beer.id, condition="half drunk")])]
    monkeypatch.setattr(llm, "ask_checked", lambda b, s, p, schema, check, **k: (prompts.append(p), answers.pop(0))[1:] + ([],))
    p = plan_all("cli", w, [Ask(item="do", who=me.id, words="drink half the beer")])["do"]
    assert p.steps[0].use == "act" and p.steps[0].conditions[0].condition == "half drunk" and not p.steps[0].problem
    assert "a condition: half drunk" in prompts[-1]


def test_another_persons_planned_step_says_how_others_see_it():
    """Another person's planned step needs others_see; the player's own steps don't."""
    from rehearsal.actions import ActionPlan, Ask, ItemPlan, Plans, PlanStep, errand_steps, plan_problems
    w = server.load_scenario("roommates")
    step = PlanStep(text="take a water from the fridge", move_to="", door="", minutes=0.5, use="wait")
    plans = Plans(plans=[ItemPlan(item="errand 1", summary="", feasible=True, why_not="", steps=[step]),
                         ItemPlan(item="do", summary="", feasible=True, why_not="", steps=[step])])
    asks = [Ask(item="errand 1", who="jordan", words="get a water"), Ask(item="do", who=w.player().id, words="get a water")]
    assert [(i, x) for i, _, x in plan_problems(w, asks, plans)] == [
        ("errand 1", 'item "errand 1" step 1 ("take a water from the fridge") has no others_see.')]
    seen = step.model_copy(update={"others_see": "takes a water from the fridge"})
    assert errand_steps(ActionPlan(summary="", feasible=True, why_not="", steps=[seen]))[0].text == "takes a water from the fridge"


def test_an_alias_never_hides_a_kind_of_that_name():
    """A kind made later (the workshop, make_object) wins over another kind's alias with the same name."""
    from rehearsal import catalog
    catalog.add_entries({"jacuzzi tub": {"category": "plumbing", "aliases": ["spa"], "size": [2, 2],
                                         "look": [{"rect": [0, 0, "w", "h"], "fill": "#85c1e9"}]}})
    assert catalog.ALIASES.get("spa") == "jacuzzi tub"
    catalog.add_entries({"spa": {"category": "plumbing", "size": [1, 1], "look": [{"rect": [0, 0, "w", "h"], "fill": "#85c1e9"}]}})
    assert "spa" not in catalog.ALIASES and "spa" in catalog.KINDS


def test_try_scenario_finds_what_people_cant_do_here(monkeypatch):
    """try_scenario (trial.py) finds missing objects, wrong states, standing sitters and unplannable activities."""
    from rehearsal import actions, draft, llm, trial
    from rehearsal.actions import ActionPlan
    d = draft.Draft()
    d.data = json.loads(json.dumps(server.load_scenario("thanksgiving").model_dump(mode="json")))
    d.backend = "cli"
    assert "not tried since the last change" in d.run("look", {})[0]
    w = d.world()[0]
    standing = next(c for c in w.characters if c.id == "priya")  # at the island, not on a seat

    def fake_ask_json(backend, system, prompt, model):
        assert model is trial.TextCheck and "tv15" in prompt and "PERSON mom" in prompt
        return trial.TextCheck(named=[
            trial.Named(source="activity mom", words="the turkey", thing="turkey", object_id="oven", state=""),
            trial.Named(source="activity priya", words="cheese on a platter", thing="platter", object_id="", state=""),
            trial.Named(source="activity dad", words="watching football", thing="TV", object_id="tv15", state="off")],
            seated=[trial.Seated(who="priya", words="sitting on the sofa", on="sofa14"),
                    trial.Seated(who="biscuit", words="lying on the kitchen floor", on="")])
    monkeypatch.setattr(llm, "ask_json", fake_ask_json)
    asked = []

    def fake_plan_all(backend, w_, asks):
        asked.extend(a.item for a in asks)
        plan = lambda use: ActionPlan(summary="", feasible=True, why_not="", steps=[_step("x", use)])
        out = {a.item: plan("sofa14:Sit on {the}") for a in asks}
        out["activity mom"] = plan("wait")
        out["try 1"] = ActionPlan(summary="", feasible=False, why_not="there's no dishwasher", steps=[])
        return out
    monkeypatch.setattr(actions, "plan_all", fake_plan_all)
    msg, ok = d.run("try_scenario", {"tries": ["load the dishwasher", "sit with Nani"]})[:2]
    assert ok, msg
    assert {"activity mom", "activity dad", "try 1", "try 2"} <= set(asked)
    assert "no platter on the map" in msg and "tv15 is on (the text needs off)" in msg
    assert f"Priya is \"sitting on the sofa\" but starts standing at {list(standing.pos)}, not on sofa14" in msg
    assert "Biscuit" not in msg.split("CHECK")[0]  # the floor needs no seat
    assert "the player: \"load the dishwasher\" can't be done here: there's no dishwasher" in msg
    assert "Mom: \"fussing over the turkey at the stove\" was planned only as wait" in msg
    assert "no turkey" not in msg  # the turkey is in the oven: found
    look = d.run("look", {})[0]
    assert "no platter on the map" in look and "not tried since" not in look
    d.run("change_furniture", {"id": "tv15", "state": "off"})
    assert "not tried since the last change" in d.run("look", {})[0]
    d.backend = "mock"
    assert not d.run("try_scenario", {"tries": []})[1]


def test_a_map_with_no_landmarks_can_be_planned_on():
    """The place description and perception don't need a landmark."""
    from rehearsal.actions import place_description
    from rehearsal.perception import perceive
    w = server.load_scenario("roommates")
    w.room.spots = {}
    assert "near nothing in particular" in place_description(w)
    assert "standing." in perceive(w, w.char("jordan")) or "sitting on" in perceive(w, w.char("jordan"))


def test_the_builder_cant_finish_with_problems_left(monkeypatch):
    """A builder run that stops with problems left is sent back up to 3 times; leftovers go to the gap log."""
    from rehearsal import agent, draft
    s = agent.BuildSession("cli")
    s.draft.data = json.loads(json.dumps(server.load_scenario("roommates").model_dump(mode="json")))
    for c in s.draft.data["characters"]:
        c["when_upset"] = "goes quiet"
    prompts = []

    def fake_claude(prompt):
        prompts.append(prompt)
        if len(prompts) == 1:  # the request: it edits, and stops without trying
            s.draft.run("change_furniture", {"id": "pasta_pot", "label": "the big pot"})
            s._say("agent", "Done: Sam's pasta pot is the big pot now.")
        elif len(prompts) == 2:  # sent back: it tries, and the try finds something
            s.draft.tried = (s.draft.version, ["Sam is \"cooking pasta\" but stove is off"])
        else:  # sent back again: it fixes that and tries again
            s.draft.run("change_furniture", {"id": "stove", "state": "on"})
            s.draft.tried = (s.draft.version, [])
            s._say("agent", "I also turned the stove on, since Sam's cooking.")
    monkeypatch.setattr(s, "_claude", fake_claude)
    s.running = True
    s._run("make the pasta pot bigger")
    assert len(prompts) == 3
    assert "not tried since the last change" in prompts[1] and "stove is off" in prompts[2]
    assert "YOU STOPPED, BUT THESE PROBLEMS ARE LEFT" in prompts[1]
    chat = [m.text for m in s.chat]
    assert chat == ["Done: Sam's pasta pot is the big pot now.", "I also turned the stove on, since Sam's cooking."]
    s2 = agent.BuildSession("cli")
    s2.draft.data = s.draft.data
    calls = []
    monkeypatch.setattr(s2, "_claude", lambda p: calls.append(p) or s2.draft.run("change_furniture", {"id": "stove", "state": "off"}))
    s2.running = True
    s2._run("turn the stove off")
    assert len(calls) == 4 and "This is your last try" in calls[3] and "last try" not in calls[2]
    log = (draft.GAPS_DIR / "gaps.jsonl").read_text()
    assert '"kind": "left at finish"' in log and "not tried since the last change" in log
    assert draft.problems_left(s2.draft) and s2.draft.world()[0] is not None  # problems, but it can be played


def test_what_someone_starts_holding_is_a_real_kind():
    """Starting holdings must name a kind; "area:<name>" is a place like the plain name."""
    from rehearsal import draft
    from rehearsal.world_map import resolve
    d = draft.Draft()
    d.data = json.loads(json.dumps(server.load_scenario("thanksgiving").model_dump(mode="json")))
    assert d.run("change_person", {"id": "marcus", "holding": ["his phone"]})[1]
    msg, ok = d.run("change_person", {"id": "priya", "holding": ["two drinks"]})[:2]
    assert not ok and "'two drinks'" in msg
    w = server.load_scenario("thanksgiving")
    assert resolve(w, "area:kitchen", "mom") == resolve(w, "kitchen", "mom") is not None


def test_the_builder_keeps_one_conversation_per_build(monkeypatch):
    """Later requests resume the first claude conversation; if that fails, a new one gets the recent chat."""
    from rehearsal import agent
    s = agent.BuildSession("cli")
    s.draft.data = json.loads(json.dumps(server.load_scenario("roommates").model_dump(mode="json")))
    for c in s.draft.data["characters"]:
        c["when_upset"] = "goes quiet"
    runs = []
    gone = {"fail": False}

    def fake_run(prompt, session):
        runs.append((prompt, session))
        if gone["fail"] and session[0] == "--resume":
            raise RuntimeError("No conversation found")
        s._say("agent", "ok")
    monkeypatch.setattr(s, "_claude_run", fake_run)
    s.running = True
    s.chat.append(agent.Message(who="you", text="make it a Friday"))
    s._run("make it a Friday")
    s.chat.append(agent.Message(who="you", text="add a plant"))
    s._run("add a plant")
    (p1, s1), (p2, s2) = runs
    assert s1[0] == "--session-id" and s2 == ["--resume", s1[1]]
    assert "THE DRAFT NOW" in p2 and "There's no draft yet" not in p2 and "EARLIER IN THIS CONVERSATION" not in p2
    gone["fail"] = True
    s.chat.append(agent.Message(who="you", text="add a lamp"))
    s._run("add a lamp")
    assert runs[-2][1][0] == "--resume" and runs[-1][1][0] == "--session-id" and runs[-1][1][1] != s1[1]
    assert "EARLIER IN THIS CONVERSATION" in runs[-1][0] and "add a plant" in runs[-1][0]


def test_the_builder_cant_set_states_or_event_places_that_dont_exist():
    """States, mood-rule states and event places that don't exist are sent back."""
    from rehearsal import draft
    d = draft.Draft()
    d.data = json.loads(json.dumps(server.load_scenario("thanksgiving").model_dump(mode="json")))
    msg, ok = d.run("change_furniture", {"id": "tv15", "state": "playing"})[:2]
    assert not ok and "no state 'playing'" in msg and "off, on" in msg
    assert d.run("change_furniture", {"id": "tv15", "state": "off"})[1]
    msg, ok = d.run("set_bothers", {"person": "nani", "bothers": [{"label": "TV blaring", "mood": -3, "near": "tv", "state": "loud"}]})[:2]
    assert not ok and "no state 'loud'" in msg
    ev = {"id": "timer", "earliest_minute": 5, "text": "The oven timer goes off.", "everyone": False, "thoughts": [], "moves": [], "needs": []}
    msg, ok = d.run("set_event", {**ev, "at": "the_garage"})[:2]
    assert not ok and "'the_garage'" in msg
    msg, ok = d.run("set_event", {**ev, "at": "oven", "moves": [{"character": "mom", "place": "the moon"}]})[:2]
    assert not ok and "can't go to 'the moon'" in msg
    assert d.run("set_event", {**ev, "at": "oven", "moves": [{"character": "mom", "place": "at:oven"}]})[1]
