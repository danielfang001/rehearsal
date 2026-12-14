"""A picture of a map as a PNG, so the builder agent can look at what it made (the text map from `look` is
exact, but a picture shows shape and balance at a glance). Plain zlib, no image library."""

import struct
import zlib

from rehearsal.state import World

PX = 12  # pixels per tile
GRASS, WALL, DOOR = (107, 127, 69), (74, 69, 61), (107, 74, 46)
FURN = {"desk": (138, 90, 59), "chair": (91, 70, 54), "sofa": (142, 106, 168), "bed": (106, 140, 192),
        "counter": (143, 150, 158), "shelf": (122, 82, 54), "tv": (48, 52, 60), "board": (242, 242, 242),
        "plant": (79, 154, 74), "tree": (63, 138, 60), "table": (122, 82, 50), "window": (169, 214, 245),
        "glass": (169, 214, 245), "car": (192, 80, 77), "bench": (138, 106, 74), "bin": (107, 112, 120)}


def _hex(c: str, default=(192, 169, 131)) -> tuple[int, int, int]:
    c = c.lstrip("#")
    return tuple(int(c[i:i + 2], 16) for i in (0, 2, 4)) if len(c) == 6 else default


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
            col = WALL if c.wall else _hex(c.floor) if c.floor else (_hex(r.area(c.area).floor) if c.area and r.area(c.area) and r.area(c.area).floor else (192, 169, 131) if c.area else GRASS)
            fill(tx * PX, ty * PX, tx * PX + PX, ty * PX + PX, col)
            if not c.wall and c.area:  # faint tile lines on floors
                fill(tx * PX, ty * PX, tx * PX + PX, ty * PX + 1, tuple(max(0, v - 12) for v in col))
    for f in r.furniture:
        col = DOOR if f.kind == "door" else FURN.get(f.kind, (138, 106, 74))
        pad = 0 if f.kind == "door" else 2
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
