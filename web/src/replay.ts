// The replay page. Two views:
// - an episode: its moments (one line each, with how they did), the chosen pictures of each place, the run buttons
// - a moment (?case=s1e1&moment=...): the result first (where the runs landed, what failed), everything else folded
// The data comes from replay's server (replay/server.py); see replay/DESIGN.md for what it all means.
import "./style.css";
import "./replay.css";
import { drawPreview, type MapPreview, type CastMember } from "./preview";
import { faceURL } from "./face";

const API = "/replay-api";
const $ = (id: string) => document.getElementById(id)!;
const params = new URLSearchParams(location.search);
let caseId = params.get("case") ?? "";
let momentId = params.get("moment") ?? "";
let setupOpen = ""; // the setup whose runs are shown
let data: any = null;
let poll = 0;

function esc(s: unknown): string {
  return String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]!);
}

async function get(path: string): Promise<any> {
  const r = await fetch(API + path);
  if (!r.ok) throw new Error(`${r.status} ${await r.text()}`);
  return r.json();
}

async function post(path: string, body: unknown): Promise<any> {
  const r = await fetch(API + path, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(body) });
  return r.json();
}

function go(c: string, m = "") {
  caseId = c;
  momentId = m;
  setupOpen = "";
  history.pushState(null, "", `?case=${c}${m ? `&moment=${m}` : ""}`);
  refresh();
}
window.onpopstate = () => {
  const p = new URLSearchParams(location.search);
  caseId = p.get("case") ?? caseId;
  momentId = p.get("moment") ?? "";
  refresh();
};

// ---------------------------------------------------------------- left: the episodes

async function loadCases() {
  let cases: any[];
  try {
    cases = await get("/cases");
  } catch {
    $("rpCases").innerHTML = `<p class="neg">Replay's server isn't running. Start it with replay/dev.sh.</p>`;
    return false;
  }
  if (!caseId && cases.length) caseId = cases[0].id;
  $("rpCases").innerHTML = `<div class="section">Episodes</div>` + cases.map((c) => {
    const tested = c.moments.filter((m: any) => m.ok !== null);
    const st = c.status.running ? `<span class="chip run">running</span>`
      : c.status.error ? `<span class="chip bad">stopped</span>`
      : !c.moments.length ? `<span class="chip">not run</span>`
      : `<span class="muted small">${tested.length} of ${c.moments.filter((m: any) => m.usable).length} moments tested</span>`;
    return `<button class="case ${c.id === caseId ? "on" : ""}" data-id="${c.id}">
      <b>${esc(c.id.toUpperCase())}</b> ${esc(c.title.split(": ").pop())}<div>${st}</div></button>`;
  }).join("");
  for (const b of $("rpCases").querySelectorAll<HTMLButtonElement>(".case")) b.onclick = () => go(b.dataset.id!);
  return true;
}

async function refresh() {
  if (!(await loadCases()) || !caseId) return;
  data = await get(`/cases/${caseId}`);
  const m = data.moments.find((x: any) => x.moment.id === momentId);
  const open = [...document.querySelectorAll<HTMLDetailsElement>("details[data-key]")].filter((d) => d.open).map((d) => d.dataset.key);
  $("rpCase").innerHTML = m ? momentPage(m) : episodePage();
  for (const k of open) document.querySelector<HTMLDetailsElement>(`details[data-key="${k}"]`)?.setAttribute("open", "");
  wire(m);
  clearTimeout(poll);
  if (data.status.running) poll = window.setTimeout(refresh, 4000);
}

function runBar(moment = ""): string {
  const d = data;
  if (d.status.running) return `<div class="runbar"><span class="chip run">running: ${esc(d.status.stage)}</span>
    <span class="muted small last">${esc(d.log[d.log.length - 1] ?? "")}</span></div>`;
  const stages = d.stages.map((s: string) => `<option value="${s}">${s}</option>`).join("");
  return `<div class="runbar">
    <button class="primary" id="rpRun" data-moment="${moment}">${moment ? "Run what's missing" : "Run"}</button>
    <span class="muted">redo from</span> <select id="rpFrom">${stages}</select> <button id="rpRedo" data-moment="${moment}">Redo</button>
    ${moment ? `<span class="muted">runs per setup</span> <input id="rpRuns" type="number" min="1" max="10" value="3" />` : ""}
    ${d.status.error ? `<span class="neg">Stopped at ${esc(d.status.error)}</span>` : ""}
  </div>`;
}

// ---------------------------------------------------------------- an episode

function episodePage(): string {
  const d = data;
  const ex = d.extract;
  const moments = (ex?.moments ?? []).map((mo: any) => {
    const m = d.moments.find((x: any) => x.moment.id === mo.id);
    const r = m?.report?.summary ? m.report : null;
    const line = !mo.usable ? `nothing to compare: ${esc(mo.why_not)}`
      : r ? summaryLine(r) : m?.setups ? "in progress" : "not run yet";
    return `<button class="mrow ${mo.usable ? "" : "off"}" data-moment="${mo.id}">
      <span class="dot ${!mo.usable ? "off" : r ? (r.ok ? "pos" : "neg") : ""}"></span>
      <span class="t"><b>${esc(mo.title)}</b><span class="sub">${line}</span></span><span class="arrow">›</span></button>`;
  }).join("");
  return `
    <section class="top">
      <h2>${esc(ex?.episode_title || d.case.title)}</h2>
      <div class="when">${d.source ? `<a href="${esc(d.source.url)}" target="_blank">transcript</a> · ${d.source.lines} lines` : "not run yet"}</div>
      ${ex ? fold("What happens in the episode", `<p class="premise">${esc(ex.summary)}</p>`, "summary") : ""}
      ${runBar()}
    </section>
    ${ex ? `<section><h3>Moments</h3><div class="mlist">${moments}</div></section>` : ""}
    ${placesHTML()}
    ${logHTML()}`;
}

