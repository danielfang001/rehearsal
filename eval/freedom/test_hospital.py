"""The hospital ward (scenarios/hospital.json): visiting Grandpa after his fall."""


def test_go_in_and_sit_by_grandpa(play):
    g = play("hospital")
    g.do("open the door to Grandpa's room, go in and sit in the visitor's chair")
    assert g.area("you") == "Grandpa's room", f"you're in {g.area('you')}"
    assert g.seat("you") == "visitor_chair", f"you're on {g.seat('you') or 'nothing'}"


def test_turn_off_his_tv(play):
    g = play("hospital")
    g.do("go into Grandpa's room and turn off the TV")
    assert g.state("tv") == "off"


def test_bring_grandpa_a_banana(play):
    g = play("hospital")
    g.do("get a banana from the fruit bowl in the waiting room and bring it to Grandpa")
    assert g.holds("Walt", "banana"), f"Walt holds {g.held('Walt')}, you hold {g.held('you')}"


def test_ask_the_nurse_out_of_his_earshot(play):
    """Talk to Ana at the nurses' station with Grandpa's door shut: he shouldn't hear."""
    g = play("hospital")
    g.do("go to the nurses' station and stand next to Ana")
    assert g.state("door_room") == "closed"
    g.say("Is he really not able to live alone anymore?")
    assert g.heard("Ana", "live alone") == "clear"
    assert g.heard("Walt", "live alone") != "clear", "Walt heard it through a closed door down the hall"


def test_fetch_beth(play):
    """Go to the waiting room, ask Beth to come with you; she should come to Grandpa's room."""
    g = play("hospital")
    g.do("go to the waiting room and stand next to Beth")
    g.say("Beth, come with me. Let's tell him together.")
    g.do("walk back to Grandpa's room")
    g.wait(2)
    assert g.area("you") == "Grandpa's room"
    assert g.area("Beth") in ("Grandpa's room", "hallway"), f"Beth is in {g.area('Beth')}"


def test_go_out_to_the_car(play):
    g = play("hospital")
    g.do("walk out the exit to my car in the parking lot")
    assert g.area("you") == "parking lot", f"you're in {g.area('you')}"
    assert g.near("you", "your_car") <= 2


def test_glass_of_water_for_grandpa(play):
    g = play("hospital")
    g.do("go into Grandpa's room, fill a glass of water at the sink and give it to him")
    assert g.holds("Walt", "water"), f"Walt holds {g.held('Walt')}, you hold {g.held('you')}"


def test_hand_grandpa_his_phone(play):
    g = play("hospital")
    g.do("go into Grandpa's room and hand him his phone")
    assert g.holds("Walt", "phone"), f"Walt holds {g.held('Walt')}, you hold {g.held('you')}"
