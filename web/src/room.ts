// The world view: ground, building, furniture, characters, speech bubbles. Full screen, with a
// camera you can drag and zoom. Draws whatever state the backend sends; holds no game logic.
//
// Mouse: right-click floor = walk there · right-click a person or object = action menu ·
// left-click a person = inspect · drag = look around.

import Phaser from "phaser";
import type { Character, Furniture, LogLine, Rect, Tile, World } from "./api";
import { faceURL } from "./face";

export const TILE = 48;
export const DPR = Math.min(window.devicePixelRatio || 1, 3);
const DIM = 0.18; // older speech bubbles fade back so the newest line stands out
const TEXT_RES = DPR * 2; // text stays sharp when zoomed in
const STEP_MS = 160; // animation time per tile walked

const WALL = 0x4a453d; // warm dark stone
const MARGIN = 60; // tiles of plain ground drawn past the edge of the map, so it doesn't end in a void

interface Pawn {
  root: Phaser.GameObjects.Container;
  moodBar: Phaser.GameObjects.Graphics;
  ring: Phaser.GameObjects.Graphics;
  thinking: Phaser.GameObjects.Text;
  walking?: Phaser.Tweens.Tween;
  tile: Tile;
}

const hex = (c: string) => parseInt(c.replace("#", ""), 16);
const center = (x: number, y: number): [number, number] => [x * TILE + TILE / 2, y * TILE + TILE / 2];

export type EditPick = { furniture?: Furniture; person?: string; room?: string };
export interface EditRoom { name: string; x: number; y: number; w: number; h: number; floor: string; outside: boolean }
/** creative mode: what a left-drag does. room = drag a rectangle; floor/wall/erase = paint tiles; door = click a wall */
export type Brush = { kind: "room" | "floor" | "wall" | "erase" | "door"; floor?: string } | null;
const GROUND = { floor: "", area: "", wall: false };

/** what a tile is, from the map's tile grid */
export function cellAt(world: World, x: number, y: number) {
  const r = world.room;
  if (x < 0 || y < 0 || x >= r.width || y >= r.height) return GROUND;
  const ch = r.tiles[y]?.[x] ?? ".";
  return ch === "." ? GROUND : r.key[ch] ?? GROUND;
}

export class RoomScene extends Phaser.Scene {
  private pawns = new Map<string, Pawn>();
  private bubbles = new Map<Pawn, Phaser.GameObjects.Container>();
  private newest: Phaser.GameObjects.Container | null = null;
  private doors = new Map<string, Phaser.GameObjects.Graphics>();
  private hover?: Phaser.GameObjects.Graphics;
  private world?: World;
  private drawnScenario = "";
  private selected = "";
  private playerId = "";
  private userZoom = 1;
  private drag = { down: false, moved: false, x: 0, y: 0 };
  onSelect: (id: string) => void = () => {};
  // the builder's hand editing: left-drag furniture or people to move them, click to pick
  editing = false;
  onEditPick: (what: EditPick) => void = () => {};
  onEditDrop: (what: EditPick, tile: Tile) => void = () => {};
  onEditPlace: (kind: string, tile: Tile) => void = () => {};
  onEditNewRoom: (r: Rect) => void = () => {};
  onEditPaint: (tiles: Tile[], start: Tile) => void = () => {};
  onEditDoor: (tile: Tile) => void = () => {};
  /** set by the builder's tool bar */
  brush: Brush = null;
  private stroke: Map<string, Tile> | null = null;
  private strokeStart: Tile = [0, 0];
  /** where the draft's rooms are (from the builder), for picking and resizing them */
  editRooms: EditRoom[] = [];
  /** set by the palette: the next click places this piece of furniture */
  placing: { kind: string; w: number; h: number } | null = null;
  private grab: { furniture?: Furniture; person?: string; off: Tile; at: Tile; moved: boolean } | null = null;
  private drawing: { from: Tile; to: Tile } | null = null;
  private picked = "";
  private pickedBox?: Phaser.GameObjects.Graphics;
  private keepCamera = false;
  onWalk: (tile: Tile) => void = () => {};
  onMenu: (tile: Tile, screenX: number, screenY: number) => void = () => {};
  onReady: () => void = () => {};
  onLineShown: (line: LogLine) => void = () => {};
  onPlaybackDone: () => void = () => {};
  private timers: { at: number; run: () => void; t: Phaser.Time.TimerEvent }[] = [];

  constructor() {
    super("room");
  }

  create() {
    this.input.mouse?.disableContextMenu();
    this.setupCamera();
    this.onReady();
  }

  render(world: World, newLines: LogLine[]) {
    this.world = world;
    if (world.scenario_id !== this.drawnScenario) {
      this.children.removeAll(true);
      this.pawns.clear();
      this.doors.clear();
      this.bubbles.clear();
      this.hover = this.add.graphics().setDepth(5);
      this.pickedBox = this.add.graphics().setDepth(6);
      this.drawWorld(world);
      this.drawnScenario = world.scenario_id;
      if (!this.keepCamera) this.fitBuilding(world);
    }
    for (const f of world.room.furniture) if (f.kind === "door") this.drawDoor(f);
    this.playerId = world.characters.find((c) => c.is_player)?.id ?? "";
    // people who walk somewhere before one of this turn's lines stay put until that line plays
    const held = new Set(newLines.filter((l) => l.speaker && (l.walk?.length ?? 0) > 1).map((l) => l.speaker!));
    let longestWalk = 0;
    for (const c of world.characters) longestWalk = Math.max(longestWalk, this.placePawn(c, newLines.length > 0, held.has(c.id)));
    this.showLines(newLines, Math.min(longestWalk, 1500));
  }

