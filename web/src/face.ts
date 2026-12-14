// Draws a person's portrait from their looks (made in backend/src/rehearsal/looks.py): head and shoulders,
// front-facing, in the plain flat style of RimWorld's colonist portraits. One SVG string, used for the start
// screen, the people bar, the builder and (as a texture) the pawns on the map.

export interface Looks {
  species?: string; // "person" (default) or any animal: "dog", "cat", "bird", ...
  breed?: string;
  ears?: string; // animals: floppy / pointy / long / none
  size?: string; // animals: small / medium / large
  marking_hex?: string; // animals: muzzle, chest and other markings (a bird's beak)
  presentation?: string;
  skin?: string;
  hair: string;
  hair_color?: string;
  beard: string | null;
  glasses: boolean | null;
  age?: string;
  skin_hex: string;
  hair_hex: string;
}

// the choices for each part, for face editors (match backend/src/rehearsal/looks.py)
export const HAIRS = ["short", "buzz", "side part", "curly", "long", "ponytail", "bun", "bob", "afro", "bald"];
export const HAIR_COLORS = ["black", "dark brown", "brown", "auburn", "red", "blonde", "light blonde", "grey", "white"];
export const SKINS = ["pale", "light", "medium", "olive", "tan", "brown", "dark"];
export const BEARDS = ["", "stubble", "full", "moustache", "goatee"];
export const AGES = ["", "young", "adult", "older"];

const OUT = "#2a2420"; // outline, like RimWorld's dark line around everything

function shade(hex: string, f: number) {
  const n = parseInt(hex.slice(1), 16);
  const c = (v: number) => Math.max(0, Math.min(255, Math.round(v * f)));
  return `#${[(n >> 16) & 255, (n >> 8) & 255, n & 255].map((v) => c(v).toString(16).padStart(2, "0")).join("")}`;
}

/** Hair behind the head (drawn first). */
function hairBack(style: string, h: string) {
  const o = `fill="${h}" stroke="${OUT}" stroke-width="1.5"`;
  switch (style) {
    case "long": return `<path d="M17 26 Q16 46 20 52 L44 52 Q48 46 47 26 Z" ${o}/>`;
    case "bob": return `<path d="M17.5 26 Q17 40 21 42 L43 42 Q47 40 46.5 26 Z" ${o}/>`;
    case "afro": return `<circle cx="32" cy="24" r="19" ${o}/>`;
    case "ponytail": return `<path d="M44 22 Q55 26 51 42 Q47 36 44 32 Z" ${o}/>`;
    case "bun": return `<circle cx="32" cy="9.5" r="6" ${o}/>`;
    case "curly": return [14, 21, 32, 43, 50].map((x, i) => `<circle cx="${x}" cy="${[27, 16, 12, 16, 27][i]}" r="7" ${o}/>`).join("");
    default: return "";
  }
}

/** Hair on top of the head. */
function hairFront(style: string, h: string) {
  const o = `fill="${h}" stroke="${OUT}" stroke-width="1.5" stroke-linejoin="round"`;
  switch (style) {
    case "bald": return "";
    case "buzz": return `<path d="M18.5 25 Q19 11 32 11 Q45 11 45.5 25 Q40 18 32 18 Q24 18 18.5 25 Z" fill="${h}" opacity="0.75"/>`;
    case "side part": return `<path d="M18 27 Q17 10 32 10 Q47 10 46 27 Q44 19 38 17 Q30 21 20 20 Q19 23 18 27 Z" ${o}/>`;
    case "afro": return `<path d="M18 24 Q20 13 32 13 Q44 13 46 24 Q40 19 32 19 Q24 19 18 24 Z" ${o}/>`;
    case "curly": return `<path d="M18 25 Q19 12 32 12 Q45 12 46 25 Q42 18 37 20 Q32 16 27 20 Q22 18 18 25 Z" ${o}/>`;
    case "long": case "bob": case "ponytail": case "bun":
      return `<path d="M17.5 28 Q16 10 32 10 Q48 10 46.5 28 Q45 19 40 17 Q32 20 24 17 Q19 19 17.5 28 Z" ${o}/>`;
    default: // short
      return `<path d="M18 25 Q17 10 32 10 Q47 10 46 25 Q43 18 32 18 Q21 18 18 25 Z" ${o}/>`;
  }
}

function beard(style: string | null, h: string, skin: string) {
  const o = `fill="${h}" stroke="${OUT}" stroke-width="1.2" stroke-linejoin="round"`;
  switch (style) {
    case "stubble": return `<path d="M19.5 31 Q21 43 32 44 Q43 43 44.5 31 Q41 37 32 37.5 Q23 37 19.5 31 Z" fill="${h}" opacity="0.35"/>`;
    case "full": return `<path d="M19 29 Q20 45 32 46 Q44 45 45 29 Q42 37 37 36 Q32 34 27 36 Q22 37 19 29 Z" ${o}/>`
      + `<path d="M29 39.5 Q32 41 35 39.5" stroke="${shade(skin, 0.55)}" stroke-width="1.4" fill="none" stroke-linecap="round"/>`;
    case "moustache": return `<path d="M27 36.5 Q32 33.5 37 36.5 Q32 35.5 27 36.5 Z" ${o}/>`;
    case "goatee": return `<path d="M28.5 40 Q32 46 35.5 40 Q32 42 28.5 40 Z" ${o}/><path d="M28 36.5 Q32 34 36 36.5" ${o} fill="none"/>`;
    default: return "";
  }
}

