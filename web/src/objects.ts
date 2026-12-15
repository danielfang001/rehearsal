// The Objects tab on the start screen: every kind of object in the catalog, by category (docs/CATEGORIES.md).
// Categories exist first to give kinds shared attributes, then to sort them: a kind shows under its home category
// and every extra one (`also`). The tree has any depth. The picked kind is on the right, where its home category
// can be changed. Filters show what the game drew during play, what isn't sorted yet, and what's missing a field.

export interface ObjectInfo {
  name: string; category: string; aliases: string[]; size: [number, number]; source: string;
  traits: string[]; states: string[]; uses: string[]; contains: Record<string, number>;
  from_category: string[]; // fields it gets from its categories' defaults, not its own entry
  also: string[]; // more categories it takes attributes from
  leaves: string | null; // a consumable's leftover when finished ("" nothing, null not said)
  needs: string[]; // fields its categories require that it doesn't give
  finishes: string[]; // the uses its author marked as finishing it
}
interface Category { label: string; desc: string }

const esc = (s: string) => s.replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]!);
const cap = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);
/** "Eat {the}" as the menu shows it for an apple: "Eat the apple". */
const useLabel = (u: string, name: string) => u.replace("{the}", `the ${name}`).replace("{held}", "what you hold").replace("{name}", "someone");

type Filter = "all" | "play" | "other" | "needs";
const depth = (c: string) => c.split("/").length - 1;
/** "consumable/drink/alcohol" -> consumable, consumable/drink, consumable/drink/alcohol */
const ancestors = (c: string) => c.split("/").map((_, i, a) => a.slice(0, i + 1).join("/"));
const under = (c: string, cat: string) => c === cat || c.startsWith(cat + "/");
const matchesFilter = (o: ObjectInfo, f: Filter) =>
  f === "all" || (f === "play" ? o.source === "made during play" : f === "other" ? o.category === "other" : o.needs.length > 0);

export class ObjectsTab {
  private list: ObjectInfo[] = [];
  private cats: Record<string, Category> = {};
  private picked = "";
  private filter: Filter = "all";
  private query = "";
  private cat = ""; // the category rail's pick: "" all, "consumable", "consumable/food/fruit"
  private version = Date.now();
  private saved = "";

  private listEl: HTMLElement;
  private detailEl: HTMLElement;

  constructor(listEl: HTMLElement, detailEl: HTMLElement) {
    this.listEl = listEl;
    this.detailEl = detailEl;
  }

  async open() {
    const d = await (await fetch("/api/objects")).json();
    this.list = d.objects;
    this.cats = d.categories;
    if (!this.list.some((o) => o.name === this.picked)) this.picked = this.list[0]?.name ?? "";
    this.render();
  }

  private get cur() { return this.list.find((o) => o.name === this.picked); }

  private catLabel(id: string) {
    return ancestors(id).map((c) => this.cats[c]?.label ?? c).join(" · ");
  }

  private shown() {
    const q = this.query.trim().toLowerCase();
    return this.list.filter((o) => matchesFilter(o, this.filter)
      && (!q || o.name.includes(q) || o.aliases.some((a) => a.includes(q)) || [o.category, ...o.also].some((c) => c.includes(q))));
  }

  /** Shown and in the rail's category. */
  private inCat(list: ObjectInfo[], cat = this.cat) {
    return cat ? list.filter((o) => [o.category, ...o.also].some((c) => under(c, cat))) : list;
  }

  private render() {
    this.renderList();
    this.renderDetail();
  }

  /** Just the object, cropped and large; drawn again when the catalog changes (a redrawn entry). */
  private picture(name: string): string {
    return `<img src="/api/objects/${encodeURIComponent(name)}/icon?v=${this.version}" alt="" loading="lazy" />`;
  }

