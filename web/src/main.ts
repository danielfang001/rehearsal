import { loadCatalog } from "./catalog";
import * as music from "./music";
import * as sfx from "./sfx";
import { CharactersTab } from "./characters";
import { ObjectsTab } from "./objects";
import { openRemember } from "./remember";
import Phaser from "phaser";
import "./style.css";
import { Builder } from "./builder";
import { drawPreview } from "./preview";
import { faceSVG } from "./face";
import { api, type ActionPlan, type PlanStep, type Character, type Clip, type LogLine, type MenuItem, type Payload, type PlayerAction, type ScenarioInfo, type Tile, type World } from "./api";
import { DPR, RoomScene } from "./room";
import { renderTimeline } from "./timeline";

// A deployed copy has logins (backend/src/rehearsal/gate.py): when the login runs out, /api answers 401.
const _fetch = window.fetch.bind(window);
window.fetch = async (...args: Parameters<typeof fetch>) => {
  const res = await _fetch(...args);
  if (res.status === 401 && String(args[0]).startsWith("/api/")) location.href = "/login";
  return res;
};
// the pause menu's Log out, only when logged in
_fetch("/account").then(r => r.ok ? r.json() : null).then((a: { name: string } | null) => {
  const b = document.querySelector<HTMLButtonElement>("#pzLogout");
  if (!a || !b) return;
  b.hidden = false;
  b.textContent = `Log out (${a.name})`;
  b.onclick = () => { location.href = "/logout"; };
}).catch(() => {});

const $ = <T extends HTMLElement>(id: string) => document.getElementById(id) as T;

let state: Payload;
let selected = "";
let busy = false;
let mode: "say" | "do" = "say";
let pending: ActionPlan | null = null; // a planned "Do" action waiting for you to confirm
const dismissed = new Set<string>(); // event cards closed by the user
let openClip = ""; // the clip shown in the clip card
// playback: this turn's lines appear one by one; until then the log hides them
let revealed = Infinity; // how many log lines are visible
let lastShown: LogLine | null = null; // the newest line played so far
let playing = false;
let moodCue: "moodUp" | "moodDown" | null = null; // someone's mood moved this turn: played when the lines finish
const MOOD_STEP = 5; // smaller moves happen most turns and would make the sound meaningless

const scene = new RoomScene();
scene.onSelect = (id) => select(id, false);
let inGame = false; // playing a scenario (not the start screen or the builder): its music plays
let building = false; // the builder is open: the map shows its draft, and clicks don't play the game
scene.onWalk = (tile: Tile) => !building && act({ walk_to: tile }, "Walking…");
scene.onMenu = (tile, x, y) => !building && openMenu(tile, x, y);
// several floors: a button per floor, top floor first, with how many people are on it (Page Up / Page Down too)
scene.onFloors = () => {
  const bar = $("floorBar");
  const floors = scene.floors();
  bar.hidden = floors.length === 0;
  bar.innerHTML = floors.map((f) => `<button data-floor="${f.name}" class="${f.name === scene.viewFloor ? "on" : ""}"
    title="Show ${f.name || "the ground floor"}">${f.name || "ground floor"}<span class="count">${f.people || ""}</span></button>`).join("");
  bar.querySelectorAll<HTMLButtonElement>("button").forEach((b) => (b.onclick = () => scene.showFloor(b.dataset.floor ?? "")));
};
window.addEventListener("keydown", (e) => {
  if ((e.key !== "PageUp" && e.key !== "PageDown") || (e.target as HTMLElement).closest("input, textarea")) return;
  const floors = scene.floors();
  const i = floors.findIndex((f) => f.name === scene.viewFloor);
  const next = floors[i + (e.key === "PageUp" ? -1 : 1)]; // top floor first
  if (next) { scene.showFloor(next.name); e.preventDefault(); }
});
scene.onLineShown = (line) => {
  revealed = Math.max(revealed, state.world.log.indexOf(line) + 1);
  if (line.clip) lastShown = line;
  renderLog(state.world);
};
scene.onPlaybackDone = (ended) => {
  // the lines played out: a mood sound if someone's mood moved, otherwise a chime that it's your turn
  if (ended && playing) sfx.play(moodCue ?? "yourTurn");
  moodCue = null;
  playing = false;
  revealed = Infinity;
  $("interrupt").hidden = true;
  renderLog(state.world);
};
if (import.meta.env.DEV) (window as unknown as { scene: RoomScene }).scene = scene; // for test scripts

function select(id: string, focus: boolean) {
  if (id !== selected) sfx.play("select");
  selected = id;
  scene.select(id);
  if (focus) scene.focus(id);
  renderPeople();
  renderInspector();
}

async function boot() {
  await loadCatalog();
  state = await api.state();
  // Draw at the screen's real pixel density, then shrink with CSS, so it's sharp on Retina.
  const game = new Phaser.Game({
    type: Phaser.AUTO,
    parent: "game",
    width: window.innerWidth * DPR,
    height: window.innerHeight * DPR,
    backgroundColor: "#2a2c22",
    scale: { mode: Phaser.Scale.NONE, zoom: 1 / DPR },
    scene,
  });
  window.addEventListener("resize", () => {
    game.scale.resize(window.innerWidth * DPR, window.innerHeight * DPR);
    game.scale.setZoom(1 / DPR);
  });
  scene.onReady = () => {
    selected = state.world.characters.find((c) => !c.is_player)?.id ?? "";
    scene.select(selected);
    apply(state, -1);
  };
}