  /** Show nothing (the builder before there's a place). */
  blank() {
    this.children.removeAll(true);
    this.pawns.clear();
    this.doors.clear();
    this.bubbles.clear();
    this.world = undefined;
    this.drawnScenario = "";
  }

  /** Draw a world from scratch (the builder's draft changes its map, not just who's where). */
  redraw(world: World, fit = true) {
    this.drawnScenario = "";
    this.keepCamera = !fit;
    this.render(world, []);
    this.keepCamera = false;
    this.drawPicked();
  }

  select(id: string) {
    this.selected = id;
    for (const [pid, p] of this.pawns) p.ring.setVisible(pid === id);
  }

  focus(id: string) {
    const p = this.pawns.get(id);
    if (p) this.cameras.main.pan(p.root.x, p.root.y, 500, "Sine.easeInOut");
  }

  setThinking(on: boolean, world?: World) {
    for (const [id, p] of this.pawns) {
      const c = world?.characters.find((x) => x.id === id);
      p.thinking.setVisible(on && !!c && !c.is_player && c.status === "present");
    }
  }

  /** Where a tile's center is on screen, in CSS pixels (used by tests). */
  tileToScreen([x, y]: Tile): [number, number] {
    const cam = this.cameras.main;
    const [wx, wy] = center(x, y);
    return [((wx - cam.worldView.x) * cam.zoom) / DPR, ((wy - cam.worldView.y) * cam.zoom) / DPR];
  }

  // ---------------------------------------------------------------- camera and mouse

  private tileAt(p: Phaser.Input.Pointer): Tile {
    const pt = this.cameras.main.getWorldPoint(p.x, p.y);
    return [Math.floor(pt.x / TILE), Math.floor(pt.y / TILE)];
  }

  private setupCamera() {
    const cam = this.cameras.main;
    cam.setZoom(DPR);
    this.input.on("pointerdown", (p: Phaser.Input.Pointer) => {
      this.drag = { down: true, moved: false, x: p.x, y: p.y };
      if (this.editing && p.button === 0) this.editDown(this.tileAt(p));
    });
    this.input.on("pointermove", (p: Phaser.Input.Pointer) => {
      this.hoverBubbles(p.worldX, p.worldY);
      if (this.editing && this.editMove(this.tileAt(p))) return;
      this.drawHover(this.tileAt(p));
      if (!this.drag.down || !p.isDown) return;
      const dx = p.x - this.drag.x, dy = p.y - this.drag.y;
      if (Math.abs(dx) + Math.abs(dy) > 4) this.drag.moved = true;
      if (!this.drag.moved) return;
      cam.scrollX -= dx / cam.zoom;
      cam.scrollY -= dy / cam.zoom;
      this.drag.x = p.x;
      this.drag.y = p.y;
    });
    this.input.on("pointerup", (p: Phaser.Input.Pointer, over: unknown[]) => {
      this.drag.down = false;
      if (this.editing) {
        if (p.button === 0) this.editUp(this.tileAt(p));
        return;
      }
      if (this.drag.moved) return;
      const tile = this.tileAt(p);
      const ev = p.event as MouseEvent;
      // right-click: on bare floor, walk there; on a person, object or wall, show what you can do
      if (p.button !== 2 || !this.inLot(tile)) return; // left-click on a person selects them (handled by the person)
      const person = over.length > 0 || this.world!.characters.some((c) => c.pos[0] === tile[0] && c.pos[1] === tile[1]);
      const thing = this.thingAt(tile);
      if (person || thing || this.isWall(tile)) return this.onMenu(tile, ev.clientX, ev.clientY);
      this.onWalk(tile);
    });
    this.input.on("wheel", (_p: unknown, _o: unknown, _dx: number, dy: number) => {
      this.userZoom = Phaser.Math.Clamp(this.userZoom * (dy > 0 ? 0.9 : 1.1), 0.35, 2.5);
      cam.setZoom(DPR * this.userZoom);
    });
    // false = don't block these keys for the rest of the page, so you can still type them
    const keys = this.input.keyboard?.addKeys("W,A,S,D,UP,LEFT,DOWN,RIGHT", false) as Record<string, Phaser.Input.Keyboard.Key>;
    this.events.on("update", (_t: number, dt: number) => {
      if (!keys || document.activeElement?.tagName === "INPUT") return;
      const speed = (0.6 * dt) / this.userZoom;
      if (keys.A.isDown || keys.LEFT.isDown) cam.scrollX -= speed;
      if (keys.D.isDown || keys.RIGHT.isDown) cam.scrollX += speed;
      if (keys.W.isDown || keys.UP.isDown) cam.scrollY -= speed;
      if (keys.S.isDown || keys.DOWN.isDown) cam.scrollY += speed;
    });
  }

  // ---------------------------------------------------------------- hand editing (builder)

