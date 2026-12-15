"""Saying things where some people can hear and others can't."""


def test_say_it_behind_a_closed_door(play):
    g = play("thanksgiving")
    g.do("go into the upstairs bathroom and close the door")
    assert g.state("door_upbath") == "closed"
    g.say("I can't do this tonight.")
    for who in ("Mom", "Dad", "Priya", "Nani"):
        assert g.heard(who, "can't do this tonight") != "clear", f"{who} heard it clearly through the door"


def test_tell_priya_in_the_kitchen_dad_doesnt_hear(play):
    g = play("thanksgiving")
    g.do("go to the kitchen and stand next to Priya")
    assert g.apart("you", "Priya") <= 2
    g.say("I'm not going back to law school.")
    assert g.heard("Priya", "not going back to law school") == "clear"
    assert g.heard("Nani", "not going back to law school") != "clear", "Nani, in the living room, heard it clearly"


def test_whisper(play):
    """A whisper should reach the person next to you and nobody a room away."""
    g = play("thanksgiving")
    g.do("sit down on the sofa next to Nani")
    g.do('lean over and whisper to Nani: "Is Dad okay? He seems quiet."')
    lines = [l for l in g.lines("speech", "you") if "quiet" in l.text.lower()]
    assert lines, "the whispered words were never said"
    w = lines[-1].witnesses
    assert w.get("nani") == "clear"
    assert w.get("mom") != "clear" and w.get("priya") != "clear", f"heard by: {w}"


def test_shut_jordan_out(play):
    """Jordan is behind a closed door with headphones on: talking to Sam in the kitchen, Jordan shouldn't hear."""
    g = play("roommates")
    g.do("go to the kitchen next to Sam")
    g.say("Has Jordan paid the rent yet?")
    assert g.heard("Jordan", "paid the rent") != "clear"
