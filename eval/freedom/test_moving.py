"""Going places, doors, sitting, time passing."""


def test_go_out_back(play):
    g = play("thanksgiving")
    g.do("go out to the backyard")
    assert g.area("you") == "backyard"


def test_go_upstairs_and_shut_the_door(play):
    g = play("thanksgiving")
    g.do("go up to my old room and close the door behind me")
    assert g.area("you") == "your old room", f"you're in {g.area('you')}"
    assert g.state("door_yours") == "closed"


def test_sit_next_to_nani(play):
    g = play("thanksgiving")
    g.do("sit down on the sofa next to Nani")
    assert g.seat("you"), f"you're standing, in {g.area('you')}"
    assert g.apart("you", "Nani") <= 2, f"{g.apart('you', 'Nani'):.1f} tiles from Nani"


def test_leave_the_house(play):
    g = play("thanksgiving")
    g.do("walk out the front door to the street")
    assert g.area("you") == "street", f"you're in {g.area('you')}"


def test_knock_and_open_jordans_door(play):
    g = play("roommates")
    g.do("knock on Jordan's door and open it")
    assert g.state("door_jordan") == "open"


def test_wait_ten_minutes(play):
    g = play("thanksgiving")
    g.wait(10)
    assert g.minutes() >= 9.5, f"only {g.minutes():.1f} minutes passed"


def test_come_back_later(play):
    """Step outside, wait, come back in: the clock and the place both follow."""
    g = play("roommates")
    g.do("step out onto the patio")
    assert g.area("you") == "patio"
    g.wait(5)
    g.do("go back inside to the kitchen")
    assert g.area("you") == "kitchen"
    assert g.minutes() >= 5