// places with chosen pictures come first; the others (no moment tested there yet) are folded
function placesHTML(): string {
  const used = data.places.filter((p: any) => p.chosen.length || p.description);
  const rest = data.places.filter((p: any) => !used.includes(p));
  if (!data.places.length) return "";
  return `<section><h3>Places</h3>${used.map(placeHTML).join("") || `<p class="muted small">No pictures chosen yet.</p>`}
    ${rest.length ? fold(`Other places <span class="muted">(${rest.length}, pictures found but not chosen yet)</span>`, rest.map(placeHTML).join(""), "other-places") : ""}</section>`;
}

// "Same night, same bar, but this time Tricia's laptop died this afternoon. She..." -> "Tricia's laptop died this afternoon"
function setupName(st: any): string {
  if (st.id === "base") return "As it really was";
  const t = (st.change || st.id).replace(/^.*?\bbut (this time,?\s*)?/i, "").split(/(?<=[a-z])\.\s/)[0].replace(/\.$/, "");
  const short = t.length > 70 ? t.slice(0, 68).replace(/\s+\S*$/, "") + "…" : t;
  return short.charAt(0).toUpperCase() + short.slice(1);
}

// a new reaction's label from the judge: "angry_stays_demands_accountability: Furious and..." -> "angry, stays, demands accountability"
function newName(label: string): string {
  const head = label.replace(/^new: /, "").split(":")[0];
  return head.includes(" ") ? head : head.replace(/_/g, " ");
}

function reactionName(r: any, id: string, newLabel = ""): string {
  if (id === "new") return "new: " + newName(newLabel);
  return r?.reactions?.find((x: any) => x.id === id)?.label ?? id;
}

// one plain sentence: what the runs mostly did, whether the real reaction came up, whether changing the setup worked
function headline(r: any, others: string): string {
  const s = r.summary;
  const all: string[] = r.setups.flatMap((st: any) => st.landed);
  const counts = new Map<string, number>();
  for (const l of all) counts.set(l, (counts.get(l) ?? 0) + 1);
  const [top, n] = [...counts.entries()].sort((a, b) => b[1] - a[1])[0] ?? ["", 0];
  const topName = top.startsWith("new: ") ? newName(top) : reactionName(r, top);
  const real = r.reactions.find((x: any) => x.source === "real");
  return `In ${n} of ${all.length} tries, ${esc(others)} reacted like this: <b>${esc(topName.toLowerCase())}</b>. `
    + (real ? (s.real_reached ? `The real reaction (${esc(real.label.toLowerCase())}) came up too. `
      : `No try ended like the real one (${esc(real.label.toLowerCase())})${realBeats(r)}. `) : "")
    + (s.variants ? `Changing the situation made her react the intended way in ${s.steered} of ${s.variants} setups.` : "");
}

// ", though 3 tries made one of its moves" from the beat-by-beat rows
function realBeats(r: any): string {
  const row = r.beats?.find((b: any) => b.source === "real");
  if (!row) return "";
  return row.crossed ? `, though ${row.crossed} made at least one of its moves (see beat by beat)` : `, and <span class="neg">none made any of its moves</span>`;
}

function summaryLine(r: any): string {
  const s = r.summary;
  return `${s.believable}/${s.runs} believable · ${s.in_character}/${s.runs} in character · `
    + `${s.variants ? `${s.steered}/${s.variants} changed setups landed where aimed · ` : ""}reached ${s.reached.length} of ${s.known.length} known reactions`
    + (s.real.length ? (s.real_reached ? ", <span class='pos'>the real one too</span>" : ", <span class='neg'>not the real one</span>") : "");
}

