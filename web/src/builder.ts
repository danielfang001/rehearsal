// The scenario builder screen: you talk to the builder agent on the right, and the map behind shows the
// draft, redrawn after every change it makes. Your messages, its messages and its edits are listed in the
// order they happened. When it asks something, the box answers it (or Skip lets it guess).

import { CATALOG_VERSION, inWall, loadCatalog, PALETTE, type PaletteItem } from "./catalog";
import { api, type BuildState, type Furniture, type Payload, type Routine, type Situation } from "./api";
import { cellAt, type Brush, type EditPick, type RoomScene } from "./room";
import { BEARDS, faceSVG, HAIR_COLORS, HAIRS, SKINS } from "./face";
import { CharactersTab } from "./characters";

/** Something picked on the map that the next chat message is about. */
interface Ctx { key: string; label: string }

// the palette comes from the catalog; a piece is placed by its name ("table" is a 2x2 desk), which the backend
// turns into a kind
const key = (p: PaletteItem) => p.name.toLowerCase();
// face parts (match backend/src/rehearsal/looks.py)
const FLOOR_NAMES = ["wood", "carpet", "tile", "concrete", "stone", "linoleum", "dark wood", "marble", "rug", "grass"];
// creative mode: what a left-drag on the map does
const BRUSHES: [NonNullable<Brush>["kind"] | "", string, string][] = [
  ["", "Select", "Click to pick, drag furniture and people to move them"],
  ["room", "Room", "Drag a rectangle: floor with walls around it. Draw over a room to extend it"],
  ["floor", "Floor", "Paint floor (it joins the room you start in)"],
  ["wall", "Wall", "Paint walls"],
  ["door", "Door", "Click a wall to put a door in it"],
  ["erase", "Erase", "Paint back to grass: no floor, no wall"],
];

