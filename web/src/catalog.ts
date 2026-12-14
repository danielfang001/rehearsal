// The catalog: every kind of object, as data (backend/catalog/base.json, docs/WORKSHOP.md). The map draws objects
// from their shapes here, and the builder's palette lists what you can place.

import type Phaser from "phaser";

type Num = number | string; // a number, or a formula like "w-4"
interface When { label?: string; label_ends?: string; label_not?: string; wide?: boolean }
interface Shape {
  rect?: Num[]; rrect?: Num[]; ellipse?: Num[]; circle?: Num[]; line?: Num[];
  r?: number; fill?: string; stroke?: string; width?: number; alpha?: number;
  when?: When; repeat?: Num; colors?: string[];
}
export interface Kind { size: [number, number]; color: string; look: Shape[]; solid?: boolean; seat?: boolean }
export interface PaletteItem { kind: string; name: string; size: [number, number]; swatch: string }

export let KINDS: Record<string, Kind> = {};
export let PALETTE: PaletteItem[] = [];

export async function loadCatalog() {
  const c = await (await fetch("/api/catalog")).json();
  KINDS = c.objects;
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

function applies(w: When | undefined, label: string, fw: number, fh: number) {
  if (!w) return true;
  if (w.label !== undefined && label !== w.label) return false;
  if (w.label_ends !== undefined && !label.endsWith(w.label_ends)) return false;
  if (w.label_not !== undefined && label === w.label_not) return false;
  if (w.wide !== undefined && (fw >= fh) !== w.wide) return false;
  return true;
}

/** Draw one object from its kind's shapes, with its top-left corner at x, y (pixels). Unknown kinds draw nothing. */
export function drawObject(g: Phaser.GameObjects.Graphics, kind: string, label: string,
                           x: number, y: number, fw: number, fh: number, tile: number) {
  const k = KINDS[kind];
  if (!k) return;
  const base = { w: fw * tile, h: fh * tile, fw, fh, T: tile, i: 0 };
  for (const s of k.look) {
    if (!applies(s.when, label, fw, fh)) continue;
    const times = s.repeat === undefined ? 1 : Math.max(0, Math.floor(num(s.repeat, base)));
    for (let i = 0; i < times; i++) {
      const v = { ...base, i };
      const fill = s.colors?.length ? s.colors[i % s.colors.length] : s.fill;
      const a = s.alpha ?? 1;
      const n = (list: Num[]) => list.map((f) => num(f, v));
      if (fill) g.fillStyle(hex(fill), a);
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