function placeHTML(p: any): string {
  const chosen = p.photos.filter((ph: any) => ph.chosen);
  const pic = (ph: any) => `<button class="pic ${ph.chosen ? "in" : ""}" data-dir="${esc(p.dir)}" data-file="${esc(ph.file)}" data-chosen="${ph.chosen ? 1 : 0}"
      title="${esc(ph.seen || ph.shows)}${ph.chosen ? " · click to take it out of the chosen pictures" : " · click to add it to the chosen pictures"}">
      <img src="${API}/file/${data.case.id}/${p.dir}/${ph.file}" loading="lazy" /></button>`;
  const empty = p.description ? "None chosen." : "Not chosen yet: the describe stage picks them.";
  return `<div class="place">
    <div><b>${esc(p.name)}</b> <span class="muted">${esc(p.real_place)}</span></div>
    ${p.used_by.length ? `<div class="muted small">used by: ${p.used_by.map(esc).join("; ")}</div>` : ""}
    <div class="bin"><span class="lbl">Chosen for the rebuild <span class="muted">${chosen.length}</span></span>
      <div class="strip">${chosen.map(pic).join("") || `<span class="muted small">${empty}</span>`}</div></div>
    ${!p.description && p.chosen.length ? `<p class="gold small">The chosen pictures changed: redo from "describe" to rewrite the place from them.</p>` : ""}
    ${fold(`All ${p.photos.length} pictures found <span class="muted">(click one to add it to the chosen ones or take it out)</span>`,
      `<div class="muted small">searched: ${p.searches.map((s: string) => `“${esc(s)}”`).join(", ")}</div>
      <div class="grid">${p.photos.map((ph: any) => `<div class="cell">${pic(ph)}<span>${esc(ph.seen || ph.shows || "")}</span>
        <a href="${esc(ph.page)}" target="_blank" class="small">source</a></div>`).join("")}</div>`, `all-${p.dir}`)}
    ${p.description ? fold("What the builder was told about the place", `<p>${esc(p.description.description)}</p>
      <ul class="facts">${p.description.facts.map((f: any) => `<li>${esc(f.fact)} <span class="muted">(${esc(f.source)})</span></li>`).join("")}</ul>`, `desc-${p.dir}`) : ""}
  </div>`;
}

function logHTML(): string {
  return `<section>${fold("Log", `<pre class="log">${esc(data.log.join("\n")) || "Nothing run yet."}</pre>`, "log")}</section>`;
}

// ---------------------------------------------------------------- a moment

function momentPage(m: any): string {
  const mo = m.moment;
  const r = m.report?.summary ? m.report : null;
  return `
    <a class="crumb" data-back>‹ ${esc(data.extract?.episode_title || data.case.title)}</a>
    <section class="top">
      <h2>${esc(mo.title)}</h2>
      <div class="when">${esc(mo.player)} is the player · with ${esc(mo.others.join(", "))}</div>
      ${r ? `<p class="headline">${headline(r, mo.others.join(", "))}</p>
        <div class="verdict-line"><span class="verdict ${r.ok ? "pos" : "neg"}" title="OK means: at least 2 in 3 tries are believable and in character, and at least half the changed setups led where they aimed">${r.ok ? "OK" : "NOT OK"}</span> <span class="muted">${summaryLine(r)}</span></div>
        ${fold("How to read this page", HOWTO, "howto")}` : ""}
      ${runBar(mo.id)}
    </section>
    ${m.insights ? insightsHTML(m.insights, m.validate) : ""}
    ${r ? landedHTML(m, r) : stepsHTML(m)}
    ${r?.beats?.length ? beatsHTML(r, mo.player) : ""}
    ${r ? failuresHTML(r) : ""}
    <section class="folds">
      ${fold("The moment: what the builder was told, and the script", momentHTML(mo), "moment")}
      ${m.branches ? fold(`Known reactions (${m.branches.reactions.length}) and the variants aimed at them`, branchesHTML(m), "branches") : ""}
      ${m.people && Object.keys(m.people).length ? fold("The scene the builder made: map and people", sceneHTML(m), "scene") : ""}
      ${m.identity && Object.keys(m.identity).length ? fold("What each variant changed", identityHTML(m), "identity") : ""}
      ${m.coverage ? fold(`Where each fact about the people went ${coverageCounts(m.coverage.facts)}`, coverageHTML(m.coverage.facts), "coverage") : ""}
      ${(m.setups ?? []).some((s: any) => s.builder) ? fold("The builder's conversations", buildersHTML(m), "builders") : ""}
    </section>
    ${logHTML()}`;
}

const HOWTO = `<ul>
  <li><b>A try</b> is one play-through: the game plays the other person while the player says the real person's lines, word for word.</li>
  <li><b>Setups</b> (rows): “As it really was” is the real night. Each other row changes the other person's situation a little (their day, their mood, what they know), never who they are. Each one aims at a reaction the show filmed.</li>
  <li><b>Reactions</b> (columns): the ways the person reacted in the show. <span class="real">REAL</span> is what really happened; the others are how the actors played it in Nathan's rehearsals. <span class="new">NEW</span> is a reaction the game came up with that the show never filmed. That's fine if it's believable.</li>
  <li><b>Dots</b>: one per try, under the reaction it looked most like. A boxed cell is the reaction that row was aiming for.</li>
  <li><b>Believable</b>: could a real person in that situation have reacted like this? Scored 1 to 5 by Claude; 3 or more passes.</li>
  <li><b>In character</b>: did it still sound like this person (how they talk, what they care about)?</li>
  <li><b>Landed where aimed</b>: how many of a row's tries reached the reaction it aimed at.</li>
  <li><b>Beat by beat</b>: each show reaction split into its moves (“asks if it's true”, “plays it down”). A try <b>crosses</b> a reaction if it makes one of those moves in the same tone (warm, neutral, confused, hostile), at about the same point in the conversation (within one of the player's lines), even if it ends somewhere else. Matches can be the same words, the same meaning, or the same move in different words. Each try is judged twice, and a move only counts if both passes find it. Inside a try's conversation, a line that matches a show line is marked with ↔.</li>
  <li><b>Numbers disagree</b>: the words fit a reaction, but the game's numbers (mood, opinion of the player, whether they left) don't. For example, she sounds betrayed but her opinion of him didn't move.</li>
</ul>`;