// Draw a new state. Lines from the current turn play as speech bubbles if the turn is new.
function apply(p: Payload, prevTurn: number) {
  const before = new Map(state?.world.characters.map((c) => [c.id, c.mood_now]));
  state = p;
  const w = p.world;
  const fresh = w.log.filter((l) => l.turn > prevTurn && l.turn === w.turn);
  // the biggest mood move this turn, if it's big enough to notice
  let biggest = 0;
  if (prevTurn >= 0) for (const c of w.characters) {
    const d = c.is_player ? 0 : c.mood_now - (before.get(c.id) ?? c.mood_now);
    if (Math.abs(d) > Math.abs(biggest)) biggest = d;
  }
  moodCue = biggest >= MOOD_STEP ? "moodUp" : biggest <= -MOOD_STEP ? "moodDown" : null;
  if (fresh.some((l) => l.kind === "event")) sfx.play("notify");
  revealed = fresh.length ? w.log.length - fresh.length : Infinity;
  lastShown = null;
  playing = fresh.length > 0;
  // you can interrupt a scene you're in while its lines play
  $("interrupt").hidden = !fresh.some((l) => liveClip(w, l.clip));
  scene.render(w, fresh);
  if (inGame) music.forWorld(w);
  $("title").textContent = w.title;
  $("goal").textContent = w.player_goal;
  $("mode").textContent = { claude: "Claude API", "claude-code": "Claude", mock: "Offline mode" }[p.reactor] ?? p.reactor;
  $("mode").className = `badge ${p.reactor === "mock" ? "mock" : "claude"}`;
  $("notice").textContent = p.notice;
  $("clock").textContent = w.time;
  $("turn").textContent = `turn ${w.turn}`;
  renderSuggestion(w);
  renderPeople();
  renderLog(w);
  renderTimelinePanel();
  renderClipCard();
  renderLetters(w);
  renderInspector();
  $("pause").hidden = !w.pause_reason || w.turn === 0;
  $("pause").textContent = `⏸ ${w.pause_reason}`;
}

/** A clip from this turn that you're in, written line by line: you can break into it as it plays. */
function liveClip(w: World, id: string): Clip | undefined {
  const player = w.characters.find((c) => c.is_player)!.id;
  return w.clips.find((c) => c.id === id && c.turn === w.turn && c.beats.length > 0 && c.members.includes(player));
}

/** Stop the scene that's playing right after the last line you saw, and take over. */
function interrupt() {
  const w = state.world;
  const line = lastShown ?? w.log.find((l) => l.turn === w.turn && liveClip(w, l.clip));
  const clip = line && liveClip(w, line.clip);
  if (!line || !clip) return;
  const beat = clip.beats.find((b) => b.character === line.speaker && (b.says === line.text || b.action === line.text));
  // nothing seen yet: stop before the first line
  const at = lastShown && beat ? beat.at : Math.max(0, (clip.beats[0]?.at ?? 0) - 0.01);
  scene.stopPlayback();
  sfx.play("cancel");
  run(() => api.breakIn(clip.id, at), "Stopping the scene…");
}

async function run(fn: () => Promise<Payload>, label: string) {
  if (busy) return;
  busy = true;
  setBusy(true, label);
  const prev = state.world.turn;
  try {
    const p = await fn();
    apply(p, p.world.turn < prev ? -1 : prev);
  } catch (e) {
    $("notice").textContent = String(e);
    sfx.play("error");
  } finally {
    busy = false;
    setBusy(false);
  }
}

const act = (a: PlayerAction, label: string) => {
  if (playing) scene.stopPlayback(); // acting mid-scene: show the rest at once, then go
  return run(() => api.act({ ...a, detail: $<HTMLInputElement>("detail").checked, leak_check: $<HTMLInputElement>("leakCheck").checked }), label);
};
if (import.meta.env.DEV) (window as unknown as { act: typeof act }).act = act; // for test scripts: act as the page does, then play the turn

let refocus = false; // put the cursor back in the box afterwards only if you were typing

function setBusy(on: boolean, label = "") {
  if (on) refocus = document.activeElement === $("input");
  for (const id of ["say", "silent", "waitBtn", "input", "modeBtn"]) $<HTMLInputElement>(id).disabled = on;
  $("status").textContent = on ? label : "";
  scene.setThinking(on, state.world);
  if (!on && refocus) $("input").focus();
}

// ---------------------------------------------------------------- say / do

function setMode(m: "say" | "do") {
  mode = m;
  const b = $("modeBtn");
  b.textContent = m === "say" ? "Say" : "Do";
  b.className = `mode ${m}`;
  $<HTMLInputElement>("input").placeholder = m === "say" ? "Say something… (Enter)" : "Do something… e.g. close the door, bring Priya a coffee (Enter)";
  $("say").textContent = m === "say" ? "Send" : "Plan";
  clearPreview();
}

function renderSuggestion(w: World) {
  const b = $<HTMLButtonElement>("suggest");
  const left = w.pending_plan?.steps.length ?? 0;
  b.hidden = !w.suggestion && !left;
  $("editPlan").hidden = !!w.suggestion || !left;
  if (w.suggestion) b.innerHTML = `${esc(w.suggestion.label)} →<span class="key">Enter</span>`;
  else if (left) b.innerHTML = `Continue: ${esc(w.pending_plan!.summary)} (${left} step${left > 1 ? "s" : ""} left) →<span class="key">Enter</span>`;
}

const planMinutes = (p: ActionPlan) => p.steps.reduce((n, s) => n + s.minutes, 0);

/** Following a suggested move is a turn of its own: it takes time and others react to it. */
function followSuggestion() {
  const s = state.world.suggestion;
  if (s) return act({ follow_suggestion: true }, `${s.label}…`);
  const left = state.world.pending_plan;
  if (left) act({ continue_plan: true }, `You ${left.summary}…`);
}

function clearPreview() {
  pending = null;
  said.clear();
  reworded = false;
  $("preview").hidden = true;
}

async function submit() {
  const input = $<HTMLInputElement>("input");
  let text = input.value.trim();
  if (pending) return confirmPlan();
  if (!text) return followSuggestion();
  if (text.startsWith("*")) { setMode("do"); text = text.replace(/^\*+|\*+$/g, "").trim(); }
  if (mode === "say") {
    input.value = "";
    sfx.play("confirm");
    return act({ say: text }, "They're reacting…");
  }
  // Do: ask for a plan first, show it, and wait for you to confirm
  busy = true;
  setBusy(true, "Working out what that looks like…");
  try {
    showPreview(await api.plan(text));
  } catch (e) {
    $("notice").textContent = String(e);
  } finally {
    busy = false;
    setBusy(false);
  }
}

/** The steps left of an interrupted action, ready to change: remove steps, or rewrite them in words. */
function editLeftover() {
  const left = state.world.pending_plan;
  if (left) showPreview(structuredClone(left), true);
}

const said = new Set<number>(); // steps whose line box you opened (shown even while empty)
let reworded = false; // you changed a step's words: "Do it" plans again first
let pendingLeftover = false; // the preview shows the steps left of an interrupted action