const BIRDS = ["bird", "parrot", "chicken", "duck", "pigeon", "crow", "owl", "goose", "hen"];

/** An animal, front-facing, built from coat, markings and ear shape, so any breed or species works.
 *  Dogs and cats wear a collar in their colour; birds get a beak and wings instead of ears and a muzzle. */
function animalSVG(lk: Looks, color: string, opts: { mood?: number; bg?: string; px?: number }) {
  const sp = (lk.species ?? "").toLowerCase();
  const coat = lk.hair_hex || "#8a6a44", mark = lk.marking_hex || shade(coat, 1.35);
  const o = `stroke="${OUT}" stroke-width="1.5" stroke-linejoin="round"`;
  const happy = opts.mood === undefined || opts.mood >= 55;
  const size = opts.px ? ` width="${opts.px}" height="${opts.px}"` : "";
  // on a dark coat, a light ring keeps the eyes visible
  const dark = parseInt(coat.slice(1, 3), 16) + parseInt(coat.slice(3, 5), 16) + parseInt(coat.slice(5, 7), 16) < 200;
  const eyes = (dark ? `<circle cx="26" cy="23" r="2.9" fill="#6a5a4a"/><circle cx="38" cy="23" r="2.9" fill="#6a5a4a"/>` : "")
    + `<circle cx="26" cy="23" r="1.9" fill="${OUT}"/><circle cx="38" cy="23" r="1.9" fill="${OUT}"/>`
    + `<circle cx="26.6" cy="22.4" r="0.6" fill="#fff"/><circle cx="38.6" cy="22.4" r="0.6" fill="#fff"/>`
    + (happy ? "" : `<path d="M23 19.5 L28 20.5 M41 19.5 L36 20.5" stroke="${OUT}" stroke-width="1.2" stroke-linecap="round"/>`);
  let out = `<svg viewBox="0 0 64 64"${size} xmlns="http://www.w3.org/2000/svg">` + (opts.bg ? `<rect width="64" height="64" fill="${opts.bg}"/>` : "");
  if (BIRDS.includes(sp)) {
    return out
      + `<ellipse cx="32" cy="52" rx="17" ry="14" fill="${coat}" ${o}/>`
      + `<path d="M15 50 Q10 58 18 62 L24 54 Z M49 50 Q54 58 46 62 L40 54 Z" fill="${shade(coat, 0.8)}" ${o}/>`
      + `<circle cx="32" cy="27" r="13" fill="${coat}" ${o}/>`
      + eyes + `<path d="M28 29 L36 29 L32 37 Z" fill="${mark}" ${o}/></svg>`;
  }
  const collar = sp === "dog" || sp === "cat";
  const ears = lk.ears === "pointy"
    ? `<path d="M17 22 L15 5 L28 15 Z" fill="${coat}" ${o}/><path d="M47 22 L49 5 L36 15 Z" fill="${coat}" ${o}/>`
      + `<path d="M19 18 L18 9 L25 15 Z" fill="${shade(coat, 0.75)}"/><path d="M45 18 L46 9 L39 15 Z" fill="${shade(coat, 0.75)}"/>`
    : lk.ears === "long"
      ? `<path d="M19 15 Q8 18 10 42 Q16 46 21 38 Z" fill="${shade(coat, 0.8)}" ${o}/><path d="M45 15 Q56 18 54 42 Q48 46 43 38 Z" fill="${shade(coat, 0.8)}" ${o}/>`
      : lk.ears === "none" ? ""
        : `<path d="M19 15 Q9 17 11 33 Q16 37 21 29 Z" fill="${shade(coat, 0.85)}" ${o}/><path d="M45 15 Q55 17 53 33 Q48 37 43 29 Z" fill="${shade(coat, 0.85)}" ${o}/>`;
  const cat = sp === "cat";
  out += `<path d="M12 64 Q13 47 24 44 L40 44 Q51 47 52 64 Z" fill="${coat}" ${o}/>`
    + `<path d="M25 64 Q26 50 32 48 Q38 50 39 64 Z" fill="${mark}"/>`
    + (collar ? `<path d="M22 45 Q32 50 42 45" fill="none" stroke="${color}" stroke-width="3.2" stroke-linecap="round"/>`
      + `<circle cx="32" cy="49" r="1.8" fill="#e0c060" stroke="${OUT}" stroke-width="0.8"/>` : "")
    + ears
    + `<ellipse cx="32" cy="25" rx="14" ry="${cat ? 13 : 14}" fill="${coat}" ${o}/>`
    + (cat
      ? `<ellipse cx="32" cy="31.5" rx="6" ry="4.5" fill="${mark}"/>` + eyes
        + `<path d="M30.5 29 L33.5 29 L32 31 Z" fill="#d9808a" stroke="${OUT}" stroke-width="0.8"/>`
        + `<path d="M32 31 L32 32.5 M29.5 33.5 Q32 35 34.5 33.5" stroke="${OUT}" stroke-width="1" fill="none" stroke-linecap="round"/>`
        + `<path d="M25 31 L15 29.5 M25 32.5 L15 33.5 M39 31 L49 29.5 M39 32.5 L49 33.5" stroke="${OUT}" stroke-width="0.6" opacity="0.7"/>`
      : `<ellipse cx="32" cy="34" rx="8.5" ry="7" fill="${mark}" ${o}/>` + eyes
        + `<ellipse cx="32" cy="30.5" rx="3.2" ry="2.3" fill="${OUT}"/>`
        + `<path d="M32 32.8 L32 35 M28.5 35.5 Q32 38 35.5 35.5" stroke="${OUT}" stroke-width="1.2" fill="none" stroke-linecap="round"/>`
        + (happy && sp === "dog" ? `<path d="M30 36.6 Q32 42 34 36.6 Z" fill="#d9707a" stroke="${OUT}" stroke-width="0.9"/>` : ""))
    + `</svg>`;
  return out;
}

