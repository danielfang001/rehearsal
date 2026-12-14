// "End and remember": when you end a rehearsal, Claude writes what each person would remember of it
// (backend/src/rehearsal/memories.py). You keep, edit or drop each one; kept ones go into the person's character
// file, and their next scenario includes them.

import { faceSVG, type Looks } from "./face";

interface Proposed { character: string; profile: string; name: string; color: string; looks: Looks | null; memories: string[] }
interface Proposal { people: Proposed[]; skipped: { name: string; why: string }[] }

const $ = <T extends HTMLElement>(id: string) => document.getElementById(id) as T;
const esc = (s: string) => s.replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]!);

async function post<T>(path: string, body: unknown = {}): Promise<T> {
  const res = await fetch(`/api/memories/${path}`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  if (!res.ok) throw new Error((await res.json().catch(() => ({}))).detail ?? res.statusText);
  return res.json();
}

/** Show the review. `done` runs when you've kept or skipped (go back to the start screen). */
export async function openRemember(done: () => void) {
  const box = $("remember");
  const inner = box.querySelector<HTMLElement>(".rm")!;
  box.hidden = false;
  inner.innerHTML = `<h2>What they'll remember</h2><p class="hint">Writing what each person would remember…</p>`;
  let p: Proposal;
  try {
    p = await post<Proposal>("propose");
  } catch (e) {
    inner.innerHTML = `<h2>What they'll remember</h2><p class="hint">${esc(String(e instanceof Error ? e.message : e))}</p>
      <div class="btns"><button id="rmClose">Back</button></div>`;
    $("rmClose").onclick = () => { box.hidden = true; };
    return;
  }
  const memoryRow = (text: string, on = true) => `<div class="mem"><input type="checkbox" ${on ? "checked" : ""} title="Keep this one" />
      <textarea rows="2">${esc(text)}</textarea></div>`;
  inner.innerHTML = `<h2>What they'll remember</h2>
    <p class="hint">This was practice. What you keep becomes something they remember next time, as if it happened.
      Keep only what they should remember; edit anything that's off.</p>
    ${p.people.length ? "" : `<p class="hint"><b>No one here can keep memories.</b> Only people saved in the character library can.</p>`}
    <div class="people">${p.people.map((x) => `<div class="who" data-profile="${esc(x.profile)}">
        <div class="head">${x.looks ? `<span class="av">${faceSVG(x.looks, x.color)}</span>` : ""}<b>${esc(x.name)}</b></div>
        <div class="mems">${x.memories.map((m) => memoryRow(m)).join("") || `<p class="hint">Nothing stood out for them.</p>`}</div>
        <button class="small add">+ Add a memory</button></div>`).join("")}</div>
    ${p.skipped.length ? `<p class="hint">Not kept (not in the character library): ${p.skipped.map((s) => esc(s.name)).join(", ")}</p>` : ""}
    <div class="btns"><button id="rmBack">Back to the rehearsal</button><span class="grow"></span>
      <button id="rmSkip">End without keeping</button><button id="rmKeep" class="primary">Keep checked memories</button></div>`;
  for (const who of inner.querySelectorAll<HTMLElement>(".who")) {
    who.querySelector<HTMLButtonElement>(".add")!.onclick = () => {
      who.querySelector(".mems > p")?.remove();
      who.querySelector(".mems")!.insertAdjacentHTML("beforeend", memoryRow(""));
      who.querySelector<HTMLTextAreaElement>(".mem:last-child textarea")!.focus();
    };
  }
  $("rmBack").onclick = () => { box.hidden = true; };
  $("rmSkip").onclick = () => { box.hidden = true; done(); };
  $("rmKeep").onclick = async () => {
    const items = [...inner.querySelectorAll<HTMLElement>(".who")].flatMap((who) =>
      [...who.querySelectorAll<HTMLElement>(".mem")]
        .filter((m) => m.querySelector<HTMLInputElement>("input")!.checked)
        .map((m) => ({ profile: who.dataset.profile!, text: m.querySelector("textarea")!.value })));
    try {
      await post("keep", { items });
      box.hidden = true;
      done();
    } catch (e) {
      $("rmKeep").textContent = `Not saved: ${e instanceof Error ? e.message : e}`;
    }
  };
}
