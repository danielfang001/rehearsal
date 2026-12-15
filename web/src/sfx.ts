// Short sound effects: clicks, speech blips, "your turn", mood up and down.
// Each file is loaded once and can play over itself, so quick lines don't cut each other off.
// Sound effects on/off and volume are in the pause menu's settings, next to music, and are remembered.

const DIR = "/audio/";
const SOUNDS = {
  click: "ui/ui_click.ogg",
  select: "ui/ui_select.ogg",
  confirm: "ui/ui_confirm.ogg",
  cancel: "ui/ui_cancel.ogg",
  open: "ui/ui_open.ogg",
  close: "ui/ui_close.ogg",
  error: "ui/ui_error.ogg",
  yourTurn: "ui/ui_your_turn.ogg",
  blip: "ui/ui_text_blip.ogg",
  blipYou: "ui/ui_text_blip_alt.ogg",
  notify: "ui/ui_notify_chime.wav",
  rewind: "ui/ui_rewind.ogg",
  moodUp: "mood/mood_up_soft.ogg",
  moodDown: "mood/mood_down.ogg",
} as const;
export type Sound = keyof typeof SOUNDS;

let on = localStorage.getItem("sfx") !== "off";
let level = Number(localStorage.getItem("sfxVolume") ?? 0.8);
let ctx: AudioContext | null = null;
const buffers = new Map<Sound, AudioBuffer>();

// Browsers keep audio locked until the first click or key press; make the context then.
function unlock() {
  if (!ctx) {
    ctx = new AudioContext();
    for (const name of Object.keys(SOUNDS) as Sound[]) load(name);
  }
  if (ctx.state === "suspended") ctx.resume().catch(() => {});
}
window.addEventListener("pointerdown", unlock, { capture: true });
window.addEventListener("keydown", unlock, { capture: true });

async function load(name: Sound) {
  try {
    const res = await fetch(DIR + SOUNDS[name]);
    buffers.set(name, await ctx!.decodeAudioData(await res.arrayBuffer()));
  } catch {
    // a missing or broken file just stays silent
  }
}

/** Play a sound once. gain scales it against the volume setting (0.5 = half as loud). */
export function play(name: Sound, gain = 1) {
  if (!on || !ctx || ctx.state !== "running") return;
  const buf = buffers.get(name);
  if (!buf) return;
  const src = ctx.createBufferSource();
  const g = ctx.createGain();
  g.gain.value = Math.min(1, Math.max(0, level * gain));
  src.buffer = buf;
  src.connect(g).connect(ctx.destination);
  src.start();
}

export const isOn = () => on;
export const volume = () => level;

/** Turn sound effects on or off; remembered between visits. */
export function setOn(v: boolean) {
  on = v;
  localStorage.setItem("sfx", on ? "on" : "off");
}

/** Sound effects volume, 0 to 1; remembered between visits. */
export function setVolume(v: number) {
  level = v;
  localStorage.setItem("sfxVolume", String(v));
}
