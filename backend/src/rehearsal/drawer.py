"""Drawing things that turned up during play (docs/OBJECTS.md, "Things people bring out")."""

import json
import logging
import threading

from pydantic import BaseModel, Field

from rehearsal import catalog, llm, things
from rehearsal.state import World

log_ = logging.getLogger(__name__)

_busy: set[str] = set()
_failed: set[str] = set()
_lock = threading.Lock()


class Drawn(BaseModel):
    same_as: str = Field("", description='a carried thing already in the catalog that this is (a "bread roll" when '
                                         "there's a \"dinner roll\"); then leave the rest empty")
    category: str = Field("", description='a new entry\'s home category, the most specific that fits; "other" only '
                                          "if none does")
    new_category: str = Field("", description='only with "other": the category it would need ("musical '
                                              'instruments")')
    # text, not a model: the entry's own schema has tuples, which claude -p can't take
    entry: str = Field("", description="the catalog entry, as JSON text")


def _system() -> str:
    from rehearsal.draft import TOOLS
    examples = {k: catalog.KINDS[k].model_dump(exclude_none=True, exclude_defaults=True)
                for k in ("apple", "beer", "lighter") if k in catalog.KINDS}
    return ("You add one kind of small object to the catalog of a life simulation: something a person just brought "
            "out during a scene (a dinner roll, their phone, a cigarette). It's carried in the hand, so it's "
            "portable, 1x1, and drawn small in the middle of its tile. Answer with `entry`: the entry as a JSON "
            "object, like the examples. Give it the uses that are special to it (Eat, "
            "Drink, Smoke...); Take, Put down, Give and Throw away come for free. How to write an entry:\n\n"
            + TOOLS["make_object"].desc + "\n\nEntries already in the catalog, as examples (`entry` is one of "
            "these values, without the name around it):\n" + json.dumps(examples, indent=1)
            + "\n\nFirst check the things people already carry in this catalog. If one of them is the same thing "
            "under another name (\"cellphone\" and \"phone\", \"bread roll\" and \"dinner roll\"), answer only "
            "`same_as` with its name, and it'll be drawn that way. Something merely similar (a croissant isn't a "
            "dinner roll) is new.\nCategories exist to give their kinds shared attributes (what they are, what they "
            "can do, what they must say), and only then to sort them. A new entry needs its home `category`, the "
            "most specific that fits; \"other\" only if none does, and then `new_category` says what category it "
            "would need. In the entry, `also` lists more categories it takes attributes from (a candle: home "
            "lighting, also consumable). Anything consumable (eaten, drunk, smoked, burned down) needs a use of its "
            "own that finishes it, with what that leaves: {\"finish\": \"empty bottle\"} in its effects, one of the "
            "kinds in the catalog (LEFTOVERS), or {\"finish\": \"\"} for nothing.\nCARRIED THINGS IN THE CATALOG: "
            + ", ".join(sorted(k for k, v in catalog.KINDS.items() if v.portable and k != "thing"))
            + "\nLEFTOVERS: " + ", ".join(sorted(k for k in catalog.KINDS if catalog.in_category(k, "trash"))))


def _name(t) -> str:
    return things.bare(t.label or t.kind)


def _stand_in(t) -> bool:
    return (t.kind == "thing" and bool(t.label)) or t.kind not in catalog.KINDS


def _known(n: str) -> str:
    k, label = things.kind_for(n)
    return "" if label or k == "thing" else k


def unknown(w: World) -> list[str]:
    return sorted({_name(t) for t in w.things if _stand_in(t) and _name(t) and not _known(_name(t))})


def settle(w: World) -> None:
    for t in w.things:
        k = _known(_name(t)) if _stand_in(t) else ""
        if k:
            t.kind, t.label = k, ""


def draw(backend: str, name: str) -> bool:
    prompt, error = f"Make: {name}", ""
    for _ in range(2):
        try:
            r = llm.ask_json(backend, _system(), prompt + (f"\n\nYour last try failed: {error}" if error else ""),
                             Drawn, effort="low")
            same = r.same_as.strip().lower()
            if same:
                if same not in catalog.KINDS or not catalog.KINDS[same].portable:
                    raise ValueError(f"{same!r} isn't one of the carried things listed")
                catalog.save_alias(name, same)
                log_.info("%s is drawn as %s", name, same)
                return True
            raw = json.loads(r.entry)
            if len(raw) == 1 and isinstance(next(iter(raw.values())), dict):  # {"dinner roll": {...}}: unwrap
                raw = next(iter(raw.values()))
            if not raw.get("look"):
                raise ValueError("the entry has no look: write its shapes in `look`")
            k = catalog.check_entry(name, kind={**raw, "category": r.category.strip() or raw.get("category", ""),
                                                "portable": True, "made_in_play": True}, new_category=r.new_category)
            catalog.KINDS[name] = k  # try drawing it before saving
            try:
                from rehearsal.picture import object_png
                object_png(name)
            except ValueError:
                del catalog.KINDS[name]
                raise
            catalog.save_entry(name, k, r.new_category)
            log_.info("drew %s for the catalog", name)
            return True
        except Exception as e:  # noqa: BLE001 (a bad drawing just stays a plain box)
            log_.info("drawing %s failed: %r", name, e)
            error = str(e)[:400]
    log_.warning("couldn't draw %s: %s", name, error)
    return False


def queue(w: World, backend: str) -> None:
    settle(w)
    if backend != "cli" and backend != "api":
        return
    for name in unknown(w):
        with _lock:
            if name in _busy or name in _failed:
                continue
            _busy.add(name)

        def run(n=name):
            try:
                if not draw(backend, n):
                    _failed.add(n)
            finally:
                _busy.discard(n)
        threading.Thread(target=run, daemon=True).start()