  private renderList() {
    const shown = this.shown();
    const count = (f: Filter) => this.list.filter((o) => matchesFilter(o, f)).length;
    const chip = (f: Filter, label: string) => `<button class="chip ${this.filter === f ? "on" : ""}" data-f="${f}">${label} <span>${count(f)}</span></button>`;
    // the rail: every top category with how many it holds (empty ones dimmed); along the picked one's path, each
    // level's sub-categories open under it, indented by depth
    const open = new Set(this.cat ? ancestors(this.cat) : []);
    const visible = Object.keys(this.cats).filter((c) => depth(c) === 0 || open.has(c.slice(0, c.lastIndexOf("/"))));
    const rail = `<button class="rcat ${this.cat === "" ? "on" : ""}" data-cat="">All <span>${shown.length}</span></button>`
      + visible.map((c) => {
        const n = this.inCat(shown, c).length;
        return `<button class="rcat ${depth(c) ? "sub" : ""} ${this.cat === c ? "on" : ""} ${n ? "" : "none"}" data-cat="${c}"
          style="padding-left:${10 + 12 * depth(c)}px">${esc(this.cats[c].label)} <span>${n || ""}</span></button>`;
      }).join("");
    const order = Object.keys(this.cats); // the rail's order: structure, furniture, ... other
    const here = this.inCat(shown).sort((a, b) => order.indexOf(a.category) - order.indexOf(b.category) || a.name.localeCompare(b.name));
    const slot = (o: ObjectInfo) => `<button class="slot ${this.picked === o.name ? "sel" : ""} ${o.source === "made during play" ? "play" : ""}"
        data-id="${esc(o.name)}" title="${esc(cap(o.name))} · ${esc(this.catLabel(o.category))}">
        ${this.picture(o.name)}<span>${esc(cap(o.name))}</span></button>`;
    const where = this.cat ? this.catLabel(this.cat) : "All objects";
    this.listEl.innerHTML = `<div class="inv">
      <div class="invtop"><input id="oSearch" placeholder="Find an object" value="${esc(this.query)}" />
        ${chip("all", "All")}${chip("play", "Made during play")}${chip("other", "Not sorted")}${chip("needs", "Missing something")}</div>
      <div class="invbody"><nav class="rail">${rail}</nav>
        <div class="slots-wrap"><div class="invhead">${esc(where)} <span>${here.length}</span></div>
          ${here.length ? `<div class="slots">${here.map(slot).join("")}</div>`
            : `<p class="empty">${this.filter === "play" ? "Nothing has been drawn during play yet. When someone brings out a thing the catalog doesn't have, the game draws it and it shows up here."
              : this.filter === "other" ? "Everything is sorted." : this.filter === "needs" ? "Every kind has what its categories require." : this.query ? "No object matches." : "Nothing in this category yet."}</p>`}</div></div></div>`;
    for (const el of this.listEl.querySelectorAll<HTMLElement>(".slot")) el.onclick = () => this.pick(el.dataset.id!);
    for (const el of this.listEl.querySelectorAll<HTMLElement>(".rcat")) el.onclick = () => { this.cat = el.dataset.cat!; this.renderList(); };
    for (const el of this.listEl.querySelectorAll<HTMLElement>(".chip")) el.onclick = () => { this.filter = el.dataset.f as Filter; this.renderList(); };
    const search = this.listEl.querySelector<HTMLInputElement>("#oSearch")!;
    search.oninput = () => {
      this.query = search.value;
      this.renderList();
      const s = this.listEl.querySelector<HTMLInputElement>("#oSearch")!;
      s.focus();
      s.setSelectionRange(s.value.length, s.value.length);
    };
    search.onkeydown = (e) => e.stopPropagation(); // typing isn't moving through the slots
  }

  private pick(name: string) {
    this.picked = name;
    this.saved = "";
    for (const el of this.listEl.querySelectorAll<HTMLElement>(".slot")) el.classList.toggle("sel", el.dataset.id === name);
    this.listEl.querySelector<HTMLElement>(".slot.sel")?.scrollIntoView({ block: "nearest" });
    this.renderDetail();
  }

