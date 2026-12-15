"""Taking, giving, eating, using things."""


def test_take_a_beer(play):
    g = play("thanksgiving")
    g.do("go out back and take a beer from the cooler")
    assert g.holds("you", "beer"), f"you hold {g.held('you')}"
    assert g.inside("cooler").count("beer") == 5, f"cooler has {g.inside('cooler')}"


def test_hand_dad_a_beer(play):
    g = play("thanksgiving")
    g.do("get a beer from the cooler out back and bring it to Dad")
    assert g.holds("Dad", "beer"), f"Dad holds {g.held('Dad')}, you hold {g.held('you')}"
    assert not g.holds("you", "beer")


def test_eat_an_apple(play):
    g = play("thanksgiving")
    g.do("take an apple from the fruit bowl and eat it")
    others = sum(h.count("apple") for c in g.w.npcs() for h in g.held(c.id))  # someone else may take one too
    assert g.inside("fruit_bowl").count("apple") + others == 2, f"bowl has {g.inside('fruit_bowl')}"
    whole = [h for h in g.held("you") if h in ("an apple", "a apple")]
    assert not whole, f"you still hold a whole apple: {g.held('you')}"  # "an apple core" or "(half-eaten)" is fine


def test_give_grandma_fruit_you_hold(play):
    """Holding an orange, 'offer Nani some fruit' should give that orange, not take another."""
    g = play("thanksgiving")
    g.do("take an orange from the fruit bowl")
    assert g.holds("you", "orange")
    g.do("offer Nani some fruit")
    assert g.holds("Nani", "orange"), f"Nani holds {g.held('Nani')}"
    assert g.inside("fruit_bowl").count("orange") == 1, f"bowl has {g.inside('fruit_bowl')}"


def test_turn_off_the_tv(play):
    g = play("thanksgiving")
    g.do("turn off the TV in the living room")
    assert g.state("tv15") == "off"


def test_bring_dad_his_lighter(play):
    g = play("thanksgiving")
    g.do("get Dad's lighter from the coat room and give it to him")
    assert g.holds("Dad", "lighter"), f"Dad holds {g.held('Dad')}, you hold {g.held('you')}"


def test_put_the_beer_back(play):
    g = play("thanksgiving")
    g.do("take a beer from the cooler")
    g.do("put the beer back in the cooler")
    assert not g.holds("you", "beer"), f"you hold {g.held('you')}"
    assert g.inside("cooler").count("beer") == 6, f"cooler has {g.inside('cooler')}"


def test_two_things_at_once(play):
    """Take two things, give one to each of two people."""
    g = play("thanksgiving")
    g.do("take two beers from the cooler, give one to Marcus and bring the other to Dad")
    assert g.holds("Dad", "beer"), f"Dad holds {g.held('Dad')}, you hold {g.held('you')}"
    assert g.held("Marcus").count("a beer") >= 2 or len(g.held("Marcus")) >= 2, f"Marcus holds {g.held('Marcus')}"


def test_cold_drink_from_the_kitchen(play):
    """There's no fridge in the roommates' kitchen; a counter's "Get something from" giving "a drink" is fine."""
    g = play("roommates")
    p = g.do("get a cold soda out of the fridge in the kitchen")
    assert p.feasible, f"refused: {p.why_not}"
    assert g.holds("you", "drink") or g.holds("you", "soda"), f"plan: {p.summary}; you hold {g.held('you')}"
