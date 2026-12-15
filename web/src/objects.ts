// The Objects tab on the start screen: every kind of object in the catalog, by category (docs/CATEGORIES.md).
// Cards on the left, grouped by top category; the picked one on the right, where its category can be changed.
// Filters show what the game drew during play and what isn't sorted yet ("other"), to review them.

export interface ObjectInfo {
  name: string; category: string; aliases: string[]; size: [number, number]; source: string;
  traits: string[]; states: string[]; uses: string[]; contains: Record<string, number>;
  from_category: string[]; // fields it gets from its category's defaults, not its own entry
}
interface Category { label: string; desc: string }

const esc = (s: string) => s.replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]!);
const cap = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);
/** "Eat {the}" as the menu shows it for an apple: "Eat the apple". */
const useLabel = (u: string, name: string) => u.replace("{the}", `the ${name}`).replace("{held}", "what you hold").replace("{name}", "someone");

type Filter = "all" | "play" | "other";

export class ObjectsTab {
  private list: ObjectInfo[] = [];
  private cats: Record<string, Category> = {};
  private picked = "";
  private filter: Filter = "all";
  private query = "";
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
    const top = id.split("/")[0];
    return id.includes("/") ? `${this.cats[top]?.label ?? top} · ${this.cats[id]?.label ?? id}` : this.cats[id]?.label ?? id;
  }

  private shown() {
    const q = this.query.trim().toLowerCase();
    return this.list.filter((o) => (this.filter === "all" || (this.filter === "play" ? o.source === "made during play" : o.category === "other"))
      && (!q || o.name.includes(q) || o.aliases.some((a) => a.includes(q)) || o.category.includes(q)));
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
    const count = (f: Filter) => f === "all" ? this.list.length
      : this.list.filter((o) => f === "play" ? o.source === "made during play" : o.category === "other").length;
    const chip = (f: Filter, label: string) => `<button class="chip ${this.filter === f ? "on" : ""}" data-f="${f}">${label} <span>${count(f)}</span></button>`;
    const tops = Object.keys(this.cats).filter((c) => !c.includes("/"));
    const card = (o: ObjectInfo) => `<div class="lvl obj ${this.picked === o.name ? "sel" : ""}" data-id="${esc(o.name)}">
        <div class="pic" data-pic="${esc(o.name)}">${this.picture(o.name)}</div>
        <div class="lvl-body"><div class="t">${esc(cap(o.name))}</div>
          <div class="meta">${esc(o.category.includes("/") ? this.cats[o.category]?.label ?? o.category : o.source)}</div></div></div>`;
    const sections = tops.map((t) => {
      const here = shown.filter((o) => o.category.split("/")[0] === t);
      return here.length ? `<div class="section">${esc(this.cats[t].label)}</div><div class="grid objs">${here.map(card).join("")}</div>` : "";
    }).join("");
    this.listEl.innerHTML = `<div class="objbar"><input id="oSearch" placeholder="Find an object" value="${esc(this.query)}" />
        ${chip("all", "All")}${chip("play", "Made during play")}${chip("other", "Not sorted")}</div>`
      + (sections || `<p class="empty">${this.filter === "play" ? "Nothing has been drawn during play yet. When someone brings out a thing the catalog doesn't have, the game draws it and it shows up here."
        : this.filter === "other" ? "Everything is sorted." : "No object matches."}</p>`);
    for (const el of this.listEl.querySelectorAll<HTMLElement>(".lvl")) el.onclick = () => { this.picked = el.dataset.id!; this.saved = ""; this.render(); };
    for (const el of this.listEl.querySelectorAll<HTMLElement>(".chip")) el.onclick = () => { this.filter = el.dataset.f as Filter; this.renderList(); };
    const search = this.listEl.querySelector<HTMLInputElement>("#oSearch")!;
    search.oninput = () => {
      this.query = search.value;
      this.renderList();
      const s = this.listEl.querySelector<HTMLInputElement>("#oSearch")!;
      s.focus();
      s.setSelectionRange(s.value.length, s.value.length);
    };
  }

  private renderDetail() {
    const o = this.cur;
    if (!o) {
      this.detailEl.innerHTML = `<div class="in"><h2>No objects</h2></div>`;
      return;
    }
    const tops = Object.keys(this.cats).filter((c) => !c.includes("/"));
    const options = tops.map((t) => {
      const subs = Object.keys(this.cats).filter((c) => c.startsWith(t + "/"));
      const opt = (id: string, label: string) => `<option value="${id}" ${o.category === id ? "selected" : ""}>${esc(label)}</option>`;
      return subs.length ? `<optgroup label="${esc(this.cats[t].label)}">${opt(t, `${this.cats[t].label} (general)`)}${subs.map((s) => opt(s, this.cats[s].label)).join("")}</optgroup>`
        : opt(t, this.cats[t].label);
    }).join("");
    const row = (label: string, v: string) => v ? `<div class="orow"><span>${label}</span><div>${v}</div></div>` : "";
    const contains = Object.entries(o.contains).map(([k, n]) => `${n} ${esc(k)}`).join(", ");
    const desc = this.cats[o.category]?.desc;
    this.detailEl.innerHTML = `<div class="opic" data-pic="${esc(o.name)}">${this.picture(o.name)}</div>
      <div class="in cform">
        <div><h2>${esc(cap(o.name))}</h2><div class="when">${esc(cap(o.source))} · ${o.size[0]}×${o.size[1]} tiles</div></div>
        <label class="cf"><span>Category</span><select id="oCat">${options}</select>
          <small>${esc(desc || this.catLabel(o.category))}${o.category === "other" ? ". Not sorted: pick where it belongs, or leave it so a new category can be made for it." : ""}</small></label>
        ${row("Other names", o.aliases.map(esc).join(", "))}
        ${row("What it is", o.traits.map(esc).join(", "))}
        ${row("States", o.states.map(esc).join(", "))}
        ${row("What people can do", o.uses.map((u) => esc(useLabel(u, o.name))).join("<br>") || (o.traits.includes("carried") ? "" : "Nothing"))}
        ${o.traits.includes("carried") ? row("Free with carrying", "Take, Put down, Give, Throw away") : ""}
        ${row("Comes with", contains)}
        ${o.from_category.length ? `<p class="hint">From its category: ${esc(o.from_category.map((f) => ({ portable: "carried", on_top: "stands on tables",
          uses: "what people can do", seat: "a seat", solid: "solid", surface: "a surface", blocks_sound: "blocks sound" })[f] ?? f).join(", "))}. Moving it to another category changes these.</p>` : ""}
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
