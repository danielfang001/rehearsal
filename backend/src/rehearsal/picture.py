"""Pictures for the builder agent: the whole map (see_map) and one object (see_object). The text map from `look`
is exact; a picture shows shape, balance and how things look at a glance. Objects are drawn from their catalog
looks, as in the game."""

import io

from rehearsal.catalog import KINDS, TILES
from rehearsal.state import World

PX = 24  # pixels per tile on the map picture (the game uses 48: objects are drawn at half size)
GRASS, WALL = (107, 127, 69), (74, 69, 61)


def _hex(c: str, default=(192, 169, 131)) -> tuple[int, int, int]:
    c = c.lstrip("#")
    return tuple(int(c[i:i + 2], 16) for i in (0, 2, 4)) if len(c) == 6 else default


def _floor(f: str, row: int = 0) -> tuple[int, int, int]:
    """A floor's colour: a tile kind's name ("cut grass", striped on every other row) or a colour."""
    if f in TILES:
        t = TILES[f]
        return _hex(t.stripe if t.stripe and row % 2 else t.color)
    return _hex(f)


def png(w: World) -> bytes:
    """The map: floors, walls, every object drawn from its look in its current state, people as dots (you with a
    white ring)."""
    from PIL import Image, ImageDraw
    r = w.room
    S = 2  # drawn at twice the size, then shrunk: smooth edges
    P = PX * S
    img = Image.new("RGB", (r.width * P, r.height * P), GRASS)
    d = ImageDraw.Draw(img, "RGBA")

    def floor_at(tx, ty):
        c = r.cell((tx, ty))
        if c.wall:
            return WALL
        if c.floor:
            return _floor(c.floor, ty)
        a = r.area(c.area) if c.area else None
        return _floor(a.floor, ty) if a and a.floor else (192, 169, 131) if c.area else GRASS

    for ty in range(r.height):
        for tx in range(r.width):
            col = floor_at(tx, ty)
            d.rectangle([tx * P, ty * P, (tx + 1) * P - 1, (ty + 1) * P - 1], fill=col)
            c = r.cell((tx, ty))
            if not c.wall and c.area:  # faint tile lines on floors
                d.line([tx * P, ty * P, (tx + 1) * P - 1, ty * P], fill=tuple(max(0, v - 12) for v in col), width=S)

    def solid(tx, ty):
        return r.cell((tx, ty)).wall or any(o.kind in ("wall", "glass", "window") and o.x <= tx < o.x + o.w and o.y <= ty < o.y + o.h
                                            for o in r.furniture)
    for f in sorted(r.furniture, key=lambda f: bool(f.kind in KINDS and KINDS[f.kind].on_top)):  # on top last
        if f.kind not in KINDS:
            continue
        k = KINDS[f.kind]
        state = f.state or k.default_state
        wall, under = "flat", FLOOR_BG
        if k.in_wall:  # as the map does it: which way the wall runs, and the floor on the inner side
            upright = False if f.w > f.h else True if f.h > f.w else not (solid(f.x - 1, f.y) or solid(f.x + 1, f.y))
            wall = "upright" if upright else "flat"
            under = floor_at(f.x - 1, f.y) if upright else floor_at(f.x, f.y - 1)
        draw_kind(d, f.kind, state, f.x * P, f.y * P, P / OBJ_TILE, f.label, wall=wall, floor=under, size=(f.w, f.h))
    for c in w.characters:
        x, y = c.pos
        box = [x * P + 2 * S, y * P + 2 * S, (x + 1) * P - 2 * S, (y + 1) * P - 2 * S]
        d.ellipse(box, fill=_hex(c.color, (230, 230, 230)), outline=(255, 255, 255) if c.is_player else None,
                  width=3 * S if c.is_player else 0)
    img = img.resize((r.width * PX, r.height * PX), Image.LANCZOS)
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return buf.getvalue()