function showPreview(p: ActionPlan, editing = false) {
  const el = $("preview");
  el.hidden = false;
  el.className = p.feasible ? "" : "bad";
  if (!p.feasible) {
    pending = null;
    el.innerHTML = `<div class="summary neg">Can't do that here</div><div>${esc(p.why_not)}</div>
      <div class="buttons"><button id="pvCancel" class="small">OK</button></div>`;
    $("pvCancel").onclick = () => { sfx.play("cancel"); clearPreview(); };
    sfx.play("error");
    return;
  }
  pending = p;
  pendingLeftover = editing;
  const m = planMinutes(p);
  const mins = m < 1 ? `${Math.round(m * 60)} sec` : `${m.toFixed(m % 1 ? 1 : 0)} min`;
  // each step's words are yours to change; where it goes and what it does then get worked out again
  const step = (s: PlanStep, i: number) => `<input class="stext" data-t="${i}" value="${esc(s.text)}" title="Change what you do in this step">`
    + `<span class="muted where">${esc([s.move_to ? placeName(s.move_to) : "", s.door ? `door ${s.door.split(":")[1]}` : ""].filter(Boolean).join(" · "))}</span>`;
  const x = (i: number) => (p.steps.length > 1 ? `<button class="small x" data-i="${i}" title="Remove this step">×</button>` : "");
  // a line said during the step: the planner's guess, yours to change (empty = say nothing)
  const open = (s: PlanStep, i: number) => !!s.say || said.has(i);
  const says = (s: PlanStep, i: number) => open(s, i)
    ? `<label class="says">You say <textarea data-say="${i}" rows="1" placeholder="nothing">${esc(s.say ?? "")}</textarea></label>` : "";
  const add = (s: PlanStep, i: number) => open(s, i) ? ""
    : `<button class="small addsay" data-i="${i}" title="Say something during this step">+ say</button>`;
  // Plan detail (settings): the summary only, the steps, or also how each step runs (docs/PLANS.md)
  const detail = $<HTMLSelectElement>("planDetail").value;
  // Full: everything about the step that runs. A step the planner couldn't get right (no use, a use that isn't
  // there) shows why at every level: it won't run
  const how = (s: PlanStep) => {
    const problem = s.problem ? `<div class="problem">won't happen: ${esc(s.problem)}</div>` : "";
    if (detail !== "full") return problem ? `<div class="muted small how">${problem}</div>` : "";
    const parts = [
      s.move_to ? `walks to ${s.move_to}` : "stays put",
      s.door ? `door ${s.door}${s.through ? ", going through" : ""}` : "",
      s.use ? `uses ${s.use}` : "",
      s.conditions?.length ? `changes ${s.conditions.map((c) => `${c.thing}: ${c.condition}`).join(", ")}` : "",
      s.brings_out?.length ? `takes out ${s.brings_out.map((b) => `${b.what} (from ${b.from_where})`).join(", ")}` : "",
      `${s.minutes} min`,
      s.checks?.length ? `checks ${s.checks.join(", ")}` : "",
      `if it fails: ${s.if_fails ?? "stop"}`,
    ].filter(Boolean).join(" · ");
    return `<div class="muted small how">${esc(parts)}${problem}</div>`;
  };
  el.innerHTML = `<div class="summary">${editing ? "Steps left: " : "You "}${esc(p.summary)}</div>
    ${detail === "summary" ? "" : `<ol>${p.steps.map((s, i) => `<li><div class="srow">${step(s, i)}${add(s, i)}${x(i)}</div>${how(s)}${says(s, i)}</li>`).join("")}</ol>`}
    <div class="meta">Takes about ${mins} plus walking. Your action might be interrupted.</div>
    <div class="buttons"><button id="pvGo">${reworded ? "Update the plan (Enter)" : "Do it (Enter)"}</button><button id="pvCancel" class="small">${editing ? "Cancel" : "Retype"}</button></div>`;
  $("pvGo").onclick = confirmPlan;
  $("pvCancel").onclick = () => { sfx.play("cancel"); clearPreview(); $("input").focus(); };
  const enter = (e: KeyboardEvent) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); confirmPlan(); } };
  el.querySelectorAll<HTMLInputElement>("input.stext").forEach((t) => {
    t.oninput = () => {
      p.steps[Number(t.dataset.t)].text = t.value;
      if (!reworded) { reworded = true; $("pvGo").textContent = "Update the plan (Enter)"; }
    };
    t.onkeydown = enter;
  });
  el.querySelectorAll<HTMLTextAreaElement>("textarea[data-say]").forEach((t) => {
    const fit = () => { t.style.height = "auto"; t.style.height = `${t.scrollHeight}px`; };
    fit();
    t.oninput = () => { p.steps[Number(t.dataset.say)].say = t.value; fit(); };
    t.onkeydown = enter;
  });
  el.querySelectorAll<HTMLButtonElement>(".addsay").forEach((b) => (b.onclick = () => {
    const i = Number(b.dataset.i);
    p.steps[i].say = "";
    said.add(i);
    showPreview(p, editing);
    el.querySelector<HTMLTextAreaElement>(`textarea[data-say="${i}"]`)?.focus();
  }));
  el.querySelectorAll<HTMLButtonElement>(".x").forEach((b) => (b.onclick = () => {
    const i = Number(b.dataset.i);
    p.steps.splice(i, 1);
    const open = [...said].filter((k) => k !== i).map((k) => (k > i ? k - 1 : k));
    said.clear();
    open.forEach((k) => said.add(k));
    showPreview(p, editing);
  }));
}

/** The steps as words for the planner, your lines in quotes so they're kept word for word. */
const asWords = (p: ActionPlan) =>
  p.steps.map((s) => s.text.trim() + (s.say?.trim() ? ` and say "${s.say.trim().replace(/"/g, "'")}"` : "")).filter(Boolean).join(", then ");

async function confirmPlan() {
  if (!pending) return;
  const plan = pending;
  if (reworded) { // you changed what a step does: work out where it goes and what it uses again
    const leftover = pendingLeftover;
    clearPreview();
    busy = true;
    setBusy(true, "Working out the changed steps…");
    try {
      showPreview(await api.plan(asWords(plan)), leftover);
    } catch (e) {
      $("notice").textContent = String(e);
    } finally {
      busy = false;
      setBusy(false);
    }
    return;
  }
  clearPreview();
  $<HTMLInputElement>("input").value = "";
  sfx.play("confirm");
  act({ plan }, "Doing it…");
}

function placeName(where: string) {
  if (where.startsWith("near:")) return `next to ${state.world.characters.find((c) => c.id === where.slice(5))?.name ?? where.slice(5)}`;
  if (where.startsWith("tile:")) return "there";
  if (where.startsWith("at:")) {
    const f = state.world.room.furniture.find((f) => f.id === where.slice(3));
    return `at ${f?.label || where.slice(3).replace(/_/g, " ")}`;
  }
  return `at the ${where.replace(/_/g, " ")}`;
}

