// The Characters tab on the start screen: the character library (backend/src/rehearsal/library.py).
// A card per character on the left; the picked one's file on the right, as a form.
//
// The form is built from the field list the backend sends (GET /api/characters/fields): each field says how to
// show it ("short", "long", "lines", "rows", "face", "color", "readonly", "hidden"). A new field added in
// library.py shows up here with no change to this file. Every change saves at once.

import { AGES, BEARDS, faceSVG, HAIR_COLORS, HAIRS, SKINS, type Looks } from "./face";

export interface Field { name: string; ui: string; label: string; hint: string; fields?: Field[]; options?: string[] }
export interface CharacterFile {
  id: string; name: string; color: string; looks: Partial<Looks> | null; face: Looks; updated: string;
  scenarios?: string[];
  [field: string]: unknown;
}

const esc = (s: string) => s.replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]!);

async function call<T>(path: string, method = "GET", body?: unknown): Promise<T> {
  const res = await fetch(`/api/characters${path}`, body === undefined ? { method }
    : { method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  if (!res.ok) throw new Error((await res.json().catch(() => ({}))).detail ?? res.statusText);
  return res.json();
}

const SHIRT = "#7a8a9a"; // portraits without a colour

export class CharactersTab {
  private list: CharacterFile[] = [];
  private fields: Field[] = [];
  private picked = ""; // a character id, or "new"
  private note = ""; // the last reply from Claude, or an error
  private asking = false;
  private deleteArmed = false;
  private saving: Promise<void> = Promise.resolve();

  private listEl: HTMLElement;
  private detailEl: HTMLElement;

  constructor(listEl: HTMLElement, detailEl: HTMLElement) {
    this.listEl = listEl;
    this.detailEl = detailEl;
  }

  async open() {
    [this.list, this.fields] = await Promise.all([call<CharacterFile[]>(""), call<Field[]>("/fields")]);
    if (!this.list.some((c) => c.id === this.picked)) this.picked = this.list[0]?.id ?? "new";
    this.render();
  }

  /** Show only one character's form (the builder's "More…"): no list, the same fields and saving. */
  async openOne(id: string) {
    [this.list, this.fields] = await Promise.all([call<CharacterFile[]>(""), call<Field[]>("/fields")]);
    this.picked = id;
    this.renderDetail();
  }

  private get cur() { return this.list.find((c) => c.id === this.picked); }

  private render() {
    this.renderList();
    this.renderDetail();
  }

  // ------------------------------------------------------------ the cards

  private renderList() {
    const card = (c: CharacterFile) => `<div class="lvl char ${this.picked === c.id ? "sel" : ""}" data-id="${c.id}">
        <div class="portrait">${faceSVG(c.face, c.color || SHIRT)}</div>
        <div class="lvl-body"><div class="t">${esc(c.name)}</div>
          <div class="meta about">${esc(String(c.about ?? "") || "No description yet")}</div>
          <div class="meta">${c.scenarios?.length ? `In ${c.scenarios.length} scenario${c.scenarios.length > 1 ? "s" : ""}` : "Not in a scenario yet"}</div></div></div>`;
    this.listEl.innerHTML = `<div class="section">Your characters</div><div class="grid chars">`
      + `<div class="lvl new char ${this.picked === "new" ? "sel" : ""}" data-id="new"><div class="icon">+</div>
           <div class="lvl-body"><div class="t">New character</div><div class="meta">Someone you want in your rehearsals</div></div></div>`
      + this.list.map(card).join("") + `</div>`
      + (this.list.length ? "" : `<p class="empty">Characters are saved here when you press Save and play in the builder, or when you make one here.</p>`);
    for (const el of this.listEl.querySelectorAll<HTMLElement>(".lvl")) {
      el.onclick = () => { this.picked = el.dataset.id!; this.note = ""; this.deleteArmed = false; this.render(); };
    }
  }

  // ------------------------------------------------------------ the picked character's file

  private renderDetail() {
    const d = this.detailEl;
    if (this.picked === "new" || !this.cur) {
      d.innerHTML = `<div class="icon big">+</div><div class="in"><h2>New character</h2>
        <p class="premise">Give them a name. Then fill in who they are, or describe them to Claude below the form.</p>
        <label class="cf"><span>Name</span><input id="cNewName" placeholder="Grandma" /></label></div>
        <div class="foot"><button class="go" id="cCreate">Create</button></div>`;
      const name = d.querySelector<HTMLInputElement>("#cNewName")!;
      const create = async () => {
        if (!name.value.trim()) return name.focus();
        const c = await call<CharacterFile>("", "POST", { name: name.value.trim() });
        this.list.push({ ...c, scenarios: [] });
        this.picked = c.id;
        this.render();
      };
      d.querySelector<HTMLButtonElement>("#cCreate")!.onclick = create;
      name.onkeydown = (e) => { if (e.key === "Enter") create(); };
      name.focus();
      return;
    }
    const c = this.cur;
    const known = new Set(this.fields.map((f) => f.name).concat(["face", "scenarios"]));
    const extra = Object.keys(c).filter((k) => !known.has(k) && typeof c[k] === "string");
    d.innerHTML = `<div class="in cform">
        <div class="chead"><span class="cface">${faceSVG(c.face, c.color || SHIRT)}</span>
          <div><h2>${esc(c.name)}</h2>
          <div class="when">${c.scenarios?.length ? `In: ${c.scenarios.map(esc).join(", ")}` : "Not in a scenario yet"}</div></div></div>
        ${this.fields.map((f) => this.field(f, c)).join("")}
        ${extra.map((k) => this.field({ name: k, ui: "short", label: k, hint: "" }, c)).join("")}
      </div>
      <div class="foot cask">
        ${this.note ? `<div class="reply">${esc(this.note)}</div>` : ""}
        ${!this.note && this.thin(c) ? `<div class="askrow"><span class="hint">${esc(c.name)} will play as a generic type until you say how they really behave.</span>
          <button id="cInterview" class="small">Interview me about ${esc(c.name)}</button></div>` : ""}
        <div class="askrow"><textarea id="cAsk" rows="2" placeholder="Ask Claude to change ${esc(c.name)} (&quot;she's hard of hearing and hates being fussed over&quot;)"></textarea>
          <button id="cAskBtn" class="go" ${this.asking ? "disabled" : ""}>${this.asking ? "Working…" : "Ask"}</button></div>
        <div class="askrow"><span class="saved" id="cSaved"></span><span class="grow"></span>
          <button id="cDelete" class="${this.deleteArmed ? "danger" : ""}">${this.deleteArmed ? "Click again to delete" : "Delete character"}</button></div>
      </div>`;
    this.wire(c);
  }

  /** True while the fields that make someone act like themselves are mostly empty. */
  private thin(c: CharacterFile) {
    const filled = ["sayings", "when_upset", "unsaid", "habits"].filter((k) => {
      const v = c[k];
      return Array.isArray(v) ? v.length > 0 : !!v;
    });
    return filled.length < 2;
  }

  /** One field of the form, by its kind. */
  private field(f: Field, c: CharacterFile): string {
    const v = c[f.name];
    const hint = f.hint ? `<small>${esc(f.hint)}</small>` : "";
    const head = `<span>${esc(f.label)}</span>${hint}`;
    switch (f.ui) {
      case "hidden": return "";
      case "readonly": return v ? `<div class="cf ro">${head}<div>${esc(String(v))}</div></div>` : "";
      case "long": return `<label class="cf">${head}<textarea data-f="${f.name}" rows="3">${esc(String(v ?? ""))}</textarea></label>`;
      case "lines": return `<label class="cf">${head}<textarea data-f="${f.name}" data-lines rows="3">${esc(((v as string[]) ?? []).join("\n"))}</textarea></label>`;
      case "choice": return `<label class="cf">${head}<select data-f="${f.name}">${(f.options ?? []).map((o) =>
        `<option value="${esc(o)}" ${o === (v ?? "") ? "selected" : ""}>${esc(o || "not set")}</option>`).join("")}</select></label>`;
      case "color": return `<label class="cf inline">${head}<input type="color" data-f="${f.name}" value="${esc(String(v || SHIRT))}" /></label>`;
      case "face": return `<div class="cf">${head}${this.faceEditor(c)}</div>`;
      case "rows": {
        const rows = (v as Record<string, string>[]) ?? [];
        const sub = f.fields ?? [];
        return `<div class="cf rows" data-rows="${f.name}">${head}
          ${rows.map((r, i) => `<div class="row" data-i="${i}">${sub.map((s) => s.ui === "long"
            ? `<textarea data-k="${s.name}" rows="2" placeholder="${esc(s.label)}${s.hint ? ": " + esc(s.hint) : ""}">${esc(r[s.name] ?? "")}</textarea>`
            : s.ui === "character" ? this.whoPicker(s.name, r[s.name] ?? "", c.id)
            : `<input data-k="${s.name}" placeholder="${esc(s.label)}${s.hint ? ": " + esc(s.hint) : ""}" value="${esc(r[s.name] ?? "")}" />`).join("")}
            <button class="small x" data-del="${i}" title="Remove">×</button></div>`).join("")}
          <button class="small add" data-add="${f.name}">+ Add</button></div>`;
      }
      default: return `<label class="cf">${head}<input data-f="${f.name}" value="${esc(String(v ?? ""))}" /></label>`;
    }
  }

  /** A dropdown of "you" and every other character (by name; the value is their id). */
  private whoPicker(key: string, cur: string, self: string): string {
    const opts: [string, string][] = [["", "Who…"], ["you", "You"],
      ...this.list.filter((o) => o.id !== self).map((o): [string, string] => [o.id, o.name])];
    if (cur && !opts.some(([id]) => id === cur)) opts.push([cur, `${cur} (not in the library)`]);
    return `<select data-k="${key}">${opts.map(([id, name]) => `<option value="${esc(id)}" ${id === cur ? "selected" : ""}>${esc(name)}</option>`).join("")}</select>`;
  }

  private faceEditor(c: CharacterFile): string {
    const lk = c.looks ?? {};
    const animal = !!lk.species && lk.species !== "person";
    const sel = (part: keyof Looks, label: string, options: string[]) =>
      `<label>${label}<select data-look="${part}">${options.map((o) => `<option value="${o}" ${o === (lk[part] ?? "") ? "selected" : ""}>${o || "any"}</option>`).join("")}</select></label>`;
    return `<div class="faceedit">
      <label>kind<input data-look="species" list="cSpecies" value="${esc(lk.species ?? "person")}" /></label>
      <datalist id="cSpecies"><option>person</option><option>dog</option><option>cat</option><option>bird</option></datalist>
      ${animal
        ? `<label>breed<input data-look="breed" value="${esc(lk.breed ?? "")}" placeholder="any" /></label>
           ${sel("ears", "ears", ["", "floppy", "pointy", "long", "none"])}${sel("size", "size", ["", "small", "medium", "large"])}`
        : `${sel("hair", "hair", ["", ...HAIRS])}${sel("hair_color", "hair colour", ["", ...HAIR_COLORS])}${sel("skin", "skin", ["", ...SKINS])}
           ${sel("beard", "beard", BEARDS)}${sel("age", "age", AGES)}
           ${sel("presentation", "presentation", ["", "masc", "femme"])}
           <label class="check"><input type="checkbox" data-look="glasses" ${lk.glasses ? "checked" : ""} /> glasses</label>`}
    </div><small>Presentation: set only when you know their pronouns.</small>`;
  }

  private wire(c: CharacterFile) {
    const d = this.detailEl;
    // plain fields save when you leave them
    for (const el of d.querySelectorAll<HTMLInputElement | HTMLTextAreaElement>("[data-f]")) {
      el.onchange = () => {
        const v = el.hasAttribute("data-lines") ? el.value.split("\n").map((s) => s.trim()).filter(Boolean) : el.value;
        this.save({ [el.dataset.f!]: v }, el.dataset.f === "name" || el.dataset.f === "color");
      };
    }
    // the face: each part saves and redraws
    for (const el of d.querySelectorAll<HTMLInputElement | HTMLSelectElement>("[data-look]")) {
      el.onchange = () => {
        const part = el.dataset.look!;
        const v = el instanceof HTMLInputElement && el.type === "checkbox" ? el.checked : el.value;
        const looks: Record<string, unknown> = { ...(this.cur!.looks ?? {}), [part]: v };
        if (part === "species" || part === "breed") { delete looks.ears; delete looks.size; } // they come with the kind
        if (v === "") delete looks[part];
        this.save({ looks }, true);
      };
    }
    // lists of records: edit, add, remove
    for (const box of d.querySelectorAll<HTMLElement>("[data-rows]")) {
      const name = box.dataset.rows!;
      const read = () => [...box.querySelectorAll<HTMLElement>(".row")].map((r) =>
        Object.fromEntries([...r.querySelectorAll<HTMLInputElement | HTMLSelectElement>("[data-k]")].map((i) => [i.dataset.k!, i.value])));
      for (const i of box.querySelectorAll<HTMLInputElement | HTMLSelectElement>("[data-k]")) i.onchange = () => this.save({ [name]: read() });
      for (const b of box.querySelectorAll<HTMLButtonElement>("[data-del]")) {
        b.onclick = () => { const rows = read(); rows.splice(Number(b.dataset.del), 1); this.save({ [name]: rows }, true); };
      }
      box.querySelector<HTMLButtonElement>("[data-add]")!.onclick = () => {
        const sub = this.fields.find((f) => f.name === name)?.fields ?? [];
        const blank = Object.fromEntries(sub.map((s) => [s.name, s.name === "date" ? new Date().toISOString().slice(0, 10) : ""]));
        this.cur![name] = [...read(), blank]; // shown at once; saved when something is typed in it
        this.renderDetail();
        d.querySelector<HTMLElement>(`[data-rows="${name}"] .row:last-of-type [data-k]`)?.focus();
      };
    }
    // ask Claude
    const ask = d.querySelector<HTMLTextAreaElement>("#cAsk")!;
    const send = async (preset?: string) => {
      const text = preset ?? ask.value;
      if (!text.trim() || this.asking) return;
      this.asking = true;
      const previous = this.note; // Claude's last question, so a short answer makes sense
      this.note = "";
      this.renderDetail();
      try {
        const r = await call<{ character: CharacterFile; reply: string }>(`/${c.id}/ask`, "POST", { text, previous });
        this.replace(r.character);
        this.note = r.reply;
      } catch (e) {
        this.note = `${e instanceof Error ? e.message : e}`;
      }
      this.asking = false;
      this.render();
    };
    d.querySelector<HTMLButtonElement>("#cAskBtn")!.onclick = () => send();
    const iv = d.querySelector<HTMLButtonElement>("#cInterview");
    if (iv) iv.onclick = () => send(`Interview me about ${c.name}, one question at a time.`);
    ask.onkeydown = (e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); send(); } };
    // delete: a second click confirms
    d.querySelector<HTMLButtonElement>("#cDelete")!.onclick = async () => {
      if (!this.deleteArmed) { this.deleteArmed = true; return this.renderDetail(); }
      await call(`/${c.id}`, "DELETE");
      this.list = this.list.filter((x) => x.id !== c.id);
      this.picked = this.list[0]?.id ?? "new";
      this.deleteArmed = false;
      this.note = "";
      this.render();
    };
  }

  /** Save some fields of the picked character. The change applies here at once; saves go to the server one at
   * a time, in order, each with the whole file as it is now (two at once could undo each other).
   * `redraw`: draw the form again when the save is back (the face or name changed). */
  private save(patch: Record<string, unknown>, redraw = false) {
    const c = this.cur!;
    Object.assign(c, patch);
    this.saving = this.saving.then(async () => {
      try {
        const { scenarios, face, ...file } = c;
        const saved = await call<CharacterFile>(`/${c.id}`, "PUT", file);
        c.face = saved.face; // drawn from the looks just saved
        c.updated = saved.updated;
        if (redraw && this.picked === c.id) this.renderDetail();
        this.renderList();
        const s = this.detailEl.querySelector("#cSaved");
        if (s) s.textContent = "Saved";
      } catch (e) {
        this.note = `Not saved: ${e instanceof Error ? e.message : e}`;
        this.renderDetail();
      }
    });
  }

  private replace(c: CharacterFile) {
    const i = this.list.findIndex((x) => x.id === c.id);
    const scenarios = this.list[i]?.scenarios ?? [];
    if (i >= 0) this.list[i] = { ...c, scenarios };
  }
}
