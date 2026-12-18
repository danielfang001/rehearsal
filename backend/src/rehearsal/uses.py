"""Uses: what people can do with objects, from the catalog (docs/WORKSHOP.md, docs/PLANS.md)."""

import logging
from dataclasses import dataclass

from rehearsal.catalog import in_category, leftover, KINDS, Use, When, tile_kind, tiles
from rehearsal.catalog import state as catalog_state
from rehearsal.state import CHECKS, Character, Furniture, World, sense  # noqa: F401

log_ = logging.getLogger("rehearsal")


def the(f: Furniture) -> str:
    label = f.label or f"the {f.kind}"
    return label if label.startswith(("the ", "a ", "an ", "your ")) or "'s " in label else f"the {label.lower()}"


def state_of(f: Furniture) -> str:
    return catalog_state(f)


def _applies(w: When | None, f: Furniture) -> bool:
    if not w:
        return True
    if w.label is not None and f.label != w.label:
        return False
    if w.label_ends is not None and not f.label.endswith(w.label_ends):
        return False
    if w.label_not is not None and f.label == w.label_not:
        return False
    if w.wide is not None and (f.w >= f.h) != w.wide:
        return False
    return True


def held_thing(u: Use, who: Character | None, w: World | None) -> Furniture | None:
    if not u.if_holding or not who or not w:
        return None
    from rehearsal import things
    hs = things.held(w, who)
    return next((t for t in hs if u.if_holding == "*" or matches(t, u.if_holding)), None)


def held(u: Use, who: Character | None, w: World | None) -> str:
    from rehearsal.things import describe
    t = held_thing(u, who, w)
    return describe(t) if t else ""


def uses_of(f: Furniture, who: Character | None = None, w: World | None = None, every_state: bool = False) -> list[Use]:
    k = KINDS.get(f.kind)
    if not k or f.inside or (who is not None and f.held_by and f.held_by != who.id):
        return []
    st = state_of(f)
    return [u for u in k.uses + _free(f, k, w) if _applies(u.when, f) and (every_state or not u.if_state or u.if_state == st)
            and (who is None or not u.if_holding or held(u, who, w))
            and (who is None or u.if_carried is None or (f.carried_by == who.id) == u.if_carried)]


def _free(f: Furniture, k, w: World | None) -> list[Use]:
    from rehearsal.catalog import Effect
    if f.filled and w is not None:
        from rehearsal import things
        kinds = list(dict.fromkeys(t.kind for t in things.inside(w, f)))
        return [Use(label=f"Take {things.name(Furniture(id='', kind=kd, x=0, y=0))} from {{the}}",
                    effects=[Effect(go="here"), Effect(take_out=kd)]) for kd in kinds]
    if not k.portable:
        return []
    if not f.held_by:
        return [Use(label="Take {the}", effects=[Effect(go="here"), Effect(take=True)])]
    out = [Use(label="Put {the} down", effects=[Effect(put=True)]),
           Use(label="Give {the} to {name}", for_each_person=True, effects=[Effect(go="person"), Effect(hand_to=True)]),
           Use(label="Throw {the} away", effects=[Effect(put_in="bin")])]
    if w is not None:
        from rehearsal.catalog import in_category
        seen = set()
        for c in w.room.furniture:
            if in_category(c.kind, "containers") and c.kind != "bin" and the(c) not in seen:
                seen.add(the(c))
                out.append(Use(label=f"Put {{the}} in {the(c)}", effects=[Effect(put_in=c.id)]))
    return out


def fill(text: str, f: Furniture, name: str = "", item: str = "") -> str:
    return text.replace("{the}", the(f)).replace("{name}", name).replace("{held}", item or "what you're holding")


@dataclass
class Plan:
    text: str
    move_to: str
    door: str
    minutes: float


def parts(u: Use) -> list[list]:
    out: list[list] = [[]]
    for e in u.effects:
        if e.go and any(x.go for x in out[-1]):
            out.append([])
        out[-1].append(e)
    return out


def plans(f: Furniture, u: Use, here: str = "", person: tuple[str, str] | None = None, item: str = "") -> list[Plan]:
    name = person[1] if person else ""
    out = []
    ps = parts(u)
    for n, part in enumerate(ps):
        move_to, door, minutes = "", "", 0.0
        for e in part:
            if e.go == "here":
                move_to = here or f"at:{f.id}"
            elif e.go == "seat":
                move_to = f"at:{f.id}"
            elif e.go == "person" and person:
                move_to = f"near:{person[0]}"
            if e.wait is not None:
                minutes += e.wait
            if e.door:
                door = f"{f.id}:{e.door}"
        say = u.say[n] if isinstance(u.say, list) else u.say
        text = say or u.label[:1].lower() + u.label[1:]
        out.append(Plan(text=fill(text, f, name, item).rstrip("…"), move_to=move_to, door=door, minutes=minutes or 0.05))
    return out


