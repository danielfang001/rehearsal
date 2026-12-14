import { inWall } from "./catalog";
import type { Looks } from "./face";
// A small picture of a scenario's map, for the start screen: floors, walls, furniture and where people start.
// Plain canvas, so it works without the game running.

export interface MapPreview {
  width: number;
  height: number;
  building: { x: number; y: number; w: number; h: number } | null;
  tiles: string[]; // one string per row; "." = grass, other characters are looked up in key
  key: Record<string, { floor: string; area: string; wall: boolean }>;
  areas: { x: number; y: number; w: number; h: number; floor: string; name: string }[];
  furniture: { x: number; y: number; w: number; h: number; kind: string; state: string }[];
}

export interface CastMember { name: string; role: string; color: string; pos: [number, number] | null; player: boolean; looks: Looks }

const WALL = "#4a453d";
const FURN: Record<string, string> = {
  desk: "#8a5a3b", chair: "#5b4636", sofa: "#8e6aa8", bed: "#6a8cc0", "pet bed": "#8a5a4a", counter: "#8f969e", shelf: "#7a5236",
  tv: "#30343c", board: "#f2f2f2", plant: "#4f9a4a", tree: "#3f8a3c", bin: "#6b7078", bench: "#8a6a4a",
  car: "#c0504d", window: "#a9d6f5", glass: "#a9d6f5", door: "#6b4a2e", wall: WALL,
};

function floorOf(name: string, floor: string): string {
  if (floor.startsWith("#")) return floor;
  if (name === "lawn") return "#6b7f45";
  if (name === "street") return "#4a4d52";
  if (name.includes("sidewalk")) return "#b5b0a4";
  if (name.includes("kitchen")) return "#cbc7bd";
  return "#c0a983";
}

/** Draw the map into a canvas, centred: fitted inside it, or (cover) filling it with the edges cut off. */
export function drawPreview(canvas: HTMLCanvasElement, map: MapPreview, cast: CastMember[] = [], cover = false) {
  const dpr = window.devicePixelRatio || 1;
  const cw = canvas.clientWidth, ch = canvas.clientHeight;
  canvas.width = cw * dpr;
  canvas.height = ch * dpr;
  const g = canvas.getContext("2d")!;
  g.scale(dpr, dpr);
  const s = cover ? Math.max(cw / map.width, ch / map.height) : Math.min(cw / map.width, ch / map.height);
  const ox = (cw - map.width * s) / 2, oy = (ch - map.height * s) / 2;
  g.fillStyle = "#4f5c37";
  g.fillRect(0, 0, cw, ch);
  g.save();
  g.translate(ox, oy);
  // every tile: grass, floor or wall
  for (let y = 0; y < map.height; y++)
    for (let x = 0; x < map.width; x++) {
      const ch = map.tiles[y]?.[x] ?? ".";
      const c = ch === "." ? null : map.key[ch];
      g.fillStyle = !c ? "#6b7f45" : c.wall ? WALL : c.floor ? c.floor : c.area ? floorOf(c.area, "") : "#6b7f45";
      g.fillRect(x * s, y * s, s + 0.5, s + 0.5);
    }
  for (const f of map.furniture) {
    if (f.kind === "wall") {
      g.fillStyle = WALL;
      g.fillRect(f.x * s, f.y * s, f.w * s, f.h * s);
      continue;
    }
    const pad = inWall(f.kind) ? 0 : Math.max(0.5, s * 0.1);
    g.fillStyle = FURN[f.kind] ?? "#8a6a4a";
    if (f.kind === "plant" || f.kind === "tree") {
      g.beginPath();
      g.arc((f.x + 0.5) * s, (f.y + 0.5) * s, s * (f.kind === "tree" ? 0.48 : 0.36), 0, Math.PI * 2);
      g.fill();
    } else {
      g.fillRect(f.x * s + pad, f.y * s + pad, f.w * s - 2 * pad, f.h * s - 2 * pad);
    }
  }
  // people: a dot where each starts, with a white ring for you
  for (const c of cast) {
    if (!c.pos) continue;
    const r = Math.max(2.5, s * 0.42);
    g.beginPath();
    g.arc((c.pos[0] + 0.5) * s, (c.pos[1] + 0.5) * s, r, 0, Math.PI * 2);
    g.fillStyle = c.color;
    g.fill();
    g.lineWidth = Math.max(1, r * 0.3);
    g.strokeStyle = c.player ? "#ffffff" : "rgba(0,0,0,0.45)";
    g.stroke();
  }
  g.restore();
}
