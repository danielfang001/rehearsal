"""Make a job's map and cast with the game's own builder, from a description, the way a player would ask for it.

    cd backend && uv run python games/build_job.py bank       # writes games/built/bank/

The builder runs in a private backend (eval/replay's Backend), answers its own questions from the description, and
saves scenario.json, map.png and builder.json (its chat, steps and problems) in games/built/<job>/. Kinds it makes
and its gap reports go there too, never into your own catalog. Then the job is edited by hand on top.
"""
import os
import sys
from pathlib import Path
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "eval" / "replay"))

REQUESTS = {
    "bank": ("Jules", """I'm Jules, the player. This is a heist game: I'm going to rob a small neighbourhood bank branch,
Harbor Savings, on a Friday at 3:35 pm, 25 minutes before it closes. No weapons: it's all talk, timing and nerve.

The branch: a lobby off the street with a glass front door, a waiting bench and a long counter with two teller
windows. Behind the counter, the tellers' area. A glass-walled manager's office off the lobby. A back hallway behind
the tellers with a small break room (a table, chairs, a coffee machine), a staff toilet, and a steel back door to
the alley where the staff smoke. The vault room is off the back hallway behind a locked steel door that only opens
with the manager's keycard. In the vault room, a cash cart loaded with deposit bags waiting for the armoured-car
pickup at 4:15. Outside: the sidewalk and street at the front, the alley at the back.

The people:
- Dolores Reyes, the branch manager, 50s, proud of her branch, hates surprises from head office. She keeps the
  vault keycard on a lanyard, so she holds it. She's at her desk in her office. At 3:50 she goes to the break room
  to phone head office and puts the keycard down on the break room table while she talks.
- Marcus Bell, a teller, 24, two weeks into the job, chatty, believes anyone who sounds official, and tells Dolores
  everything. At his teller window.
- Hank Kowalski, the security guard, 61, hard of hearing, retires next month. Stands by the front door. At 3:55 he
  goes out the back door to the alley for a ten-minute smoke.
- Ida Kim, an elderly customer at the other teller window, depositing a jar of coins. Notices everything, loves to
  talk.
- Tess Alvarez, an off-duty police officer in plain clothes, waiting on the bench to cash a cheque. The real
  danger: she notices people who are where they shouldn't be.
- The armoured-car courier is due at 4:15. Nobody at the branch has met this week's courier.

I start on the sidewalk outside the front door."""),
    "detective": ("Sam Ortiz", """I'm the player, Detective Sam Ortiz. A detective game: tonight, during a family dinner
party, someone steals a sapphire brooch, and I have to find out who.

The place: the Ashgrove house, a big old two-storey house on a winter evening. Eleanor Ashgrove's 65th birthday
dinner. Ground floor: a front hall with the front door, a coat rack where the guests' coats hang, and the stairs up;
a dining room with a long table and chairs; a living room with a sofa, armchairs and a fireplace; a kitchen with a
back door to the garden; a small downstairs toilet. Upstairs: Eleanor's bedroom, with a dresser and the jewelry box
on it where her late mother's sapphire brooch is kept; a guest bedroom; a bathroom; the landing. Outside: the front
garden and the street, where my car is parked, and the back garden.

The people (everyone but Eleanor is a suspect):
- Eleanor Ashgrove, the host, widowed, sharp, sentimental about the brooch.
- Theo Ashgrove, her son, 35, charming, owes money to people he shouldn't.
- Victor Lane, Eleanor's fiancé of three months, smooth, and nobody knows much about his past.
- Clara Whitfield, Eleanor's oldest friend, an antiques dealer who valued the brooch last month.
- Mrs. Pell, the housekeeper, thirty years with the family. She serves dinner and sees everything.
- Nina Ashgrove, Theo's younger sister, a nursing student, who wants Victor gone.

At 7:30 pm everyone is downstairs having drinks in the living room; dinner is at 8 in the dining room, dessert at
8:45. I start in my car on the street outside the house."""),
}


def main(job: str) -> None:
    player, request = REQUESTS[job]
    out = HERE / "built" / job
    out.mkdir(parents=True, exist_ok=True)
    os.environ["REHEARSAL_CATALOG_MINE"] = str(out / "catalog")  # kinds the builder makes stay with the job
    os.environ["REHEARSAL_GAPS"] = str(out / "gaps")
    os.environ["REPLAY_DATA"] = str(HERE / "built")  # where stages prints paths from
    import stages  # eval/replay: the private backend and the builder loop
    stages._builder(out, request, SimpleNamespace(before=request, player=player))


if __name__ == "__main__":
    main(sys.argv[1])