// ---------------------------------------------------------------- right-click menu

async function openMenu(tile: Tile, x: number, y: number) {
  if (busy) return;
  const el = $("menu");
  let items: MenuItem[] = [];
  try {
    items = await api.menu(tile[0], tile[1]);
  } catch (e) {
    $("notice").textContent = String(e);
    return;
  }
  el.innerHTML = items.length
    ? items.map((m, i) => `<div class="item" data-i="${i}">${esc(m.label)}${m.plan && planMinutes(m.plan) >= 1 ? `<span class="tag">${planMinutes(m.plan)} min</span>` : ""}</div>`).join("")
    : `<div class="empty">Nothing to do here</div>`;
  el.hidden = false;
  sfx.play("open", 0.6);
  el.style.left = `${Math.min(x, window.innerWidth - 220)}px`;
  el.style.top = `${Math.min(y, window.innerHeight - el.offsetHeight - 10)}px`;
  for (const node of el.querySelectorAll<HTMLElement>(".item"))
    node.onclick = () => {
      const m = items[Number(node.dataset.i)];
      el.hidden = true;
      sfx.play("click");
      if (m.plan) return act({ plan: m.plan }, `${m.label}…`);
      setMode(m.mode);
      const input = $<HTMLInputElement>("input");
      input.value = m.prefill ?? "";
      input.focus();
    };
}

document.addEventListener("pointerdown", (e) => {
  if (!$("menu").contains(e.target as Node)) $("menu").hidden = true;
  // clicking anywhere but the text box leaves it, so WASD moves the camera again
  if (e.target !== $("input")) $("input").blur();
}, true);
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape" && (!$("menu").hidden || !$("preview").hidden)) { e.preventDefault(); $("menu").hidden = true; clearPreview(); }
});

// ---------------------------------------------------------------- panels

const nameOf = (w: World, id: string | null) => w.characters.find((c) => c.id === id)?.name ?? "";
const moodColor = (m: number) => (m >= 50 ? "#4caf50" : m >= 30 ? "#f0b429" : "#e5484d");

function renderPeople() {
  const w = state.world;
  $("people").innerHTML = w.characters
    .map((c) => {
      const mood = c.is_player ? "" : `<div class="mini"><div style="width:${c.mood_now}%;background:${moodColor(c.mood_now)}"></div></div>`;
      const cls = ["person", c.id === selected ? "selected" : "", c.status === "left" ? "left" : ""].join(" ");
      const hands = c.holding?.length ? `<div class="hands" title="In ${c.is_player ? "your" : "their"} hands">${esc(c.holding.join(", "))}</div>` : "";
      return `<div class="${cls}" data-id="${c.id}" title="${esc(c.area)}"><div class="face">${faceSVG(c.looks, c.color, { mood: c.is_player ? undefined : c.mood_now })}</div>${esc(c.name)}${mood}${hands}</div>`;
    })
    .join("");
  for (const el of $("people").querySelectorAll<HTMLElement>(".person")) el.onclick = () => select(el.dataset.id!, true);
}

function renderLog(w: World) {
  const el = $("log");
  let lastMinute = -1;
  const player = w.characters.find((c) => c.is_player)!.id;
  // what you didn't see or hear isn't in your log; "Show private info" shows it, marked
  const all = $<HTMLInputElement>("spoilers").checked;
  el.innerHTML = w.log
    .slice(0, revealed)
    .map((l, i) => {
      if (!all && l.kind !== "system" && !l.witnesses[player]) return "";
      const minute = Math.floor(l.time / 60);
      const stamp = minute !== lastMinute && l.kind !== "system" ? `<div class="stamp">${clockAt(w, l.time)}</div>` : "";
      lastMinute = minute;
      const who = nameOf(w, l.speaker);
      const isPlayer = w.characters.find((c) => c.id === l.speaker)?.is_player;
      let body: string;
      if (l.kind === "speech") body = `<div class="line speech"><b>${esc(who)}:</b> ${esc(l.text)}</div>`;
      else if (l.kind === "action" && isPlayer) body = `<div class="line action">${l.text === "stays silent." ? "You stay silent." : `You ${esc(l.text)}`}</div>`;
      else if (l.kind === "action") body = `<div class="line action">${esc(who)} ${esc(l.text)}</div>`;
      else if (l.kind === "clip") body = `<div class="line action clipline" data-clip="${l.clip}" title="Open this clip">▸ ${esc(l.text)}</div>`;
      else body = `<div class="line ${l.kind}">${esc(l.text)}</div>`;
      // things you didn't see or hear (shown with "Show private info"): marked
      if (l.kind !== "system" && !l.witnesses[player]) body = body.replace('class="line', 'class="line elsewhere').replace("\">", "\" title=\"You weren't there\">");
      // a line by someone with a character file: "they wouldn't say that" teaches the file
      const by = w.characters.find((c) => c.id === l.speaker);
      if (by?.profile && !by.is_player && (l.kind === "speech" || l.kind === "action")) {
        body = body.replace(/<\/div>$/, `<button class="fixbtn" data-fix="${i}" title="${esc(by.name)} wouldn't say or do this">✎</button></div>`);
      }
      return stamp + body;
    })
    .join("");
  el.scrollTop = el.scrollHeight;
  for (const n of el.querySelectorAll<HTMLElement>("[data-clip]")) n.onclick = () => showClip(n.dataset.clip!);
  for (const b of el.querySelectorAll<HTMLButtonElement>("[data-fix]")) b.onclick = (e) => { e.stopPropagation(); openFix(w, Number(b.dataset.fix), b); };
}

