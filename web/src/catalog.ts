// The catalog: every kind of object, as data (backend/catalog/base.json, docs/WORKSHOP.md). The map draws objects
// from their shapes here, and the builder's palette lists what you can place.

import type Phaser from "phaser";

type Num = number | string; // a number, or a formula like "w-4"
interface When { label?: string; label_ends?: string; label_not?: string; wide?: boolean; wall?: "flat" | "upright" }
interface Shape {
  rect?: Num[]; rrect?: Num[]; ellipse?: Num[]; circle?: Num[]; line?: Num[];
  r?: number; fill?: string; stroke?: string; width?: number; alpha?: number;
  when?: When; repeat?: Num; colors?: string[];
}
export interface Kind {
  size: [number, number]; color: string; look: Shape[] | Record<string, Shape[]>; solid?: boolean; seat?: boolean;
  aliases?: string[];
  in_wall?: boolean; states?: string[]; default_state?: string;
  on_top?: boolean; // small: it can stand on a table, sharing its tile; drawn and picked above it
}

/** Doors, gates: things that stand in a wall. */
export const inWall = (kind: string) => !!KINDS[kind]?.in_wall;
/** Things whose look depends on their state: drawn again whenever the map is. */
export const hasStates = (kind: string) => !!KINDS[kind] && !Array.isArray(KINDS[kind].look);

/** Extra facts some looks need: the object's state, which way its wall runs, and the floor colour beside it. */
export interface Where { state?: string; wall?: "flat" | "upright"; floor?: number }
export interface PaletteItem { kind: string; name: string; size: [number, number]; swatch: string }

export let KINDS: Record<string, Kind> = {};
export let PALETTE: PaletteItem[] = [];

/** Kinds of floor: grass, cut grass, wood... A map's tile names one, or (older maps) gives a colour. */
export interface TileKind { color: string; stripe?: string }
export let TILES: Record<string, TileKind> = {};
/** Goes up when the builder makes a new kind: then fetch the catalog again. */
export let CATALOG_VERSION = -1;

export async function loadCatalog() {
  const c = await (await fetch("/api/catalog")).json();
  KINDS = c.objects;
  TILES = c.tiles ?? {};
  CATALOG_VERSION = c.version ?? 0;
  PALETTE = c.palette;
}

// ---------------------------------------------------------------- formulas

const cache = new Map<string, (v: Record<string, number>) => number>();

/** Work out a formula: numbers, names (w, h, fw, fh, T, i), + - * / %, brackets and floor(). */
export function num(f: Num, vars: Record<string, number>): number {
  if (typeof f === "number") return f;
  let fn = cache.get(f);
  if (!fn) {
    fn = compile(f);
    cache.set(f, fn);
  }
  return fn(vars);
}

function compile(src: string): (v: Record<string, number>) => number {
  const toks = src.match(/\d+\.?\d*|\.\d+|[A-Za-z_]+|[-+*/%()]/g) ?? [];
  if (toks.join("") !== src.replace(/\s+/g, "")) throw new Error(`can't read formula ${src}`);
  let p = 0;
  type Node = (v: Record<string, number>) => number;
  const expr = (): Node => {
    let left = term();
    while (toks[p] === "+" || toks[p] === "-") {
      const op = toks[p++], a = left, b = term();
      left = op === "+" ? (v) => a(v) + b(v) : (v) => a(v) - b(v);
    }
    return left;
  };
  const term = (): Node => {
    let left = unary();
    while (toks[p] === "*" || toks[p] === "/" || toks[p] === "%") {
      const op = toks[p++], a = left, b = unary();
      left = op === "*" ? (v) => a(v) * b(v) : op === "/" ? (v) => a(v) / b(v) : (v) => a(v) % b(v);
    }
    return left;
  };
  const unary = (): Node => {
    if (toks[p] === "-") { p++; const a = unary(); return (v) => -a(v); }
    if (toks[p] === "+") { p++; return unary(); }
    return atom();
  };
  const atom = (): Node => {
    const t = toks[p++];
    if (t === "(") { const a = expr(); p++; return a; }
    if (t === "floor") { p++; const a = expr(); p++; return (v) => Math.floor(a(v)); }
    if (/^[\d.]/.test(t)) { const n = Number(t); return () => n; }
    return (v) => v[t] ?? 0;
  };
  const out = expr();
  return out;
}

