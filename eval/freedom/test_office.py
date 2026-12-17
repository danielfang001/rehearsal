"""The office (scenarios/office.json): asking Dana for a raise."""


def test_make_yourself_a_coffee(play):
    g = play("office")
    g.do("go to the kitchen and make myself a coffee")
    assert g.holds("you", "coffee"), f"you hold {g.held('you')}"


def test_bring_dana_a_coffee(play):
    g = play("office")
    g.do("make a coffee for Dana and bring it to her office")
    assert g.holds("Dana", "coffee"), f"Dana holds {g.held('Dana')}, you hold {g.held('you')}"


def test_knock_go_in_and_shut_the_door(play):
    g = play("office")
    g.do("knock on Dana's door, go in and close the door behind me")
    assert g.area("you") == "Dana's office", f"you're in {g.area('you')}"
    assert g.state("door_dana") == "closed"


def test_ask_behind_closed_door(play):
    """Raj is nosy, but he's in the open office: with Dana's door shut he shouldn't hear the ask."""
    g = play("office")
    g.do("go into Dana's office and close the door behind me")
    assert g.state("door_dana") == "closed"
    g.say("Dana, I'd like to talk about a raise.")
    assert g.heard("Dana", "talk about a raise") == "clear"
    assert g.heard("Raj", "talk about a raise") != "clear", "Raj heard it clearly through a closed door"


def test_write_on_the_whiteboard(play):
    """Writing stays on the board for others to see: the board's condition should say so."""
    g = play("office")
    g.do('go into the meeting room and write "Raise: 3 yrs, 2 big clients" on the whiteboard')
    assert g.area("you") == "meeting room"
    assert g.thing("whiteboard").condition, "the whiteboard shows nothing written on it"


def test_eat_a_banana_and_bin_the_peel(play):
    g = play("office")
    g.do("take a banana from the fruit bowl, eat it, and throw the peel in the bin")
    assert "banana peel" in g.inside("kitchen_bin"), f"bin has {g.inside('kitchen_bin')}, you hold {g.held('you')}"
    assert not g.held("you"), f"you still hold {g.held('you')}"


def test_step_outside(play):
    g = play("office")
    g.do("walk out the front door onto the sidewalk")
    assert g.area("you") == "sidewalk", f"you're in {g.area('you')}"


def test_grab_your_phone(play):
    g = play("office")
    g.do("grab my phone")
    assert g.holds("you", "phone"), f"you hold {g.held('you')}"


def test_lunch_from_the_fridge(play):
    g = play("office")
    g.do("get a sandwich out of the kitchen fridge")
    assert g.holds("you", "sandwich"), f"you hold {g.held('you')}"
