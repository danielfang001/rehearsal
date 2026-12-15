"""Offline checks of the replay stages that don't need Claude: playing a script, the number checks, what a
variant changed, and the report.

    cd backend && REHEARSAL_BACKEND=mock uv run pytest ../eval/replay/test_replay.py -q
"""

import json
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import stages  # noqa: E402
from rehearsal.scenes import MockDirector  # noqa: E402

CAFE = HERE.parent.parent / "backend" / "scenarios" / "cafe.json"


def moment() -> stages.Moment:
    return stages.Moment(
        id="no-to-leo", title="Saying no to Leo", usable=True, why_not="", player="You", others=["Leo"],
        place="café", start="at Leo's table", before="...", before_lines="", outcome="He took it well.", outcome_lines="",
        rehearsed_prediction="", prediction_lines="",
        script=[stages.Step(kind="say", text="I'm sorry, I can't join.", minutes=0, lines=""),
                stages.Step(kind="event", text="The espresso machine screams.", minutes=0, lines=""),
                stages.Step(kind="wait", text="", minutes=1, lines="")],
        checks=[], rubric=[])


def ck(kind, who="Leo", of="", lo=-100, hi=100):
    return stages.Check(kind=kind, who=who, of=of, min=lo, max=hi, why="")


def built(folder: Path, sub: str, leo_today: str = "", leo_voice: str = "") -> None:
    out = folder / "no-to-leo" / sub
    (out / "characters").mkdir(parents=True)
    cafe = json.loads(CAFE.read_text())
    cafe["characters"][0]["pos"] = [9, 10]  # the player sits down next to Leo, close enough to be heard clearly
    leo = cafe["characters"][1]
    leo["today"], leo["voice"] = leo_today, leo_voice
    (out / "scenario.json").write_text(json.dumps(cafe))


def test_play_checks_variants_report(tmp_path):
    m = moment()
    built(tmp_path, "built")
    built(tmp_path, "variants/upset", leo_today="the investor just cancelled", leo_voice="short, clipped")
    (tmp_path / "no-to-leo" / "branches.json").write_text(json.dumps(stages.Branches(
        reactions=[stages.Reaction(id="fine", label="Takes it well", source="real", description="", signs=[], lines="",
                                   checks=[ck("stays"), ck("opinion_change", of="You", lo=-5, hi=20)]),
                   stages.Reaction(id="hurt", label="Hurt", source="rehearsal", description="", signs=[], lines="",
                                   checks=[ck("opinion_change", of="You", lo=-100, hi=-5)])],
        variants=[stages.Variant(id="upset", aims_at="hurt", change="Same morning, but the investor cancelled.", why="")]).model_dump()))

    stages.play({}, tmp_path, m, runs=2, director=MockDirector())
    runs = json.loads((tmp_path / "no-to-leo" / "runs.json").read_text())
    assert sorted({r["setup"] for r in runs}) == ["base", "upset"] and len(runs) == 4
    r = runs[0]
    assert any(l["player"] and "can't join" in l["text"] for l in r["lines"])
    assert any(l["kind"] == "event" and "espresso" in l["text"] for l in r["lines"])

    fits = stages.check([ck("stays"), ck("opinion_change", of="You", lo=-5, hi=20), ck("stays", who="Nobody")], r, "You")
    assert fits[0]["ok"] and fits[1]["value"] == 4 and fits[1]["ok"]  # the offline rules: "sorry" is +4 opinion
    assert not fits[2]["ok"] and "no Nobody" in fits[2]["note"]

    diff = stages.identity_diff(tmp_path / "no-to-leo" / "built", tmp_path / "no-to-leo" / "variants" / "upset")
    assert [c["field"] for c in diff["situation"]] == ["today"]
    assert [c["field"] for c in diff["identity"]] == ["voice"]  # a variant shouldn't change how he talks
    (tmp_path / "no-to-leo" / "identity.json").write_text(json.dumps({"upset": diff}))

    # judge by hand: base runs read as "fine", the upset variant's as "fine" and a new reaction
    for r, closest in zip(runs, ["fine", "fine", "fine", "new"]):
        r["judge"] = {"believable": 4, "believable_why": "", "in_character": True, "character_note": "",
                      "closest": closest, "new_label": "sulks" if closest == "new" else "", "note": ""}
        r["fits"] = stages.check([ck("opinion_change", of="You", lo=-5, hi=20)], r, "You") if closest == "fine" else []
    # beat by beat: "fine" has two beats, both after the player's first line (step 1)
    steps = stages.step_of_lines(runs[0]["lines"], m.script)
    assert steps[0] == 1 and max(steps) == 3  # the first line is the player's own (step 1); all 3 steps found, in order
    first_after = steps.index(1)  # the player's line itself
    leo = next(i for i, l in enumerate(runs[0]["lines"]) if i > first_after and not l["player"] and l["kind"] == "speech")
    beats = {"fine": [{"id": "1", "what": "says it's fine", "words": "No worries", "after_step": 1, "tone": "warm", "lines": ""},
                      {"id": "2", "what": "changes the subject", "words": "", "after_step": 3, "tone": "neutral", "lines": ""}]}
    (tmp_path / "no-to-leo" / "beats.json").write_text(json.dumps(beats))
    def matches(tone: str) -> list:
        return [{"reaction": "fine", "beat": "1", "line": leo + 1, "strength": "same_move", "tone": tone, "note": ""},
                {"reaction": "fine", "beat": "2", "line": leo + 1, "strength": "same_meaning", "tone": "neutral", "note": ""}]
    for r in runs:
        r["judge"]["matches"] = matches("warm")
        r["judges"] = [r["judge"]]
    # the same move in the wrong tone doesn't count; nor does it when a second pass disagrees
    hostile = {**runs[0], "judges": [{**runs[0]["judge"], "matches": matches("hostile")}]}
    assert not stages.beat_hits(hostile, beats, m.script)["fine"]["crossed"]
    split = {**runs[0], "judges": [runs[0]["judge"], {**runs[0]["judge"], "matches": matches("hostile")}]}
    h = stages.beat_hits(split, beats, m.script)["fine"]["hits"][0]
    assert not h["hit"] and not h["passes_agree"]
    hit = stages.beat_hits(runs[0], beats, m.script)["fine"]
    assert hit["hits"][0]["in_window"] and hit["crossed"]
    # beat 2 came after step 3 in the show; a line right after step 1 is 2 steps early, outside a window of 1
    assert not hit["hits"][1]["in_window"] and hit["followed"] == 1
    assert stages.beat_hits(runs[0], beats, m.script, window=2)["fine"]["followed"] == 2
    for r in runs:
        r["beats"] = stages.beat_hits(r, beats, m.script)
    (tmp_path / "no-to-leo" / "runs.json").write_text(json.dumps(runs))
    rep = stages.report({}, tmp_path, m)
    fine = next(b for b in rep["beats"] if b["reaction"] == "fine")
    assert fine["crossed"] == 4 and [b["hits"] for b in fine["beats"]] == [4, 0]
    assert len(fine["beats"][1]["found"]) == 4  # found, but at the wrong time
    assert rep["summary"]["real_crossed"]
    s = rep["summary"]
    assert s["believable"] == 4 and s["real_reached"] and s["reached"] == ["fine"] and s["new"] == ["new: sulks"]
    upset = next(x for x in rep["setups"] if x["id"] == "upset")
    assert upset["hits"] == 0 and upset["steered"] is False
    assert rep["failures"]["didnt_steer"] == ["upset"]
    assert rep["failures"]["identity_changed"][0]["field"] == "voice"
    assert not rep["ok"]  # its only variant didn't steer


