"""What a character looks like. The frontend draws faces and pawns from this.

People: skin, hair, beard, glasses. Animals (`species` is anything but "person": dog, cat, bird, horse, ...):
a coat, markings, ears and size. Dogs and cats get their look from a breed table; any other animal from
SPECIES_LOOK, or a plain brown coat. `hair_color` overrides an animal's coat.

Every person gets looks. If a scenario doesn't give any, they're made from the person's id, so the same
person always looks the same. A scenario (or the builder agent) can set any part; the rest is filled in.
`presentation` steers the guess: "masc" can get a beard and short hair, "femme" gets no beard and longer
hair more often, "" picks from everything without beards.
"""

import hashlib
import random
from typing import Literal

from pydantic import BaseModel, computed_field

SKIN = {
    "pale": "#f6d7c3", "light": "#eec1a0", "medium": "#d9a47c", "olive": "#c38e5f", "tan": "#a86f47",
    "brown": "#8a5634", "dark": "#5f3a24",
}
HAIR_COLOR = {
    "black": "#1f1b18", "dark brown": "#3b2a20", "brown": "#6a4529", "auburn": "#8a3f22", "red": "#b5532a",
    "blonde": "#d8b56a", "light blonde": "#e8d29a", "grey": "#9b9a96", "white": "#e6e4df",
}
# dogs: what a breed looks like. coat, a second colour for markings (muzzle, chest, saddle), ears
# (floppy / pointy / long), size (small / medium / large). Any breed not here is drawn as a medium mutt;
# `hair_color`, `ears` and `size` on the looks override the breed.
BREEDS = {
    "golden retriever": ("#d9a043", "#f0cf8a", "floppy", "large"),
    "labrador": ("#2a2420", "#2a2420", "floppy", "large"),
    "yellow labrador": ("#e0c07a", "#f0dca8", "floppy", "large"),
    "chocolate labrador": ("#5a3a24", "#5a3a24", "floppy", "large"),
    "border collie": ("#2a2420", "#f2efe8", "floppy", "medium"),
    "german shepherd": ("#a8743c", "#2a2420", "pointy", "large"),
    "husky": ("#8a8c90", "#f2efe8", "pointy", "large"),
    "corgi": ("#d08a3c", "#f2efe8", "pointy", "small"),
    "shiba inu": ("#d0803a", "#f2e6cf", "pointy", "small"),
    "beagle": ("#b07a40", "#f2efe8", "long", "small"),
    "dachshund": ("#7a4424", "#7a4424", "long", "small"),
    "poodle": ("#e8e2d4", "#e8e2d4", "long", "medium"),
    "pug": ("#d8c08a", "#2a2420", "floppy", "small"),
    "bulldog": ("#e2d2b6", "#f2efe8", "floppy", "medium"),
    "chihuahua": ("#d8b07a", "#f0dcb8", "pointy", "small"),
    "mutt": ("#8a6a44", "#c8a878", "floppy", "medium"),
}
CAT_BREEDS = {
    "tabby": ("#b0865a", "#e6d2b0", "pointy", "small"), "orange": ("#d8843a", "#f2dcb8", "pointy", "small"),
    "black": ("#2a2420", "#2a2420", "pointy", "small"), "white": ("#eeeae2", "#f6d6d6", "pointy", "small"),
    "grey": ("#8a8c90", "#c8cacc", "pointy", "small"), "siamese": ("#e8dcc4", "#5a4434", "pointy", "small"),
    "calico": ("#eeeae2", "#d8843a", "pointy", "small"), "tuxedo": ("#2a2420", "#f2efe8", "pointy", "small"),
    "cat": ("#9a8a78", "#d8ccbc", "pointy", "small"),
}
# other animals: coat, markings, ears, size
SPECIES_LOOK = {
    "bird": ("#6a8ab0", "#e8c04a", "none", "small"), "parrot": ("#4a9a4a", "#d8403a", "none", "small"),
    "chicken": ("#eeeae2", "#d8403a", "none", "small"), "duck": ("#8a7a5a", "#2a6a4a", "none", "small"),
    "rabbit": ("#b8a08a", "#eeeae2", "long", "small"), "squirrel": ("#9a5a2a", "#e6c8a0", "pointy", "small"),
    "horse": ("#7a4a2a", "#2a2420", "pointy", "large"), "cow": ("#eeeae2", "#2a2420", "floppy", "large"),
    "goat": ("#d8ccb8", "#8a7a6a", "floppy", "medium"), "sheep": ("#eeeae2", "#3a3430", "floppy", "medium"),
    "pig": ("#e8b0a0", "#d89080", "floppy", "medium"), "raccoon": ("#7a7a78", "#2a2420", "pointy", "small"),
    "fox": ("#c8642a", "#f2efe8", "pointy", "small"), "deer": ("#9a6a3a", "#eeeae2", "pointy", "large"),
}
HAIR = ["short", "buzz", "side part", "curly", "long", "ponytail", "bun", "bob", "afro", "bald"]
BEARD = ["", "stubble", "full", "moustache", "goatee"]