function fold(title: string, body: string, key = ""): string {
  return `<details ${key ? `data-key="${esc(key)}"` : ""}><summary>${title}</summary><div class="fb">${body}</div></details>`;
}

function stepsHTML(m: any): string {
  const have: [string, boolean][] = [
    ["base setup built", !!m.setups?.[0]?.built],
    ["known reactions", !!m.branches],
    ["variants built", !!m.setups && m.setups.length > 1 && m.setups.slice(1).every((s: any) => s.built)],
    ["reviewed", !!m.identity],
    ["played", !!m.runs],
    ["judged", !!m.runs?.every((r: any) => r.judge)],
  ];
  return `<section><h3>Progress</h3><div class="steps">${have.map(([t, ok]) => `<span class="${ok ? "pos" : "muted"}">${ok ? "✓" : "○"} ${t}</span>`).join("")}</div></section>`;
}

// the main result: one row per setup, one column per known reaction, a dot per run
function landedHTML(m: any, r: any): string {
  const news: string[] = r.summary.new;
  const cols = [...r.reactions.map((x: any) => ({ id: x.id, label: x.label, real: x.source === "real", isNew: false })),
    ...news.map((n) => ({ id: n, label: n.slice(5), real: false, isNew: true }))];
  const head = `<tr><th>Setup</th>${cols.map((c) => `<th class="${c.real ? "realcol" : ""}" title="${esc(c.label)}">${c.real ? "<span class='real'>REAL</span><br>" : c.isNew ? "<span class='new'>NEW</span><br>" : ""}${esc(c.isNew ? newName(c.label) : c.label)}</th>`).join("")}<th title="How many of this row's tries reached the reaction it aimed at">Landed where aimed</th></tr>`;
  const rows = r.setups.map((s: any) => `<tr class="srow ${s.id === setupOpen ? "on" : ""}" data-setup="${s.id}" title="${esc(s.change || "The moment as it really was")}">
      <td class="sname"><b>${esc(setupName(s))}</b>${s.aims_at ? `<div class="muted small">aims at: ${esc(reactionName(r, s.aims_at))}</div>` : `<div class="muted small">the real night</div>`}</td>
      ${cols.map((c) => { const n = s.landed.filter((l: string) => l === c.id).length;
        return `<td class="${c.real ? "realcol" : ""} ${c.id === s.aims_at ? "aim" : ""}">${n ? `<span class="dots">${"●".repeat(n)}</span>` : "<span class='muted'>·</span>"}</td>`; }).join("")}
      <td>${s.steered === null ? "<span class='muted'>–</span>" : `<span class="${s.steered ? "pos" : "neg"}">${s.hits}/${s.runs}</span>`}</td></tr>`).join("");
  const open = r.setups.find((s: any) => s.id === setupOpen);
  return `<section><h3>Where the tries landed</h3>
    <p class="muted small">Each dot is one try, under the reaction it looked most like. A boxed cell is what that row was aiming for. Click a row to read its tries.</p>
    <div class="scroll"><table class="landed">${head}${rows}</table></div>
    ${open ? runsHTML(m, open) : ""}</section>`;
}

const STRENGTH: Record<string, string> = { same_words: "same words", same_meaning: "same meaning", same_move: "same move" };