  /** Arrow keys move through the slots, as in a game's inventory. True if it used the key. */
  key(e: KeyboardEvent): boolean {
    const slots = [...this.listEl.querySelectorAll<HTMLElement>(".slot")];
    if (!slots.length || !["ArrowLeft", "ArrowRight", "ArrowUp", "ArrowDown"].includes(e.key)) return false;
    const i = Math.max(0, slots.findIndex((el) => el.dataset.id === this.picked));
    const top0 = slots[0].offsetTop;
    const perRow = Math.max(1, slots.filter((el) => el.offsetTop === top0).length);
    const step = { ArrowLeft: -1, ArrowRight: 1, ArrowUp: -perRow, ArrowDown: perRow }[e.key]!;
    const next = slots[Math.min(slots.length - 1, Math.max(0, i + step))];
    this.pick(next.dataset.id!);
    return true;
  }

  private renderDetail() {
    const o = this.cur;
    if (!o) {
      this.detailEl.innerHTML = `<div class="in"><h2>No objects</h2></div>`;
      return;
    }
    // every category, indented by depth (a select can't nest groups more than one level)
    const options = Object.keys(this.cats).map((c) =>
      `<option value="${c}" ${o.category === c ? "selected" : ""}>${"\u00a0\u00a0\u00a0".repeat(depth(c))}${esc(this.cats[c].label)}</option>`).join("");
    const row = (label: string, v: string) => v ? `<div class="orow"><span>${label}</span><div>${v}</div></div>` : "";
    const contains = Object.entries(o.contains).map(([k, n]) => `${n} ${esc(k)}`).join(", ");
    const desc = this.cats[o.category]?.desc;
    this.detailEl.innerHTML = `<div class="opic" data-pic="${esc(o.name)}">${this.picture(o.name)}</div>
      <div class="in cform">
        <div><h2>${esc(cap(o.name))}</h2><div class="when">${esc(cap(o.source))} · ${o.size[0]}×${o.size[1]} tiles</div></div>
        <label class="cf"><span>Home category</span><select id="oCat">${options}</select>
          <small>${esc(desc || this.catLabel(o.category))}${o.category === "other" ? ". Not sorted: pick where it belongs, or leave it so a new category can be made for it." : ""}</small></label>
        ${row("Also in", o.also.map((c) => esc(this.catLabel(c))).join("<br>"))}
        ${o.traits.includes("consumable") ? row("When finished", o.leaves === null ? "" : o.leaves ? `leaves ${esc(o.leaves)}` : "leaves nothing") : ""}
        ${o.needs.length ? row("Missing", `<span class="neg">${o.needs.map(esc).join(", ")}</span>: its categories require it`) : ""}
        ${row("Other names", o.aliases.map(esc).join(", "))}
        ${row("What it is", o.traits.map(esc).join(", "))}
        ${row("States", o.states.map(esc).join(", "))}
        ${row("What people can do", o.uses.map((u) => esc(useLabel(u, o.name)) + (o.finishes.includes(u) ? ` <span class="muted">(finishes it)</span>` : "")).join("<br>") || (o.traits.includes("carried") ? "" : "Nothing"))}
        ${o.traits.includes("carried") ? row("Free with carrying", "Take, Put down, Give, Throw away") : ""}
        ${row("Comes with", contains)}
        ${o.from_category.length ? `<p class="hint">From its categories: ${esc(o.from_category.map((f) => ({ portable: "carried", on_top: "stands on tables",
          uses: "what people can do", seat: "a seat", solid: "solid", surface: "a surface", blocks_sound: "blocks sound", consumable: "consumable" })[f] ?? f).join(", "))}. Moving it to another category changes these.</p>` : ""}
      </div>
      <div class="foot"><span class="saved" id="oSaved">${esc(this.saved)}</span></div>`;
    const sel = this.detailEl.querySelector<HTMLSelectElement>("#oCat")!;
    sel.onchange = async () => {
      const res = await fetch(`/api/objects/${encodeURIComponent(o.name)}/category`, {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ category: sel.value }),
      });
      if (!res.ok) {
        this.saved = `Couldn't save: ${(await res.json().catch(() => ({}))).detail ?? res.statusText}`;
      } else {
        o.category = sel.value;
        this.saved = `Moved to ${this.catLabel(sel.value)}.`;
      }
      this.render();
    };
  }
}