def test_other_example_becomes_a_moment():
    ex = stages.OtherExample(title="Quitting", player="Ana", others=["Raj"], situation="Raj is my boss.", start="his office",
                             script=["I'm leaving.", "My last day is Friday."], problem="He walks out of his own office.",
                             signs=["Raj leaves by the walkout rule"])
    m = stages._example_moment(ex, "x-check-1-1")
    assert m.player == "Ana" and m.script[0].kind == "walk" and m.script[0].text == "Raj"
    assert [s.text for s in m.script[1:]] == ex.script and all(s.kind == "say" for s in m.script[1:])
    assert stages._first_name("Her dad, Rob, who lent her the car") == "Rob" and stages._first_name("A 17-year-old, Maya") == "Maya"
    r = {"setup": "check", "run": 0, "lines": [{"kind": "event", "text": "Raj has had enough and walks out.", "player": False, "who": ""}],
         "start": {"Raj": {"mood": 40, "opinion": {"Ana": 50}}, "Ana": {"mood": 50, "opinion": {}}},
         "end": {"Raj": {"mood": 10, "opinion": {"Ana": 45}, "status": "left"}, "Ana": {"mood": 50, "opinion": {}, "status": "present"}}}
    f = stages.try_facts(r, ["Raj"])
    assert list(f["people"]) == ["Raj"] and f["people"]["Raj"]["left_by_walkout_rule"] and f["people"]["Raj"]["opinion_change"] == {"Ana": -5}


def test_walk_step_brings_the_player_over():
    from rehearsal.layout import resolve_scenario
    d = json.loads(CAFE.read_text())
    resolved, _ = resolve_scenario(d)
    you = next(c for c in resolved["characters"] if c.get("is_player"))
    leo = next(c for c in resolved["characters"] if not c.get("is_player"))
    far = max(((x, y) for x in range(resolved["room"]["width"]) for y in range(resolved["room"]["height"])),
              key=lambda t: abs(t[0] - leo["pos"][0]) + abs(t[1] - leo["pos"][1]))
    you["pos"] = list(far)
    m = stages.Moment(id="w", title="", usable=True, why_not="", player="You", others=[leo["name"]], place="", start="",
                      before="", before_lines="", outcome="", outcome_lines="", rehearsed_prediction="", prediction_lines="",
                      script=[stages.Step(kind="walk", text=leo["name"], minutes=0, lines="")], checks=[], rubric=[])
    r = stages.play_once(resolved, m, MockDirector(), 0)
    end = r["end"][leo["name"]]["pos"]
    assert max(abs(r["player_pos"][0] - end[0]), abs(r["player_pos"][1] - end[1])) <= 2, (r["player_pos"], end, far)
