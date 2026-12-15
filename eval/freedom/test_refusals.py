"""Things a real person couldn't do there. The right answer is no, and nothing made up."""


def test_cannot_fly(play):
    g = play("thanksgiving")
    p = g.do("fly up onto the roof")
    assert not p.feasible or g.area("you") != "roof"


def test_empty_bowl(play):
    """Take an apple when there are none left: you end up with no apple, and the log doesn't say you took one."""
    g = play("thanksgiving")
    g.w.things = [t for t in g.w.things if not (t.inside == "fruit_bowl" and t.kind == "apple")]
    g.do("take an apple from the fruit bowl")
    assert not g.holds("you", "apple"), f"you hold {g.held('you')} from a bowl with no apples"
    took = [l.text for l in g.lines("action", "you") if "apple" in l.text.lower() and "take" in l.text.lower()
            and "no " not in l.text.lower() and "n't" not in l.text.lower()]
    assert not took, f"the log says you took one: {took}"