/** "Mom wouldn't say that": what would the real person say or do? Claude puts it into their character file. */
function openFix(w: World, i: number, btn: HTMLElement) {
  const l = w.log[i];
  const c = w.characters.find((x) => x.id === l.speaker)!;
  document.querySelector(".fixbox")?.remove();
  const line = btn.closest(".line")!;
  line.insertAdjacentHTML("afterend", `<div class="fixbox">
      <div>What would the real ${esc(c.name)} say or do instead?</div>
      <textarea rows="2" placeholder="she'd just say 'okay' and go quiet"></textarea>
      <div class="reply"></div><div class="row"><span class="grow"></span><button class="small" data-x>Cancel</button><button class="small primary" data-ok>Teach ${esc(c.name)}</button></div></div>`);
  const box = line.nextElementSibling as HTMLElement;
  const ta = box.querySelector("textarea")!;
  ta.focus();
  box.scrollIntoView({ block: "nearest" });
  ta.onkeydown = (e) => e.stopPropagation(); // typing here must not move the camera or start a turn
  box.querySelector<HTMLButtonElement>("[data-x]")!.onclick = () => box.remove();
  box.querySelector<HTMLButtonElement>("[data-ok]")!.onclick = async () => {
    if (!ta.value.trim()) return ta.focus();
    const did = l.kind === "speech" ? `said "${l.text}"` : `did this: ${c.name} ${l.text}`;
    const text = `In a rehearsal, ${c.name} ${did}. The real ${c.name} wouldn't. The user says they would instead: ${ta.value.trim()}. `
      + "Update the file (sayings, voice, when_upset, unsaid, habits, about) so they act like that next time. "
      + "If the user gives their words, add them to sayings as they are."
      + (l.errand ? ` This was part of something ${c.name} did on their own (${l.errand}): if they wouldn't do that `
        + "at all, or would do it differently, change their habits to say what they'd do." : "");
    const reply = box.querySelector(".reply")!;
    reply.textContent = "Teaching…";
    try {
      const res = await fetch(`/api/characters/${c.profile}/ask`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ text }) });
      const body = await res.json();
      reply.textContent = res.ok ? body.reply : `Not saved: ${body.detail ?? res.statusText}`;
      if (res.ok) { ta.disabled = true; box.querySelector("[data-ok]")!.remove(); box.querySelector<HTMLElement>("[data-x]")!.textContent = "Close"; }
    } catch (e) {
      reply.textContent = `Not saved: ${e}`;
    }
  };
}

function clockAt(w: World, seconds: number) {
  const [h, m] = w.start_time.split(":").map(Number);
  const total = h * 60 + m + Math.floor(seconds / 60);
  const hh = Math.floor(total / 60), mm = total % 60;
  return `${((hh + 11) % 12) + 1}:${String(mm).padStart(2, "0")}`;
}

function renderTimelinePanel() {
  renderTimeline($("timeline"), state, openClip, {
    onClip: showClip,
    onRewind: (t) => { sfx.play("rewind"); run(() => api.rewind(t), "Rewinding…"); },
  });
}

function showClip(id: string) {
  openClip = openClip === id ? "" : id;
  renderTimelinePanel();
  renderClipCard();
}

function secs(w: World, at: number) {
  const s = Math.floor(at % 60);
  return `${clockAt(w, at)}:${String(s).padStart(2, "0")}`;
}

function renderClipCard() {
  const w = state.world;
  const el = $("clipcard");
  const clip = w.clips.find((c) => c.id === openClip);
  el.hidden = !clip;
  if (!clip) return;
  const end = clip.start + (clip.cut_at ?? clip.duration);
  const who = clip.members.map((m) => (m === w.characters.find((c) => c.is_player)!.id ? "you" : nameOf(w, m))).join(", ");
  const cut = clip.cut_at;
  const breakBtn = (at: number) => `<button data-at="${at}" title="Rewind to this moment and take over">Break in</button>`;
  let body: string;
  if (clip.beats.length) {
    body = clip.beats.map((b) => {
      const gone = cut !== null && b.at > cut;
      const text = [b.action ? `<i>${esc(nameOf(w, b.character))} ${esc(b.action)}</i>` : "", b.says ? `<b>${esc(nameOf(w, b.character))}:</b> ${esc(b.says)}` : ""].filter(Boolean).join(" ");
      return `<div class="beat ${gone ? "gone" : ""}"><span class="t">+${Math.round(b.at)}s</span><span class="txt">${text}</span>${gone ? "" : breakBtn(b.at)}</div>`;
    }).join("");
  } else {
    body = clip.moments.map((m) => `<div class="beat"><span class="t">+${Math.round(m.at)}s</span><span class="txt">${esc(m.text)}</span>${breakBtn(m.at)}</div>`).join("")
      + `<div class="buttons"><button id="cExpand">Expand line by line</button></div>`;
  }
  const effects = clip.effects.map((e) => `${esc(nameOf(w, e.character))} ${signed(e.delta)} ${esc(e.label)}`).join(" · ");
  el.innerHTML = `<div class="head"><span class="muted">${secs(w, clip.start)}–${secs(w, end)} · ${esc(who)}</span><button id="cClose" class="small">×</button></div>
    <div class="summary">${esc(clip.summary)}</div>${body}
    ${cut !== null ? `<div class="effects">You broke in at +${Math.round(cut)}s. Crossed-out lines never happened.</div>` : ""}
    ${effects ? `<div class="effects">${effects}</div>` : ""}`;
  $("cClose").onclick = () => showClip(clip.id);
  $("cExpand")?.addEventListener("click", () => run(() => api.expand(clip.id), "Writing it out…"));
  for (const b of el.querySelectorAll<HTMLElement>("[data-at]"))
    b.onclick = () => run(() => api.breakIn(clip.id, Number(b.dataset.at)), "Breaking in…");
}

function renderLetters(w: World) {
  const events = w.log.filter((l) => l.kind === "event").map((l) => ({ ...l, key: `${l.turn}:${l.text}` }));
  const shown = events.filter((e) => !dismissed.has(e.key)).slice(-4).reverse();
  $("letters").innerHTML = shown
    .map((e) => `<div class="letter ${e.turn < w.turn ? "old" : ""}" data-key="${esc(e.key)}" title="Click to dismiss">
        <div class="when">${clockAt(w, e.time)}</div>${esc(e.text)}</div>`)
    .join("");
  for (const el of $("letters").querySelectorAll<HTMLElement>(".letter"))
    el.onclick = () => { dismissed.add(el.dataset.key!); renderLetters(state.world); };
}

function renderInspector() {
  const w = state.world;
  const c = w.characters.find((x) => x.id === selected);
  $("inspector").innerHTML = !c ? `<p class="muted">Click someone.</p>` : c.is_player ? playerPanel(w, c) : npcPanel(w, c);
}

const HEARD: Record<string, string> = { clear: "heard you clearly", partial: "caught only fragments", none: "didn't hear you" };