def plan(f: Furniture, u: Use, here: str = "", person: tuple[str, str] | None = None, item: str = "") -> Plan:
    ps = plans(f, u, here, person, item)
    return Plan(text=fill(u.say if isinstance(u.say, str) and u.say else u.label[:1].lower() + u.label[1:],
                          f, person[1] if person else "", item).rstrip("…"),
                move_to=ps[-1].move_to, door=next((p.door for p in ps if p.door), ""), minutes=sum(p.minutes for p in ps))


NEW = "new:"  # docs/FREEDOM.md, layer 2
HELD = "held:"


def matches(t: Furniture, want: str) -> bool:
    from rehearsal.catalog import in_category
    from rehearsal.things import bare, name
    return t.kind == want or bare(name(t)) == bare(want) or in_category(t.kind, want)


def bind(w: World, r: str, who: Character) -> tuple[str, str]:
    """By kind or category, since the thing may not exist yet when the plan is written (docs/PLANS.md)."""
    if not r.startswith(HELD):
        return r, ""
    want, _, rest = r[len(HELD):].partition(":")
    from rehearsal import things
    t = next((t for t in things.held(w, who) if matches(t, want)), None)
    return (f"{t.id}:{rest}", "") if t else ("", want)


def _bare(s: str) -> str:
    from rehearsal.things import bare
    return bare(s)


def valid_held(w: World, r: str, who: Character) -> bool:
    if not r.startswith(HELD):
        return False
    want, _, label = r[len(HELD):].partition(":")
    label = label.partition("@")[0]
    for kd, k in KINDS.items():
        if k.portable and (kd == want or in_category(kd, want)):
            if any(u.label == label for u in uses_of(Furniture(id="", kind=kd, x=0, y=0, held_by=who.id), w=w,
                                                         every_state=True)):
                return True
    return False


def check(w: World, cond: str, who: Character | None = None) -> str:
    """docs/PLANS.md. The reason is worded to follow "but": "Marcus isn't around"."""
    from rehearsal import things
    what, _, rest = cond.partition(":")
    obj = lambda i: next((x for x in [*w.room.furniture, *w.things] if x.id == i), None)
    if what == "holding" and who:
        return "" if any(matches(t, rest) for t in things.held(w, who)) else f"there's no {rest.split('/')[-1]} in hand"
    if what == "here":
        c = next((c for c in w.characters if c.id == rest), None)
        return "" if c and c.status == "present" else f"{c.name if c else rest} isn't around"
    if what == "has":
        fid, _, want = rest.partition(":")
        f = obj(fid)
        if not f:
            return f"there's no {fid.replace('_', ' ')}"
        return "" if any(matches(t, want) for t in things.inside(w, f)) else f"there's no {want.split('/')[-1]} in {the(f)}"
    if what == "state":
        fid, _, st = rest.partition(":")
        f = obj(fid)
        if not f:
            return f"there's no {fid.replace('_', ' ')}"
        now = state_of(f)
        return "" if now == st else f"{the(f)} is {now}" if now else f"{the(f)} isn't {st}"
    log_.warning("unknown check %r", cond)
    return ""


def first_failed(w: World, conds: list[str], who: Character | None = None) -> str:
    return next((r for r in (check(w, c, who) for c in conds) if r), "")


def held_listing(w: World, who: Character) -> str:
    kinds = list(dict.fromkeys([t.kind for t in w.things if t.inside or not t.held_by]
                               + [f.kind for f in w.room.furniture if f.kind in KINDS and KINDS[f.kind].portable]))
    kinds += [t.kind for t in w.things if t.held_by and t.kind not in kinds]  # anyone's: plans are for everyone
    out = []
    for kd in kinds:  # grows as it goes: what finishing a use leaves (a banana's peel) can be used later in the plan
        k = KINDS.get(kd)
        if not k or not k.portable:
            continue
        kinds += [left for u in k.uses if (left := leftover(u)) and left not in kinds]
        f = Furniture(id="", kind=kd, x=0, y=0, held_by=who.id)
        us = uses_of(f, w=w, every_state=True)
        names = [u.label + ("@<person id>" if u.for_each_person else "")
                 + (f" (when {u.if_state})" if u.if_state and u.if_state != state_of(f) else "")
                 for u in us if u.effects]
        if names:
            out.append(f"{kd} ({k.category}): " + " | ".join(names))
    return "; ".join(out)