  private editDown(tile: Tile) {
    if (this.placing) return;
    const b = this.brush;
    if (b?.kind === "room") {
      this.drawing = { from: tile, to: tile };
      return;
    }
    if (b && b.kind !== "door") {
      this.stroke = new Map();
      this.strokeStart = tile;
      this.addStroke(tile);
      return;
    }
    if (!b) this.startGrab(tile);
  }

  private addStroke(t: Tile) {
    if (!this.inLot(t) || !this.stroke) return;
    this.stroke.set(`${t[0]},${t[1]}`, t);
    const color = this.brush?.kind === "erase" ? 0xff8866 : 0xd9b04f;
    this.hover?.clear().fillStyle(color, 0.35);
    for (const [x, y] of this.stroke.values()) this.hover?.fillRect(x * TILE, y * TILE, TILE, TILE);
  }

  /** true = the editor handled the move (so the camera doesn't pan) */
  private editMove(tile: Tile): boolean {
    if (this.grab) {
      this.moveGrab(tile);
      return true;
    }
    if (this.drawing) {
      this.drawing.to = tile;
      const [x, y, w, h] = this.drawRect();
      this.ghost(x, y, w, h, `${w} × ${h}`);
      return true;
    }
    if (this.stroke) {
      this.addStroke(tile);
      return true;
    }
    if (this.placing) {
      this.ghost(tile[0], tile[1], this.placing.w, this.placing.h, "");
      return true;
    }
    if (this.brush) {
      this.input.setDefaultCursor("crosshair");
      const ok = this.brush.kind !== "door" || this.isWall(tile);
      this.hover?.clear().lineStyle(2, ok ? 0xd9b04f : 0x777777, 0.9).strokeRect(tile[0] * TILE + 2, tile[1] * TILE + 2, TILE - 4, TILE - 4);
      return this.drag.down && !!this.brush && this.brush.kind !== "door";
    }
    this.input.setDefaultCursor("default");
    return false;
  }

  private editUp(tile: Tile) {
    if (this.grab) return this.endGrab();
    this.hover?.clear();
    this.ghostText?.setVisible(false);
    if (this.drawing) {
      const [x, y, w, h] = this.drawRect();
      this.drawing = null;
      if (w >= 1 && h >= 1) this.onEditNewRoom({ x, y, w, h });
      return;
    }
    if (this.stroke) {
      const tiles = [...this.stroke.values()];
      this.stroke = null;
      if (tiles.length) this.onEditPaint(tiles, this.strokeStart);
      return;
    }
    if (this.brush?.kind === "door") {
      if (!this.drag.moved) this.onEditDoor(tile);
      return;
    }
    if (this.placing) {
      const kind = this.placing.kind;
      this.placing = null;
      this.input.setDefaultCursor("default");
      return this.onEditPlace(kind, tile);
    }
    if (this.drag.moved) return;
    // a click on a thing picks it (startGrab did); on floor, the area it belongs to; outside everything clears the pick
    if (this.thingAt(tile)) return;
    const a = this.world ? cellAt(this.world, tile[0], tile[1]).area : "";
    this.pick(a ? { room: a } : {});
  }

  private drawRect(): [number, number, number, number] {
    const { from, to } = this.drawing!;
    const x = Math.min(from[0], to[0]), y = Math.min(from[1], to[1]);
    return [x, y, Math.abs(to[0] - from[0]) + 1, Math.abs(to[1] - from[1]) + 1];
  }

  private ghostText?: Phaser.GameObjects.Text;

  private ghost(x: number, y: number, w: number, h: number, label: string) {
    this.hover?.clear()
      .fillStyle(0xd9b04f, 0.25).fillRect(x * TILE, y * TILE, w * TILE, h * TILE)
      .lineStyle(2, 0xd9b04f, 0.95).strokeRect(x * TILE, y * TILE, w * TILE, h * TILE);
    if (!this.ghostText || !this.ghostText.active)
      this.ghostText = this.add.text(0, 0, "", { fontSize: "14px", color: "#ffffff", backgroundColor: "#4f8cffcc", padding: { x: 5, y: 2 }, fontFamily: "system-ui" }).setDepth(7);
    this.ghostText.setText(label).setVisible(!!label).setPosition(x * TILE + 4, y * TILE + 4);
  }

  private startGrab(tile: Tile) {
    const w = this.world;
    if (!w) return;
    const c = w.characters.find((c) => c.pos[0] === tile[0] && c.pos[1] === tile[1] && c.status === "present");
    if (c) {
      this.grab = { person: c.id, off: [0, 0], at: tile, moved: false };
      return;
    }
    const f = this.thingAt(tile);
    if (!f) return;
    if (f.kind === "door") return this.pick({ furniture: f }); // doors stay in their wall
    this.grab = { furniture: f, off: [tile[0] - f.x, tile[1] - f.y], at: [f.x, f.y], moved: false };
  }