// ---------------------------------------------------------------- drawing

const hex = (c: string) => parseInt(c.replace("#", ""), 16);

function applies(w: When | undefined, label: string, fw: number, fh: number, at: Where) {
  if (!w) return true;
  if (w.wall !== undefined && at.wall !== w.wall) return false;
  if (w.label !== undefined && label !== w.label) return false;
  if (w.label_ends !== undefined && !label.endsWith(w.label_ends)) return false;
  if (w.label_not !== undefined && label === w.label_not) return false;
  if (w.wide !== undefined && (fw >= fh) !== w.wide) return false;
  return true;
}

/** Draw one object from its kind's shapes, with its top-left corner at x, y (pixels). Unknown kinds draw nothing. */
export function drawObject(g: Phaser.GameObjects.Graphics, kind: string, label: string,
                           x: number, y: number, fw: number, fh: number, tile: number, at: Where = {}) {
  const k = KINDS[kind];
  if (!k) {
    // something the catalog doesn't have (a dinner roll someone brought out): a small plain lump, so it shows
    const r = Math.min(fw, fh) * tile * 0.32;
    g.fillStyle(0xd8c3a0, 1).fillCircle(x + (fw * tile) / 2, y + (fh * tile) / 2, r);
    g.lineStyle(1, 0x6b5a40, 1).strokeCircle(x + (fw * tile) / 2, y + (fh * tile) / 2, r);
    return;
  }
  const base = { w: fw * tile, h: fh * tile, fw, fh, T: tile, i: 0 };
  const look = Array.isArray(k.look) ? k.look : k.look[at.state || k.default_state || ""] ?? Object.values(k.look)[0] ?? [];
  for (const s of look) {
    if (!applies(s.when, label, fw, fh, at)) continue;
    const times = s.repeat === undefined ? 1 : Math.max(0, Math.floor(num(s.repeat, base)));
    for (let i = 0; i < times; i++) {
      const v = { ...base, i };
      const fill = s.colors?.length ? s.colors[i % s.colors.length] : s.fill;
      const a = s.alpha ?? 1;
      const n = (list: Num[]) => list.map((f) => num(f, v));
      if (fill) g.fillStyle(fill === "floor" ? at.floor ?? 0xc9a27a : hex(fill), a);
      if (s.stroke) g.lineStyle(s.width ?? 1, hex(s.stroke), a);
      if (s.rect) {
        const [rx, ry, rw, rh] = n(s.rect);
        if (fill) g.fillRect(x + rx, y + ry, rw, rh);
        if (s.stroke) g.strokeRect(x + rx, y + ry, rw, rh);
      } else if (s.rrect) {
        const [rx, ry, rw, rh] = n(s.rrect);
        if (fill) g.fillRoundedRect(x + rx, y + ry, rw, rh, s.r ?? 0);
        if (s.stroke) g.strokeRoundedRect(x + rx, y + ry, rw, rh, s.r ?? 0);
      } else if (s.ellipse) {
        const [cx, cy, ew, eh] = n(s.ellipse);
        if (fill) g.fillEllipse(x + cx, y + cy, ew, eh);
        if (s.stroke) g.strokeEllipse(x + cx, y + cy, ew, eh);
      } else if (s.circle) {
        const [cx, cy, r] = n(s.circle);
        if (fill) g.fillCircle(x + cx, y + cy, r);
        if (s.stroke) g.strokeCircle(x + cx, y + cy, r);
      } else if (s.line) {
        const [x1, y1, x2, y2] = n(s.line);
        g.lineBetween(x + x1, y + y1, x + x2, y + y2);
      }
    }
  }
}