# ---------------------------------------------------------------- objects drawn from their looks
# The browser draws the same looks (web/src/catalog.ts drawObject). The two must agree: the playthrough compares
# them for every kind and state (sheet_png here, web/drawtest.html there).

OBJ_TILE = 48  # pixels per tile, as in the browser, so formulas like "w-12" look the same
FLOOR_BG = (201, 162, 122)  # the floor under objects in these pictures (#c9a27a); also what fill "floor" means
MARGIN = 12  # room around an object's tiles: some looks draw a little outside them (shadows)


def looks_of(kind: str) -> dict[str, list]:
    """A kind's looks by state ("" when it has one look)."""
    k = KINDS[kind]
    return k.look if isinstance(k.look, dict) else {"": k.look}


def draw_kind(d, kind: str, state: str, ox: float, oy: float, S: float = 1, label: str = "",
              wall: str = "flat", floor: tuple[int, int, int] = FLOOR_BG, size: tuple[int, int] | None = None) -> None:
    """Draw one state of a kind with its top-left tile corner at (ox, oy), scale S. Same rules as drawObject:
    shapes in order, `when` checked, `repeat` with i, `colors` by i. `wall`: which way the wall runs, for things
    in a wall; `floor`: what fill "floor" means; `size`: this one's size in tiles, if not the kind's."""
    from rehearsal.catalog import eval_formula
    fw, fh = size or KINDS[kind].size
    T = OBJ_TILE
    base = {"w": fw * T, "h": fh * T, "fw": fw, "fh": fh, "T": T, "i": 0}
    look = KINDS[kind].look  # as drawObject picks it: the one look, or this state's, or the default's, or the first
    shapes = look if isinstance(look, list) else look.get(state or KINDS[kind].default_state) or next(iter(look.values()), [])
    for s in shapes:
        w_ = s.when
        if w_ and (w_.label is not None and label != w_.label or w_.label_ends is not None and not label.endswith(w_.label_ends)
                   or w_.label_not is not None and label == w_.label_not or w_.wide is not None and (fw >= fh) != w_.wide
                   or w_.wall is not None and w_.wall != wall):
            continue
        times = 1 if s.repeat is None else max(0, int(eval_formula(s.repeat, base)))
        for i in range(min(times, 200)):
            v = {**base, "i": i}
            fill = s.colors[i % len(s.colors)] if s.colors else s.fill
            a = int(round(255 * s.alpha))
            fc = (*(floor if fill == "floor" else _hex(fill)), a) if fill else None
            sc = (*_hex(s.stroke), a) if s.stroke else None
            nums = [eval_formula(x, v) * S for x in (s.rect or s.rrect or s.ellipse or s.circle or s.line)]
            lw = s.width * S

            def outline(draw_shape, grow):  # a stroke is centred on the edge, as in the browser
                if sc:
                    draw_shape(grow(lw / 2), fill=None, outline=sc, width=max(1, round(lw)))
            if s.rect or s.rrect:
                x, y, w, h = nums
                box = lambda g=0: [ox + min(x, x + w) - g, oy + min(y, y + h) - g, ox + max(x, x + w) + g, oy + max(y, y + h) + g]  # noqa: E731
                if s.rrect:
                    r = s.r * S
                    if fc:
                        d.rounded_rectangle(box(), radius=r, fill=fc)
                    outline(lambda b, **k: d.rounded_rectangle(b, radius=r + lw / 2, **k), box)
                else:
                    if fc:
                        d.rectangle(box(), fill=fc)
                    outline(lambda b, **k: d.rectangle(b, **k), box)
            elif s.ellipse or s.circle:
                if s.ellipse:
                    cx, cy, w, h = nums
                    rx, ry = abs(w) / 2, abs(h) / 2
                else:
                    cx, cy, r = nums
                    rx = ry = abs(r)
                box = lambda g=0: [ox + cx - rx - g, oy + cy - ry - g, ox + cx + rx + g, oy + cy + ry + g]  # noqa: E731
                if fc:
                    d.ellipse(box(), fill=fc)
                outline(lambda b, **k: d.ellipse(b, **k), box)
            elif s.line and sc:
                x1, y1, x2, y2 = nums
                d.line([ox + x1, oy + y1, ox + x2, oy + y2], fill=sc, width=max(1, round(lw)))