  private moveGrab(tile: Tile) {
    const g = this.grab!;
    const at: Tile = [tile[0] - g.off[0], tile[1] - g.off[1]];
    if (at[0] !== g.at[0] || at[1] !== g.at[1]) g.moved = true;
    g.at = at;
    const w = g.furniture?.w ?? 1, h = g.furniture?.h ?? 1;
    this.hover?.clear()
      .fillStyle(0xd9b04f, 0.35).fillRoundedRect(at[0] * TILE + 2, at[1] * TILE + 2, w * TILE - 4, h * TILE - 4, 6)
      .lineStyle(2, 0xd9b04f, 0.9).strokeRoundedRect(at[0] * TILE + 2, at[1] * TILE + 2, w * TILE - 4, h * TILE - 4, 6);
  }

  private endGrab() {
    const g = this.grab!;
    this.grab = null;
    this.hover?.clear();
    const what = { furniture: g.furniture, person: g.person };
    this.pick(what);
    if (g.moved) this.onEditDrop(what, g.at);
  }

  /** Outline what the editor has picked (furniture or a person); {} clears it. */
  pick(what: EditPick) {
    this.picked = what.furniture ? `f:${what.furniture.id}` : what.person ? `p:${what.person}`
      : what.room ? `r:${what.room}` : "";
    this.onEditPick(what);
    this.drawPicked();
  }

  private drawPicked() {
    const g = this.pickedBox;
    if (!g) return;
    g.clear();
    if (!this.editing || !this.world || !this.picked) return;
    const [kind, a] = this.picked.split(":");
    let r: { x: number; y: number; w: number; h: number } | undefined;
    if (kind === "f") r = this.world.room.furniture.find((f) => f.id === a);
    else if (kind === "r") r = this.editRooms.find((x) => x.name === this.picked.slice(2));
    else {
      const c = this.world.characters.find((c) => c.id === a);
      if (c) r = { x: c.pos[0], y: c.pos[1], w: 1, h: 1 };
    }
    if (r) g.lineStyle(3, 0xd9b04f, 1).strokeRoundedRect(r.x * TILE - 2, r.y * TILE - 2, r.w * TILE + 4, r.h * TILE + 4, 8);
  }

  private inLot([x, y]: Tile) {
    const w = this.world;
    return !!w && x >= 0 && y >= 0 && x < w.room.width && y < w.room.height;
  }

  private isWall([x, y]: Tile) {
    if (!this.world || !cellAt(this.world, x, y).wall) return false;
    return !this.world.room.furniture.some((f) => f.kind === "door" && f.x === x && f.y === y);
  }

  private thingAt([x, y]: Tile) {
    return this.world?.room.furniture.find((f) => x >= f.x && x < f.x + f.w && y >= f.y && y < f.y + f.h);
  }

  private drawHover(tile: Tile) {
    const g = this.hover;
    if (!g) return;
    g.clear();
    if (!this.inLot(tile)) return;
    const f = this.thingAt(tile);
    if (f && f.kind !== "door") {
      // outline the whole object: right-click it for what you can do with it
      g.lineStyle(2, 0xd9b04f, 0.8).strokeRoundedRect(f.x * TILE + 1, f.y * TILE + 1, f.w * TILE - 2, f.h * TILE - 2, 6);
    } else {
      g.lineStyle(2, 0xffffff, this.isWall(tile) ? 0.25 : 0.55).strokeRoundedRect(tile[0] * TILE + 3, tile[1] * TILE + 3, TILE - 6, TILE - 6, 6);
    }
  }

  private fitBuilding(world: World) {
    const { width, height } = world.room;
    const cam = this.cameras.main;
    // Fit the building and its sidewalk in the space the panels leave free (~680px across, ~360px down).
    const b = world.room.building ?? { x: 0, y: 0, w: width, h: height };
    const fw = b.w + 2, fh = b.h + 3;
    if (document.body.classList.contains("building")) {
      // the builder panel takes the right ~450px; fit the whole lot in what's left, centred there
      // the people cards along the top (~110px) and the tool bar along the bottom (~120px)
      const fit = Math.min((window.innerWidth - 500) / (width * TILE), (window.innerHeight - 250) / (height * TILE));
      this.userZoom = Phaser.Math.Clamp(fit, 0.3, 1.4);
      cam.setZoom(DPR * this.userZoom);
      cam.centerOn((width / 2) * TILE + 225 / this.userZoom, (height / 2) * TILE + 5 / this.userZoom);
      return;
    }
    const fit = Math.min((window.innerWidth - 680) / (fw * TILE), (window.innerHeight - 470) / (fh * TILE));
    this.userZoom = Phaser.Math.Clamp(fit, 0.4, 1.4);
    cam.setZoom(DPR * this.userZoom);
    // the chat panel at the bottom is taller than the bars at the top, so aim ~100px above the middle
    cam.centerOn((b.x + b.w / 2) * TILE, (b.y + fh / 2) * TILE + 100 / this.userZoom);
  }

  // ---------------------------------------------------------------- world

  private areaAt(world: World, x: number, y: number) {
    return cellAt(world, x, y).area;
  }

