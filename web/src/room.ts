// The world view: ground, building, furniture, characters, speech bubbles. Full screen, with a
// camera you can drag and zoom. Draws whatever state the backend sends; holds no game logic.
//
// Mouse: right-click floor = walk there · right-click a person or object = action menu ·
// left-click a person = inspect · drag = look around.

import Phaser from "phaser";
import type { Character, Furniture, LogLine, Tile, World } from "./api";

export const TILE = 48;
export const DPR = Math.min(window.devicePixelRatio || 1, 3);
const DIM = 0.18; // older speech bubbles fade back so the newest line stands out
const TEXT_RES = DPR * 2; // text stays sharp when zoomed in
const STEP_MS = 160; // animation time per tile walked

const WALL = 0x3a3f4b;
const SKIN = 0xf0c896;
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
      this.drawWorld(world);
      this.drawnScenario = world.scenario_id;
      this.fitBuilding(world);
    }
    for (const f of world.room.furniture) if (f.kind === "door") this.drawDoor(f);
    this.playerId = world.characters.find((c) => c.is_player)?.id ?? "";
    let longestWalk = 0;
    for (const c of world.characters) longestWalk = Math.max(longestWalk, this.placePawn(c, newLines.length > 0));
    this.showLines(newLines, Math.min(longestWalk, 1500));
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
    });
    this.input.on("pointermove", (p: Phaser.Input.Pointer) => {
      this.hoverBubbles(p.worldX, p.worldY);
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

  private inLot([x, y]: Tile) {
    const w = this.world;
    return !!w && x >= 0 && y >= 0 && x < w.room.width && y < w.room.height;
  }

  private isWall([x, y]: Tile) {
    const b = this.world?.room.building;
    if (!b || x < b.x || y < b.y || x >= b.x + b.w || y >= b.y + b.h) return false;
    const edge = x === b.x || y === b.y || x === b.x + b.w - 1 || y === b.y + b.h - 1;
    return edge && !this.world!.room.furniture.some((f) => f.kind === "door" && f.x === x && f.y === y);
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
      g.lineStyle(2, 0xffe066, 0.8).strokeRoundedRect(f.x * TILE + 1, f.y * TILE + 1, f.w * TILE - 2, f.h * TILE - 2, 6);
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
    const fit = Math.min((window.innerWidth - 680) / (fw * TILE), (window.innerHeight - 470) / (fh * TILE));
    this.userZoom = Phaser.Math.Clamp(fit, 0.4, 1.4);
    cam.setZoom(DPR * this.userZoom);
    // the chat panel at the bottom is taller than the bars at the top, so aim ~100px above the middle
    cam.centerOn((b.x + b.w / 2) * TILE, (b.y + fh / 2) * TILE + 100 / this.userZoom);
  }

  // ---------------------------------------------------------------- world

  private areaAt(world: World, x: number, y: number) {
    return world.room.areas.find((a) => x >= a.x && x < a.x + a.w && y >= a.y && y < a.y + a.h)?.name ?? "";
  }

  private floorColor(world: World, x: number, y: number, depth = 0): number {
    let a = this.areaAt(world, x, y);
    const b = world.room.building;
    const indoors = b && x > b.x && x < b.x + b.w - 1 && y > b.y && y < b.y + b.h - 1;
    if (indoors && (a === "lawn" || a === "") && depth < 2) {
      // a gap in an inner wall (a doorway without a door): use the floor next to it
      for (const [dx, dy] of [[-1, 0], [0, -1], [1, 0], [0, 1]]) {
        const n = this.areaAt(world, x + dx, y + dy);
        if (n && n !== "lawn") return this.floorColor(world, x + dx, y + dy, depth + 1);
      }
    }
    const odd = (x + y) % 2 === 1;
    const set = world.room.areas.find((ar) => ar.name === a)?.floor;
    if (set) {
      // the scenario's colour, with a faint checker so tiles stay readable
      const c = Phaser.Display.Color.HexStringToColor(set);
      return odd ? c.color : c.darken(3).color;
    }
    if (a.includes("kitchen")) return odd ? 0xe2e5e8 : 0xd8dce0;
    if (a.includes("meeting")) return odd ? 0x8fa3b8 : 0x8b9fb4;
    if (a.includes("hall")) return odd ? 0xc9bda6 : 0xc3b79f;
    if (a.includes("sidewalk")) return odd ? 0xbdb8ac : 0xb5b0a4;
    if (a === "street") return 0x4a4d52;
    if (a === "lawn" || a === "") return [0x6f9b52, 0x6a9550, 0x74a157][(x * 7 + y * 13) % 3];
    return odd ? 0xd8c4a0 : 0xd1bc96;
  }

  private drawWorld(world: World) {
    const { width, height } = world.room;
    const g = this.add.graphics();
    // past the edge of the map: flat, darker ground with nothing on it
    g.fillStyle(0x4d6b3c).fillRect(-MARGIN * TILE, -MARGIN * TILE, (width + 2 * MARGIN) * TILE, (height + 2 * MARGIN) * TILE);
    const b = world.room.building;
    if (b) g.fillStyle(0x000000, 0.25).fillRect(b.x * TILE + 8, b.y * TILE + 10, b.w * TILE, b.h * TILE);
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
    // area names, faint on the floor (not the lawn, which is everywhere)
    for (const a of world.room.areas) {
      if (a.name === "lawn") continue;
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
        g.fillStyle(0x000000, 0.18).fillRoundedRect(x + 6, y + 8, w - 4, h - 4, 6);
        g.fillStyle(0x8a5a3b).fillRoundedRect(x + 2, y + 2, w - 4, h - 4, 6);
        g.lineStyle(2, 0x6b4129).strokeRoundedRect(x + 2, y + 2, w - 4, h - 4, 6);
        if (/desk$/.test(f.label) && f.label !== "an empty desk") { // someone's desk: monitor and mug
          g.fillStyle(0x30343c).fillRect(x + w / 2 - 16, y + 8, 32, h - 18); // monitor
          g.fillStyle(0xffffff).fillCircle(x + w - 14, y + h - 14, 5); // mug
        }
        break;
      case "chair":
        g.fillStyle(0x5b4636).fillRoundedRect(x + 10, y + 10, TILE - 20, TILE - 20, 6);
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
      case "bed":
        g.fillStyle(0x000000, 0.18).fillRoundedRect(x + 6, y + 8, w - 6, h - 6, 6);
        g.fillStyle(0xe8e4dc).fillRoundedRect(x + 3, y + 3, w - 6, h - 6, 6);
        g.fillStyle(0x6c8ebf).fillRoundedRect(x + 3, y + h * 0.35, w - 6, h * 0.65 - 3, 6);
        g.fillStyle(0xffffff).fillRoundedRect(x + 8, y + 8, w - 16, h * 0.22, 5);
        break;
      case "sofa":
        g.fillStyle(0x000000, 0.18).fillRoundedRect(x + 4, y + 10, w - 4, h - 8, 8);
        g.fillStyle(0x7a5c8f).fillRoundedRect(x + 2, y + 6, w - 4, h - 10, 8);
        g.fillStyle(0x8f6fa6).fillRoundedRect(x + 8, y + 16, w - 16, h - 24, 6);
        break;
      case "tv":
        g.fillStyle(0x1b1d22).fillRect(x + 4, y + 6, w - 8, 12);
        g.fillStyle(0x3a5a7a).fillRect(x + 8, y + 8, w - 16, 7);
        break;
      case "shelf":
        g.fillStyle(0x6b4a2e).fillRect(x + 2, y + 2, w - 4, h - 4);
        for (let i = 0; i < (w * h) / (TILE * TILE) * 4; i++)
          g.fillStyle([0xc0504d, 0x4f8cff, 0xe8c547, 0x58b368][i % 4]).fillRect(x + 6 + (i * 9) % (w - 14), y + 6 + Math.floor((i * 9) / (w - 14)) * 14, 6, 10);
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
        g.fillStyle(0x000000, 0.2).fillRoundedRect(x + 6, y + 10, w - 8, h - 10, 10);
        g.fillStyle(0xb8423b).fillRoundedRect(x + 2, y + 6, w - 8, h - 12, 10);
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

  /** Put a character where the backend says, walking along their path. Returns walk time in ms. */
  private placePawn(c: Character, animate: boolean): number {
    let p = this.pawns.get(c.id);
    if (!p) {
      p = this.makePawn(c, ...center(...c.pos));
      this.pawns.set(c.id, p);
    }
    p.root.setAlpha(c.status === "left" ? 0.3 : 1);
    this.drawMood(p, c);
    if (p.tile[0] === c.pos[0] && p.tile[1] === c.pos[1]) return 0;
    p.tile = c.pos;
    p.walking?.stop();
    const route = animate && c.path.length > 1 ? c.path.slice(1) : [c.pos];
    const pawn = p;
    let i = 0;
    const step = () => {
      if (i >= route.length) return;
      const [x, y] = center(...route[i++]);
      pawn.walking = this.tweens.add({ targets: pawn.root, x, y, duration: animate ? STEP_MS : 300, onComplete: step });
    };
    step();
    return route.length * STEP_MS;
  }

  private makePawn(c: Character, x: number, y: number): Pawn {
    const ring = this.add.graphics();
    ring.lineStyle(3, 0xffe066).strokeCircle(0, 2, 24).setVisible(c.id === this.selected);

    const g = this.add.graphics();
    g.fillStyle(0x000000, 0.2).fillEllipse(0, 18, 34, 10);
    g.fillStyle(hex(c.color)).fillRoundedRect(-13, -2, 26, 20, 8);
    g.lineStyle(2, 0x222222, 0.6).strokeRoundedRect(-13, -2, 26, 20, 8);
    g.fillStyle(SKIN).fillCircle(0, -10, 10);
    g.lineStyle(2, 0x222222, 0.6).strokeCircle(0, -10, 10);
    g.fillStyle(0x3b2a20).fillEllipse(0, -16, 18, 8);
    const body = this.add.container(0, 0, [g]);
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
      delay += line.kind === "speech" ? Math.min(3200, 900 + text.length * 35) : 700;
    }
    schedule(() => this.onPlaybackDone());
  }

  /** Stop playing this turn's lines. finish=true shows the rest at once (as text, not bubbles). */
  stopPlayback(finish = true) {
    const rest = [...this.timers];
    this.timers = [];
    for (const e of rest) e.t.remove(false);
    if (finish) this.onPlaybackDone();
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
