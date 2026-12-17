// A headless Chrome that can only do what a person at the screen can: look (a screenshot), click at a point, type,
// press a key, scroll, wait. No page text, no HTML: whoever drives it sees the game only through the pictures.
// For the playtest (an AI playing the game). It listens for commands on a local port:
//
//   node scripts/eyes.mjs <game url> <folder for screenshots> [port]
//   curl "localhost:9333/click?x=500&y=300"          (add &button=right for a right-click)
//   curl "localhost:9333/type?text=hello"   curl "localhost:9333/key?k=Enter"   curl "localhost:9333/wait?s=5"
//   curl "localhost:9333/scroll?x=700&y=400&dy=-300"   curl "localhost:9333/hover?x=500&y=300"
//   curl "localhost:9333/shot?name=03"               saves <folder>/03.png and prints its path
import http from "node:http";
import puppeteer from "puppeteer-core";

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
  try {
    let msg = "ok";
    switch (q.pathname) {
      case "/click": await page.mouse.click(n("x"), n("y"), { button: q.searchParams.get("button") || "left" }); break;
      case "/type": await page.keyboard.type(q.searchParams.get("text"), { delay: 10 }); break;
      case "/key": await page.keyboard.press(q.searchParams.get("k")); break;
      case "/hover": await page.mouse.move(n("x"), n("y")); break;
      case "/scroll": await page.mouse.move(n("x"), n("y")); await page.mouse.wheel({ deltaY: n("dy") }); break;
      case "/wait": await new Promise((r) => setTimeout(r, n("s") * 1000)); break;
      case "/shot": msg = `${out}/${q.searchParams.get("name")}.png`; await page.screenshot({ path: msg }); break;
      case "/errors": msg = errors.join("\n") || "no page errors"; break;
      case "/quit": res.end("bye"); await browser.close(); process.exit(0);
      default: msg = "unknown command";
    }
    res.end(msg + "\n");
  } catch (e) {
    res.end("error: " + e.message + "\n");
  }
}).listen(Number(port), "127.0.0.1", () => console.log(`eyes on ${url}, port ${port}`));