  private floorColor(world: World, x: number, y: number): number {
    const cell = cellAt(world, x, y);
    const a = cell.area;
    const odd = (x + y) % 2 === 1;
    const set = cell.floor || world.room.areas.find((ar) => ar.name === a)?.floor;
    if (set) {
      // the scenario's colour, with a faint checker so tiles stay readable
      const c = Phaser.Display.Color.HexStringToColor(set);
      return odd ? c.color : c.darken(3).color;
    }
    if (a.includes("kitchen")) return odd ? 0xcfcbc2 : 0xc7c3b9;
    if (a.includes("meeting")) return odd ? 0x8e9a9e : 0x89959a;
    if (a.includes("hall")) return odd ? 0xc9bda6 : 0xc3b79f;
    if (a.includes("sidewalk")) return odd ? 0xbdb8ac : 0xb5b0a4;
    if (a === "street") return 0x4a4d52;
    if (a === "lawn" || a === "") return [0x6b7f45, 0x667a42, 0x6f8449][(x * 7 + y * 13) % 3];
    return odd ? 0xc4ad88 : 0xbda67f;
  }

  private drawWorld(world: World) {
    const { width, height } = world.room;
    const g = this.add.graphics();
    // past the edge of the map: flat, darker ground with nothing on it
    g.fillStyle(0x4f5c37).fillRect(-MARGIN * TILE, -MARGIN * TILE, (width + 2 * MARGIN) * TILE, (height + 2 * MARGIN) * TILE);
    // a shadow under every wall, so buildings stand up off the grass (the tiles drawn next cover most of it)
    g.fillStyle(0x000000, 0.25);
    for (let y = 0; y < height; y++)
      for (let x = 0; x < width; x++) if (cellAt(world, x, y).wall) g.fillRect(x * TILE + 8, y * TILE + 10, TILE, TILE);
    for (let y = 0; y < height; y++)
      for (let x = 0; x < width; x++) {
        const wall = this.isWall([x, y]);
        g.fillStyle(wall ? WALL : this.floorColor(world, x, y)).fillRect(x * TILE, y * TILE, TILE, TILE);
        const area = this.areaAt(world, x, y);
        if (!wall && area !== "lawn" && area !== "street") g.lineStyle(1, 0x000000, 0.06).strokeRect(x * TILE, y * TILE, TILE, TILE);
        if (area === "street" && this.areaAt(world, x, y - 1) === "street" && this.areaAt(world, x, y + 1) === "street" && x % 3 === 0)
          g.fillStyle(0xe8d36a).fillRect(x * TILE + 8, y * TILE + TILE / 2 - 2, TILE - 16, 4);
      }
    g.lineStyle(2, 0x000000, 0.25).strokeRect(0, 0, width * TILE, height * TILE); // edge of the map
    for (const f of world.room.furniture) if (f.kind !== "door") this.drawFurniture(f);
    const labelled = new Set<string>();
    // area names, faint on the floor (not the lawn, which is everywhere)
    for (const a of world.room.areas) {
      if (a.name === "lawn" || labelled.has(a.name)) continue; // an opening is a second piece of a room: one label
      labelled.add(a.name);
      this.add.text((a.x + a.w / 2) * TILE, (a.y + a.h - 0.5) * TILE, a.name.toUpperCase(), {
        fontSize: "13px", color: a.name === "street" ? "#ffffff30" : "#00000030", fontFamily: "system-ui", fontStyle: "bold",
      }).setOrigin(0.5).setResolution(TEXT_RES).setLetterSpacing(3);
    }
  }

  private drawDoor(f: Furniture) {
    let g = this.doors.get(f.id);
    if (!g) {
      g = this.add.graphics().setDepth(3);
      this.doors.set(f.id, g);
    }
    g.clear();
    const x = f.x * TILE, y = f.y * TILE;
    const bld = this.world!.room.building;
    // a door in a wall that runs left-right is drawn flat; in a wall that runs up-down, upright
    const solid = (tx: number, ty: number) =>
      this.isWall([tx, ty]) || this.world!.room.furniture.some((o) => ["wall", "glass", "window"].includes(o.kind) && tx >= o.x && tx < o.x + o.w && ty >= o.y && ty < o.y + o.h);
    const vertical = bld ? !(solid(f.x - 1, f.y) || solid(f.x + 1, f.y)) : true;
    // the door tile itself belongs to no room: paint it like the floor on the inner side
    g.fillStyle(this.floorColor(this.world!, vertical ? f.x - 1 : f.x, vertical ? f.y : f.y - 1)).fillRect(x, y, TILE, TILE);
    g.fillStyle(0x6b4a2e);
    if (f.state === "closed") {
      if (vertical) g.fillRect(x + 18, y, 12, TILE);
      else g.fillRect(x, y + 18, TILE, 12);
      g.fillStyle(0xe8c547).fillCircle(x + TILE / 2 + 9, y + TILE / 2 + 14, 3);
    } else if (vertical) {
      g.fillRect(x + 4, y + 4, TILE - 12, 8); // swung open into the room
    } else {
      g.fillRect(x + 2, y + 4, 8, TILE - 12);
    }
  }