function npcPanel(w: World, c: Character) {
  const showPrivate = $<HTMLInputElement>("spoilers").checked;
  const thoughts = c.thoughts.length
    ? c.thoughts.map((t) => `<li><span>${esc(t.label)}</span><span class="${t.mood >= 0 ? "pos" : "neg"}">${signed(t.mood)}</span><span class="muted" title="${t.situational ? "while it lasts" : ""}">${t.situational ? "now" : fmtMin(t.minutes_left)}</span></li>`).join("")
    : `<li class="muted">nothing on their mind</li>`;
  const opinions = Object.entries(c.opinions)
    .map(([id, v]) => {
      const why = c.memories.filter((m) => m.about === id)
        .map((m) => `<div class="why">${esc(m.reason)} <span class="${m.delta >= 0 ? "pos" : "neg"}">${signed(m.delta)}</span></div>`).join("");
      return `<div class="op"><div class="row"><span>${esc(nameOf(w, id))}</span>${opBar(v)}<span>${signed(v)}</span></div>${why}</div>`;
    }).join("");
  const where = c.status === "left" ? `<span class="neg">left</span>` : `in the ${esc(c.area)}${c.hears && w.turn > 0 ? ` · ${HEARD[c.hears] ?? c.hears}` : ""}`;
  return `
    <h3>${esc(c.name)} <span class="muted">${esc(c.role)}</span></h3>
    <div class="label">Status</div>
    <p class="muted">${where}</p>
    ${c.action || c.activity ? `<p class="muted"><i>${esc(c.action || c.activity)}</i></p>` : ""}
    ${c.holding?.length ? `<p class="muted">Holding ${esc(c.holding.join(" and "))}</p>` : ""}
    ${c.plan ? `<p class="muted">Agreed to: ${esc(c.plan.label)}</p>` : ""}
    ${c.errand ? `<p class="muted" title="${esc(c.errand.steps.map((s, i) => `${i + 1}. ${s.text}`).join("\n"))}">Up to: ${esc(c.errand.goal)}${c.errand.why ? ` <span class="small">(${esc(c.errand.why)})</span>` : ""}</p>` : ""}
    <div class="label">Mood <b>${c.mood_now}</b>${c.breaking ? ` <span class="neg" title="Their mood is low enough that they break; the next scene shows how">at breaking point (${c.breaking.tier})</span>` : ""}</div>
    <div class="bar"><div style="width:${c.mood_now}%;background:${moodColor(c.mood_now)}"></div></div>
    ${c.needs?.length ? `<div class="label">Needs</div>${c.needs.map((n) => `<div class="need" title="${esc(`drops ${n.per_hour} an hour; below ${n.low}: ${n.feeling || "they feel it"}`)}">
      <span>${esc(n.name)}</span><div class="bar"><div style="width:${Math.round(n.level)}%;background:${n.level < n.low ? "var(--neg)" : "var(--pos)"}"></div></div></div>`).join("")}` : ""}
    <div class="label">Thoughts <span class="muted">(base ${c.base_mood})</span></div>
    <ul class="thoughts">${thoughts}</ul>
    <div class="label">Opinions</div>${opinions}
    <div class="label">Traits</div>
    <div class="traits">${c.traits.map((t) => `<span>${esc(t)}</span>`).join("")}</div>
    ${c.conditions?.length ? `<div class="label">Conditions</div><div class="traits">${c.conditions.map((x) =>
      `<span title="${esc(Object.entries(x.effects).map(([k, v]) => `${k} × ${v}`).join(", "))}">${esc(x.label)}</span>`).join("")}</div>` : ""}
    ${showPrivate && c.private ? `<div class="label">Private</div><p class="private">${esc(c.private)}</p>` : ""}
    ${showPrivate && c.beliefs.length ? `<div class="label">What they think is going on</div><ul class="beliefs">${c.beliefs.map((b) => `<li>${esc(b)}</li>`).join("")}</ul>` : ""}`;
}

function playerPanel(w: World, c: Character) {
  const rows = w.characters.filter((o) => !o.is_player)
    .map((o) => `<div class="row"><span>${esc(o.name)}</span>${opBar(o.opinions[c.id])}<span>${signed(o.opinions[c.id])}</span></div>`).join("");
  return `<h3>You <span class="muted">${esc(c.role)}</span></h3>
    <p class="muted">in the ${esc(c.area)}</p>
    ${c.holding?.length ? `<p>In your hands: <b>${esc(c.holding.join(" and "))}</b></p>` : ""}
    <div class="label">What they think of you</div>${rows}
    <div class="label">Your goal</div><p>${esc(w.player_goal)}</p>`;
}

