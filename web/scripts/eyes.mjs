// A headless Chrome that can only do what a person at the screen can do with a mouse and keyboard, and nothing else:
// no page text, no HTML. Whoever drives it sees the game only through screenshots. For the playtest (an AI playing).
//
//   node scripts/eyes.mjs <game url> <folder for screenshots> [port]
//
// Commands, on a local port (curl "localhost:9333/<command>?..."):
//   Mouse    click?x&y[&button=right|middle][&count=2]   (count=2 is a double-click)
//            hover?x&y                                     move the mouse there (tooltips, faded bubbles)
//            drag?x&y&tox&toy[&button=right]              press, move in steps, release (pan the map, sliders)
//            down?x&y[&button]  up?[button]               press or release on its own
//            scroll?x&y&dy[&dx]                            the wheel over that point: the map zooms, the log or a
//                                                          panel scrolls, whatever is under the mouse
//   Keyboard type?text   key?k   (one press: Enter, Tab, Escape, ArrowUp, Shift+Enter, Control+a...)
//            hold?k&ms                                     hold a key (W/A/S/D pans the map)
//   Look     shot?name                                     the whole screen, saved as <folder>/<name>.png
//            zoom?name&x&y&w&h                             a part of the screen, enlarged 2x (leaning closer)
//   Other    wait?s   resize?w&h   errors   quit
import http from "node:http";
import puppeteer from "puppeteer-core";

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

const [url, out, port = "9333"] = process.argv.slice(2);
const CHROME = process.env.CHROME ?? "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome";
const browser = await puppeteer.launch({ executablePath: CHROME, headless: "new", defaultViewport: { width: 1440, height: 900 } });
const page = await browser.newPage();
const errors = [];
page.on("pageerror", (e) => errors.push(String(e)));
await page.goto(url, { waitUntil: "networkidle2" });

http.createServer(async (req, res) => {
  const q = new URL(req.url, "http://x");
  const n = (k) => Number(q.searchParams.get(k));
  const btn = () => q.searchParams.get("button") || "left";
  try {
    let msg = "ok";
    switch (q.pathname) {
      case "/click": await page.mouse.click(n("x"), n("y"), { button: btn(), count: n("count") || 1 }); break;
      case "/hover": await page.mouse.move(n("x"), n("y"), { steps: 5 }); break;
      case "/drag":
        await page.mouse.move(n("x"), n("y"));
        await page.mouse.down({ button: btn() });
        await page.mouse.move(n("tox"), n("toy"), { steps: 20 });
        await page.mouse.up({ button: btn() });
        break;
      case "/down": await page.mouse.move(n("x"), n("y")); await page.mouse.down({ button: btn() }); break;
      case "/up": await page.mouse.up({ button: btn() }); break;
      case "/scroll": await page.mouse.move(n("x"), n("y")); await page.mouse.wheel({ deltaY: n("dy") || 0, deltaX: n("dx") || 0 }); break;
      case "/type": await page.keyboard.type(q.searchParams.get("text"), { delay: 10 }); break;
      case "/key": {
        const keys = q.searchParams.get("k").split("+");  // "Shift+Enter": hold the first ones, press the last
        for (const k of keys.slice(0, -1)) await page.keyboard.down(k);
        await page.keyboard.press(keys.at(-1));
        for (const k of keys.slice(0, -1).reverse()) await page.keyboard.up(k);
        break;
      }
      case "/hold": await page.keyboard.down(q.searchParams.get("k")); await sleep(n("ms") || 500); await page.keyboard.up(q.searchParams.get("k")); break;
      case "/wait": await sleep(n("s") * 1000); break;
      case "/shot": msg = `${out}/${q.searchParams.get("name")}.png`; await page.screenshot({ path: msg }); break;
      case "/zoom": {
        msg = `${out}/${q.searchParams.get("name")}.png`;
        const clip = { x: n("x"), y: n("y"), width: n("w"), height: n("h"), scale: 2 };
        await page.screenshot({ path: msg, clip });
        break;
      }
      case "/resize": await page.setViewport({ width: n("w"), height: n("h") }); break;
      case "/errors": msg = errors.join("\n") || "no page errors"; break;
      case "/quit": res.end("bye"); await browser.close(); process.exit(0);
      default: msg = "unknown command";
    }
    res.end(msg + "\n");
  } catch (e) {
    res.end("error: " + e.message + "\n");
  }
}).listen(Number(port), "127.0.0.1", () => console.log(`eyes on ${url}, port ${port}`));