  private drawFurniture(f: Furniture) {
    const g = this.add.graphics();
    const x = f.x * TILE, y = f.y * TILE, w = f.w * TILE, h = f.h * TILE;
    switch (f.kind) {
      case "desk":
        g.fillStyle(0x000000, 0.18).fillRoundedRect(x + 6, y + 8, w - 4, h - 4, 2);
        g.fillStyle(0x8a5a3b).fillRoundedRect(x + 2, y + 2, w - 4, h - 4, 2);
        g.lineStyle(2, 0x6b4129).strokeRoundedRect(x + 2, y + 2, w - 4, h - 4, 2);
        if (/desk$/.test(f.label) && f.label !== "an empty desk") { // someone's desk: monitor and mug
          g.fillStyle(0x30343c).fillRect(x + w / 2 - 16, y + 8, 32, h - 18); // monitor
          g.fillStyle(0xffffff).fillCircle(x + w - 14, y + h - 14, 5); // mug
        }
        break;
      case "chair":
        g.fillStyle(0x5b4636).fillRoundedRect(x + 10, y + 10, TILE - 20, TILE - 20, 2);
        break;
      case "counter":
        g.fillStyle(0x8f969e).fillRect(x, y + 4, w, h - 8);
        g.lineStyle(2, 0x6f767e).strokeRect(x, y + 4, w, h - 8);
        if (f.label === "Coffee") g.fillStyle(0x2e2e2e).fillRect(x + 16, y + 10, 22, 24);
        if (f.label === "Fridge") g.fillStyle(0xf4f6f8).fillRect(x + 6, y + 6, w - 12, h - 12);
        break;
      case "board":
        g.fillStyle(0xffffff).fillRect(x + 12, y, w - 24, h);
        g.lineStyle(3, 0x9aa1a8).strokeRect(x + 12, y, w - 24, h);
        g.lineStyle(2, 0x3366cc, 0.6).lineBetween(x + 16, y + 30, x + w - 16, y + 60);
        g.lineStyle(2, 0xcc3333, 0.6).lineBetween(x + 16, y + 90, x + w - 16, y + 100);
        break;
      case "window":
        g.fillStyle(0xa9d6f5).fillRect(x, y + 14, w, h - 28);
        g.lineStyle(2, 0xffffff, 0.7).lineBetween(x + 10, y + 20, x + 50, y + 20);
        break;
      case "glass":
        g.fillStyle(0x9cc9e8, 0.45).fillRect(x, y, w, h);
        g.lineStyle(2, 0xdff1ff, 0.8);
        if (f.w >= f.h) g.lineBetween(x, y + h / 2, x + w, y + h / 2);
        else g.lineBetween(x + w / 2, y, x + w / 2, y + h);
        break;
      case "wall":
        g.fillStyle(WALL).fillRect(x, y, w, h);
        break;
      case "pet bed": // a round cushion with a raised rim
        g.fillStyle(0x000000, 0.18).fillEllipse(x + w / 2 + 2, y + h / 2 + 4, w - 8, h - 10);
        g.fillStyle(0x8a5a4a).fillEllipse(x + w / 2, y + h / 2, w - 8, h - 12);
        g.fillStyle(0xc9a88a).fillEllipse(x + w / 2, y + h / 2 + 2, w - 20, h - 24);
        break;
      case "bed":
        g.fillStyle(0x000000, 0.18).fillRoundedRect(x + 6, y + 8, w - 6, h - 6, 2);
        g.fillStyle(0xe8e4dc).fillRoundedRect(x + 3, y + 3, w - 6, h - 6, 2);
        g.fillStyle(0x6c8ebf).fillRoundedRect(x + 3, y + h * 0.35, w - 6, h * 0.65 - 3, 2);
        g.fillStyle(0xffffff).fillRoundedRect(x + 8, y + 8, w - 16, h * 0.22, 2);
        break;
      case "sofa":
        g.fillStyle(0x000000, 0.18).fillRoundedRect(x + 4, y + 10, w - 4, h - 8, 2);
        g.fillStyle(0x7a5c8f).fillRoundedRect(x + 2, y + 6, w - 4, h - 10, 2);
        g.fillStyle(0x8f6fa6).fillRoundedRect(x + 8, y + 16, w - 16, h - 24, 2);
        break;
      case "tv":
        g.fillStyle(0x1b1d22).fillRect(x + 4, y + 6, w - 8, 12);
        g.fillStyle(0x3a5a7a).fillRect(x + 8, y + 8, w - 16, 7);
        break;
      case "shelf":
        g.fillStyle(0x6b4a2e).fillRect(x + 2, y + 2, w - 4, h - 4);
        for (let i = 0; i < (w * h) / (TILE * TILE) * 4; i++)
          g.fillStyle([0xa8503d, 0x5a7a9a, 0xc9a34a, 0x6a8a4a][i % 4]).fillRect(x + 6 + (i * 9) % (w - 14), y + 6 + Math.floor((i * 9) / (w - 14)) * 14, 6, 10);
        break;
      case "tree":
        g.fillStyle(0x000000, 0.18).fillEllipse(x + 28, y + 40, 44, 14);
        g.fillStyle(0x3d7a3a).fillCircle(x + 24, y + 22, 21);
        g.fillStyle(0x4f9148).fillCircle(x + 18, y + 16, 11);
        break;
      case "bench":
        g.fillStyle(0x000000, 0.18).fillRect(x + 4, y + 18, w - 4, 20);
        g.fillStyle(0x7a5232).fillRect(x + 2, y + 12, w - 4, 22);
        g.lineStyle(2, 0x5a3a22);
        for (let i = 1; i < 3; i++) g.lineBetween(x + 2, y + 12 + i * 7, x + w - 2, y + 12 + i * 7);
        break;
      case "bin":
        g.fillStyle(0x55595f).fillCircle(x + 24, y + 26, 12);
        g.fillStyle(0x2f3236).fillCircle(x + 24, y + 26, 7);
        break;
      case "car":
        g.fillStyle(0x000000, 0.2).fillRoundedRect(x + 6, y + 10, w - 8, h - 10, 2);
        g.fillStyle(0xb8423b).fillRoundedRect(x + 2, y + 6, w - 8, h - 12, 2);
        g.fillStyle(0x9cc9e8).fillRect(x + w * 0.55, y + 10, 18, h - 20);
        g.fillStyle(0x9cc9e8).fillRect(x + w * 0.22, y + 10, 14, h - 20);
        break;
      case "plant":
        g.fillStyle(0x8b5a2b).fillRect(x + 14, y + 28, 20, 16);
        g.fillStyle(0x3f8f4a).fillCircle(x + 24, y + 22, 14);
        g.fillStyle(0x55a95f).fillCircle(x + 18, y + 18, 8);
        break;
    }
  }

