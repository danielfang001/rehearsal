// Background music: one quiet loop at a time, picked to suit the place, faded in and out when it changes.
// Browsers only allow sound after you've clicked something, so the first track waits for a click.
// Music on/off and volume are in the pause menu's settings, and are remembered.

import type { World } from "./api";

const DIR = "/audio/bgm/";
const TRACKS: Record<string, string> = {
  menu: "bgm_lofi_alt.ogg",
  home: "bgm_home_evening.ogg",
  office: "bgm_office_lofi.ogg",
  cafe: "bgm_cafe_bossa.mp3",
};
const FADE_MS = 1500;

let current: HTMLAudioElement | null = null;
let currentName = "";
let on = localStorage.getItem("music") !== "off";
let level = Number(localStorage.getItem("musicVolume") ?? 0.5);
let waiting = false; // a track is waiting for the first click

/** Which track suits a scenario: by words in its title, setting and area names. */
export function trackFor(w: World): string {
  const text = [w.title, (w as unknown as { setting?: string }).setting ?? "", ...w.room.areas.map((a) => a.name)].join(" ").toLowerCase();
  if (/caf[eé]|coffee shop|restaurant|bar\b|diner/.test(text)) return "cafe";
  if (/office|desk|manager|meeting|work/.test(text)) return "office";
  return "home";
}

function fade(a: HTMLAudioElement, to: number, done?: () => void) {
  const from = a.volume, start = performance.now();
  const step = (t: number) => {
    const k = Math.min(1, (t - start) / FADE_MS);
    a.volume = Math.min(1, Math.max(0, from + (to - from) * k)); // rounding can go a hair below 0, which throws
    if (k < 1) requestAnimationFrame(step);
    else done?.();
  };
  requestAnimationFrame(step);
}

/** Play a track by name ("menu", "home", "office", "cafe"); the same track keeps playing. */
export function play(name: string) {
  if (name === currentName && current) return;
  const old = current;
  currentName = name;
  current = null;
  if (old) fade(old, 0, () => old.pause());
  if (!on) return;
  const a = new Audio(DIR + TRACKS[name]);
  a.loop = true;
  a.volume = 0;
  current = a;
  a.play().then(() => fade(a, level)).catch(() => {
    // not allowed yet: start on the first click anywhere
    if (waiting) return;
    waiting = true;
    window.addEventListener("pointerdown", () => {
      waiting = false;
      if (current === a) a.play().then(() => fade(a, level)).catch(() => {});
    }, { once: true });
  });
}

export function forWorld(w: World) {
  play(trackFor(w));
}

export const isOn = () => on;
export const volume = () => level;

/** Turn music on or off; remembered between visits. */
export function setOn(v: boolean) {
  on = v;
  localStorage.setItem("music", on ? "on" : "off");
  const name = currentName;
  if (!on && current) {
    const a = current;
    current = null;
    fade(a, 0, () => a.pause());
  } else if (on && name) {
    currentName = "";
    play(name);
  }
}

/** Music volume, 0 to 1; remembered between visits. */
export function setVolume(v: number) {
  level = v;
  localStorage.setItem("musicVolume", String(v));
  if (current) current.volume = Math.min(1, Math.max(0, v));
}