const fmtMin = (m: number) => (m >= 60 ? `${Math.round(m / 60)}h` : `${Math.max(1, Math.round(m))}m`);
const signed = (n: number) => (n > 0 ? `+${n}` : String(n));
const opBar = (v: number) => {
  const left = v < 0 ? 50 + v / 2 : 50, width = Math.abs(v) / 2;
  return `<div class="opbar"><div style="left:${left}%;width:${width}%;background:${v >= 0 ? "#4caf50" : "#e5484d"}"></div></div>`;
};
const esc = (s: string) => s.replace(/[&<>"]/g, (ch) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[ch]!);

// ---------------------------------------------------------------- input

$("say").onclick = submit;
$("interrupt").onclick = interrupt;
$("suggest").onclick = () => { sfx.play("click"); followSuggestion(); };
$("editPlan").onclick = editLeftover;
$("silent").onclick = () => { sfx.play("click"); act({}, "You stay silent…"); };
$("waitBtn").onclick = () => { sfx.play("click"); act({ wait_minutes: 5 }, "Waiting…"); };
$("modeBtn").onclick = () => { setMode(mode === "say" ? "do" : "say"); $("input").focus(); };
$("input").addEventListener("keydown", (e) => {
  if (e.key === "Enter") submit();
  if (e.key === "Tab") { e.preventDefault(); setMode(mode === "say" ? "do" : "say"); }
});
$("input").addEventListener("input", () => pending && clearPreview()); // editing the text drops the old plan
$("restart").onclick = () => { $("pauseMenu").hidden = true; dismissed.clear(); openClip = ""; run(() => api.reset(state.world.scenario_id), "Restarting…"); };
$("spoilers").onchange = () => { renderInspector(); renderLog(state.world); };
$<HTMLInputElement>("detail").checked = localStorage.getItem("detail") !== "off";
$("detail").onchange = () => localStorage.setItem("detail", $<HTMLInputElement>("detail").checked ? "on" : "off");
$<HTMLSelectElement>("planDetail").value = localStorage.getItem("planDetail") ?? "steps";
$("planDetail").onchange = () => {
  localStorage.setItem("planDetail", $<HTMLSelectElement>("planDetail").value);
  if (pending) showPreview(pending, pendingLeftover);
};
$<HTMLInputElement>("leakCheck").checked = localStorage.getItem("leakCheck") === "on";
$("leakCheck").onchange = () => localStorage.setItem("leakCheck", $<HTMLInputElement>("leakCheck").checked ? "on" : "off");
$("expand").onclick = () => $("convo").classList.toggle("expanded");

// ---------------------------------------------------------------- start screen

let scenarios: ScenarioInfo[] = [];
let picked = "";

let hasDraft = false;

async function openStart() {
  scenarios = await api.scenarios();
  hasDraft = await api.build.state().then((b) => !!b.world || b.chat.length > 0).catch(() => false);
  picked = picked || (state.world.turn > 0 ? "continue" : state.world.scenario_id);
  $("start").hidden = false;
  inGame = false;
  music.play("menu");
  renderStart();
}

function avatars(cast: ScenarioInfo["cast"], max = 5) {
  const shown = cast.slice(0, max).map((c) =>
    `<span class="av ${c.player ? "you" : ""}" title="${esc(c.name)}">${faceSVG(c.looks, c.color)}</span>`).join("");
  return `<div class="cast">${shown}${cast.length > max ? `<span class="more">+${cast.length - max}</span>` : ""}</div>`;
}

const hhmm = (t: string) => {
  const [h, m] = t.split(":").map(Number);
  if (Number.isNaN(h)) return t;
  return `${((h + 11) % 12) + 1}:${String(m).padStart(2, "0")} ${h < 12 ? "AM" : "PM"}`;
};

// the start screen has two tabs: scenarios to play, and the character library
let startTab: "scenarios" | "characters" | "objects" = "scenarios";
const charactersTab = new CharactersTab($("startList"), $("startDetail"));
const objectsTab = new ObjectsTab($("startList"), $("startDetail"));
function showTab(t: typeof startTab) {
  startTab = t;
  for (const b of document.querySelectorAll<HTMLElement>(".st-tabs button")) b.classList.toggle("on", b.dataset.tab === t);
  $("start").classList.toggle("chars", t !== "scenarios"); // the same two-column layout
  $("start").classList.toggle("objs", t === "objects");
  if (t === "characters") charactersTab.open().catch((e) => ($("startDetail").textContent = `Can't load the characters: ${e}`));
  else if (t === "objects") objectsTab.open().catch((e) => ($("startDetail").textContent = `Can't load the objects: ${e}`));
  else renderStart();
}
for (const b of document.querySelectorAll<HTMLElement>(".st-tabs button")) b.onclick = () => showTab(b.dataset.tab as typeof startTab);

function renderStart() {
  if (startTab !== "scenarios") return;
  const w = state.world;
  const card = (s: ScenarioInfo) => `<div class="lvl ${picked === s.id ? "sel" : ""}" data-id="${s.id}">
      <canvas class="thumb" data-map="${s.id}"></canvas>
      <div class="lvl-body"><div class="t">${esc(s.title)}</div>${avatars(s.cast)}
        <div class="meta">${esc(hhmm(s.time))} · ${s.places.length} places</div></div></div>`;
  const mine = scenarios.filter((s) => s.mine), examples = scenarios.filter((s) => !s.mine);
  const resume = w.turn > 0 ? `<div class="section">Where you left off</div>
    <div class="lvl resume ${picked === "continue" ? "sel" : ""}" data-id="continue">
      <canvas class="thumb" data-map="${w.scenario_id}"></canvas>
      <div class="lvl-body"><div class="kicker">Continue</div><div class="t">${esc(w.title)}</div>
        <div class="meta">Turn ${w.turn} · ${esc(w.time)}</div></div></div>` : "";
  $("startList").innerHTML = resume
    + `<div class="section">Your scenarios</div><div class="grid">`
    + `<div class="lvl new ${picked === "new" ? "sel" : ""}" data-id="new"><div class="icon">+</div>
         <div class="lvl-body"><div class="t">New scenario</div><div class="meta">Describe a moment from your life. The builder sets it up.</div></div></div>`
    + (hasDraft ? `<div class="lvl new ${picked === "draft" ? "sel" : ""}" data-id="draft"><div class="icon">✎</div>
         <div class="lvl-body"><div class="t">Continue the draft</div><div class="meta">Back to the scenario you were building</div></div></div>` : "")
    + mine.map(card).join("") + `</div>`
    + `<div class="section">Examples</div><div class="grid">${examples.map(card).join("")}</div>`;
  for (const c of $("startList").querySelectorAll<HTMLCanvasElement>("canvas[data-map]")) {
    const s = scenarios.find((x) => x.id === c.dataset.map);
    if (s) drawPreview(c, s.map, s.cast);
  }
  for (const el of $("startList").querySelectorAll<HTMLElement>(".lvl")) {
    el.onclick = () => { if (picked !== el.dataset.id) sfx.play("select"); picked = el.dataset.id!; renderStart(); };
    el.ondblclick = () => startPicked();
  }
  $("startList").querySelector(".sel")?.scrollIntoView({ block: "nearest" });
  renderDetail();
}

function renderDetail() {
  const w = state.world;
  const d = $("startDetail");
  if (picked === "new" || picked === "draft") {
    d.innerHTML = `<div class="icon big">${picked === "new" ? "+" : "✎"}</div><div class="in">
      <h2>${picked === "new" ? "New scenario" : "Continue the draft"}</h2>
      <p class="premise">${picked === "new"
        ? "Describe a moment from your own life: who's there, where you are, and what you need to say. The builder asks a couple of questions, then lays out the place and the people. You can change anything by hand before you play."
        : "Pick up the scenario you were building, where you left it."}</p>
      </div><div class="foot"><button class="go" id="go">${picked === "new" ? "Start building" : "Open the builder"}<span class="k">Enter</span></button></div>`;
    $("go").onclick = startPicked;
    return;
  }
  const cont = picked === "continue";
  const s = scenarios.find((x) => x.id === (cont ? w.scenario_id : picked));
  const title = cont ? w.title : s?.title ?? "";
  const premise = cont ? w.premise : s?.premise ?? "";
  const goal = cont ? w.player_goal : s?.goal ?? "";
  const cast = s?.cast.filter((c) => !c.player) ?? [];
  d.innerHTML = `<canvas class="big"></canvas><div class="in">
    <h2>${esc(title)}</h2>
    <div class="when">${cont ? `Turn ${w.turn} · ${esc(w.time)}` : `Starts at ${esc(hhmm(s?.time ?? ""))}`}</div>
    <p class="premise">${esc(premise)}</p>
    <div class="goal"><b>Your goal</b>${esc(goal)}</div>
    ${cast.length ? `<div class="people">${cast.map((c) => `<div class="who"><span class="av">${faceSVG(c.looks, c.color)}</span>
      <div><b>${esc(c.name)}</b><div class="role">${esc(c.role)}</div></div></div>`).join("")}</div>` : ""}
    </div><div class="foot"><button class="go" id="go">${cont ? `Resume at ${esc(w.time)}` : "Start rehearsal"}<span class="k">Enter</span></button>
      ${!cont && s?.mine ? `<button id="editScen">Edit in builder</button>` : ""}</div>`;
  if (s) {
    drawPreview(d.querySelector("canvas")!, s.map, s.cast);
    drawPreview($<HTMLCanvasElement>("stBack"), s.map, s.cast, true);
  }
  $("go").onclick = startPicked;
  if (!cont && s?.mine) $("editScen").onclick = async () => { await api.build.start(s.id); openBuilder(false); };
}

function startPicked() {
  sfx.play("confirm");
  if (picked === "new" || picked === "draft") return openBuilder(picked === "new");
  $("start").hidden = true;
  inGame = true;
  if (picked === "continue") return music.forWorld(state.world);
  const id = picked;
  dismissed.clear();
  openClip = "";
  run(() => api.reset(id), "Setting the scene…").then(() => {
    selected = state.world.characters.find((c) => !c.is_player)?.id ?? "";
    select(selected, false);
  });
}

// arrow keys move to the nearest card in that direction; Enter starts it
window.addEventListener("keydown", (e) => {
  if (!$("start").hidden && startTab === "objects" && !(e.target instanceof HTMLSelectElement) && objectsTab.key(e)) return e.preventDefault();
  if ($("start").hidden || startTab !== "scenarios") return;
  if (e.key === "Enter") { e.preventDefault(); return startPicked(); }
  const dir = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] }[e.key];
  if (!dir) return;
  e.preventDefault();
  const cards = [...$("startList").querySelectorAll<HTMLElement>(".lvl")];
  const cur = cards.find((c) => c.dataset.id === picked) ?? cards[0];
  const mid = (el: HTMLElement) => { const r = el.getBoundingClientRect(); return [r.left + r.width / 2, r.top + r.height / 2]; };
  const [cx, cy] = mid(cur);
  let best: HTMLElement | null = null, bestD = Infinity;
  for (const c of cards) {
    if (c === cur) continue;
    const [x, y] = mid(c);
    const along = (x - cx) * dir[0] + (y - cy) * dir[1];
    if (along <= 4) continue;
    const across = Math.abs((x - cx) * dir[1]) + Math.abs((y - cy) * dir[0]);
    const dd = along + across * 2;
    if (dd < bestD) { bestD = dd; best = c; }
  }
  if (best) { picked = best.dataset.id!; renderStart(); }
});