def sheet_cells() -> list[tuple[str, str, int, int, int, int]]:
    """Every kind and state, one cell each, stacked top to bottom: (kind, state, x, y, w, h). The browser's
    drawtest page lays out the same cells from the same catalog (sorted by name)."""
    out, y = [], 0
    for kind in sorted(KINDS):
        fw, fh = KINDS[kind].size
        w, h = fw * OBJ_TILE + 2 * MARGIN, fh * OBJ_TILE + 2 * MARGIN
        for state in looks_of(kind):
            out.append((kind, state, 0, y, w, h))
            y += h
    return out


def sheet_png() -> bytes:
    """Every kind in every state, as sheet_cells lays them out, on a plain floor."""
    from PIL import Image, ImageDraw
    cells = sheet_cells()
    S = 4  # drawn larger, then shrunk: smooth edges, like the browser's
    W = max(c[4] for c in cells)
    H = sum(c[5] for c in cells)
    img = Image.new("RGB", (W * S, H * S), FLOOR_BG)
    d = ImageDraw.Draw(img, "RGBA")
    for kind, state, x, y, _, _ in cells:
        draw_kind(d, kind, state, (x + MARGIN) * S, (y + MARGIN) * S, S)
    img = img.resize((W, H), Image.LANCZOS)
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return buf.getvalue()


# ---------------------------------------------------------------- one object, for the workshop

def object_icon(kind: str, size: int = 160) -> bytes:
    """Just the object, in its first state, on a clear background, cropped to what's drawn and scaled to fit
    `size` pixels: for the objects tab, where a 1x1 apple would be a dot on a floor tile."""
    from PIL import Image, ImageDraw
    fw, fh = KINDS[kind].size
    T, S = OBJ_TILE, 4
    img = Image.new("RGBA", (fw * T * S, fh * T * S), (0, 0, 0, 0))
    draw_kind(ImageDraw.Draw(img, "RGBA"), kind, next(iter(looks_of(kind))), 0, 0, S, "")
    box = img.getbbox()
    if box:
        m = 2 * S
        img = img.crop((max(0, box[0] - m), max(0, box[1] - m), min(img.width, box[2] + m), min(img.height, box[3] + m)))
    img.thumbnail((size * 2, size * 2), Image.LANCZOS)  # twice the size, for sharp screens
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return buf.getvalue()


def object_png(kind: str, label: str = "") -> bytes:
    """An object drawn from its catalog look, once per state, side by side on a plain floor, with each state's
    name under it. Raises ValueError if a formula can't be worked out."""
    from PIL import Image, ImageDraw, ImageFont
    fw, fh = KINDS[kind].size
    looks = looks_of(kind)
    T, S = OBJ_TILE, 2
    pad = T // 2
    cw, ch = fw * T + 2 * pad, fh * T + 2 * pad + 18
    img = Image.new("RGB", (cw * len(looks) * S, ch * S), FLOOR_BG)
    d = ImageDraw.Draw(img, "RGBA")
    for n, state in enumerate(looks):
        ox, oy = (n * cw + pad) * S, pad * S
        draw_kind(d, kind, state, ox, oy, S, label)
        d.rectangle([ox, oy, ox + fw * T * S, oy + fh * T * S], outline=(0, 0, 0, 60), width=1)  # its tiles
        if state:
            d.text((ox, oy + (fh * T + 4) * S), state, fill=(40, 40, 40), font=ImageFont.load_default(size=13 * S))
    img = img.resize((img.width // S, img.height // S), Image.LANCZOS)
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return buf.getvalue()
