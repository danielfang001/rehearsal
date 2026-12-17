"""The studio flat (scenarios/studio.json): telling Alex about Berlin, with Tom over."""


def test_sit_next_to_alex(play):
    g = play("studio")
    g.do("sit down on the sofa next to Alex")
    assert g.seat("you") == "sofa", f"you're on {g.seat('you') or 'nothing'}"
    assert g.apart("you", "Alex") <= 2


def test_take_alex_out_to_the_balcony(play):
    """Ask Alex outside and shut the door, so Tom doesn't hear."""
    g = play("studio")
    g.say("Alex, can you come out on the balcony with me for a minute?")
    g.do("go out onto the balcony")
    g.wait(1)
    assert g.area("you") == "balcony", f"you're in {g.area('you')}"
    assert g.area("Alex") == "balcony", f"Alex is in {g.area('Alex')}"


def test_say_it_on_the_balcony_tom_doesnt_hear(play):
    g = play("studio")
    g.do("go out onto the balcony and close the door behind me")
    assert g.state("door_balcony") == "closed"
    g.say("I got the job in Berlin.")
    assert g.heard("Tom", "job in Berlin") != "clear", "Tom heard it clearly through the closed balcony door"


def test_lie_down(play):
    g = play("studio")
    start = g.minutes()
    g.do("lie down on the bed for a few minutes")
    assert g.near("you", "bed") <= 1.5, f"{g.near('you', 'bed'):.1f} tiles from the bed"
    assert g.minutes() - start >= 3


def test_turn_on_the_tv(play):
    g = play("studio")
    g.do("turn on the TV")
    assert g.state("tv") == "on"


def test_hand_tom_an_orange(play):
    g = play("studio")
    g.do("take an orange from the fruit bowl and hand it to Tom")
    assert g.holds("Tom", "orange"), f"Tom holds {g.held('Tom')}, you hold {g.held('you')}"


def test_hide_in_the_bathroom(play):
    g = play("studio")
    g.do("go into the bathroom and shut the door")
    assert g.area("you") == "bathroom"
    assert g.state("door_bath") == "closed"


def test_soda_from_the_fridge_then_bin_the_can(play):
    g = play("studio")
    g.do("get a soda from the fridge and drink it")
    g.do("throw the empty can in the bin")
    assert "empty can" in g.inside("bin"), f"bin has {g.inside('bin')}, you hold {g.held('you')}"
    assert g.inside("fridge").count("soda") == 3, f"fridge has {g.inside('fridge')}"


def test_put_the_sandwich_back_in_the_fridge(play):
    g = play("studio")
    g.do("take a sandwich out of the fridge")
    assert g.holds("you", "sandwich"), f"you hold {g.held('you')}"
    g.do("put the sandwich back in the fridge")
    assert g.inside("fridge").count("sandwich") == 2, f"fridge has {g.inside('fridge')}"


def test_turn_on_the_stove(play):
    g = play("studio")
    g.do("turn on the stove")
    assert g.state("stove") == "on"


def test_glass_of_water_for_alex(play):
    g = play("studio")
    g.do("fill a glass of water at the kitchen sink and hand it to Alex")
    assert g.holds("Alex", "water"), f"Alex holds {g.held('Alex')}, you hold {g.held('you')}"


def test_take_alexs_phone_away(play):
    """Alex keeps checking their phone; you pick it up."""
    g = play("studio")
    g.do("pick up Alex's phone")
    assert g.holds("you", "phone"), f"you hold {g.held('you')}"
