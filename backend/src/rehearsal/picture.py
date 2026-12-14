"""A picture of a map as a PNG, so the builder agent can look at what it made (the text map from `look` is
exact, but a picture shows shape and balance at a glance). Plain zlib, no image library."""

import io
import struct
import zlib

from rehearsal.catalog import KINDS, TILES
from rehearsal.state import World

PX = 12  # pixels per tile
GRASS, WALL, DOOR = (107, 127, 69), (74, 69, 61), (107, 74, 46)


def _hex(c: str, default=(192, 169, 131)) -> tuple[int, int, int]:
    c = c.lstrip("#")
    return tuple(int(c[i:i + 2], 16) for i in (0, 2, 4)) if len(c) == 6 else default


def _furn(kind: str) -> tuple[int, int, int]:
    """One colour per kind, from the catalog (which can grow while the server runs)."""
    return _hex(KINDS[kind].color) if kind in KINDS else (138, 106, 74)


def _floor(f: str) -> tuple[int, int, int]:
    """A floor's colour: a tile kind's name ("cut grass") or a colour."""
    return _hex(TILES[f].color) if f in TILES else _hex(f)


def png(w: World) -> bytes:
    r = w.room
    W, H = r.width * PX, r.height * PX
    img = [[GRASS] * W for _ in range(H)]

    def fill(x0, y0, x1, y1, col):
        for y in range(max(0, y0), min(H, y1)):
            row = img[y]
            for x in range(max(0, x0), min(W, x1)):
                row[x] = col

    for ty in range(r.height):
        for tx in range(r.width):
            c = r.cell((tx, ty))
            col = WALL if c.wall else _floor(c.floor) if c.floor else (_floor(r.area(c.area).floor) if c.area and r.area(c.area) and r.area(c.area).floor else (192, 169, 131) if c.area else GRASS)
            fill(tx * PX, ty * PX, tx * PX + PX, ty * PX + PX, col)
            if not c.wall and c.area:  # faint tile lines on floors
                fill(tx * PX, ty * PX, tx * PX + PX, ty * PX + 1, tuple(max(0, v - 12) for v in col))
    for f in r.furniture:
        col = DOOR if KINDS.get(f.kind) and KINDS[f.kind].in_wall else _furn(f.kind)
        pad = 0 if col == DOOR else 2
        fill(f.x * PX + pad, f.y * PX + pad, (f.x + f.w) * PX - pad, (f.y + f.h) * PX - pad, col)
    for c in w.characters:
        x, y = c.pos
        col = _hex(c.color, (230, 230, 230))
        for dy in range(PX):
            for dx in range(PX):
                if (dx - PX / 2 + 0.5) ** 2 + (dy - PX / 2 + 0.5) ** 2 <= (PX / 2 - 1) ** 2:
                    yy, xx = y * PX + dy, x * PX + dx
                    if 0 <= yy < H and 0 <= xx < W:
                        img[yy][xx] = (255, 255, 255) if c.is_player and (dx - PX / 2 + 0.5) ** 2 + (dy - PX / 2 + 0.5) ** 2 > (PX / 2 - 3) ** 2 else col
    raw = b"".join(b"\x00" + bytes(v for px in row for v in px) for row in img)

    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)

    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", W, H, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 6)) + chunk(b"IEND", b""))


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


def draw_kind(d, kind: str, state: str, ox: float, oy: float, S: int = 1, label: str = "") -> None:
    """Draw one state of a kind with its top-left tile corner at (ox, oy), scale S. Same rules as drawObject:
    shapes in order, `when` checked (a wall runs left-right), `repeat` with i, `colors` by i."""
    from rehearsal.catalog import eval_formula
    fw, fh = KINDS[kind].size
    T = OBJ_TILE
    base = {"w": fw * T, "h": fh * T, "fw": fw, "fh": fh, "T": T, "i": 0}
    for s in looks_of(kind).get(state, []):
        w_ = s.when
        if w_ and (w_.label is not None and label != w_.label or w_.label_ends is not None and not label.endswith(w_.label_ends)
                   or w_.label_not is not None and label == w_.label_not or w_.wide is not None and (fw >= fh) != w_.wide
                   or w_.wall is not None and w_.wall != "flat"):
            continue
        times = 1 if s.repeat is None else max(0, int(eval_formula(s.repeat, base)))
        for i in range(min(times, 200)):
            v = {**base, "i": i}
            fill = s.colors[i % len(s.colors)] if s.colors else s.fill
            a = int(round(255 * s.alpha))
            fc = (*(FLOOR_BG if fill == "floor" else _hex(fill)), a) if fill else None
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