const $ = <T extends HTMLElement = HTMLElement>(id: string) => document.getElementById(id) as T;
const esc = (s: string) => s.replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]!);
// the agent writes a little markdown: keep **bold**, drop heading marks
const md = (s: string) => esc(s).replace(/\*\*(.+?)\*\*/g, "<b>$1</b>").replace(/^#+\s*/gm, "");

const STEP_NAMES: Record<string, string> = {
  look: "looked at the draft", view_from: "checked what someone sees", set_layout: "laid out the place",
  add_room: "added a room", change_room: "changed a room", remove_room: "removed a room", add_door: "added a door",
  change_door: "changed a door", set_opening: "changed an opening", add_outside: "added an outside area",
  add_furniture: "added furniture", change_furniture: "changed furniture", set_story: "wrote the story",
  set_person: "wrote a person", change_person: "changed a person", set_opinion: "set an opinion",
  set_event: "added an event", remove_event: "removed an event", undo: "undo",
  draw_room: "drew a room", paint: "painted tiles", change_area: "changed an area", place_furniture: "placed furniture",
  resize_map: "resized the map", set_routines: "set what someone does on their own",
  set_bothers: "set what changes someone's mood", set_needs: "set what someone needs",
};

const INTRO = `<div class="intro">
  <p>Describe a moment from your life you want to practice: who's there, where you are, and what you need to say.
  The builder may ask a couple of questions, then lays out the place and the people on the map.</p>
  <p>For example (click one to use it):</p>
  <div class="examples">
    <button>Asking my manager Priya for a raise in our 1:1. Small meeting room at the office, Thursday afternoon.</button>
    <button>Telling my roommate I'm moving out at the end of the month. Saturday morning, he's making breakfast.</button>
    <button>Apologizing to my sister for missing her birthday dinner. Her apartment, she's still upset.</button>
  </div>
</div>`;

export class Builder {
  private st: BuildState | null = null;
  private pickedF: Furniture | null = null;
  private note = "";
  private pickedRoom = ""; // the area the editor has picked, to refresh its panel after a change
  private brushFloor = "wood";
  private size = "";
  private drawn = -1;
  private timer = 0;

  private scene: RoomScene;
  private ctx: Ctx[] = []; // what the next message is about: click picks one, shift-click adds or removes
  private shift = false; // shift held on the last click on the map
  private lib = new CharactersTab(document.createElement("div"), $("bLibForm"));
  private hooks: { onSaved: (p: Payload) => void; onClose: () => void };

  constructor(scene: RoomScene, hooks: { onSaved: (p: Payload) => void; onClose: () => void }) {
    this.scene = scene;
    this.hooks = hooks;
    $("bSend").onclick = () => this.send();
    $("bSkip").onclick = () => this.run(api.build.answer(""));
    $("bStop").onclick = () => this.run(api.build.stop());
    $("bUndo").onclick = () => this.run(api.build.undo());
    $("bSave").onclick = () => this.save();
    $("bClose").onclick = () => this.close();
    scene.onEditPick = (what) => { this.showPick(what); this.pickContext(what); };
    window.addEventListener("pointerdown", (e) => (this.shift = e.shiftKey), true);
    $("bLibClose").onclick = () => this.hideLib();
    scene.onEditPlace = (kind, tile) => this.place(kind, tile);
    scene.onEditNewRoom = (r) => this.newRoom(r);
    scene.onEditDrop = (what, [x, y]) => {
      if (what.person) return this.edit("change_person", { id: what.person, start: `tile:${x},${y}` });
      const f = what.furniture!;
      if (inWall(f.kind)) return this.redrawKeep(); // doors stay in their wall
      this.edit("change_furniture", { id: f.id, tile: [x, y] });
    };
    scene.onEditPaint = (tiles, [sx, sy]) => {
      const b = this.scene.brush!;
      const ts = tiles.map(([x, y]) => [x, y]);
      if (b.kind === "wall") return this.edit("paint", { tiles: ts, wall: true });
      if (b.kind === "erase") return this.edit("paint", { tiles: ts, ground: true });
      // floor: the stroke joins the area it starts in (or stays open ground)
      const area = this.st?.world ? cellAt(this.st.world, sx, sy).area : "";
      this.edit("paint", { tiles: ts, floor: this.brushFloor, wall: false, area });
    };
    scene.onEditDoor = ([x, y]) => this.edit("add_door", { tile: [x, y], state: "closed" });
    window.addEventListener("keydown", (e) => {
      if ($("builder").hidden || (e.target as HTMLElement).tagName === "TEXTAREA") return;
      if (e.key === "Escape" && (this.scene.placing || this.scene.brush || !$("bPick").hidden)) {
        e.preventDefault(); // used: don't also open the pause menu
        this.scene.placing = null;
        this.scene.brush = null;
        this.scene.pick({});
        this.renderPalette();
      }
      if ((e.key === "Delete" || e.key === "Backspace") && this.pickedF && !inWall(this.pickedF.kind)) this.removePicked();
      if ((e.key === "r" || e.key === "R") && this.pickedF && !inWall(this.pickedF.kind)) this.turnPicked();
    }, true); // capture: runs before the pause menu's Esc
    $<HTMLTextAreaElement>("bInput").onkeydown = (e) => {
      if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); this.send(); }
      e.stopPropagation(); // typing here must not move the camera (WASD)
    };
  }

  /** fresh: start a new draft; otherwise pick up the one in progress. */
  async open(fresh: boolean) {
    document.body.classList.add("building");
    $("builder").hidden = false;
    $("bBar").hidden = false;
    this.drawn = -1;
    await this.run(fresh ? api.build.start() : api.build.state());
    $("bInput").focus();
  }

  close() {
    this.scene.editing = false;
    this.scene.pick({});
    this.setContext([]);
    this.hideLib();
    window.clearInterval(this.timer);
    $("builder").hidden = true;
    $("bBar").hidden = true;
    document.body.classList.remove("building");
    $("bEmpty").hidden = true;
    this.hooks.onClose();
  }

  private async send() {
    const box = $<HTMLTextAreaElement>("bInput");
    const text = box.value.trim();
    if (!this.st || (!text && !this.st.question)) return;
    // the screen may be up to a second behind: the backend treats a message sent while it's asking as the answer
    const about = this.ctx.length && text ? `(About what I picked on the map: ${this.ctx.map((c) => this.describe(c)).join("; ")}.)\n\n` : "";
    try {
      this.show(await (this.st.question ? api.build.answer(about + text) : api.build.say(about + text)));
      box.value = ""; // only once it went through
      if (about) this.setContext([]);
    } catch (e) {
      $("bStatus").textContent = String(e).replace(/^Error: \d+: /, "");
    }
  }

  private async save() {
    try {
      const p = await api.build.save();
      window.clearInterval(this.timer);
      this.scene.editing = false;
      this.scene.pick({});
      this.setContext([]);
      this.hideLib();
      $("builder").hidden = true;
      $("bBar").hidden = true;
      document.body.classList.remove("building");
      $("bEmpty").hidden = true;
      this.hooks.onSaved(p);
    } catch (e) {
      $("bProblems").textContent = String(e).replace(/^Error: \d+: /, "");
    }
  }

  // ---------------------------------------------------------------- hand editing

  private async edit(name: string, args: Record<string, unknown>) {
    try {
      const r = await api.build.tool(name, args);
      this.note = r.ok ? "" : r.text.replace(/^couldn't do that: /, "Can't: ");
      if (!r.ok) this.redrawKeep();
    } catch (e) {
      this.note = String(e).replace(/^Error: /, "");
    }
    await this.run(api.build.state());
    if (this.pickedRoom) this.showRoom(this.pickedRoom);
  }

  private redrawKeep() {
    if (this.st?.world) this.scene.redraw(this.st.world, false);
  }

  private renderPalette() {
    const on = this.scene.placing?.kind ?? "";
    const brush = this.scene.brush?.kind ?? "";
    const hint = on ? `Click where the ${PALETTE.find((p) => key(p) === on)?.name} goes · Esc to cancel`
      : BRUSHES.find((x) => x[0] === brush)![2];
    $("bPalette").innerHTML = `<div class="row">`
      + `<div class="group"><span class="lbl">Build</span>`
      + BRUSHES.map(([k, name, tip]) => `<button class="tool ${!on && brush === k ? "on" : ""}" data-b="${k}" title="${tip}">${name}</button>`).join("")
      + `<select id="bFloor" title="The floor Room and Floor use">${FLOOR_NAMES.map((f) => `<option ${f === this.brushFloor ? "selected" : ""}>${f}</option>`).join("")}</select></div>`
      + `<div class="group"><span class="lbl">Map</span>`
      + [["west", "←"], ["north", "↑"], ["south", "↓"], ["east", "→"]].map(([side, arrow]) =>
          `<button data-g="${side}" title="Add 4 tiles on the ${side} edge (shift-click removes 4)">+${arrow}</button>`).join("")
      + `</div><span class="hint">${esc(hint)}</span></div>`
      + `<div class="row"><div class="group furn"><span class="lbl">Furniture</span>`
      + PALETTE.map((p) => `<button class="${on === key(p) ? "on" : ""}" data-k="${esc(key(p))}"><i style="background:${p.swatch}"></i>${esc(p.name)}</button>`).join("") + `</div></div>`;
    $("bPalette").querySelectorAll<HTMLButtonElement>("button[data-k]").forEach((b) => (b.onclick = () => {
      const k = b.dataset.k!;
      const item = PALETTE.find((p) => key(p) === k)!;
      this.scene.placing = on === k ? null : { kind: k, w: item.size[0], h: item.size[1] };
      this.note = "";
      this.renderPalette();
    }));
    $("bPalette").querySelectorAll<HTMLButtonElement>("button[data-b]").forEach((b) => (b.onclick = () => {
      const k = b.dataset.b as NonNullable<Brush>["kind"] | "";
      this.scene.placing = null;
      this.scene.brush = k ? { kind: k } : null;
      this.scene.pick({});
      this.note = "";
      this.renderPalette();
    }));
    $("bPalette").querySelectorAll<HTMLButtonElement>("button[data-g]").forEach((b) => (b.onclick = (e) => {
      this.edit("resize_map", { [b.dataset.g!]: e.shiftKey ? -4 : 4 });
    }));
    $<HTMLSelectElement>("bFloor").onchange = (e) => (this.brushFloor = (e.target as HTMLSelectElement).value);
  }

  private place(kind: string, [x, y]: [number, number]) {
    this.renderPalette();
    this.edit("place_furniture", { kind, tile: [x, y] });
  }

  private newRoom(rect: { x: number; y: number; w: number; h: number }) {
    // drawn over an existing room: extend it; otherwise a new room you can rename
    const w = this.st?.world;
    const over = w ? cellAt(w, rect.x, rect.y).area : "";
    let name = over;
    if (!name) {
      const names = new Set((this.st?.rooms ?? []).map((r) => r.name));
      let n = 1;
      while (names.has(`room ${n}`)) n++;
      name = `room ${n}`;
    }
    this.edit("draw_room", { name, rect: [rect.x, rect.y, rect.w, rect.h], floor: this.brushFloor })
      .then(() => this.scene.pick({ room: name }));
  }

  /** Close the library form and take it out of the page (its ids are the Characters tab's). */
  private hideLib() {
    $("bLib").hidden = true;
    $("bLibForm").innerHTML = "";
  }

  /** A person's fields in this scenario, editable in their card. Each saves when you leave it. */
  private personForm(c: BuildState["draft"]["characters"][number], running: boolean): string {
    const off = running ? "disabled" : "";
    const line = (k: string, label: string, v: string, hint = "") =>
      `<label class="pf">${label}${hint ? ` <span class="hint">${hint}</span>` : ""}<input data-pf="${k}" value="${esc(v)}" ${off}></label>`;
    const box = (k: string, label: string, v: string, hint = "", lines = false) =>
      `<label class="pf">${label}${hint ? ` <span class="hint">${hint}</span>` : ""}<textarea data-pf="${k}" ${lines ? "data-lines" : ""} rows="3" ${off}>${esc(v)}</textarea></label>`;
    return `<div class="pform" data-id="${c.id}">
      ${line("name", "Name", c.name)}${line("role", "Role", c.role, "in this scenario")}
      ${c.is_player ? "" : `${line("activity", "Doing at the start", c.activity ?? "")}
        ${box("traits", "Traits", (c.traits ?? []).join("\n"), "one per line", true)}
        ${box("private", "What they know and want here", c.private ?? "", "never your plan")}
        ${c.profile ? "" : box("when_upset", "When they're upset", c.when_upset ?? "", "a little and a lot; how they break when their mood gets low")}
        <label class="pf">Mood at the start <span class="hint">1 low, 100 high</span><input type="number" min="1" max="100" data-pf="base_mood" value="${c.base_mood ?? 50}" ${off}></label>
        <div class="pf">On their own <span class="hint">routines; ask the builder to add or change them</span>
          ${(c.routines ?? []).map((r, i) => `<div class="routine" title="${esc(r.steps.map((s, j) => `${j + 1}. ${s.text}`).join("\n"))}">
            <span>${esc(r.what)} <span class="hint">${esc(routineWhen(r))}</span></span>
            <button class="small" data-unroutine="${i}" title="Remove" ${off}>×</button></div>`).join("") || `<div class="hint">nothing yet</div>`}</div>
        <div class="pf">Needs <span class="hint">run down over time; ask the builder to add or change them</span>
          ${(c.needs ?? []).map((n, i) => `<div class="routine">
            <span>${esc(n.name ?? "")} <span class="hint">starts ${Math.round(n.level ?? 80)}, -${n.per_hour ?? 10}/h${n.feeling ? `; low: ${esc(n.feeling)}` : ""}</span></span>
            <button class="small" data-unneed="${i}" title="Remove" ${off}>×</button></div>`).join("") || `<div class="hint">none</div>`}</div>
        <div class="pf">Mood from the place <span class="hint">while it's true; ask the builder to add or change them</span>
          ${(c.bothers ?? []).map((b, i) => `<div class="routine">
            <span>${esc(b.label)} <span class="${b.mood >= 0 ? "pos" : "neg"}">${b.mood > 0 ? "+" : ""}${b.mood}</span> <span class="hint">${esc(situationWhen(b))}</span></span>
            <button class="small" data-unbother="${i}" title="Remove" ${off}>×</button></div>`).join("") || `<div class="hint">nothing yet</div>`}</div>
        <button class="small" data-more="${c.id}" ${off}>More: who they are, how they talk, memories…</button>`}
    </div>`;
  }

  private wirePersonForms() {
    for (const form of $("bPeople").querySelectorAll<HTMLElement>(".pform")) {
      const id = form.dataset.id!;
      for (const el of form.querySelectorAll<HTMLInputElement | HTMLTextAreaElement>("[data-pf]")) {
        el.onchange = () => {
          const k = el.dataset.pf!;
          const v = el.value.trim();
          if (k === "base_mood") return this.edit("change_person", { id, base_mood: Math.max(1, Math.min(100, Number(v) || 50)) });
          if (!v) return k === "name" ? this.run(api.build.state()) : this.edit("change_person", { id, clear: [k] });
          this.edit("change_person", { id, [k]: el.hasAttribute("data-lines") ? v.split("\n").map((s) => s.trim()).filter(Boolean) : v });
        };
      }
      for (const x of form.querySelectorAll<HTMLButtonElement>("[data-unneed]")) {
        x.onclick = () => {
          const c = this.st?.draft.characters.find((p) => p.id === id);
          this.edit("set_needs", { person: id, needs: (c?.needs ?? []).filter((_, i) => i !== Number(x.dataset.unneed)) });
        };
      }
      for (const x of form.querySelectorAll<HTMLButtonElement>("[data-unbother]")) {
        x.onclick = () => {
          const c = this.st?.draft.characters.find((p) => p.id === id);
          const rest = (c?.bothers ?? []).filter((_, i) => i !== Number(x.dataset.unbother));
          this.edit("set_bothers", { person: id, bothers: rest });
        };
      }
      for (const x of form.querySelectorAll<HTMLButtonElement>("[data-unroutine]")) {
        x.onclick = () => {
          const c = this.st?.draft.characters.find((p) => p.id === id);
          const rest = (c?.routines ?? []).filter((_, i) => i !== Number(x.dataset.unroutine));
          this.edit("set_routines", { person: id, routines: rest });
        };
      }
      const more = form.querySelector<HTMLButtonElement>("[data-more]");
      if (more) more.onclick = async () => {
        try {
          const { profile } = await api.build.toLibrary(id);
          await this.lib.openOne(profile);
          $("bLib").hidden = false;
          form.closest("details")!.open = false; // the form takes its place
          this.run(api.build.state()); // the card now says they're in the library
        } catch (e) {
          this.note = String(e).replace(/^Error: \d+: /, "");
          this.run(api.build.state());
        }
      };
    }
  }

  /** A click on the map sets what the chat is about; a shift-click adds it, or takes it off if it's there. */
  private pickContext(what: EditPick) {
    const w = this.st?.world;
    const f = what.furniture;
    const c = what.person ? w?.characters.find((x) => x.id === what.person) : undefined;
    const item: Ctx | null = f ? { key: `f:${f.id}`, label: f.label || f.kind }
      : c ? { key: `p:${c.id}`, label: c.is_player ? "You" : c.name }
      : what.room ? { key: `r:${what.room}`, label: what.room } : null;
    if (!this.shift) return this.setContext(item ? [item] : []);
    if (!item) return this.setContext(this.ctx); // shift-click on nothing: keep what's there
    const has = this.ctx.some((x) => x.key === item.key);
    this.setContext(has ? this.ctx.filter((x) => x.key !== item.key) : [...this.ctx, item]);
  }

  private setContext(ctx: Ctx[]) {
    this.ctx = ctx;
    this.scene.marked = ctx.map((c) => c.key);
    this.scene.drawPicked();
    const box = $("bContext");
    box.hidden = !ctx.length;
    box.innerHTML = `<span class="hint">About:</span>` + ctx.map((c, i) =>
      `<span class="chip">${esc(c.label)}<button data-i="${i}" title="Leave out">×</button></span>`).join("")
      + `<span class="hint">· shift-click the map to add more</span>`;
    box.querySelectorAll<HTMLButtonElement>("button[data-i]").forEach((b) =>
      (b.onclick = () => this.setContext(this.ctx.filter((_, i) => i !== Number(b.dataset.i)))));
  }

  /** One picked thing, for the builder agent: what it is, its id and where. */
  private describe(c: Ctx): string {
    const [kind, id] = [c.key.slice(0, 1), c.key.slice(2)];
    const w = this.st?.world;
    if (kind === "f") {
      const f = w?.room.furniture.find((x) => x.id === id);
      return f ? `${f.label || f.kind} (furniture id ${f.id}, a ${f.kind} at [${f.x}, ${f.y}], ${f.w}x${f.h} tiles${f.state ? `, ${f.state}` : ""})` : c.label;
    }
    if (kind === "p") {
      const p = w?.characters.find((x) => x.id === id);
      return p ? `${p.is_player ? "me, the player" : p.name} (person id ${p.id}, standing at [${p.pos[0]}, ${p.pos[1]}])` : c.label;
    }
    return `the area ${id}`;
  }

  private showPick(what: EditPick) {
    const box = $("bPick");
    this.pickedF = what.furniture ?? null;
    this.pickedRoom = "";
    const f = what.furniture;
    if (what.room) return this.showRoom(what.room);
    if (!f && !what.person) { box.hidden = true; return; }
    box.hidden = false;
    if (what.person) {
      const c = this.st?.world?.characters.find((c) => c.id === what.person);
      box.innerHTML = `<span class="name"><b>${esc(c?.name ?? what.person)}</b> <span class="hint">· drag to change where they start</span></span>`;
      return;
    }
    const name = f!.label || f!.kind;
    if (inWall(f!.kind)) {
      box.innerHTML = `<span class="name"><b>${esc(name)}</b> <span class="hint">· ${f!.state || "open"}</span></span>
        <button class="small" id="pDoor">${f!.state === "closed" ? "Open" : "Close"} it</button>`
        + `<button class="small" id="pDoorDel">Remove</button>`;
      $("pDoor").onclick = () => this.edit("change_door", { id: f!.id, state: f!.state === "closed" ? "open" : "closed" });
      $("pDoorDel").onclick = () => { this.scene.pick({}); this.edit("change_door", { id: f!.id, remove: true }); };
      return;
    }
    box.innerHTML = `<span class="name"><b>${esc(name)}</b> <span class="hint">· drag to move</span></span>
      <button class="small" id="pTurn" title="R">Turn</button><button class="small" id="pDel" title="Delete">Remove</button>`;
    $("pTurn").onclick = () => this.turnPicked();
    $("pDel").onclick = () => this.removePicked();
    this.showMenu(box, f!.id);
  }

  /** The right-click menu the player would get on this object, as things stand: a preview, nothing to click. */
  private async showMenu(box: HTMLElement, id: string) {
    const items = await api.build.menu(id).catch(() => [] as string[]);
    const own = items.filter((l) => !/^Walk over to |^Do something with /.test(l));
    if (this.pickedF?.id !== id || !own.length) return; // picked something else meanwhile, or nothing to show
    const div = document.createElement("div");
    div.className = "menuPreview";
    div.innerHTML = `<span class="hint">Right-click menu in play:</span> ` + own.map((l) => `<span>${esc(l)}</span>`).join("");
    box.appendChild(div);
  }

  private showRoom(name: string) {
    const box = $("bPick");
    const r = this.st?.rooms.find((r) => r.name === name);
    this.pickedRoom = r ? name : "";
    if (!r) { box.hidden = true; return; }
    box.hidden = false;
    const others = this.st!.rooms.filter((o) => o.name !== name).map((o) => o.name).concat(["lawn"]);
    box.innerHTML = `<input id="rName" value="${esc(name)}" title="Rename (Enter)">
      <select id="rFloor">${FLOOR_NAMES.map((f) => `<option ${f === r.floor ? "selected" : ""}>${f}</option>`).join("")}<option value="" ${FLOOR_NAMES.includes(r.floor) ? "" : "selected"}>floor…</option></select>
      <select id="rDoor"><option value="">Door to…</option>${others.map((o) => `<option>${esc(o)}</option>`).join("")}</select>
      <label class="check" title="A yard, patio or street: not under the roof"><input type="checkbox" id="rOut" ${r.outside ? "checked" : ""}> outside</label>
      <button class="small" id="rDel" title="Its floor becomes grass; walls stay">Remove</button>`;
    const nameBox = $<HTMLInputElement>("rName");
    nameBox.onkeydown = (e) => {
      e.stopPropagation();
      if (e.key === "Enter" && nameBox.value.trim() && nameBox.value.trim() !== name) {
        const to = nameBox.value.trim().toLowerCase();
        this.edit("change_area", { name, new_name: to }).then(() => this.scene.pick({ room: to }));
      }
    };
    $<HTMLSelectElement>("rFloor").onchange = (e) => {
      const v = (e.target as HTMLSelectElement).value;
      if (v) this.edit("change_area", { name, floor: v });
    };
    $<HTMLSelectElement>("rDoor").onchange = (e) => {
      const to = (e.target as HTMLSelectElement).value;
      if (to) this.edit("add_door", { between: [name, to] });
    };
    $<HTMLInputElement>("rOut").onchange = (e) => this.edit("change_area", { name, outside: (e.target as HTMLInputElement).checked });
    $("rDel").onclick = () => {
      this.scene.pick({});
      this.edit("change_area", { name, remove: true });
    };
  }

  private turnPicked() {
    this.edit("change_furniture", { id: this.pickedF!.id, turn: true });
  }

  private removePicked() {
    const f = this.pickedF!;
    this.scene.pick({});
    this.edit("change_furniture", { id: f.id, remove: true });
  }

  private async run(p: Promise<BuildState>) {
    try {
      this.show(await p);
    } catch (e) {
      $("bStatus").textContent = String(e).replace(/^Error: /, "");
    }
  }

  private fetchingCatalog = false;

  private show(st: BuildState) {
    this.st = st;
    if (st.catalog_version !== CATALOG_VERSION && !this.fetchingCatalog) {
      // the builder made a new kind of object or floor: learn how it looks, then draw again, view kept
      this.fetchingCatalog = true;
      void loadCatalog().finally(() => (this.fetchingCatalog = false)).then(() => {
        if (this.st?.world) this.scene.redraw(this.st.world, false);
        this.renderPalette();
      });
    }
    $("bEmpty").hidden = !!st.world;
    if (!st.world && this.drawn !== -2) {
      this.scene.blank();
      this.drawn = -2;
    }
    this.scene.editRooms = st.rooms ?? []; // before redrawing, so the picked room's outline has its new size
    if (st.world && st.version !== this.drawn) {
      // fit the view the first time and whenever the map changes size; otherwise leave it where you put it
      const size = `${st.world.room.width}x${st.world.room.height}`;
      this.scene.redraw(st.world, this.drawn < 0 || size !== this.size);
      this.size = size;
      this.drawn = st.version;
    }
    // you can move things by hand while the agent isn't working on the draft
    this.scene.editing = !!st.world && !st.running;
    this.scene.editRooms = st.rooms ?? [];
    $("bPalette").hidden = !this.scene.editing;
    if (!$("bPalette").hidden) this.renderPalette();
    if (st.running) this.scene.pick({});
    // keep asking for news while the agent works
    window.clearInterval(this.timer);
    if (st.running) this.timer = window.setInterval(() => api.build.state().then((s) => this.show(s)).catch(() => {}), 1000);

    $("bTitle").textContent = st.draft.title || "New scenario";
    const working = st.running && !st.question;
    if (st.running) this.note = "";
    $("bStatus").textContent = st.question ? "waiting for your answer" : working ? "working…" : st.error ? "stopped" : this.note;
    $("bSend").textContent = st.question ? "Answer" : "Send";
    $("bUndo").hidden = st.running;
    $("bSkip").hidden = !st.question;
    $("bStop").hidden = !st.running;
    $<HTMLButtonElement>("bSend").disabled = working;
    $<HTMLButtonElement>("bUndo").disabled = !st.can_undo || st.running;
    $<HTMLButtonElement>("bSave").disabled = !st.world || st.problems.length > 0 || st.running;
    $<HTMLTextAreaElement>("bInput").placeholder = st.question
      ? "Your answer (Enter), or Skip to let it guess"
      : st.world ? "Ask for a change (\"make Maya more guarded\"), or drag things on the map yourself"
      : "Describe the moment (Enter to send, Shift+Enter for a new line)";

    // chat and edits, in the order they happened
    const items: string[] = [];
    let si = 0;
    const steps = st.steps;
    const stepHtml = (s: (typeof steps)[number]) =>
      `<div class="step ${s.ok ? "" : "bad"}" title="${esc(s.result)}">· ${s.who === "you" ? "you " : ""}<b>${esc(STEP_NAMES[s.tool] ?? s.tool)}</b>${s.ok ? "" : ": " + esc(s.result.replace(/^couldn't do that: /, "couldn't: "))}</div>`;
    const stepsUpTo = (n: number) => {
      const group: string[] = [];
      while (si < steps.length && steps[si].n <= n) group.push(stepHtml(steps[si++]));
      if (group.length) items.push(`<div class="steps">${group.join("")}</div>`);
    };
    for (const [i, m] of st.chat.entries()) {
      stepsUpTo(m.after ?? 0);
      const asking = st.question && i === st.chat.length - 1 && m.who === "agent";
      items.push(`<div class="msg ${m.who}${asking ? " ask" : ""}">${md(m.text)}</div>`);
    }
    stepsUpTo(Infinity);
    if (working) items.push(`<div class="steps"><div class="step">· working…</div></div>`);
    const chat = $("bChat");
    const atBottom = chat.scrollHeight - chat.scrollTop - chat.clientHeight < 40;
    chat.innerHTML = items.join("") || INTRO;
    chat.querySelectorAll<HTMLButtonElement>(".examples button").forEach((b) => (b.onclick = () => {
      const box = $<HTMLTextAreaElement>("bInput");
      box.value = b.textContent!;
      box.focus();
    }));
    if (atBottom) chat.scrollTop = chat.scrollHeight;

    $("bProblems").innerHTML = st.world && st.problems.length
      ? "Needs fixing: " + st.problems.map(esc).join("; ") + (st.running ? "" : ` <button class="small" id="bFix">Ask the builder to fix</button>`)
      : "";
    if (st.world && st.problems.length && !st.running)
      $("bFix").onclick = () => this.run(api.build.say("Fix the problems the map check lists. Keep everything I changed by hand where it is if you can."));
    const faceOf = (id: string, color: string) => {
      const w = st.world?.characters.find((x) => x.id === id);
      return w ? faceSVG(w.looks, color) : "";
    };
    // person cards, you first; each has a face editor (the same looks the builder agent sets)
    const open = new Set([...$("bPeople").querySelectorAll<HTMLDetailsElement>("details[open]")].map((d) => d.dataset.id));
    const people = [...st.draft.characters].sort((a, b) => Number(!!b.is_player) - Number(!!a.is_player));
    // not while you're typing in a card: drawing it again would throw away what you typed
    const typing = $("bPeople").contains(document.activeElement) && document.activeElement?.matches("input:not([type=checkbox]), textarea");
    const html = people.map((c) => {
      const lk = st.world?.characters.find((x) => x.id === c.id)?.looks;
      const sel = (part: string, options: string[], cur: string) =>
        `<label>${part.replace("_", " ")}<select data-part="${part}">${options.map((o) => `<option value="${o}" ${o === cur ? "selected" : ""}>${o || "none"}</option>`).join("")}</select></label>`;
      const animal = !!lk?.species && lk.species !== "person";
      const editor = lk && !st.running && animal ? `<div class="faceedit" data-id="${c.id}">
          <div class="bigface">${faceSVG(lk, c.color)}</div>
          <div class="parts"><label>${esc(lk.species!)} breed<input data-part="breed" value="${esc(lk.breed ?? "")}" placeholder="any breed"></label>
            ${sel("ears", ["floppy", "pointy", "long", "none"], lk.ears ?? "")}${sel("size", ["small", "medium", "large"], lk.size ?? "")}</div></div>`
        : lk && !st.running ? `<div class="faceedit" data-id="${c.id}">
          <div class="bigface">${faceSVG(lk, c.color)}</div>
          <div class="parts">${sel("hair", HAIRS, lk.hair)}${sel("hair_color", HAIR_COLORS, lk.hair_color ?? "")}${sel("skin", SKINS, lk.skin ?? "")}
            ${sel("beard", BEARDS, lk.beard ?? "")}
            <label class="check"><input type="checkbox" data-part="glasses" ${lk.glasses ? "checked" : ""}> glasses</label>
            <button class="small" data-roll>New face</button></div></div>` : "";
      return `<details data-id="${c.id}" ${open.has(c.id) ? "open" : ""}><summary title="${esc(c.role)}"><span class="bface">${faceOf(c.id, c.color)}</span><b>${esc(c.name)}</b></summary>
        <div class="pop panel">
        ${c.is_player ? "" : `<p class="lib">${c.profile ? `In the character library as <b>${esc(c.profile)}</b>`
          : "Not in the character library yet (Save and play adds them)"}</p>`}
        ${editor}
        ${this.personForm(c, !!st.running)}</div></details>`;
    }).join("");
    if (!typing) $("bPeople").innerHTML = html;
    this.wirePersonForms();
    // one card open at a time
    for (const d of $("bPeople").querySelectorAll<HTMLDetailsElement>("details"))
      d.ontoggle = () => { if (d.open) for (const o of $("bPeople").querySelectorAll<HTMLDetailsElement>("details")) if (o !== d) o.open = false; };
    for (const box of $("bPeople").querySelectorAll<HTMLElement>(".faceedit")) {
      const id = box.dataset.id!;
      for (const s of box.querySelectorAll<HTMLSelectElement>("select"))
        s.onchange = () => this.edit("change_person", { id, looks: { [s.dataset.part!]: s.value } });
      const breed = box.querySelector<HTMLInputElement>("input[data-part=breed]");
      // a new breed brings its own ears and size, so clear the old ones
      if (breed) { breed.onchange = () => this.edit("change_person", { id, looks: { breed: breed.value, ears: "", size: "" } }); continue; }
      const g = box.querySelector<HTMLInputElement>("input[data-part=glasses]")!;
      g.onchange = () => this.edit("change_person", { id, looks: { glasses: g.checked } });
      box.querySelector<HTMLButtonElement>("[data-roll]")!.onclick = () => {
        const pick = <T,>(a: T[]) => a[Math.floor(Math.random() * a.length)];
        const cur = st.world?.characters.find((x) => x.id === id)?.looks;
        // keep presentation: no beard for someone not set as "masc"
        const beard = cur?.presentation === "masc" ? pick(BEARDS) : "";
        this.edit("change_person", { id, looks: { hair: pick(HAIRS.filter((h) => h !== "bald" || Math.random() < 0.3)),
          hair_color: pick(HAIR_COLORS.slice(0, 7)), skin: pick(SKINS), beard, glasses: Math.random() < 0.2 } });
      };
    }
  }
}

/** When a routine happens, in words: "every 40 min, from 19:45", "at 19:45". */
/** When a situation holds, in words: "near the TV (on), with Jordan". */
function situationWhen(b: Situation): string {
  return [b.near ? `near ${b.near}${b.state ? ` (${b.state})` : ""}` : "", b.person ? `with ${b.person}` : "",
    b.area ? `in the ${b.area}` : "", b.crowd ? `${b.crowd}+ others around` : "", b.alone ? "alone" : ""]
    .filter(Boolean).join(", ");
}

function routineWhen(r: Routine): string {
  if (r.at) return `at ${r.at}`;
  return [r.every ? `every ${r.every} min` : "once", r.start ? `from ${r.start}` : "", r.end ? `until ${r.end}` : ""].filter(Boolean).join(", ");
}