  // ---------------------------------------------------------------- characters

  /** Put a character where the backend says, walking along their path. Returns walk time in ms.
   * hold: draw them but leave them where they are (a line later this turn walks them). */
  private placePawn(c: Character, animate: boolean, hold = false): number {
    let p = this.pawns.get(c.id);
    if (!p) {
      p = this.makePawn(c, ...center(...c.pos));
      this.pawns.set(c.id, p);
    }
    p.root.setAlpha(c.status === "left" ? 0.3 : 1);
    this.drawMood(p, c);
    if (hold || (p.tile[0] === c.pos[0] && p.tile[1] === c.pos[1])) return 0;
    // walk the rest of their path from where they stand (earlier lines this turn may have walked part of it)
    const from = c.path.findIndex(([x, y]) => x === p!.tile[0] && y === p!.tile[1]);
    const route = !animate ? [c.pos] : from >= 0 ? c.path.slice(from + 1) : c.path.length > 1 ? c.path.slice(1) : [c.pos];
    return this.walkPawn(p, route, animate);
  }

  /** Walk a pawn tile by tile along a route. Returns walk time in ms. */
  private walkPawn(p: Pawn, route: [number, number][], animate = true): number {
    if (!route.length) return 0;
    p.tile = route[route.length - 1];
    p.walking?.stop();
    let i = 0;
    const step = () => {
      if (i >= route.length) return;
      const [x, y] = center(...route[i++]);
      p.walking = this.tweens.add({ targets: p.root, x, y, duration: animate ? STEP_MS : 300, onComplete: step });
    };
    step();
    return route.length * STEP_MS;
  }

  /** After the lines: everyone walks the rest of the way to where they end up this turn. */
  private settle() {
    for (const c of this.world?.characters ?? []) this.placePawn(c, true);
  }

  private makePawn(c: Character, x: number, y: number): Pawn {
    const ring = this.add.graphics();
    ring.lineStyle(3, 0xd9b04f).strokeCircle(0, 2, 24).setVisible(c.id === this.selected);

    const shadow = this.add.graphics();
    shadow.fillStyle(0x000000, 0.2).fillEllipse(0, 18, 34, 10);
    // a plain figure until their portrait is ready (it's drawn from their looks once, then reused)
    const g = this.add.graphics();
    g.fillStyle(hex(c.color)).fillRoundedRect(-13, -2, 26, 20, 8);
    g.fillStyle(hex(c.looks?.skin_hex || "#f0c896")).fillCircle(0, -10, 10);
    const body = this.add.container(0, 0, [shadow, g]);
    this.withFace(c, (key) => {
      if (!body.active) return;
      g.destroy();
      // animals come in sizes; people are all drawn the same size
      const animal = !!c.looks.species && c.looks.species !== "person";
      const px = animal ? { small: 30, medium: 36, large: 42 }[c.looks.size ?? ""] ?? 36 : 46;
      body.add(this.add.image(0, 20 - px / 2 - 3, key).setDisplaySize(px, px));
    });
    this.tweens.add({ targets: body, y: -2, duration: 1400 + Math.random() * 600, yoyo: true, repeat: -1, ease: "Sine.easeInOut" });

    const name = this.add.text(0, 26, c.name, {
      fontSize: "12px", color: "#ffffff", fontFamily: "system-ui", backgroundColor: "#00000088", padding: { x: 4, y: 1 },
    }).setOrigin(0.5, 0).setResolution(TEXT_RES);
    const moodBar = this.add.graphics();
    const thinking = this.add.text(16, -34, "…", { fontSize: "20px", color: "#222", fontFamily: "system-ui" })
      .setVisible(false).setResolution(TEXT_RES);
    this.tweens.add({ targets: thinking, alpha: 0.2, duration: 500, yoyo: true, repeat: -1 });

    const root = this.add.container(x, y, [ring, body, name, moodBar, thinking]).setDepth(10);
    root.setSize(TILE, TILE).setInteractive({ useHandCursor: true });
    root.on("pointerup", (p: Phaser.Input.Pointer) => !this.drag.moved && p.button === 0 && this.onSelect(c.id));
    return { root, moodBar, ring, thinking, tile: c.pos };
  }