def ref(f: Furniture, u: Use, person: str = "", part: int | None = None) -> str:
    return f"{f.id}:{u.label}" + (f"@{person}" if person else "") + (f"#{part}" if part else "")


def part_of(r: str) -> int | None:
    head, _, n = r.rpartition("#")
    return int(n) if head and n.isdigit() else None


def find(w: World, r: str) -> tuple[Furniture, Use, str] | None:
    if part_of(r):
        r = r.rpartition("#")[0]
    r, _, person = r.partition("@")
    fid, _, label = r.partition(":")
    f = next((x for x in [*w.room.furniture, *w.things] if x.id == fid), None)
    if not f:
        return None
    p = next((c for c in w.characters if c.id == person), None)
    names = {"", p.name} if p else {""}
    u = next((u for u in uses_of(f, w=w) if u.label == label or any(fill(u.label, f, n) == label for n in names)), None)
    return (f, u, person) if u else None


OWN = ("go", "say", "wait", "act")
OWN_RULE = ('one of your own: "go" (walk to `move_to`), "say" (only talk: the words), "wait" (let time pass: '
            'watch, listen, think), "act" (something with your own body that changes no object: nod, laugh, '
            'stretch, cross your arms). Handing, taking, eating, opening are never "act": they are the object\'s use')


def problems(w: World, who: Character, name: str, use: str, move_to: str = "", says: str = "", door: str = "",
             coming: set[str] = frozenset()) -> list[str]:
    """In words for the model that wrote it (CLAUDE.md, "Reject, don't patch")."""
    from rehearsal.catalog import in_wall
    from rehearsal.world_map import resolve
    u = use.strip()
    out = []
    if not u:
        out.append(f"{name} names no use. Every one does exactly one: one of the OBJECT USES, a HELD USE, or "
                   "go / say / wait / act.")
    elif u == "go" and not move_to:
        out.append(f'{name} is "go" but has no move_to.')
    elif u == "say" and not says.strip():
        out.append(f'{name} is "say" but says nothing: write the words.')
    elif u.startswith(NEW):
        target, _, does = u[len(NEW):].partition(":")
        if not does.strip():
            out.append(f'{name}: {u!r} should be "new:<object id or kind>:<what the step does to it>".')
        elif not any(f.id == target for f in [*w.room.furniture, *w.things]) and target not in KINDS \
                and _bare(target) not in coming:
            out.append(f"{name}: {u!r}: {target!r} isn't an object id, a kind, or something an earlier step takes out.")
    elif u.startswith(HELD) and not valid_held(w, u, who):
        out.append(f"{name}: {u!r} isn't one of the HELD USES.")
    elif u not in OWN and not u.startswith(HELD) and not known(w, u):
        out.append(f"{name}: {u!r} isn't one of the OBJECT USES.")
    if move_to and resolve(w, move_to, who.id) is None:
        out.append(f"{name}: move_to {move_to!r} isn't a place here, or has no free spot.")
    if door and door.partition(":")[0] not in {f.id for f in w.room.furniture if in_wall(f)}:
        out.append(f"{name}: door {door!r} isn't one of the doors.")
    return out


def known(w: World, r: str) -> bool:
    """Also a use in another state ("Close the door" after a step that opens it): whether it can happen is decided
    when the step runs."""
    if find(w, r):
        return True
    base = r.rpartition("#")[0] if part_of(r) else r
    base, _, person = base.partition("@")
    fid, _, label = base.partition(":")
    f = next((x for x in [*w.room.furniture, *w.things] if x.id == fid), None)
    k = KINDS.get(f.kind) if f else None
    if not k or (person and not any(c.id == person for c in w.characters)):
        return False
    p = next((c for c in w.characters if c.id == person), None)
    names = {"", p.name} if p else {""}
    return any(_applies(u.when, f) and (u.label == label or any(fill(u.label, f, n) == label for n in names))
               for u in k.uses)


def plan_of(w: World, r: str, who: Character | None = None) -> Plan | None:
    found = find(w, r)
    if not found:
        return None
    f, u, pid = found
    p = next((c for c in w.characters if c.id == pid), None)
    ps = plans(f, u, person=(p.id, p.name) if p else None, item=held(u, who, w))
    return ps[min(part_of(r) or 1, len(ps)) - 1]


def later_parts(w: World, r: str) -> list[tuple[Plan, str]]:
    found = find(w, r)
    if not found or part_of(r):
        return []
    f, u, pid = found
    p = next((c for c in w.characters if c.id == pid), None)
    ps = plans(f, u, person=(p.id, p.name) if p else None)
    return [(ps[n], f"{r}#{n + 1}") for n in range(1, len(ps))]