/** mood 0..100 bends the mouth (none = a small neutral line). */
export function faceSVG(lk: Looks, shirt: string, opts: { mood?: number; bg?: string; px?: number } = {}) {
  if (lk.species && lk.species !== "person") return animalSVG(lk, shirt, opts);
  const skin = lk.skin_hex || "#eec1a0", h = lk.hair_hex || "#3b2a20";
  const m = opts.mood;
  const mouth = m === undefined || (m >= 40 && m < 65) ? `<path d="M29 39 L35 39"`
    : m >= 65 ? `<path d="M28.5 38.5 Q32 41.5 35.5 38.5"` : `<path d="M28.5 40.5 Q32 37.8 35.5 40.5"`;
  const showMouth = lk.beard !== "full";
  const size = opts.px ? ` width="${opts.px}" height="${opts.px}"` : "";
  return `<svg viewBox="0 0 64 64"${size} xmlns="http://www.w3.org/2000/svg">`
    + (opts.bg ? `<rect width="64" height="64" fill="${opts.bg}"/>` : "")
    // shoulders in their colour
    + `<path d="M8 64 Q9 49 22 46 L42 46 Q55 49 56 64 Z" fill="${shirt}" stroke="${OUT}" stroke-width="1.5"/>`
    + `<path d="M26 46 Q32 51 38 46" fill="${shade(skin, 0.9)}" stroke="${OUT}" stroke-width="1.2"/>`
    + hairBack(lk.hair, h)
    // head
    + `<ellipse cx="32" cy="28" rx="14" ry="15.5" fill="${skin}" stroke="${OUT}" stroke-width="1.5"/>`
    + `<ellipse cx="17.6" cy="29" rx="2" ry="3" fill="${shade(skin, 0.92)}" stroke="${OUT}" stroke-width="1"/>`
    + `<ellipse cx="46.4" cy="29" rx="2" ry="3" fill="${shade(skin, 0.92)}" stroke="${OUT}" stroke-width="1"/>`
    + beard(lk.beard, h, skin)
    // eyes and brows
    + `<circle cx="26.5" cy="29" r="1.7" fill="${OUT}"/><circle cx="37.5" cy="29" r="1.7" fill="${OUT}"/>`
    + `<path d="M24 25 L29 24.6 M35 24.6 L40 25" stroke="${shade(h, 0.8)}" stroke-width="1.4" stroke-linecap="round"/>`
    + (showMouth ? `${mouth} stroke="${shade(skin, 0.5)}" stroke-width="1.4" fill="none" stroke-linecap="round"/>` : "")
    + (lk.glasses ? `<g fill="none" stroke="${OUT}" stroke-width="1.3"><circle cx="26.5" cy="29" r="4"/><circle cx="37.5" cy="29" r="4"/><path d="M30.5 29 L33.5 29 M22.5 28.5 L18.5 27.5 M41.5 28.5 L45.5 27.5"/></g>` : "")
    + hairFront(lk.hair, h)
    + `</svg>`;
}

/** As an <img> data URL, for canvases and Phaser textures. */
export function faceURL(lk: Looks, shirt: string, opts: { mood?: number; bg?: string; px?: number } = {}) {
  return `data:image/svg+xml;charset=utf-8,${encodeURIComponent(faceSVG(lk, shirt, opts))}`;
}