# what to pick from, by presentation
_HAIR_BY = {
    "masc": ["short", "short", "buzz", "side part", "curly", "afro", "bald"],
    "femme": ["long", "long", "ponytail", "bun", "bob", "curly", "afro", "short"],
    "": ["short", "side part", "curly", "long", "ponytail", "bun", "bob", "afro"],
}


class Looks(BaseModel):
    species: str = "person"  # or any animal: "dog", "cat", "bird", "horse", ...
    breed: str = ""  # dogs and cats: a name from BREEDS / CAT_BREEDS (any other works, drawn plainly)
    ears: str = ""  # animals: floppy / pointy / long / none; "" = from the breed or species
    size: str = ""  # animals: small / medium / large; "" = from the breed or species
    presentation: Literal["masc", "femme", ""] = ""
    skin: str = ""  # a name from SKIN or a hex colour
    hair: str = ""  # a style from HAIR
    hair_color: str = ""  # a name from HAIR_COLOR or a hex colour
    beard: str | None = None  # a style from BEARD; "" = none; None = pick one
    glasses: bool | None = None  # None = pick
    age: Literal["young", "adult", "older", ""] = ""  # older people go grey more often

    # the colours as hex, for drawing (sent along, never stored by hand)
    @computed_field
    @property
    def skin_hex(self) -> str:
        return SKIN.get(self.skin, self.skin)

    @property
    def is_animal(self) -> bool:
        return self.species.lower() != "person"

    @computed_field
    @property
    def hair_hex(self) -> str:
        if self.is_animal and not self.hair_color:
            return self._kind()[0]
        return HAIR_COLOR.get(self.hair_color, self.hair_color)

    @computed_field
    @property
    def marking_hex(self) -> str:
        return self._kind()[1] if self.is_animal else ""

    def _kind(self) -> tuple[str, str, str, str]:
        """An animal's coat, markings, ears and size, from its breed or species."""
        sp, b = self.species.lower().strip(), self.breed.lower().strip()
        if sp == "dog":
            # "golden retriever mix", "a black lab": the longest breed name in it wins
            hit = max((k for k in BREEDS if k in b or k.replace("labrador", "lab") in b), key=len, default="mutt")
            look = BREEDS[hit]
        elif sp == "cat":
            look = CAT_BREEDS[max((k for k in CAT_BREEDS if k in b), key=len, default="cat")]
        else:
            look = SPECIES_LOOK.get(sp, ("#8a6a44", "#c8a878", "pointy", "medium"))
        coat, mark, ears, size = look
        return coat, mark, self.ears or ears, self.size or size


def _rng(seed: str) -> random.Random:
    return random.Random(int(hashlib.sha256(seed.encode()).hexdigest()[:12], 16))


def fill(looks: Looks | None, seed: str) -> Looks:
    """Fill every empty part of `looks`, the same way every time for the same seed."""
    lk = Looks.model_validate((looks or Looks()).model_dump(exclude={"skin_hex", "hair_hex"}))
    r = _rng(seed)
    if lk.is_animal:  # an animal's look comes from its breed or species
        lk.species = lk.species.lower().strip()
        _, _, ears, size = lk._kind()
        lk.ears, lk.size = ears, size
        lk.hair, lk.beard, lk.glasses = "", "", False
        return lk
    pres = lk.presentation
    picks = {  # roll everything, in a fixed order, so setting one part doesn't change the others
        "skin": r.choice(list(SKIN)),
        "hair": r.choice(_HAIR_BY[pres]),
        "hair_color": r.choices(list(HAIR_COLOR), weights=[5, 5, 4, 1, 1, 2, 1, 0, 0])[0],
        "beard": r.choices(BEARD, weights=[5, 2, 2, 1, 1])[0] if pres == "masc" else "",
        "glasses": r.random() < 0.2,
        "grey": r.random(),
    }
    if not lk.skin:
        lk.skin = picks["skin"]
    if not lk.hair:
        lk.hair = picks["hair"]
    if not lk.hair_color:
        greying = {"older": 0.6, "adult": 0.08}.get(lk.age, 0.0)
        lk.hair_color = r.choice(["grey", "white"]) if picks["grey"] < greying else picks["hair_color"]
    if lk.beard is None:
        lk.beard = picks["beard"]
    if lk.glasses is None:
        lk.glasses = picks["glasses"]
    return lk
