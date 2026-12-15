// The world view: ground, building, furniture, characters, speech bubbles. Full screen, with a
// camera you can drag and zoom. Draws whatever state the backend sends; holds no game logic.
//
// Mouse: right-click floor = walk there · right-click a person or object = action menu ·
// left-click a person = inspect · drag = look around.

import { CATALOG_VERSION, drawObject, hasStates, inWall, KINDS, loadCatalog, TILES, type Where } from "./catalog";
import Phaser from "phaser";
import type { Character, Floor, Furniture, LogLine, ObjectChange, Rect, Tile, Thing, World } from "./api";
import { faceURL } from "./face";
import * as sfx from "./sfx";

export const TILE = 48;
export const DPR = Math.min(window.devicePixelRatio || 1, 3);
const DIM = 0.18; // older speech bubbles fade back so the newest line stands out
const TEXT_RES = DPR * 2; // text stays sharp when zoomed in
const STEP_MS = 160; // animation time per tile walked

const WALL = 0x4a453d; // warm dark stone
const MARGIN = 60; // tiles of plain ground drawn past the edge of the map, so it doesn't end in a void

interface Pawn {
  id: string;
  root: Phaser.GameObjects.Container;
  moodBar: Phaser.GameObjects.Graphics;
  ring: Phaser.GameObjects.Graphics;
  thinking: Phaser.GameObjects.Text;
  walking?: Phaser.Tweens.Tween;
  tile: Tile;
  hands: Phaser.GameObjects.Container; // what they hold, drawn small at their sides
  handsKey: string; // what's drawn there now, so it's only redrawn when it changes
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
  private things = new Map<string, { g: Phaser.GameObjects.Graphics; x: number; y: number; x0: number; y0: number; look: string }>();
  private changed = new Map<string, Tile>(); // floor tiles changed this turn, not yet repainted
  private followers = new Map<string, string[]>(); // person id -> objects they push this turn
  private floorFix?: Phaser.GameObjects.Graphics;
  private lastRoom?: World["room"];
  private walksEnd = 0; // when the last walk now playing ends (scene time, ms)
  private hover?: Phaser.GameObjects.Graphics;
  private world?: World;
  // every object as the map shows it now (on the map, in hands, inside things): during playback, as of the last
  // line shown; after it, as the turn ended. Pushed ones are left out: they follow whoever pushes them.
  private shown = new Map<string, Thing>();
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
  /** ended=true when the lines played to the end, false when they were cut short. */
  onPlaybackDone: (ended: boolean) => void = () => {};
  /** the floors changed (which one is shown, who's on each): for the floor buttons */
  onFloors: () => void = () => {};
  /** the floor shown ("" the ground floor). Floors are blocks of the grid side by side; one is shown at a time. */
  viewFloor = "";
  private playerFloor = ""; // the player's floor when the view last followed them
  private covers?: Phaser.GameObjects.Graphics;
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
      this.things.clear();
      this.changed.clear();
      this.drawWorld(world);
      this.drawnScenario = world.scenario_id;
      this.covers = this.add.graphics().setDepth(40);
      this.viewFloor = "";
      if (!this.keepCamera) this.fitBuilding(world);
      const me = world.characters.find((c) => c.is_player);
      if (me) this.showFloor((this.playerFloor = this.floorAt(me.pos)?.name ?? ""));
      this.drawCovers();
    } else {
      this.updateFloor(world);
    }
    this.lastRoom = structuredClone(world.room);
    // objects as they were when the turn started: the end, with this turn's changes undone; each line puts its own
    // changes back as it plays (applyChanges), so a beer shows in your hand between taking it and giving it away
    this.shown = endObjects(world);
    for (const line of [...newLines].reverse())
      for (const c of [...(line.changes ?? [])].reverse()) {
        if (c.before) this.shown.set(c.id, c.before);
        else this.shown.delete(c.id);
      }
    const pushed = world.room.furniture.filter((f) => (f as Thing).carried_by);
    const startMap = [...[...this.shown.values()].filter(onMap), ...pushed];
    for (const f of startMap) if (hasStates(f.kind)) this.drawStateful(f);
    this.playerId = world.characters.find((c) => c.is_player)?.id ?? "";
    // people who walk somewhere before one of this turn's lines stay put until that line plays
    const held = new Set(newLines.filter((l) => l.speaker && (l.walk?.length ?? 0) > 1).map((l) => l.speaker!));
    let longestWalk = 0;
    this.updateThings({ ...world, room: { ...world.room, furniture: startMap } }); // before anyone walks: what they push follows them
    for (const p of this.pawns.values()) this.drawHands(p);
    for (const c of world.characters) longestWalk = Math.max(longestWalk, this.placePawn(c, newLines.length > 0, held.has(c.id)));
    this.showLines(newLines, Math.min(longestWalk, 1500));
  }

  // ---------------------------------------------------------------- things that change during play

  /** Floors that changed this turn (grass that got mowed): each is repainted when someone walks onto it,
   * and the rest once everyone has arrived. */
  private updateFloor(world: World) {
    const prev = this.lastRoom;
    if (!prev || !this.floorFix) return;
    const before = { ...world, room: prev } as World;
    for (let y = 0; y < world.room.height; y++)
      for (let x = 0; x < world.room.width; x++)
        if (this.floorColor(before, x, y) !== this.floorColor(world, x, y)) this.changed.set(`${x},${y}`, [x, y]);
  }

  private repaint(x: number, y: number) {
    if (!this.changed.delete(`${x},${y}`) || !this.world || !this.floorFix) return;
    this.floorFix.fillStyle(this.floorColor(this.world, x, y)).fillRect(x * TILE, y * TILE, TILE, TILE);
    this.floorFix.lineStyle(1, 0x000000, 0.06).strokeRect(x * TILE, y * TILE, TILE, TILE);
  }

  /** Objects added, removed or moved this turn. One that ends right behind someone who walked was pushed or
   * carried: it follows them step by step. */
  private updateThings(world: World) {
    const now = new Set(world.room.furniture.filter((f) => !hasStates(f.kind)).map((f) => f.id));
    for (const [id, t] of this.things) if (!now.has(id)) { t.g.destroy(); this.things.delete(id); }
    this.followers.clear();
    for (const f of world.room.furniture) {
      if (hasStates(f.kind)) continue;
      const t = this.things.get(f.id);
      if (!t || t.look !== lookKey(f)) { t?.g.destroy(); this.drawFurniture(f); continue; }
      if (t.x === f.x && t.y === f.y) continue;
      const pusher = world.characters.find((c) => c.path.length > 2 && c.path[c.path.length - 2][0] === f.x && c.path[c.path.length - 2][1] === f.y);
      if (pusher) this.followers.set(pusher.id, [...(this.followers.get(pusher.id) ?? []), f.id]);
      else this.moveThing(f.id, f.x, f.y, false);
    }
  }

  private moveThing(id: string, x: number, y: number, animate: boolean) {
    const t = this.things.get(id);
    if (!t) return;
    t.x = x;
    t.y = y;
    this.tweens.add({ targets: t.g, x: (x - t.x0) * TILE, y: (y - t.y0) * TILE, duration: animate ? STEP_MS : 0 });
  }

  /** Show nothing (the builder before there's a place). */
  blank() {
    this.children.removeAll(true);
    this.pawns.clear();
    this.doors.clear();
    this.bubbles.clear();
    this.things.clear();
    this.changed.clear();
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

  /** Center on someone: first show their floor (so the camera doesn't pan onto a covered one), then pan. */
  focus(id: string) {
    const p = this.pawns.get(id);
    if (!p) return;
    this.showFloor(this.floorAt(p.tile)?.name ?? "");
    this.cameras.main.pan(p.root.x, p.root.y, 500, "Sine.easeInOut");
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
      if (p.button !== 2 || !this.inLot(tile) || !this.inView(tile)) return; // left-click on a person selects them (handled by the person)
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
    if (inWall(f.kind)) return this.pick({ furniture: f }); // doors stay in their wall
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

  /** Things the builder chat is about besides the pick ("f:sofa", "p:sam", "r:kitchen"): outlined thinner. */
  marked: string[] = [];

  drawPicked() {
    const g = this.pickedBox;
    if (!g) return;
    g.clear();
    if (!this.editing || !this.world) return;
    const box = (key: string) => {
      const [kind, a] = key.split(":");
      if (kind === "f") return this.world!.room.furniture.find((f) => f.id === a);
      if (kind === "r") return this.editRooms.find((x) => x.name === key.slice(2));
      const c = this.world!.characters.find((c) => c.id === a);
      return c ? { x: c.pos[0], y: c.pos[1], w: 1, h: 1 } : undefined;
    };
    for (const key of [...this.marked.filter((k) => k !== this.picked), this.picked]) {
      const r = key ? box(key) : undefined;
      const width = key === this.picked ? 3 : 2;
      if (r) g.lineStyle(width, 0xd9b04f, key === this.picked ? 1 : 0.75).strokeRoundedRect(r.x * TILE - 2, r.y * TILE - 2, r.w * TILE + 4, r.h * TILE + 4, 8);
    }
  }

  private inLot([x, y]: Tile) {
    const w = this.world;
    return !!w && x >= 0 && y >= 0 && x < w.room.width && y < w.room.height;
  }

  private isWall([x, y]: Tile) {
    if (!this.world || !cellAt(this.world, x, y).wall) return false;
    return !this.world.room.furniture.some((f) => inWall(f.kind) && x >= f.x && x < f.x + f.w && y >= f.y && y < f.y + f.h);
  }

  /** The object on a tile; a mug on a table, not the table. */
  private thingAt([x, y]: Tile) {
    const here = (this.world?.room.furniture ?? []).filter((f) => x >= f.x && x < f.x + f.w && y >= f.y && y < f.y + f.h);
    return here.find((f) => KINDS[f.kind]?.on_top) ?? here[0];
  }

  private drawHover(tile: Tile) {
    const g = this.hover;
    if (!g) return;
    g.clear();
    if (!this.inLot(tile)) return;
    const f = this.thingAt(tile);
    if (f && !inWall(f.kind)) {
      // outline the whole object: right-click it for what you can do with it
      g.lineStyle(2, 0xd9b04f, 0.8).strokeRoundedRect(f.x * TILE + 1, f.y * TILE + 1, f.w * TILE - 2, f.h * TILE - 2, 6);
    } else {
      g.lineStyle(2, 0xffffff, this.isWall(tile) ? 0.25 : 0.55).strokeRoundedRect(tile[0] * TILE + 3, tile[1] * TILE + 3, TILE - 6, TILE - 6, 6);
    }
  }

  // ---------------------------------------------------------------- floors (docs/FLOORS.md)

  /** The floor a tile belongs to (undefined: the ground floor). */
  floorAt([x, y]: Tile): Floor | undefined {
    return this.world?.room.floors?.find((f) => x >= f.x && x < f.x + f.w && y >= f.y && y < f.y + f.h);
  }

  /** Floors to show buttons for, top first, with how many people are on each. */
  floors(): { name: string; level: number; people: number }[] {
    const w = this.world;
    if (!w?.room.floors?.length) return [];
    const all = [{ name: "", level: 0 }, ...w.room.floors.map((f) => ({ name: f.name, level: f.level }))];
    return all.sort((a, b) => b.level - a.level).map((f) => ({
      ...f, people: w.characters.filter((c) => c.status === "present" && (this.floorAt(c.pos)?.name ?? "") === f.name).length,
    }));
  }

  /** Show another floor. The camera stays over the same spot of the house, as if looking up or down. */
  showFloor(name: string) {
    if (name === this.viewFloor) return this.onFloors();
    const origin = (n: string) => {
      const f = this.world?.room.floors?.find((x) => x.name === n);
      return f ? [f.x - f.over[0], f.y - f.over[1]] : [0, 0];
    };
    const [ax, ay] = origin(this.viewFloor), [bx, by] = origin(name);
    const cam = this.cameras.main;
    cam.scrollX += (bx - ax) * TILE;
    cam.scrollY += (by - ay) * TILE;
    this.viewFloor = name;
    this.drawCovers();
    this.onFloors();
  }

  /** One floor at a time: everything but the shown floor is covered (in the builder, nothing is). */
  private drawCovers() {
    const g = this.covers, w = this.world;
    if (!g || !w) return;
    g.clear();
    const floors = w.room.floors ?? [];
    if (!floors.length || this.editing) return;
    g.fillStyle(0x16181c, 1);
    const shown = floors.find((f) => f.name === this.viewFloor);
    if (!shown) {
      // on the ground floor, the other floors' blocks look like more of the ground past the lot
      g.fillStyle(0x4f5c37, 1);
      for (const f of floors) g.fillRect(f.x * TILE, f.y * TILE, f.w * TILE, f.h * TILE);
      return;
    }
    const [x0, y0, x1, y1] = [-MARGIN, -MARGIN, w.room.width + MARGIN, w.room.height + MARGIN].map((v) => v * TILE);
    const [fx0, fy0, fx1, fy1] = [shown.x * TILE, shown.y * TILE, (shown.x + shown.w) * TILE, (shown.y + shown.h) * TILE];
    g.fillRect(x0, y0, x1 - x0, fy0 - y0).fillRect(x0, fy1, x1 - x0, y1 - fy1);
    g.fillRect(x0, fy0, fx0 - x0, fy1 - fy0).fillRect(fx1, fy0, x1 - fx1, fy1 - fy0);
  }

  /** Is this tile on the floor being shown? Clicks elsewhere are on a covered floor. */
  private inView(tile: Tile) {
    return !this.world?.room.floors?.length || this.editing || (this.floorAt(tile)?.name ?? "") === this.viewFloor;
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
    const kind = set ? TILES[set] : undefined;
    if (kind) {
      // a floor named in the catalog: stripes (mowed grass) run along the rows
      const c = Phaser.Display.Color.HexStringToColor(kind.stripe && y % 2 ? kind.stripe : kind.color);
      return kind.stripe ? c.color : odd ? c.color : c.darken(3).color;
    }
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
    // open air on an upper floor: the floor below, faded, as if looking down past the edge
    for (const f of world.room.floors ?? [])
      for (let y = f.y; y < f.y + f.h; y++)
        for (let x = f.x; x < f.x + f.w; x++) {
          if ((world.room.tiles[y]?.[x] ?? ".") !== ".") continue;
          const [bx, by] = [x - f.x + f.over[0], y - f.y + f.over[1]];
          g.fillStyle(0x16181c).fillRect(x * TILE, y * TILE, TILE, TILE);
          g.fillStyle(cellAt(world, bx, by).wall ? WALL : this.floorColor(world, bx, by), 0.35).fillRect(x * TILE, y * TILE, TILE, TILE);
        }
    g.lineStyle(2, 0x000000, 0.25).strokeRect(0, 0, width * TILE, height * TILE); // edge of the map
    this.floorFix = this.add.graphics().setDepth(0.5); // floors changed during play (mowed grass)
    for (const f of world.room.furniture) if (!hasStates(f.kind)) this.drawFurniture(f);
    const labelled = new Set<string>();
    // area names, faint on the floor (not the lawn, which is everywhere)
    for (const a of world.room.areas) {
      if (a.name === "lawn" || labelled.has(a.name)) continue; // an opening is a second piece of a room: one label
      labelled.add(a.name);
      this.add.text((a.x + a.w / 2) * TILE, (a.y + a.h - 0.5) * TILE, a.name.toUpperCase(), {
        fontSize: "13px", color: a.name === "street" ? "#ffffff30" : "#00000030", fontFamily: "system-ui", fontStyle: "bold",
      }).setOrigin(0.5).setResolution(TEXT_RES).setLetterSpacing(3).setDepth(2);
    }
  }

  /** Something whose look depends on its state (a door, open or closed): its own layer, drawn again on change. */
  private drawStateful(f: Furniture) {
    let g = this.doors.get(f.id);
    if (!g) {
      g = this.add.graphics().setDepth(3);
      this.doors.set(f.id, g);
    }
    g.clear();
    let at: Where = { state: f.state };
    if (inWall(f.kind)) {
      // a door in a wall that runs left-right is drawn flat; in a wall that runs up-down, upright
      const bld = this.world!.room.building;
      const solid = (tx: number, ty: number) =>
        this.isWall([tx, ty]) || this.world!.room.furniture.some((o) => ["wall", "glass", "window"].includes(o.kind) && tx >= o.x && tx < o.x + o.w && ty >= o.y && ty < o.y + o.h);
      const upright = f.w > f.h ? false : f.h > f.w ? true : bld ? !(solid(f.x - 1, f.y) || solid(f.x + 1, f.y)) : true;
      // the doorway belongs to no room: paint it like the floor on the inner side
      at = { ...at, wall: upright ? "upright" : "flat", floor: this.floorColor(this.world!, upright ? f.x - 1 : f.x, upright ? f.y : f.y - 1) };
    }
    drawObject(g, f.kind, f.label, f.x * TILE, f.y * TILE, f.w, f.h, TILE, at);
  }

  private drawFurniture(f: Furniture) {
    // how each kind looks is data: backend/catalog/base.json
    const g = this.add.graphics().setDepth(KINDS[f.kind]?.on_top ? 1.1 : 1); // a mug above its table
    drawObject(g, f.kind, f.label, f.x * TILE, f.y * TILE, f.w, f.h, TILE);
    this.things.set(f.id, { g, x: f.x, y: f.y, x0: f.x, y0: f.y, look: lookKey(f) });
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
    const start = p.tile;
    p.tile = route[route.length - 1];
    p.walking?.stop();
    let i = 0;
    const pushed = this.followers.get(p.id) ?? [];
    const step = () => {
      if (i > 0) this.repaint(...route[i - 1]); // the floor they just reached (mowed grass)
      if (i >= route.length) return;
      if (i > 0) for (const id of pushed) this.moveThing(id, ...route[i - 1], animate); // one tile behind
      const from = i > 0 ? route[i - 1] : start;
      const to = route[i++];
      const [x, y] = center(...to);
      if (Math.abs(to[0] - from[0]) + Math.abs(to[1] - from[1]) > 1 && this.floorAt(to) !== this.floorAt(from)) {
        // up or down the stairs: they arrive on the other floor at once, and the view follows the player
        p.root.setPosition(x, y);
        if (p.id === this.playerId) this.showFloor((this.playerFloor = this.floorAt(to)?.name ?? ""));
        else this.onFloors();
        p.walking = this.tweens.add({ targets: p.root, x, y, duration: animate ? STEP_MS : 300, onComplete: step });
        return;
      }
      p.walking = this.tweens.add({ targets: p.root, x, y, duration: animate ? STEP_MS : 300, onComplete: step });
    };
    step();
    this.walksEnd = Math.max(this.walksEnd, this.time.now + route.length * (animate ? STEP_MS : 300));
    return route.length * STEP_MS;
  }

  /** After the lines: everyone walks the rest of the way to where they end up this turn. */
  private settle() {
    for (const c of this.world?.characters ?? []) this.placePawn(c, true);
    if (this.world) { // anything the lines didn't show (skipped, or changed after the last line): as the turn ended
      const end = endObjects(this.world);
      const ids = new Set([...end.keys(), ...this.shown.keys()]);
      this.applyChanges([...ids].filter((id) => JSON.stringify(end.get(id)) !== JSON.stringify(this.shown.get(id)))
        .map((id) => ({ id, before: this.shown.get(id) ?? null, after: end.get(id) ?? null })));
    }
    for (const p of this.pawns.values()) this.drawHands(p);
    this.watchCatalog();
    // the view follows you up and down the stairs, but only when your floor changed: looking at another
    // floor (someone you clicked) isn't undone by the next turn
    const me = this.world?.characters.find((c) => c.is_player);
    const mine = me ? this.floorAt(me.pos)?.name ?? "" : "";
    if (me && mine !== this.playerFloor) this.showFloor(mine);
    this.playerFloor = mine;
    // once everyone has stopped walking: floors nobody walked onto, and objects not yet where they ended up
    this.time.delayedCall(Math.max(0, this.walksEnd - this.time.now) + 50, () => {
      for (const [x, y] of [...this.changed.values()]) this.repaint(x, y);
      for (const f of this.world?.room.furniture ?? []) {
        const t = this.things.get(f.id);
        if (t && (t.x !== f.x || t.y !== f.y)) this.moveThing(f.id, f.x, f.y, false);
      }
    });
  }

  /** The kind to draw a held thing as: its own, or (for "a dinner roll" someone brought out, a plain "thing"
   * until then) the kind drawn for it since, before the next turn makes it that kind. "" if there's none yet. */
  private heldKind(t: { kind: string; label: string }): string {
    if (KINDS[t.kind] && !(t.kind === "thing" && t.label)) return t.kind;
    const n = t.label.toLowerCase().replace(/^(a|an|some|the)\s+/, "").trim();
    if (KINDS[n]) return n;
    return Object.keys(KINDS).find((k) => KINDS[k].aliases?.includes(n)) ?? ""; // drawn as a kind it's another name for
  }

  private catalogTimer?: Phaser.Time.TimerEvent;

  /** While someone holds a thing the catalog can't draw, the backend is drawing it: check every few seconds
   * (for two minutes at most), then show it. */
  private watchCatalog() {
    const waiting = () => [...this.shown.values()].some((t) => t.held_by && !this.heldKind(t));
    if (this.catalogTimer || !waiting()) return;
    let tries = 0;
    this.catalogTimer = this.time.addEvent({
      delay: 4000, loop: true, callback: async () => {
        const v = (await (await fetch("/api/catalog/version")).json()).version;
        if (v !== CATALOG_VERSION) {
          await loadCatalog();
          for (const p of this.pawns.values()) this.drawHands(p);
        }
        if (!waiting() || ++tries >= 30) {
          this.catalogTimer?.remove();
          this.catalogTimer = undefined;
        }
      },
    });
  }

  /** Show what a line changed: an object taken off the map, put down, moved, switched on, or finished; and what
   * everyone holds. */
  private applyChanges(changes: ObjectChange[]) {
    if (!changes.length) return;
    for (const c of changes) {
      if (c.after) this.shown.set(c.id, c.after);
      else this.shown.delete(c.id);
      const f = c.after && onMap(c.after) ? c.after : null;
      if (f && hasStates(f.kind)) { this.drawStateful(f); continue; }
      if (!f) { // off the map now (in someone's hands, in the bin, gone)
        this.things.get(c.id)?.g.destroy();
        this.things.delete(c.id);
        this.doors.get(c.id)?.destroy();
        this.doors.delete(c.id);
        continue;
      }
      const t = this.things.get(c.id);
      if (t && t.look === lookKey(f)) this.moveThing(f.id, f.x, f.y, false);
      else { t?.g.destroy(); this.drawFurniture(f); }
    }
    for (const p of this.pawns.values()) this.drawHands(p);
  }

  /** What someone holds, drawn small at their sides from the object's own look: the first in the right hand,
   * the second in the left. */
  private drawHands(p: Pawn) {
    const held = [...this.shown.values()].filter((t) => t.held_by === p.id);
    const key = held.map((t) => `${t.id}:${this.heldKind(t)}:${t.state}:${t.condition}`).join("|");
    if (key === p.handsKey) return;
    p.handsKey = key;
    p.hands.removeAll(true);
    held.slice(0, 2).forEach((t, i) => {
      const g = this.add.graphics();
      const w = Math.max(1, t.w), h = Math.max(1, t.h);
      const kind = this.heldKind(t);
      drawObject(g, kind || t.kind, kind === t.kind || !kind ? t.label : "", (-w * TILE) / 2, (-h * TILE) / 2, w, h, TILE, { state: t.state });
      // small things (an apple, a mug) at about their size on the map; bigger ones shrunk to fit by the body
      const size = w * h === 1 ? 0.9 : 0.5 / Math.max(w, h);
      const item = this.add.container(i === 0 ? 19 : -19, 8, [g]).setScale(size);
      if (/eaten|bitten|half/.test(t.condition)) item.setAlpha(0.75);
      p.hands.add(item);
    });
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

    const hands = this.add.container(0, 0);
    const root = this.add.container(x, y, [ring, body, hands, name, moodBar, thinking]).setDepth(10);
    root.setSize(TILE, TILE).setInteractive({ useHandCursor: true });
    root.on("pointerup", (p: Phaser.Input.Pointer) => !this.drag.moved && p.button === 0 && this.onSelect(c.id));
    return { id: c.id, root, moodBar, ring, thinking, tile: c.pos, hands, handsKey: "" };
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
        schedule(() => { this.applyChanges(line.changes ?? []); this.onLineShown(line); });
        continue;
      }
      let text = line.kind === "speech" ? line.text : line.text === "stays silent." ? "…" : `*${line.text}*`;
      // your own long lines get shortened so they don't cover the people you're talking to
      if (line.speaker === this.playerId && text.length > 70) text = text.slice(0, 67).trimEnd() + "…";
      schedule(() => {
        this.applyChanges(line.changes ?? []);
        this.bubble(p!, text, line.kind === "action");
        sfx.play(line.speaker === this.playerId ? "blipYou" : "blip", line.kind === "action" ? 0.5 : 1);
        this.onLineShown(line);
      });
      // long enough to read, and to see who reacts to whom
      delay += line.kind === "speech" ? Math.min(4500, 1400 + text.length * 45) : 1400;
    }
    schedule(() => { this.settle(); this.onPlaybackDone(true); });
  }

  /** Stop playing this turn's lines. finish=true shows the rest at once (as text, not bubbles). */
  stopPlayback(finish = true) {
    const rest = [...this.timers];
    this.timers = [];
    for (const e of rest) e.t.remove(false);
    if (finish) {
      this.settle();
      this.onPlaybackDone(false);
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

/** What an object's drawing depends on, besides where it is. */
function lookKey(f: Furniture) {
  return `${f.kind}|${f.label}|${f.w}|${f.h}`;
}

/** On the map, not in someone's hands or inside something. */
const onMap = (t: Thing | Furniture) => !(t as Thing).held_by && !(t as Thing).inside;

/** Every object at the end of a turn, by id, as the backend's log lines describe them (engine.objects). */
function endObjects(w: World): Map<string, Thing> {
  const all = [...w.room.furniture, ...(w.things ?? [])] as Thing[];
  return new Map(all.filter((t) => !t.carried_by).map((t) => [t.id, t]));
}
