// The timeline, like a video editor: one row per person, time going right. Your actions are
// small blocks on your row. Clips (a scene playing out) span the rows of the people in them:
// striped = folded (only a summary so far), solid = expanded (written line by line). Ticks inside a
// clip are its key moments. Chips on top are turn ends; click one to rewind there.
//
// Quiet stretches longer than GAP seconds are squeezed so a 5-minute wait doesn't fill the strip.

import type { Clip, Payload } from "./api";

const PX = 3.2; // pixels per game second
const GAP = 8; // longest gap drawn at full width, in seconds

export interface TimelineHandlers {
  onClip: (id: string) => void;
  onRewind: (turn: number) => void;
}

interface Span { from: number; to: number }

/** Map game time to x, squeezing long empty gaps. */
function makeScale(spans: Span[], end: number) {
  const sorted = [...spans].sort((a, b) => a.from - b.from);
  const merged: Span[] = [];
  for (const s of sorted) {
    const last = merged[merged.length - 1];
    if (last && s.from <= last.to + GAP) last.to = Math.max(last.to, s.to);
    else merged.push({ ...s });
  }
  // breakpoints: [time, x]
  const points: [number, number][] = [[0, 0]];
  const gaps: { x: number; seconds: number }[] = [];
  let t = 0, x = 0;
  for (const m of merged) {
    if (m.from - t > GAP) {
      gaps.push({ x: x + (GAP * PX) / 2, seconds: m.from - t });
      x += GAP * PX;
      t = m.from;
      points.push([t, x]);
    }
    x += (m.to - t) * PX;
    t = m.to;
    points.push([t, x]);
  }
  if (end > t) points.push([end, x + Math.min(end - t, GAP) * PX]);
  const at = (time: number) => {
    for (let i = 1; i < points.length; i++) {
      const [t0, x0] = points[i - 1], [t1, x1] = points[i];
      if (time <= t1) return t1 === t0 ? x1 : x0 + ((time - t0) / (t1 - t0)) * (x1 - x0);
    }
    return points[points.length - 1][1];
  };
  return { at, gaps, width: points[points.length - 1][1] };
}

const clipEnd = (c: Clip) => c.start + (c.cut_at ?? c.duration);

export function renderTimeline(el: HTMLElement, p: Payload, selectedClip: string, h: TimelineHandlers) {
  const w = p.world;
  const player = w.characters.find((c) => c.is_player)!;
  const mine = w.log.filter((l) => l.speaker === player.id && l.turn > 0);
  const spans: Span[] = [
    ...w.clips.map((c) => ({ from: c.start, to: clipEnd(c) })),
    ...mine.map((l) => ({ from: l.time, to: l.time + 4 })),
  ];
  const scale = makeScale(spans, w.clock);
  const width = Math.max(scale.width + 40, 300);

  // turn ends: the clock after each turn's last line or clip
  const turnEnd = new Map<number, number>();
  turnEnd.set(0, 0);
  for (const l of w.log) if (l.turn > 0) turnEnd.set(l.turn, Math.max(turnEnd.get(l.turn) ?? 0, l.time));
  for (const c of w.clips) turnEnd.set(c.turn, Math.max(turnEnd.get(c.turn) ?? 0, clipEnd(c)));
  turnEnd.set(p.turns, w.clock);

  const rows = w.characters.map((c) => {
    const blocks: string[] = [];
    if (c.is_player)
      for (const l of mine) {
        const x = scale.at(l.time);
        blocks.push(`<div class="tl-act" style="left:${x}px" title="${esc(l.text)}"></div>`);
      }
    for (const clip of w.clips.filter((k) => k.members.includes(c.id))) {
      const x0 = scale.at(clip.start), x1 = scale.at(clipEnd(clip));
      const cls = ["tl-clip", clip.beats.length ? "open" : "folded", clip.cut_at !== null ? "cut" : "", clip.id === selectedClip ? "sel" : ""].join(" ");
      const ticks = clip.moments
        .filter((m) => clip.cut_at === null || m.at <= clip.cut_at)
        .map((m) => `<i style="left:${scale.at(clip.start + m.at) - x0}px"></i>`).join("");
      blocks.push(`<div class="${cls}" data-clip="${clip.id}" style="left:${x0}px;width:${Math.max(6, x1 - x0)}px" title="${esc(clip.summary)}">${ticks}</div>`);
    }
    return `<div class="tl-row"><span class="tl-name" style="color:${c.color}">${esc(c.is_player ? "You" : c.name)}</span>
      <div class="tl-track">${blocks.join("")}</div></div>`;
  });

  const chips = [...turnEnd.entries()].sort((a, b) => a[0] - b[0])
    .map(([t, time]) => `<button class="tl-turn ${t === p.turns ? "current" : ""}" data-turn="${t}" style="left:${scale.at(time)}px"
      title="${t === p.turns ? "Now" : `Rewind to the end of turn ${t}. Later turns are dropped.`}">${t === 0 ? "Start" : t}</button>`).join("");
  const gaps = scale.gaps.map((g) => `<span class="tl-gap" style="left:${g.x}px" title="${Math.round(g.seconds / 60)} min skipped">⋯</span>`).join("");

  el.innerHTML = `<div class="tl-scroll"><div class="tl-inner" style="width:${width + 60}px">
    <div class="tl-axis">${chips}</div>${rows.join("")}<div class="tl-gaps">${gaps}</div>
    <div class="tl-now" style="left:${scale.at(w.clock) + 56}px"></div></div></div>`;
  const scroll = el.querySelector<HTMLElement>(".tl-scroll")!;
  scroll.scrollLeft = scroll.scrollWidth;
  for (const b of el.querySelectorAll<HTMLElement>("[data-clip]")) b.onclick = () => h.onClip(b.dataset.clip!);
  for (const b of el.querySelectorAll<HTMLElement>("[data-turn]"))
    b.onclick = () => Number(b.dataset.turn) !== p.turns && h.onRewind(Number(b.dataset.turn));
}

const esc = (s: string) => s.replace(/[&<>"]/g, (ch) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[ch]!);
