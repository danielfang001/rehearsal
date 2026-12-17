"""What happens by itself (docs/FREEDOM.md, layer 3): reactions in the catalog, run after every use by anyone.

Water poured on the TV makes it wet; "wet electronics short out" then makes it broken, with no model call. A
reaction fires once per object (and per thing it's near), recorded in World.fired; a chain stops after 4 rounds.
"""
from rehearsal import catalog, uses
from rehearsal.catalog import Reaction, in_category
from rehearsal.state import Character, Furniture, World

ROUNDS = 4
SKIP = ("wall", "glass", "tree")


def _is(f: Furniture, what: str) -> bool:
    return f.kind == what or in_category(f.kind, what)


def _box(w: World, f: Furniture) -> tuple[int, int, int, int]:
    """Where it is, as x, y, width, height: in hand, at the holder; inside something, at that."""
    if f.held_by:
        c = w.char(f.held_by)
        return c.pos[0], c.pos[1], 1, 1
    if f.inside:
        box = next((x for x in w.room.furniture + w.things if x.id == f.inside), None)
        return _box(w, box) if box else (f.x, f.y, 1, 1)
    return f.x, f.y, max(1, f.w), max(1, f.h)


def _gap(a, b) -> int:
    dx = max(b[0] - (a[0] + a[2] - 1), a[0] - (b[0] + b[2] - 1), 0)
    dy = max(b[1] - (a[1] + a[3] - 1), a[1] - (b[1] + b[3] - 1), 0)
    return max(dx, dy)


def _trigger(w: World, r: Reaction, f: Furniture, objs: list[Furniture]) -> str | None:
    """The key this firing is kept under, or None if it doesn't apply now."""
    if r.when_state:
        return f"{r.label}|{f.id}" if uses.state_of(f) == r.when_state else None
    g = next((o for o in objs if o is not f and _is(o, r.near) and (not r.near_state or uses.state_of(o) == r.near_state)
              and _gap(_box(w, f), _box(w, o)) <= r.radius), None)
    return f"{r.label}|{f.id}|{g.id}" if g else None


def react(w: World, who: Character) -> str:
    """Run every reaction that applies now, once each, until nothing more happens. Returns what changed."""
    if not catalog.REACTIONS:
        return ""
    from rehearsal.engine import log
    done: list[str] = []
    for _ in range(ROUNDS):
        new = False
        for r in list(catalog.REACTIONS):
            for f in [o for o in w.room.furniture + w.things if o.kind not in SKIP and _is(o, r.on)]:
                objs = [o for o in w.room.furniture + w.things if o.kind not in SKIP]
                if f not in objs:
                    continue  # gone earlier this round
                key = _trigger(w, r, f, objs)
                if key is None or key in w.fired:
                    continue
                w.fired.append(key)
                before = len(done)
                for e in r.effects:
                    uses._effect(w, who, f, e, "", None, done)
                if len(done) > before:
                    new = True
                    log(w, "event", f"{r.label}: " + "; ".join(done[before:]))
        if not new:
            break
    return "; ".join(done)