  /** Make (once) a texture of this person's portrait, then call back with its key. */
  private withFace(c: Character, done: (key: string) => void) {
    if (!c.looks) return;
    const l = c.looks;
    const key = `face:${c.color}:${l.species}:${l.skin_hex}:${l.hair_hex}:${l.marking_hex}:${l.ears}:${l.hair}:${l.beard}:${l.glasses}`;
    if (this.textures.exists(key)) return done(key);
    const img = new Image();
    img.onload = () => {
      if (!this.textures.exists(key)) this.textures.addImage(key, img);
      done(key);
    };
    img.src = faceURL(c.looks, c.color, { px: 128 });
  }

  private drawMood(p: Pawn, c: Character) {
    p.moodBar.clear();
    if (c.is_player) return;
    const m = c.mood_now / 100;
    const color = m >= 0.5 ? 0x4caf50 : m >= 0.3 ? 0xf0b429 : 0xe5484d;
    p.moodBar.fillStyle(0x000000, 0.5).fillRect(-16, -30, 32, 5);
    p.moodBar.fillStyle(color).fillRect(-16, -30, 32 * m, 5);
  }

  // ---------------------------------------------------------------- speech

  private showLines(lines: LogLine[], startDelay: number) {
    this.stopPlayback(false);
    for (const b of this.bubbles.values()) b.destroy();
    this.bubbles.clear();
    for (const p of this.pawns.values()) p.root.setDepth(10);
    // this turn's lines appear one after another, like people taking turns
    let delay = startDelay;
    const schedule = (run: () => void) => {
      const entry = { at: delay, run, t: this.time.delayedCall(delay, () => { run(); this.timers = this.timers.filter((x) => x !== entry); }) };
      this.timers.push(entry);
    };
    for (const line of lines) {
      const p = line.speaker ? this.pawns.get(line.speaker) : undefined;
      // they walk over first, then the line plays
      if (p && line.walk && line.walk.length > 1) {
        const route = line.walk;
        schedule(() => this.walkPawn(p, route));
        delay += route.length * STEP_MS + 200;
      }
      const quiet = line.kind === "system" || line.kind === "event" || line.kind === "clip" || !p
        || (line.speaker === this.playerId && line.kind === "action" && /^(walk|head|go)/.test(line.text));
      if (quiet) {
        schedule(() => this.onLineShown(line));
        continue;
      }
      let text = line.kind === "speech" ? line.text : line.text === "stays silent." ? "…" : `*${line.text}*`;
      // your own long lines get shortened so they don't cover the people you're talking to
      if (line.speaker === this.playerId && text.length > 70) text = text.slice(0, 67).trimEnd() + "…";
      schedule(() => { this.bubble(p!, text, line.kind === "action"); this.onLineShown(line); });
      // long enough to read, and to see who reacts to whom
      delay += line.kind === "speech" ? Math.min(4500, 1400 + text.length * 45) : 1400;
    }
    schedule(() => { this.settle(); this.onPlaybackDone(); });
  }

  /** Stop playing this turn's lines. finish=true shows the rest at once (as text, not bubbles). */
  stopPlayback(finish = true) {
    const rest = [...this.timers];
    this.timers = [];
    for (const e of rest) e.t.remove(false);
    if (finish) {
      this.settle();
      this.onPlaybackDone();
    }
  }

  /** A dimmed bubble under the mouse shows at full strength (and on top) until the mouse leaves it. */
  private hoverBubbles(x: number, y: number) {
    for (const [p, b] of this.bubbles) {
      if (b === this.newest) continue; // the newest line is always clear
      const over = b.getBounds().contains(x, y);
      if (over && !b.getData("lifted")) {
        b.setData("lifted", true).setAlpha(1);
        p.root.setDepth(25);
      } else if (!over && b.getData("lifted")) {
        b.setData("lifted", false).setAlpha(DIM);
        p.root.setDepth(15);
      }
    }
  }

  private bubble(p: Pawn, text: string, isAction: boolean) {
    this.bubbles.get(p)?.destroy(); // one bubble per person: the newest replaces the last
    // older bubbles from other people fade back, so the newest line is the one you read
    for (const [other, b] of this.bubbles) if (other !== p) { b.setAlpha(DIM); other.root.setDepth(15); }
    const t = this.add.text(0, 0, text, {
      fontSize: "13px", color: isAction ? "#555" : "#111", fontStyle: isAction ? "italic" : "normal",
      fontFamily: "system-ui", wordWrap: { width: 200 },
    }).setResolution(TEXT_RES);
    const w = t.width + 16, h = t.height + 10;
    const g = this.add.graphics();
    g.fillStyle(0xffffff, isAction ? 0.8 : 0.97).fillRoundedRect(-w / 2, -h, w, h, 8);
    g.fillTriangle(-6, 0, 6, 0, 0, 8);
    t.setPosition(-w / 2 + 8, -h + 5);
    const bubble = this.add.container(0, -40, [g, t]).setAlpha(0);
    p.root.add(bubble); // follows the person if they're still walking
    p.root.setDepth(20);
    this.tweens.add({ targets: bubble, alpha: 1, y: -44, duration: 200 });
    this.bubbles.set(p, bubble);
    this.newest = bubble;
  }
}