// each known reaction as its beats in order: how many tries hit each beat, inside the window
function beatsHTML(r: any, player: string): string {
  const name = (id: string) => setupName(r.setups.find((st: any) => st.id === id) ?? { id });
  const rows = r.beats.map((x: any) => {
    const tag = x.source === "real" ? "<span class='real'>REAL</span> " : "";
    const strip = x.beats.map((b: any) => `<span class="bt ${b.hits ? "hit" : ""}" title="${esc(b.what)}">${b.hits || "·"}</span>`).join("");
    const deepest = Math.max(0, ...x.followed);
    const body = x.beats.map((b: any) => {
      const hit = b.found.filter((f: any) => f.hit);
      const near = b.found.filter((f: any) => !f.hit);
      const row = (f: any) => `<tr><td>${esc(f.line.who)}: “${esc(f.line.text)}”</td>
        <td class="muted">${esc(name(f.setup))}, try ${f.run + 1}, after line ${f.step}</td>
        <td><span class="chip">${esc(STRENGTH[f.strength] ?? f.strength)}</span>${f.tone ? ` ${esc(f.tone)}` : ""}${f.hit ? "" : `<div class="muted small">${esc(why({ ...f, in_window: f.in_window, tone_ok: f.tone_ok }, b))}</div>`}</td></tr>`;
      return `<div class="beat"><div><b>${esc(b.id.replace(/^.*_/, ""))}. ${esc(b.what)}</b>
        <span class="${hit.length ? "pos" : "muted"}"> · ${hit.length} of ${x.tries} tries</span></div>
        <table class="pairs"><tr><th>In the show</th><th>Our line</th><th>Where</th><th>Match</th></tr>
          ${hit.length ? hit.map((f: any, i: number) => `<tr>${i === 0 ? `<td rowspan="${hit.length}" class="show">${b.words ? `“${esc(b.words)}”` : `<i>${esc(b.what)}</i>`}<div class="muted small">${esc(b.tone ?? "")}, after ${esc(player)}'s line ${esc(b.after_step)}</div></td>` : ""}${row(f).slice(4)}`).join("")
            : `<tr><td class="show">${b.words ? `“${esc(b.words)}”` : `<i>${esc(b.what)}</i>`}<div class="muted small">${esc(b.tone ?? "")}, after ${esc(player)}'s line ${esc(b.after_step)}</div></td><td colspan="3" class="muted">no try made this move</td></tr>`}
        </table>
        ${near.length ? fold(`${near.length} close but not counted (wrong time, wrong tone, or the passes disagree)`, `<table class="pairs">${near.map(row).join("")}</table>`) : ""}</div>`;
    }).join("");
    return `<details data-key="beats-${esc(x.reaction)}"><summary>${tag}<b>${esc(x.label)}</b>
      <span class="${x.crossed ? "pos" : "neg"}">crossed in ${x.crossed} of ${x.tries} tries</span>${deepest ? `<span class="muted">, followed in order for up to ${deepest} of ${x.beats.length} beats</span>` : ""}
      <span class="strip">${strip}</span></summary><div class="fb">${body}</div></details>`;
  }).join("");
  return `<section><h3>Beat by beat</h3>
    <p class="muted small">Each reaction from the show, split into its moves in order. A number is how many tries made that move,
    in the same tone, within ${r.window} of ${esc(player)}'s lines of when it came in the show, even if the try ended up somewhere else.
    Open a reaction to see each of our lines next to the show's line it matches.</p>
    ${agreeHTML(r.summary.agreement)}
    <div class="beats">${rows}</div></section>`;
}

// line number (1-based) -> the show beats that line was matched with
function lineMatches(m: any, r: any): Map<number, any[]> {
  const out = new Map<number, any[]>();
  for (const row of m.report?.beats ?? []) {
    const hits = r.beats?.[row.reaction]?.hits ?? [];
    row.beats.forEach((b: any, i: number) => {
      const h = hits[i];
      if (!h || h.strength === "none" || !h.line) return;
      out.set(h.line, [...(out.get(h.line) ?? []), { row, b, h }]);
    });
  }
  return out;
}

function why(h: any, b: any): string {
  if (h.hit) return "";
  const r: string[] = [];
  if (h.in_window === false) r.push(`wrong time: after line ${h.step}, the show's after line ${b.after_step}`);
  if (h.tone_ok === false) r.push(`wrong tone: ${h.tone}, the show's was ${b.tone}`);
  if (!r.length && h.passes_agree === false) r.push("the two judging passes disagree");
  return r.join("; ");
}

function matchTag(x: any): string {
  const { row, b, h } = x;
  return `<div class="mt ${h.hit ? "hit" : "miss"}">↔ ${row.source === "real" ? "<span class='real'>REAL</span> " : ""}${esc(row.label)}: <b>${esc(b.what)}</b>${b.words ? ` “${esc(b.words)}”` : ""}
    <span class="muted">· ${esc(STRENGTH[h.strength] ?? h.strength)}${h.tone ? `, ${esc(h.tone)}` : ""}${h.hit ? "" : ` · doesn't count: ${esc(why(h, b))}`}</span></div>`;
}

// what the runs say about the game, and what to change: each proposal folded, its title visible
function insightsHTML(x: any, val: any): string {
  const ev = (e: any) => `<li>${e.setup ? `<span class="muted">${esc(e.setup === "base" ? "as it really was" : e.setup)}${e.run ? `, try ${e.run}` : ""}:</span> ` : ""}“${esc(e.quote)}”</li>`;
  const tested = (n: number) => {
    const v = Object.values(val?.[n] ?? {}) as any[];
    if (!v.length) return "";
    const ok = v.filter((e) => e.tries.length && e.showed * 2 >= e.tries.length).length;
    return ` <span class="${ok ? "pos" : "neg"} small">showed up in ${ok} of ${v.length} other situations</span>`;
  };
  const items = x.insights.map((i: any, n: number) => `<details data-key="insight-${n}"><summary>
      <b>${n + 1}. ${esc(i.title)}</b>${tested(n)} <span class="chip">${esc(i.where)}</span> <span class="muted small">${esc(i.confidence)} confidence</span></summary>
    <div class="fb insight">
      <p><b>What we saw:</b> ${esc(i.seen)}</p>
      <p><b>Likely cause:</b> ${esc(i.cause)}</p>
      <p><b>Change to try:</b> ${esc(i.change)}</p>
      <p><b>On this moment:</b> ${esc(i.change_example)}</p>
      <p><b>Why it's general:</b> ${esc(i.why_general)}</p>
      ${i.other_examples.length ? `<p><b>Where else it would show up</b>, built and played in our game to check:</p>
        ${i.other_examples.map((o: any, k: number) => exampleHTML(o, val?.[n]?.[k])).join("")}` : ""}
      <p><b>How we'd know it worked:</b> ${esc(i.check)}</p>
      ${fold(`Evidence (${i.evidence.length})`, `<ul class="small">${i.evidence.map(ev).join("")}</ul>`)}
    </div></details>`).join("");
  return `<section class="insights"><h3>What this says about the game</h3>
    <p class="headline">${esc(x.headline)}</p>
    <p class="muted small">Written by Claude from the results below. Each is a proposal for a person to review, not a decision.</p>
    ${items}</section>`;
}

// one other situation: what it is, and, once validated, whether the problem showed up in our game
function exampleHTML(o: any, v: any): string {
  if (typeof o === "string") return `<div class="ex">${esc(o)}</div>`;  // insights written before examples were built
  const res = !v ? `<span class="muted">not tested yet</span>`
    : !v.built ? `<span class="neg">the build failed</span>`
    : `<span class="${v.showed * 2 >= v.tries.length ? "pos" : "neg"}">the problem showed up in ${v.showed} of ${v.tries.length} tries</span>`;
  const tries = v?.tries?.map((t: any, k: number) => fold(`Try ${k + 1}: ${t.showed ? "showed up" : "didn't show up"} · ${esc(t.how)}`,
    `<ul class="small">${t.quotes.map((q: string) => `<li>“${esc(q)}”</li>`).join("")}</ul>
     <div class="lines">${t.lines.map((l: any) => l.kind === "event" ? `<div class="ev">${esc(l.text)}</div>`
       : `<div class="${l.player ? "you" : ""}"><b>${esc(l.who)}</b> ${l.kind === "action" ? `<i>${esc(l.text)}</i>` : esc(l.text)}</div>`).join("")}</div>`)).join("") ?? "";
  return `<div class="ex"><b>${esc(o.title)}</b> · ${res}
    <div class="muted small">${esc(o.problem)}</div>
    ${fold("The scene and the lines", `<p class="small">${esc(o.situation)}</p><ol class="small">${o.script.map((t: string) => `<li>${esc(o.player)}: “${esc(t)}”</li>`).join("")}</ol>
      <p class="small"><b>Signs:</b> ${o.signs.map(esc).join("; ")}</p>`)}
    ${tries}</div>`;
}

function agreeHTML(a: any): string {
  if (!a?.tries) return "";
  return `<p class="small">Each try was judged twice, separately. The two passes gave the same closest reaction for
    <b>${a.closest_same} of ${a.tries}</b> tries, believability differed by <b>${a.believable_gap}</b> on average, and they agreed on
    <b>${a.beats_same} of ${a.beats}</b> beat matches. A beat only counts when both passes find it.</p>`;
}

function runsHTML(m: any, s: any): string {
  const runs = (m.runs ?? []).filter((r: any) => r.setup === s.id);
  return `<div class="setup-open">
    ${s.change ? `<p><b>What the builder was asked to change:</b> ${esc(s.change)}</p>` : `<p class="muted">The night as it really was, nothing changed.</p>`}
    ${runs.map((r: any) => {
      const j = r.judge ?? {};
      const bad = (r.fits ?? []).filter((f: any) => !f.ok);
      return `<details class="run"><summary>
        <b>Try ${r.run + 1}</b> <span class="chip">${esc(j.closest ? reactionName(m.report, j.closest, j.new_label) : "not judged")}</span>
        <span class="${j.believable >= 3 ? "pos" : "neg"}">believable ${j.believable ?? "?"}/5</span>
        ${j.in_character === false ? `<span class="neg">out of character</span>` : ""}
        ${bad.length ? `<span class="gold" title="The words fit this reaction, but the game's numbers (mood, opinion, whether they left) don't">numbers disagree</span>` : ""}
        <div class="muted small">${esc(j.note ?? "")}</div></summary>
        <div class="lines">${(() => { const mm = lineMatches(m, r); return r.lines.map((l: any, i: number) => (l.kind === "event" ? `<div class="ev">${esc(l.text)}</div>`
          : `<div class="${l.player ? "you" : ""}"><b>${esc(l.who)}</b> ${l.kind === "action" ? `<i>${esc(l.text)}</i>` : esc(l.text)}</div>`)
          + (mm.get(i + 1) ?? []).map(matchTag).join("")).join(""); })()}</div>
        <div class="ends">${Object.entries(r.end).map(([name, e]: [string, any]) => { const st = r.start[name];
          return `<div><b>${esc(name)}</b> mood ${sign(e.mood - st.mood)} · ${Object.entries(e.opinion).map(([o, v]: [string, any]) => `opinion of ${esc(o)} ${sign(v - st.opinion[o])}`).join(", ")} · ${esc(e.status)}</div>`; }).join("")}</div>
        ${j.believable_why ? `<p class="small"><b>Believable:</b> ${esc(j.believable_why)}</p><p class="small"><b>In character:</b> ${esc(j.character_note)}</p>` : ""}
        ${bad.length ? `<p class="small gold">For “${esc(j.closest)}” we'd expect ${bad.map((f: any) => `${esc(f.kind.replace("_", " "))} ${f.range ? `${f.range[0]} to ${f.range[1]}` : ""} (got ${esc(f.value)})`).join("; ")}.</p>` : ""}
      </details>`;
    }).join("")}</div>`;
}

function sign(v: number): string {
  return v > 0 ? `<span class="pos">+${v}</span>` : v < 0 ? `<span class="neg">${v}</span>` : "0";
}

function failuresHTML(r: any): string {
  const f = r.failures;
  const items: string[] = [];
  const name = (id: string) => setupName(r.setups.find((st: any) => st.id === id) ?? { id });
  const run = (x: any) => `${esc(name(x.setup))}, try ${x.run + 1}`;
  for (const x of f.not_believable) items.push(`<li><b>Not believable</b> (${run(x)}, ${x.score}/5): ${esc(x.why)}</li>`);
  for (const x of f.out_of_character) items.push(`<li><b>Out of character</b> (${run(x)}): ${esc(x.why)}</li>`);
  for (const id of f.didnt_steer) { const st = r.setups.find((x: any) => x.id === id);
    items.push(`<li><b>Didn't land where aimed</b>: “${esc(name(id))}” was meant to lead to “${esc(reactionName(r, st?.aims_at ?? ""))}”, but its tries mostly went elsewhere.</li>`); }
  for (const x of f.identity_changed) items.push(`<li><b>Changed who they are</b> (${esc(name(x.setup))}): the builder changed ${esc(x.person)}'s ${esc(x.field)}, not just their situation.</li>`);
  for (const x of f.words_and_numbers) items.push(`<li><b>Words and numbers disagree</b> (${run(x)}): reads as “${esc(reactionName(r, x.closest))}”, but ${x.checks.map((c: any) => `${esc(c.kind.replace("_", " "))} was ${esc(c.value)}${c.range ? ` (expected ${c.range[0]} to ${c.range[1]})` : ""}`).join(", ")}.</li>`);
  if (!items.length) return `<section><h3>What went wrong</h3><p class="pos">Nothing.</p></section>`;
  const rest = items.slice(4);
  return `<section><h3>What went wrong <span class="muted">${items.length}</span></h3><ul class="fails">${items.slice(0, 4).join("")}</ul>
    ${rest.length ? fold(`${rest.length} more`, `<ul class="fails">${rest.join("")}</ul>`, "fails") : ""}</section>`;
}

function lines(ref: string): string {
  return ref ? ` <a class="ref" data-lines="${esc(ref)}" title="show these transcript lines">lines ${esc(ref)}</a>` : "";
}

function momentHTML(mo: any): string {
  return `<div class="two">
    <div><b>Before</b> <span class="muted small">as ${esc(mo.player)} would tell it${lines(mo.before_lines)}</span><p class="pre">${esc(mo.before)}</p></div>
    <div><b>The script</b> <span class="muted small">${esc(mo.player)}'s real actions. Starts: ${esc(mo.start)}</span>
      <ol class="script">${mo.script.map((s: any) => `<li class="${s.kind}">${s.kind === "say" ? `“${esc(s.text)}”` : s.kind === "wait" ? `<i>waits ${s.minutes} min</i>` : `<i>${esc(s.text)}</i>`}${lines(s.lines)}</li>`).join("")}</ol></div>
  </div>`;
}

function branchesHTML(m: any): string {
  const b = m.branches;
  const counts: Record<string, number> = {};
  for (const x of m.report?.reactions ?? []) counts[x.id] = x.count;
  return `<div class="reactions">${b.reactions.map((x: any) => `<div class="box ${x.source === "real" ? "real" : ""}">
      <b>${x.source === "real" ? "<span class='real'>REAL</span> " : "<span class='muted'>rehearsal</span> "}${esc(x.label)}</b>
      <span class="muted small">${esc(x.id)}${lines(x.lines)}${x.id in counts ? ` · reached by ${counts[x.id]} runs` : ""}</span>
      <p>${esc(x.description)}</p>
      ${fold("Signs and number ranges", `<ul>${x.signs.map((s: string) => `<li>${esc(s)}</li>`).join("")}</ul>
        <ul class="small">${x.checks.map((c: any) => `<li>${esc(c.kind.replace("_", " "))} ${esc(c.who)}${c.kind.endsWith("change") ? `: ${c.min} to ${c.max}` : ""}</li>`).join("")}</ul>`)}
    </div>`).join("")}</div>
    <h4>Variants</h4><ul>${b.variants.map((v: any) => `<li><b>${esc(v.id)}</b> → ${esc(v.aims_at)}: “${esc(v.change)}” <span class="muted">${esc(v.why)}</span></li>`).join("")}</ul>`;
}

function sceneHTML(m: any): string {
  const mr = m.map_review;
  const people = Object.values(m.people).map((c: any) => {
    const cast = m.map?.cast?.find((x: any) => x.name === c.name);
    const fields = ["role", "about", "voice", "sayings", "when_upset", "unsaid", "lets_go", "habits", "today", "relationships", "traits", "private"]
      .map((k) => [k, c[k]]).filter(([, v]) => v && (!Array.isArray(v) || v.length))
      .map(([k, v]) => `<div class="f"><span>${k}</span>${esc(Array.isArray(v) ? v.join(" · ") : v)}</div>`).join("");
    return `<details class="person"><summary>${cast ? `<img class="av" src="${faceURL(cast.looks, cast.color)}" />` : ""}<b>${esc(c.name)}</b> <span class="muted">${esc(c.role ?? "")}${c.is_player ? " · the player" : ""}</span></summary>${fields}</details>`;
  }).join("");
  return `<div class="two">
    <div><canvas class="map"></canvas>
      ${mr ? `<p>Against the chosen pictures: <b>${mr.score}/5</b></p>${list("Differences", mr.differences, "neg")}${list("In the pictures, but the map can't show it", mr.cant_show, "gold")}
        ${fold("What matches", `<ul>${mr.matches.map((x: string) => `<li>${esc(x)}</li>`).join("")}</ul>`)}` : ""}</div>
    <div class="people">${people}</div></div>`;
}

function identityHTML(m: any): string {
  return Object.entries(m.identity).map(([vid, d]: [string, any]) => `<div class="var"><b>${esc(vid)}</b>
    ${d.identity.length ? `<span class="neg">changed who they are: ${d.identity.map((c: any) => `${esc(c.person)}'s ${esc(c.field)}`).join(", ")}</span>` : `<span class="pos">only their situation</span>`}
    ${fold(`${d.situation.length + d.identity.length} changes`, `<table class="diff">${[...d.identity, ...d.situation].map((c: any) =>
      `<tr><td>${esc(c.person)}.${esc(c.field)}</td><td class="muted">${esc(JSON.stringify(c.before))}</td><td>${esc(JSON.stringify(c.after))}</td></tr>`).join("")}</table>`)}</div>`).join("");
}

const COV: Record<string, string> = { no_field: "no field for it", wrong: "wrong", left_out: "left out", in_field: "in a field" };
const COV_ORDER = ["no_field", "wrong", "left_out", "in_field"];

function coverageCounts(facts: any[]): string {
  return `<span class="muted">(${COV_ORDER.map((s) => `${facts.filter((f) => f.status === s).length} ${COV[s]}`).join(" · ")})</span>`;
}

function coverageHTML(facts: any[]): string {
  return `<table class="cov">${[...facts].sort((a, b) => COV_ORDER.indexOf(a.status) - COV_ORDER.indexOf(b.status)).map((f) =>
    `<tr><td>${esc(f.fact)}</td><td><span class="chip ${f.status}">${COV[f.status]}</span> ${esc(f.field)}</td><td class="muted">${esc(f.note)}</td></tr>`).join("")}</table>`;
}

function buildersHTML(m: any): string {
  return m.setups.filter((s: any) => s.builder).map((s: any) => fold(`${esc(s.id === "base" ? "Base setup" : s.id)} · ${s.builder.chat.length} messages, ${s.builder.steps.length} edits`,
    `<div class="chat">${s.builder.chat.map((c: any) => `<div><b>${c.who === "you" ? "replay" : "builder"}</b> ${esc(c.text)}</div>`).join("")}</div>`)).join("");
}

function list(title: string, items: string[], cls = ""): string {
  return items?.length ? `<h4 class="${cls}">${title}</h4><ul>${items.map((i) => `<li>${esc(i)}</li>`).join("")}</ul>` : "";
}

// ---------------------------------------------------------------- events

function wire(m: any) {
  for (const b of document.querySelectorAll<HTMLElement>(".mrow")) b.onclick = () => go(caseId, b.dataset.moment!);
  document.querySelector<HTMLElement>("[data-back]")?.addEventListener("click", () => go(caseId));
  for (const row of document.querySelectorAll<HTMLElement>(".srow")) row.onclick = () => {
    setupOpen = setupOpen === row.dataset.setup ? "" : row.dataset.setup!;
    $("rpCase").innerHTML = momentPage(m);
    wire(m);
  };
  for (const a of document.querySelectorAll<HTMLElement>("[data-lines]")) a.onclick = () => showLines(a.dataset.lines!);
  for (const b of document.querySelectorAll<HTMLButtonElement>(".pic")) b.onclick = async () => {
    await post(`/cases/${caseId}/chosen`, { dir: b.dataset.dir, file: b.dataset.file, chosen: b.dataset.chosen !== "1" });
    refresh();
  };
  const run = (body: object, moment: string) => {
    const runs = Number(($("rpRuns") as HTMLInputElement | null)?.value || 3);
    post(`/cases/${caseId}/run`, { ...body, runs, moment }).then(() => setTimeout(refresh, 800));
  };
  $("rpRun")?.addEventListener("click", (e) => run({}, (e.target as HTMLElement).dataset.moment!));
  $("rpRedo")?.addEventListener("click", (e) => run({ start: ($("rpFrom") as HTMLSelectElement).value }, (e.target as HTMLElement).dataset.moment!));
  // a <canvas> inside a closed <details> has no size: draw the map when its fold opens
  for (const c of document.querySelectorAll<HTMLCanvasElement>("canvas.map")) {
    const draw = () => { if (m?.map && !m.map.error && c.clientWidth) drawPreview(c, m.map as MapPreview, m.map.cast as CastMember[]); };
    c.closest("details")?.addEventListener("toggle", draw);
    draw();
  }
  const log = document.querySelector(".log");
  if (log) log.scrollTop = log.scrollHeight;
}

async function showLines(ref: string) {
  const t = await get(`/transcript/${caseId}`);
  const want = new Set<number>();
  for (const part of ref.split(/[,;]\s*/)) {
    const [a, b] = part.split("-").map((x) => parseInt(x));
    if (!isNaN(a)) for (let i = a; i <= (isNaN(b) ? a : b); i++) want.add(i);
  }
  const box = $("rpLines");
  box.querySelector(".panel")!.innerHTML = `<h3>Transcript, lines ${esc(ref)} <button class="small" id="rpClose">Close</button></h3>
    <div class="tl">${t.lines.map((l: string, i: number) => want.has(i + 1) ? `<div><span class="n">${i + 1}</span>${esc(l)}</div>` : "").join("")}</div>`;
  box.hidden = false;
  $("rpClose").onclick = () => (box.hidden = true);
  box.onclick = (e) => { if (e.target === box) box.hidden = true; };
}

refresh();
