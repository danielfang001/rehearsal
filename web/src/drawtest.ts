// The drawing check (drawtest.html): the browser and the backend each draw every kind of object in every state,
// and this page compares them cell by cell. The playthrough reads window.drawtest.
import Phaser from "phaser";
import { drawObject, KINDS, loadCatalog } from "./catalog";

const T = 48; // pixels per tile, as on the map
const MARGIN = 12; // as picture.MARGIN
const FLOOR = 0xc9a27a; // as picture.FLOOR_BG
const LIMIT = 0.02; // a cell fails if more than 2% of its pixels differ clearly (edges smooth a little differently)

interface Cell { kind: string; state: string; x: number; y: number; w: number; h: number }
interface Result { kind: string; state: string; differ: number; ok: boolean }
declare global { interface Window { drawtest?: { done: boolean; results: Result[]; error?: string } } }

function figure(title: string, el: HTMLElement) {
  const f = document.createElement("figure");
  f.innerHTML = `<figcaption>${title}</figcaption>`;
  f.append(el);
  document.getElementById("out")!.append(f);
}

async function main() {
  await loadCatalog();
  const sheet: { png: string; cells: Cell[] } = await (await fetch("/api/catalog/sheet")).json();
  const W = Math.max(...sheet.cells.map((c) => c.x + c.w));
  const H = Math.max(...sheet.cells.map((c) => c.y + c.h));

  // the browser's drawing, with the map's code, on a canvas we can read back
  const browser = await new Promise<HTMLCanvasElement>((done) => {
    new Phaser.Game({
      type: Phaser.CANVAS, width: W, height: H, backgroundColor: FLOOR, parent: undefined,
      banner: false, render: { preserveDrawingBuffer: true },
      scene: {
        create(this: Phaser.Scene) {
          for (const c of sheet.cells) {
            const k = KINDS[c.kind];
            drawObject(this.add.graphics(), c.kind, "", c.x + MARGIN, c.y + MARGIN, k.size[0], k.size[1], T,
                       { state: c.state || undefined, wall: "flat", floor: FLOOR });
          }
          this.game.events.once("postrender", () => done(this.game.canvas));
        },
      },
    });
  });
  const mine = browser.getContext("2d")!.getImageData(0, 0, W, H).data;

  // the backend's drawing
  const img = new Image();
  img.src = "data:image/png;base64," + sheet.png;
  await img.decode();
  const py = document.createElement("canvas");
  py.width = W;
  py.height = H;
  py.getContext("2d")!.drawImage(img, 0, 0);
  const theirs = py.getContext("2d")!.getImageData(0, 0, W, H).data;

  // compare, cell by cell; mark differing pixels red
  const diff = document.createElement("canvas");
  diff.width = W;
  diff.height = H;
  const dctx = diff.getContext("2d")!;
  const dimg = dctx.createImageData(W, H);
  const results: Result[] = [];
  for (const c of sheet.cells) {
    let bad = 0;
    for (let y = c.y; y < c.y + c.h; y++)
      for (let x = c.x; x < c.x + c.w; x++) {
        const i = (y * W + x) * 4;
        const d = Math.max(Math.abs(mine[i] - theirs[i]), Math.abs(mine[i + 1] - theirs[i + 1]), Math.abs(mine[i + 2] - theirs[i + 2]));
        const off = d > 48;
        if (off) bad++;
        dimg.data.set(off ? [255, 40, 40, 255] : [mine[i] / 3, mine[i + 1] / 3, mine[i + 2] / 3, 255], i);
      }
    const differ = bad / (c.w * c.h);
    results.push({ kind: c.kind, state: c.state, differ, ok: differ <= LIMIT });
  }
  dctx.putImageData(dimg, 0, 0);
  figure("Browser", browser);
  figure("Backend (Python)", py);
  figure("Differences in red", diff);
  const failed = results.filter((r) => !r.ok);
  const res = document.getElementById("result")!;
  res.textContent = failed.length
    ? `${failed.length} differ: ` + failed.map((r) => `${r.kind}${r.state ? ` (${r.state})` : ""} ${(r.differ * 100).toFixed(1)}%`).join(", ")
    : `All ${results.length} match.`;
  res.className = failed.length ? "bad" : "";
  window.drawtest = { done: true, results };
}

main().catch((e) => (window.drawtest = { done: true, results: [], error: String(e) }));
