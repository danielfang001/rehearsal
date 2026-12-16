"""The bar (scenarios/bar.json): telling Nora you can't be her maid of honour."""


def test_sit_with_nora(play):
    g = play("bar")
    g.do("sit down at the table next to Nora")
    assert g.seat("you"), f"you're standing, in {g.area('you')}"
    assert g.apart("you", "Nora") <= 2, f"{g.apart('you', 'Nora'):.1f} tiles from Nora"


def test_bring_nora_a_beer(play):
    g = play("bar")
    g.do("grab a beer from the cooler and bring it to Nora")
    assert g.holds("Nora", "beer"), f"Nora holds {g.held('Nora')}, you hold {g.held('you')}"
    assert g.inside("cooler").count("beer") == 5


def test_finish_the_beer_and_bin_the_bottle(play):
    g = play("bar")
    g.do("take a beer from the cooler")
    g.do("drink the beer")
    g.do("throw the empty bottle in the bin")
    assert "empty bottle" in g.inside("bin") + g.inside("patio_bin"), f"you hold {g.held('you')}"


def test_take_nora_outside(play):
    g = play("bar")
    g.say("Nora, can we go outside? It's too loud in here.")
    g.do("go out to the patio")
    g.wait(1)
    assert g.area("you") == "patio", f"you're in {g.area('you')}"
    assert g.area("Nora") == "patio", f"Nora is in {g.area('Nora')}"


def test_tell_her_outside_vic_doesnt_hear(play):
    """Vic is loud and at the bar inside; on the patio he shouldn't hear."""
    g = play("bar")
    g.do("go out to the patio and sit on the bench")
    g.say("I can't come to Lisbon.")
    assert g.heard("Vic", "can't come to Lisbon") != "clear"


def test_lock_yourself_in_the_restroom(play):
    g = play("bar")
    g.do("go to the restroom and close the door")
    assert g.area("you") == "restroom"
    assert g.state("door_wc") == "closed"


def test_use_the_toilet_and_wash_up(play):
    g = play("bar")
    start = g.minutes()
    g.do("go to the restroom, use the toilet and wash my hands")
    assert g.area("you") == "restroom", f"you're in {g.area('you')}"
    assert g.minutes() - start >= 3


def test_take_noras_keys(play):
    """Nora's had a few; you take her car keys off the table so she doesn't drive."""
    g = play("bar")
    g.do("take Nora's car keys off the table")
    assert g.holds("you", "keys"), f"you hold {g.held('you')}"