def run(w: World, who: Character, r: str) -> str:
    found = find(w, r)
    if not found:
        log_.warning("unknown use %r", r)
        return ""
    return apply(w, who, found, r)


def apply(w: World, who: Character, found: tuple[Furniture, Use, str], r: str = "", clock: bool = False) -> str:
    """`found` is looked up before the walk and any door change. `clock` only for the player's own actions: a
    scene's beats have their own times."""
    f, u, pid = found
    ps = parts(u)
    effects = ps[min(part_of(r) or 1, len(ps)) - 1]
    thing = held_thing(u, who, w)
    item = held(u, who, w)
    if u.if_holding and not item:
        log_.warning("%s can't %r: not holding %s", who.id, r, u.if_holding)
        return ""
    other = next((c for c in w.characters if c.id == pid and c.status == "present"), None)
    done: list[str] = []
    for e in effects:
        if e.cover:
            n, secs = _cover(w, who, f, e.cover, item, other)
            if clock:
                w.clock += secs
            if n:
                done.append(f"{who.name} went over {n} tiles")
        elif e.on_held:
            if thing in w.things:  # an earlier block may have used it up
                _effect(w, who, thing, e, item, other, done)
        else:
            _effect(w, who, f, e, item, other, done)
    from rehearsal.engine import fill_needs
    fill_needs(who, fill(u.label, f))
    from rehearsal.reactions import react
    more = react(w, who)
    return "; ".join(done + ([more] if more else []))


def _effect(w: World, who: Character, f: Furniture, e, item: str, other: Character | None, done: list[str]) -> None:
    """Not go, wait, door or cover: those are walks and time, done elsewhere."""
    if e.state:
        f.state = e.state
        f.since = [e.state, w.clock]
        done.append(f"{the(f)} is {e.state}")
    from rehearsal import things
    if e.hold or e.make:  # hold: the old name for make
        t = things.make(w, who, e.make or e.hold)
        done.append(f"{who.name} holds {things.name(t)}")
    if e.drop:
        t = things.find_held(w, who, item if e.drop == "*" else e.drop)
        if t:
            if KINDS.get(f.kind) and KINDS[f.kind].surface:
                things.put_down(w, who, t, on=f)
            else:
                things.put_in(w, t, f)
            done.append(f"{who.name} put down {things.name(t)}")
    if e.give and other:
        t = things.make(w, other, e.give)
        done.append(f"{other.name} holds {things.name(t)}")
    if e.take_out:
        t = things.take_out(w, who, f, e.take_out)
        if t:
            done.append(f"{who.name} holds {things.name(t)}")
    if e.take:
        things.take(w, who, f)
        done.append(f"{who.name} holds {things.name(f)}")
    if e.put and f.held_by == who.id:
        things.put_down(w, who, f)
        done.append(f"{who.name} put down {things.name(f)}")
    if e.put_in:
        _put_in(w, who, f, e.put_in, done)
    if e.hand_to and other and f.held_by == who.id:
        if things.hand(w, who, f, other):
            done.append(f"{other.name} holds {things.name(f)}")
    if isinstance(e.finish, str):
        was = things.name(f)
        if things.finish(w, f, e.finish):
            done.append(f"{was} is finished" + (f", leaving {things.name(f)}" if f in w.things or f in w.room.furniture else ""))
    if e.gone:
        things.gone(w, f)
        done.append(f"{things.name(f)} is gone")
    if e.becomes:
        things.become(w, f, e.becomes)
        done.append(f"it's {things.name(f)} now")
    if e.add:
        spot = _beside(w, f)
        if spot:
            k = KINDS[e.add]
            n = sum(1 for x in w.room.furniture if x.kind == e.add)
            w.room.furniture.append(Furniture(id=f"{e.add.replace(' ', '_')}_{n + 1}", kind=e.add, x=spot[0], y=spot[1],
                                              w=k.size[0], h=k.size[1]))
            done.append(f"a new {e.add} by {the(f)}")
    if e.tile:
        t = (who.pos[0], who.pos[1])
        if not e.tile.only or tile_kind(w.room.cell(t).floor) == e.tile.only:
            if w.room.paint([t], floor=e.tile.to):
                done.append(f"the {e.tile.to} under {who.name}")
    if e.take_along is True:
        f.carried_by = who.id
        done.append(f"{who.name} takes {the(f)} along")
    elif e.take_along is False and f.carried_by:
        f.carried_by = ""
        done.append(f"{who.name} leaves {the(f)}")
    if e.noise:
        from rehearsal.engine import log
        from rehearsal.world_map import area_of, carries
        at = (f.x, f.y)
        line = log(w, "event", f"Sound: {e.noise.sound} (from the {area_of(w.room, at)})")
        line.witnesses = {c.id: "clear" for c in w.characters if c.status == "present"
                          and (c.id == who.id or carries(w, at, (c.pos[0], c.pos[1]), e.noise.reach, sense(c, "hearing")))}
        done.append(f"{e.noise.sound}, heard by {len(line.witnesses)}")
    if e.remove and f in w.room.furniture:
        w.room.furniture.remove(f)
        done.append(f"{the(f)} is gone")