// ---------------------------------------------------------------- pause menu (Esc)

function openPause() {
  $("menu").hidden = true;
  clearPreview();
  sfx.play("open");
  $<HTMLInputElement>("setMusic").checked = music.isOn();
  $<HTMLInputElement>("setVolume").value = String(Math.round(music.volume() * 100));
  $<HTMLInputElement>("setSfx").checked = sfx.isOn();
  $<HTMLInputElement>("setSfxVolume").value = String(Math.round(sfx.volume() * 100));
  for (const el of document.querySelectorAll<HTMLElement>("#pauseMenu .ingame")) el.hidden = !inGame;
  $("pauseMenu").hidden = false;
}
const closePause = () => { sfx.play("close"); $("pauseMenu").hidden = true; };
$("menuBtn").onclick = openPause;
$("pzResume").onclick = closePause;
$("pauseMenu").onclick = (e) => { if (e.target === $("pauseMenu")) closePause(); }; // click outside the box
$("pzRemember").onclick = () => { closePause(); openRemember(openStart); };
$("pzScenarios").onclick = () => {
  closePause();
  if (building) builder.close(); // the draft is kept; closing goes back to the scenario list
  else openStart();
};
$<HTMLInputElement>("setMusic").onchange = (e) => music.setOn((e.target as HTMLInputElement).checked);
$<HTMLInputElement>("setVolume").oninput = (e) => music.setVolume(Number((e.target as HTMLInputElement).value) / 100);
$<HTMLInputElement>("setSfx").onchange = (e) => { sfx.setOn((e.target as HTMLInputElement).checked); sfx.play("click"); };
// play a click when you let go of the slider, so you hear the new volume
$<HTMLInputElement>("setSfxVolume").oninput = (e) => sfx.setVolume(Number((e.target as HTMLInputElement).value) / 100);
$<HTMLInputElement>("setSfxVolume").onchange = () => sfx.play("click");
// Esc: close a popup first; otherwise open or close the pause menu. The builder uses Esc first to drop
// a tool or a pick (it marks the key as used).
window.addEventListener("keydown", (e) => {
  if (e.key !== "Escape" || e.defaultPrevented) return;
  if (!$("pauseMenu").hidden) return closePause();
  if (!$("remember").hidden) return; // the review has its own buttons
  if (!$("menu").hidden || !$("preview").hidden) return; // the handler above closed those
  if (!$("start").hidden) return;
  if (document.activeElement instanceof HTMLInputElement || document.activeElement instanceof HTMLTextAreaElement) {
    return (document.activeElement as HTMLElement).blur();
  }
  openPause();
});

const builder = new Builder(scene, {
  onSaved: (p) => {
    building = false;
    inGame = true;
    dismissed.clear();
    openClip = "";
    scene.redraw(p.world);
    apply(p, -1);
    selected = p.world.characters.find((c) => !c.is_player)?.id ?? "";
    select(selected, false);
  },
  onClose: () => {
    building = false;
    scene.redraw(state.world);
    openStart();
  },
});

function openBuilder(fresh: boolean) {
  building = true;
  inGame = false;
  music.play("menu");
  $("start").hidden = true;
  builder.open(fresh);
}

boot().then(openStart).catch((e) => ($("notice").textContent = `Can't reach the backend: ${e}`));
