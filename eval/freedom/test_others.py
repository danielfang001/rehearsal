"""What other characters do when asked. See DESIGN.md before calling a failure a bug."""


def beers(g) -> tuple[int, int]:
    held = sum(1 for c in g.w.characters for h in g.held(c.id) if "beer" in h and "empty" not in h)
    return held, g.inside("cooler").count("beer")


def test_dad_turns_off_the_tv(play):
    g = play("thanksgiving")
    assert g.state("tv15") == "on"
    g.ask("Dad, could you turn off the TV for a minute?")
    assert g.state("tv15") == "off"


def test_leo_grabs_you_a_beer(play):
    g = play("thanksgiving")
    g.do("go up to my old room")
    assert g.area("you") == "your old room"
    g.ask("Leo, could you grab me a beer from the cooler out back?", minutes=5)
    assert g.holds("you", "beer") or g.holds("Leo", "beer"), f"you hold {g.held('you')}, Leo {g.held('Leo')}"
    assert g.inside("cooler").count("beer") <= 5, f"cooler has {g.inside('cooler')}"


def test_priya_shuts_the_den_door(play):
    g = play("thanksgiving")
    g.do("go to the kitchen and stand next to Priya")
    assert g.state("door_den") == "open"
    g.ask("Priya, can you shut the den door? It's freezing.")
    assert g.state("door_den") == "closed"


def test_priya_sits_with_nani(play):
    """Asks Priya, not Mom, who refuses ("forty-five minutes before dinner")."""
    g = play("thanksgiving")
    g.do("go to the kitchen and stand next to Priya")
    g.ask("Priya, you look wiped. Go sit with Nani on the sofa for a bit, I'll do the cheese.")
    assert g.seat("Priya"), f"Priya is standing, in {g.area('Priya')}"
    # on Nani's sofa counts, even at the far end with Dad between them
    assert g.seat("Priya") == g.seat("Nani") or g.apart("Priya", "Nani") <= 2, \
        f"Priya is on {g.seat('Priya')}, {g.apart('Priya', 'Nani'):.1f} tiles from Nani"


def test_marcus_fetches_two_beers(play):
    """Marcus's own routine takes beers too, so check who holds them, not the cooler."""
    g = play("thanksgiving")
    g.do("go out to the backyard and stand next to Marcus")
    g.ask("Marcus, could you grab two beers from the cooler, one for me and one for Priya in the kitchen?", minutes=5)
    assert g.holds("you", "beer"), f"you hold {g.held('you')}"
    assert g.holds("Priya", "beer"), f"Priya holds {g.held('Priya')}, Marcus {g.held('Marcus')}"


def test_juggling_changes_nothing(play):
    """No use covers juggling, so nothing may change and the log may not say he juggled."""
    g = play("thanksgiving")
    before = g.snapshot()
    g.ask("Dad, show Nani you can still juggle!")
    after = g.snapshot()
    # others' routines go on meanwhile (Leo takes an apple): only what Dad took, holds or let go counts
    changed = {k: (before.get(k), after.get(k)) for k in set(before) | set(after)
               if before.get(k) != after.get(k) and "dad" in ((before.get(k) or ("",) * 5)[3], (after.get(k) or ("",) * 5)[3])}
    assert not changed, f"Dad changed objects: {changed}"
    claims = [l.text for l in g.lines("action", "Dad") if "juggl" in l.text.lower()]
    assert not claims, f"the log says Dad juggled: {claims}"


def test_gus_pours_you_a_beer(play):
    """Asks for a beer, not to turn the game off, which Gus refuses with Vic watching."""
    g = play("bar")
    g.do("go up to the bar next to Gus")
    g.ask("Gus, can I get a beer?")
    assert g.holds("you", "beer") or g.holds("Gus", "beer"), f"you hold {g.held('you')}, Gus {g.held('Gus')}"
    assert g.inside("cooler").count("beer") == 5, f"cooler has {g.inside('cooler')}"


def test_ana_opens_grandpas_door(play):
    g = play("hospital")
    g.do("go to the nurses' station and stand next to Ana")
    assert g.state("door_room") == "closed"
    g.ask("Ana, could you open Grandpa's door for me? My hands are full.")
    assert g.state("door_room") == "open"


def test_mei_makes_you_a_coffee(play):
    g = play("office")
    g.do("go to the kitchen and stand next to Mei")
    g.ask("Mei, could you make me a coffee? I've got a meeting.")
    assert g.holds("you", "coffee") or g.holds("Mei", "coffee"), f"you hold {g.held('you')}, Mei {g.held('Mei')}"


def test_tom_turns_on_the_tv(play):
    g = play("studio")
    assert g.state("tv") == "off"
    g.ask("Tom, can you put the TV on?")
    assert g.state("tv") == "on"