def patch(w: World, who: Character, f: Furniture, radius: int) -> list[tuple[int, int]]:
    from rehearsal.world_map import blocked
    start = (who.pos[0], who.pos[1])
    c0 = w.room.cell(start)
    kind = tile_kind(c0.floor)
    taken = blocked(w.room) | {t for g in w.room.furniture if g is not f and not g.carried_by for t in tiles(g)}
    out = []
    for n, y in enumerate(range(start[1] - radius, start[1] + radius + 1)):
        xs = range(start[0] - radius, start[0] + radius + 1)
        for x in (xs if n % 2 == 0 else reversed(xs)):
            c = w.room.cell((x, y))
            if (0 <= x < w.room.width and 0 <= y < w.room.height and (x, y) not in taken and c.area == c0.area
                    and not c.wall and tile_kind(c.floor) == kind):
                out.append((x, y))
    return out


def _cover(w: World, who: Character, f: Furniture, cover, item: str, other: Character | None) -> tuple[int, int]:
    from rehearsal.engine import walk
    secs, n = 0, 0
    for t in patch(w, who, f, cover.radius):
        if t != (who.pos[0], who.pos[1]):
            took = walk(w, who, f"tile:{t[0]},{t[1]}", keep_path=True)
            if (who.pos[0], who.pos[1]) != t:
                continue
            secs += took
        for e in cover.each_tile:
            _effect(w, who, f, e, item, other, [])
        secs += int(cover.minutes_per_tile * 60)
        n += 1
    return n, secs


def _beside(w: World, f: Furniture) -> tuple[int, int] | None:
    from rehearsal.world_map import blocked
    taken = blocked(w.room) | {t for g in w.room.furniture for t in tiles(g)} | {tuple(c.pos) for c in w.characters}
    for x, y in sorted(tiles(f)):
        for t in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
            if 0 <= t[0] < w.room.width and 0 <= t[1] < w.room.height and t not in taken:
                return t
    return None


def listing(w: World, things: list[Furniture]) -> str:
    out = []
    for f in things:
        us = [u for u in uses_of(f, w=w, every_state=True) if u.effects]
        if not us:
            continue
        from rehearsal import things as _t
        now = state_of(f)
        st = ", ".join(x for x in (now, _t.contents(w, f) if f.filled else "", f.condition) if x)
        names = [u.label + ("@<person id>" if u.for_each_person else "")
                 + (f" (when {u.if_state})" if u.if_state and u.if_state != now else "")
                 + (f" (if holding {'something' if u.if_holding == '*' else u.if_holding})" if u.if_holding else "")
                 + (" (if pushing or carrying it)" if u.if_carried else " (if not pushing or carrying it)" if u.if_carried is False else "")
                 + ("" if leftover(u) is None else f" (finishes it, leaves {leftover(u)})" if leftover(u) else " (finishes it, nothing left)")
                 for u in us]
        if f.held_by:
            holder = next((c for c in w.characters if c.id == f.held_by), None)
            if not holder or holder.status != "present":
                continue
            st = ", ".join(x for x in (st, f"in {'the player' if holder.is_player else holder.name}'s hands") if x)
        out.append(f"{f.id} ({the(f)}{', ' + st if st else ''}): " + " | ".join(names))
    return "; ".join(out)


def _put_in(w: World, who: Character, f: Furniture, target: str, done: list[str]) -> None:
    from rehearsal import things
    from rehearsal.engine import walk
    from rehearsal.world_map import dist
    options = [g for g in w.room.furniture if g.id == target or g.kind == target]
    if not options:
        if f.held_by == who.id:
            things.put_down(w, who, f)
            done.append(f"no {target}: {who.name} put down {things.name(f)}")
        return
    box = min(options, key=lambda g: dist((g.x, g.y), tuple(who.pos)))
    walk(w, who, f"at:{box.id}", keep_path=True)
    things.put_in(w, f, box)
    done.append(f"{things.name(f)} is in {the(box)}")
