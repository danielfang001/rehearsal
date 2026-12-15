// The playthrough: a headless browser goes through the app the way a person would and checks each step.
// Run it with scripts/playthrough.sh (which starts a safe test copy of the app), not against your own servers.
//   node scripts/playthrough.mjs <app url> <screenshot folder>
// Prints one line per check, saves a numbered screenshot per step, and exits with 1 if anything failed.
// Chrome: set CHROME to its path if it isn't in the usual macOS place.

import puppeteer from "puppeteer-core";

const [URL = "http://localhost:5174", OUT = "playthrough"] = process.argv.slice(2);
const CHROME = process.env.CHROME ?? "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome";

const browser = await puppeteer.launch({ executablePath: CHROME, headless: "new",
  defaultViewport: { width: 1440, height: 900, deviceScaleFactor: 2 } });
const page = await browser.newPage();
const errors = [];
page.on("pageerror", (e) => errors.push(String(e)));
page.on("console", (m) => { if (m.type() === "error") errors.push(m.text()); });

let failed = 0, step = 0;
const wait = (ms) => new Promise((r) => setTimeout(r, ms));
const check = (ok, what) => { console.log(`${ok ? "ok  " : "FAIL"} ${what}`); if (!ok) failed++; };
const shot = async (name) => {
  const file = `${OUT}/${String(++step).padStart(2, "0")}-${name}.png`;
  await page.screenshot({ path: file });
  console.log(`     screenshot ${file}`);
};
const visible = (sel) => page.$eval(sel, (e) => !e.hidden && e.getBoundingClientRect().height > 0).catch(() => false);
const text = (sel) => page.$eval(sel, (e) => e.textContent ?? "").catch(() => "");
// wait until a condition holds in the page, up to ms
const until = (fn, ms = 15000, arg) => page.waitForFunction(fn, { timeout: ms }, arg).then(() => true, () => false);

try {
  // 1. start screen
  await page.goto(URL, { waitUntil: "networkidle0" });
  await wait(800);
  check(await visible("#start"), "start screen shows");
  const cards = await page.$$eval("#startList .lvl[data-id]", (els) => els.map((e) => e.dataset.id));
  check(cards.includes("new") && cards.includes("cafe"), `scenario cards listed (${cards.join(", ")})`);
  await page.keyboard.press("Escape");
  await wait(200);
  check(!(await visible("#pauseMenu")), "Esc on the start screen does nothing");
  await shot("start");

  // 2. play an example scenario
  await page.click('[data-id="cafe"]');
  await page.keyboard.press("Enter");
  check(await until(() => document.getElementById("start").hidden && document.querySelectorAll("#people .person").length > 0),
    "cafe scenario starts and shows its people");
  await wait(1500);
  await shot("game");

  // 3. say something and wait for the turn to finish
  const turn0 = await text("#turn");
  await page.click("#input");
  await page.keyboard.type("Hi, sorry I'm late.");
  await page.keyboard.press("Enter");
  check(await until((t) => document.getElementById("turn").textContent !== t, 20000, turn0), `a turn runs (${turn0} → ${await text("#turn")})`);
  check(await until(() => document.getElementById("log").textContent.includes("sorry I'm late"), 5000), "your line is in the log");
  await wait(2500); // let speech bubbles play
  await shot("after-say");

  // 4. pause menu
  await page.mouse.click(700, 450);
  await page.keyboard.press("Escape");
  await wait(300);
  check(await visible("#pauseMenu"), "Esc opens the pause menu");
  check(await visible("#restart"), "Restart is shown while playing");
  await shot("pause");
  await page.keyboard.press("Escape");
  await wait(300);
  check(!(await visible("#pauseMenu")), "Esc closes it again");

  // 4b. people get on with their lives: in the roommates scenario, waiting lets Sam and Jordan do their routines
  await page.click("#menuBtn");
  await page.click("#pzScenarios");
  await until(() => !document.getElementById("start").hidden, 5000);
  await page.click('[data-id="roommates"]');
  await page.keyboard.press("Enter");
  check(await until(() => document.getElementById("start").hidden && document.querySelectorAll("#people .person").length > 0),
    "roommates scenario starts");
  for (let i = 0; i < 2; i++) {
    const t = await text("#turn");
    await page.click("#waitBtn");
    await until((t) => document.getElementById("turn").textContent !== t && !document.getElementById("waitBtn").disabled, 20000, t);
  }
  await wait(6000); // let the walks and lines play
  const errandLines = await page.evaluate(() => fetch("/api/state").then((r) => r.json())
    .then((s) => s.world.log.filter((l) => l.errand).map((l) => l.text)));
  check(errandLines.length > 0, `waiting, people do their routines (${errandLines.slice(0, 3).join(" / ")})`);
  check((await text("#log")).includes("stirs the pasta") || (await text("#log")).includes("comes out of his room"),
    "their routine steps show in the log");
  await shot("routines");

  // 4b2. Plan detail (settings): Full shows how each step runs; Summary hides the steps
  await page.evaluate(() => { localStorage.setItem("planDetail", "full"); const el = document.getElementById("planDetail"); el.value = "full"; });
  await page.click("#modeBtn"); // Do
  await page.click("#input");
  await page.keyboard.type("stretch my arms");
  await page.keyboard.press("Enter");
  check(await until(() => !document.getElementById("preview").hidden && !!document.querySelector("#preview .how"), 10000)
        && (await text("#preview .how")).includes("if it fails: stop"), "Plan detail Full shows how each step runs");
  const how = await text("#preview .how");
  check(how.includes("stays put") && how.includes("min") && how.includes("no use: only words"),
        `Full shows where the step walks, its minutes, and that a step with no use changes nothing (${how})`);
  await shot("plan-full");
  await page.evaluate(() => { const el = document.getElementById("planDetail"); el.value = "summary"; el.dispatchEvent(new Event("change")); });
  check(await until(() => !document.querySelector("#preview ol"), 3000), "Plan detail Summary hides the steps");
  await page.evaluate(() => { const el = document.getElementById("planDetail"); el.value = "steps"; el.dispatchEvent(new Event("change")); });
  check(await until(() => !!document.querySelector("#preview ol") && !document.querySelector("#preview .how"), 3000), "Plan detail Steps shows steps only");
  await page.click("#pvCancel");
  if ((await page.evaluate(() => document.getElementById("modeBtn").textContent)) !== "Say") await page.click("#modeBtn");

  // 4c. things in hands are drawn: take an apple from the roommates' fruit bowl through its menu
  const took = await page.evaluate(async () => {
    const items = await fetch("/api/menu?x=21&y=9").then((r) => r.json());
    const it = items.find((i) => i.label.startsWith("Take an apple"));
    if (!it) return "no Take an apple in: " + items.map((i) => i.label).join(", ");
    await fetch("/api/act", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ plan: it.plan }) });
    return "";
  });
  check(!took, `the fruit bowl offers an apple ${took}`);
  const t4 = await text("#turn");
  await page.click("#waitBtn"); // the page picks up the new state
  await until((t) => document.getElementById("turn").textContent !== t && !document.getElementById("waitBtn").disabled, 20000, t4);
  await until(() => window.scene.pawns.get("you").hands.list.length > 0, 30000); // drawn once the turn's lines have played
  await wait(500);
  const hand = await page.evaluate(() => {
    const p = window.scene.pawns.get("you");
    const cam = window.scene.cameras.main, r = window.scene.game.canvas.getBoundingClientRect();
    const k = r.width / window.scene.game.canvas.width; // the canvas has more pixels than the page shows
    return { n: p.hands.list.length, x: r.left + (p.root.x - cam.worldView.x) * cam.zoom * k, y: r.top + (p.root.y - cam.worldView.y) * cam.zoom * k };
  });
  const holding = await page.evaluate(() => fetch("/api/state").then((r) => r.json()).then((s) => s.world.characters.find((c) => c.is_player).holding));
  check(holding.includes("an apple") && hand.n === 1, `the apple is in your hand and drawn there (${holding.join(", ")})`);
  // 4d. what's taken and given in one turn shows in between: take another apple and hand it to Sam; while the turn
  // plays, your hands hold two, and at the end one again
  const gave = await page.evaluate(async () => {
    const items = await fetch("/api/menu?x=21&y=9").then((r) => r.json());
    const it = items.find((i) => i.label.startsWith("Take an apple"));
    if (!it) return "no Take an apple";
    const plan = { ...it.plan, summary: "take an apple and hand it to Sam", steps: [...it.plan.steps,
      { text: "hand the apple to Sam", move_to: "", door: "", minutes: 0, use: "held:apple:Give {the} to {name}@sam", if_fails: "stop" }] };
    window.__most = 0;
    window.__watch = setInterval(() => { window.__most = Math.max(window.__most, window.scene.pawns.get("you").hands.list.length); }, 50);
    window.act({ plan }, "take an apple and hand it to Sam"); // as the page does it: the turn plays on the map
    return "";
  });
  check(!gave, `a second apple can be taken ${gave}`);
  const t5 = await text("#turn");
  await until((t) => document.getElementById("turn").textContent !== t, 20000, t5);
  await until(() => !window.scene.timers?.length, 30000);
  await wait(500);
  const most = await page.evaluate(() => { clearInterval(window.__watch); return window.__most; });
  const after = await page.evaluate(() => window.scene.pawns.get("you").hands.list.length);
  check(most === 2 && after === 1, `an apple taken and given in one turn shows in your hand in between (most ${most}, after ${after})`);
  await page.screenshot({ path: `${OUT}/${String(++step).padStart(2, "0")}-in-hand.png`,
    clip: { x: Math.max(0, hand.x - 90), y: Math.max(0, hand.y - 90), width: 180, height: 180 } });

  // 4d. a house with two floors: the Thanksgiving house has an upstairs; one floor is shown at a time
  await page.click("#menuBtn");
  await page.click("#pzScenarios");
  await until(() => !document.getElementById("start").hidden, 5000);
  await page.click('[data-id="thanksgiving"]');
  await page.keyboard.press("Enter");
  check(await until(() => !document.getElementById("floorBar").hidden && document.querySelectorAll("#floorBar button").length === 2, 10000),
    "a house with an upstairs gets floor buttons");
  await page.click('#floorBar button[data-floor="upstairs"]');
  await wait(600);
  check(await page.evaluate(() => window.scene.viewFloor === "upstairs"), "the upstairs button shows the upstairs");
  await shot("upstairs");
  await page.click('#people .person[data-id="marcus"]'); // he's out back, on the ground floor
  await wait(800);
  check(await page.evaluate(() => window.scene.viewFloor === ""), "clicking someone on another floor shows their floor");
  await page.click('#floorBar button[data-floor="upstairs"]');
  await wait(400);
  await page.keyboard.press("PageDown");
  await wait(400);
  check(await page.evaluate(() => window.scene.viewFloor === ""), "Page Down goes back to the ground floor");

  // 5. back to the scenario list, then the builder
  await page.click("#menuBtn");
  await page.click("#pzScenarios");
  check(await until(() => !document.getElementById("start").hidden, 5000), "Choose a scenario goes back to the start screen");
  await page.click('[data-id="new"]');
  await page.keyboard.press("Enter");
  check(await until(() => !document.getElementById("builder").hidden, 5000), "New scenario opens the builder");
  await page.type("#bInput", "Telling my two roommates I'm moving out, in our kitchen.");
  await page.click("#bSend");
  check(await until(() => !!document.querySelector("#bPeople details"), 30000), "the builder makes people (offline sample)");
  await wait(1500);
  await shot("builder");

  // 6. edit the map by hand: a sofa from the furniture bar, placed on the first free floor tile
  const before = await page.evaluate(() => fetch("/api/build").then((r) => r.json()).then((s) => s.world.room.furniture.length));
  await page.click('#bPalette button[data-k="sofa"]');
  const spot = await page.evaluate(async () => {
    const s = await (await fetch("/api/build")).json();
    const r = s.world.room;
    const used = new Set(r.furniture.flatMap((f) => { const t = []; for (let x = f.x - 1; x <= f.x + f.w; x++) for (let y = f.y - 1; y <= f.y + f.h; y++) t.push(`${x},${y}`); return t; }));
    for (let y = 1; y < r.height - 1; y++) for (let x = 1; x < r.width - 3; x++) {
      const ok = [0, 1, 2].every((d) => { const c = r.key[r.tiles[y][x + d]]; return c && !c.wall && c.area && !used.has(`${x + d},${y}`); });
      if (ok) return window.scene.tileToScreen([x + 1, y]);
    }
    return null;
  });
  check(!!spot, "found a free floor spot for the sofa");
  if (spot) {
    await page.mouse.click(spot[0], spot[1]);
    check(await until((n) => fetch("/api/build").then((r) => r.json()).then((s) => s.world.room.furniture.length > n), 5000, before),
      "placing a sofa adds it to the draft");
  }
  await wait(800);
  if (spot) { // pick the sofa: its panel previews the menu a player would get by right-clicking it
    await page.click('#bPalette button[data-b=""]'); // the Select tool
    await page.mouse.click(spot[0], spot[1]);
    check(await until(() => /Sit/.test(document.querySelector("#bPick .menuPreview")?.textContent ?? ""), 5000),
      "picking the sofa shows its right-click menu");
    // shift-click someone: the chat is now about the sofa and them
    const who = await page.evaluate(() => fetch("/api/build").then((r) => r.json()).then((s) => {
      const c = s.world.characters.find((c) => !c.is_player);
      return { id: c.id, at: window.scene.tileToScreen(c.pos) };
    }));
    await page.keyboard.down("Shift");
    await page.mouse.click(who.at[0], who.at[1]);
    await page.keyboard.up("Shift");
    check(await until(() => document.querySelectorAll("#bContext .chip").length === 2, 3000),
      "shift-click adds a person to what the chat is about (2 chips)");
    await page.type("#bInput", "Move them closer together.");
    await page.click("#bSend");
    check(await until(() => fetch("/api/build").then((r) => r.json()).then((s) =>
      s.chat.some((m) => m.who === "you" && /About what I picked on the map: sofa \(furniture id .+\); Sam \(person id/.test(m.text)))
      && document.getElementById("bContext").hidden, 15000),
      "sending tells the builder what's picked (ids and places), then clears the chips");
  }
  // a person's card (fields are locked while the builder works): edit their role, then open their library form with More
  await until(() => fetch("/api/build").then((r) => r.json()).then((s) => !s.running), 30000);
  await wait(1200);
  await page.evaluate(() => document.querySelector("#bPeople details:not(:first-child) summary")?.click());
  const role = await page.$("#bPeople details[open] [data-pf=role]");
  check(!!role, "a person's card has editable fields");
  if (role) {
    await role.evaluate((e) => { e.value = ""; e.focus(); });
    await role.type("the neighbour");
    await page.keyboard.press("Tab");
    check(await until(() => fetch("/api/build").then((r) => r.json()).then((s) => s.draft.characters.some((c) => c.role === "the neighbour")), 5000),
      "changing a role in the card changes the draft");
    check(await until(() => /Finally some quiet/.test(document.querySelector("#bPeople details[open]")?.textContent ?? ""), 5000),
      "the card lists what changes their mood (Mood from the place)");
    await page.evaluate(() => [...document.querySelectorAll("#bPeople details[open] [data-unbother]")].pop()?.scrollIntoView({ block: "center" }));
    await shot("builder-card");
    await page.click("#bPeople details[open] [data-more]"); // the role is saved by now; More closes the card
    check(await until(() => !document.getElementById("bLib").hidden && !!document.querySelector("#bLibForm [data-f=voice]"), 5000),
      "More opens their character library form");
    await wait(500);
    await shot("builder-person");
    await page.click("#bLibClose");
  }
  await shot("builder-edit");

  // 7. save and play the draft (its people go into the character library), then end and keep a memory
  await page.click("#bSave");
  check(await until(() => document.getElementById("builder").hidden && document.querySelectorAll("#people .person").length > 0, 10000),
    "Save and play starts the new scenario");
  const lib = await page.evaluate(() => fetch("/api/characters").then((r) => r.json()));
  check(lib.length > 0, `Save and play put its people in the library (${lib.map((c) => c.name).join(", ")})`);
  const turn1 = await text("#turn");
  await page.click("#input");
  await page.keyboard.type("I think I deserve a raise.");
  await page.keyboard.press("Enter");
  check(await until((t) => document.getElementById("turn").textContent !== t, 20000, turn1), "a turn runs in the new scenario");
  await wait(2500);
  const theirs = await page.evaluate(() => fetch("/api/state").then((r) => r.json()).then((s) => s.world.log.filter((l) =>
    ["speech", "action"].includes(l.kind) && s.world.characters.some((c) => c.id === l.speaker && c.profile && !c.is_player)).length));
  if (theirs) check(await page.$$eval("#log .fixbtn", (b) => b.length) > 0, "lines by people in the library have a 'wouldn't say that' button");
  else console.log("skip the 'wouldn't say that' button: no one in the library said or did anything this turn");
  await wait(2500);
  // the inspector shows what someone needs (the sample's Sam needs a coffee)
  await page.evaluate(() => [...document.querySelectorAll("#people .person")].find((e) => /Sam/.test(e.textContent ?? ""))?.click());
  check(await until(() => /Needs\s*coffee/.test(document.getElementById("inspector")?.textContent ?? ""), 5000),
    "the inspector shows their needs");
  await shot("inspector-needs");
  await page.mouse.click(700, 450);
  await page.keyboard.press("Escape");
  await wait(300);
  await page.click("#pzRemember");
  check(await until(() => !!document.querySelector("#remember .who"), 15000), "End and remember lists who can keep memories");
  if (!(await page.$("#remember .mem textarea"))) { // nothing proposed (they didn't hear you): add one by hand
    await page.click("#remember .who .add");
    await page.type("#remember .mem textarea", "You asked me for a raise.");
  }
  await shot("remember");
  const memo = await page.$eval("#remember .mem textarea", (t) => t.value);
  const owner = await page.$eval("#remember .who", (w) => w.dataset.profile);
  await page.click("#rmKeep");
  check(await until(() => !document.getElementById("start").hidden, 5000), "keeping them goes back to the start screen");
  const file = await page.evaluate((id) => fetch(`/api/characters/${id}`).then((r) => r.json()), owner);
  check(file.memories?.some((m) => m.text === memo), `the kept memory is in ${owner}'s character file ("${memo}")`);

  // 8. the Characters tab: make a character, fill in the form, change the face, add a relationship
  await page.click('.st-tabs button[data-tab="characters"]');
  check(await until(() => !!document.querySelector('#startList .lvl[data-id="new"]'), 5000), "the Characters tab shows");
  await page.evaluate(() => fetch("/api/characters", { method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ name: "Mom" }) })); // someone else to pick in Grandma's relationships
  await page.click('.st-tabs button[data-tab="characters"]');
  await wait(500); // the tab loads its list, then draws it
  await page.click('#startList .lvl[data-id="new"]');
  await page.type("#cNewName", "Grandma");
  await page.click("#cCreate");
  check(await until(() => !!document.querySelector('#startDetail textarea[data-f="about"]'), 5000), "a new character opens as a form");
  check(!!(await page.$("#cInterview")), "an empty character offers an interview");
  await page.type('#startDetail textarea[data-f="about"]', "Retired teacher. Hard of hearing, hates being fussed over.");
  await page.click("#startDetail .chead"); // leaving the field saves it
  await page.select('#startDetail select[data-look="hair"]', "bun");
  await page.select('#startDetail select[data-f="lets_go"]', "holds on for years");
  await wait(500);
  await page.click('#startDetail [data-add="relationships"]');
  await page.select('#startDetail [data-rows="relationships"] .row select[data-k="who"]', "you");
  await page.type('#startDetail [data-rows="relationships"] .row textarea[data-k="text"]', "her grandchild; calls every Sunday");
  await page.click("#startDetail .chead");
  await wait(600);
  const saved = await page.evaluate(() => fetch("/api/characters/grandma").then((r) => r.json()));
  check(saved.about?.startsWith("Retired teacher") && saved.looks?.hair === "bun" && saved.relationships?.[0]?.who === "you"
    && saved.lets_go === "holds on for years", "the form saves to the character file (about, face, grudges, relationship)");
  check((await text('#startList .lvl[data-id="grandma"] .about')).startsWith("Retired teacher"), "the card shows the new description");
  await shot("characters");
  const who = await page.$$eval('#startDetail [data-rows="relationships"] select[data-k="who"] option', (o) => o.map((x) => x.textContent));
  check(who.includes("You") && who.includes("Mom"), `Who lists you and the other characters (${who.join(", ")})`);
  await page.$eval('#startDetail [data-rows="relationships"]', (e) => e.scrollIntoView({ block: "center" }));
  await shot("characters-relationships");
  await page.click("#cDelete");
  await page.click("#cDelete");
  check(await until(() => !document.querySelector('#startList .lvl[data-id="grandma"]'), 5000), "Delete (clicked twice) removes the character");

  // the Objects tab: an inventory. A category rail, a grid of slots; arrow keys move through them
  await page.click('.st-tabs button[data-tab="objects"]');
  check(await until(() => !!document.querySelector('#startList .slot[data-id="apple"]'), 5000), "the Objects tab lists the apple");
  await page.click('#startList .rcat[data-cat="consumable"]');
  check(await until(() => !!document.querySelector('#startList .rcat.sub[data-cat="consumable/food"]'), 3000), "picking Consumables opens its sub-categories");
  await page.click('#startList .rcat[data-cat="consumable/food"]');
  check(await until(() => !!document.querySelector('#startList .rcat.sub[data-cat="consumable/food/fruit"]'), 3000), "a third level opens under Food");
  const inFood = await page.$$eval("#startList .slot", (els) => els.map((e) => e.dataset.id));
  check(inFood.includes("apple") && !inFood.includes("sofa") && !inFood.includes("beer"), `Food shows only food (${inFood.join(", ")})`);
  await page.click('#startList .slot[data-id="apple"]');
  check(await until(() => document.querySelector("#oCat")?.value === "consumable/food/fruit", 5000), "the apple shows its home category, fruit");
  check((await text("#startDetail")).includes("(finishes it, leaves apple core)"), "the apple's Eat says it finishes it and leaves a core");
  await shot("objects-apple");
  check(await until(() => (document.querySelector("#startDetail .opic img")?.naturalWidth ?? 0) > 50, 5000), "the picked object is drawn, large");
  await page.keyboard.press("ArrowRight");
  check(await until(() => document.querySelector("#startList .slot.sel")?.dataset.id !== "apple", 2000), "the arrow keys move to the next slot");
  await page.click('#startList .rcat[data-cat=""]');
  await wait(800); // the slot pictures load
  await shot("objects");
  await page.click('#startList .chip[data-f="other"]');
  check(await until(() => !document.querySelector('#startList .slot[data-id="apple"]'), 3000), "Not sorted hides sorted objects");
  await page.click('#startList .chip[data-f="needs"]');
  check(await until(() => !document.querySelector('#startList .slot[data-id="apple"]'), 3000), "Missing something hides complete kinds");
  await page.click('#startList .chip[data-f="all"]');
  await page.click('.st-tabs button[data-tab="scenarios"]');
} catch (e) {
  check(false, `the playthrough crashed: ${e.message}`);
  await shot("crash").catch(() => {});
}

// The map's drawing (browser) and the builder's pictures (Python) must agree, for every kind in every state.
try {
  await page.goto(`${URL}/drawtest.html`, { waitUntil: "networkidle0" });
  await until(() => window.drawtest?.done, 30000);
  const r = await page.evaluate(() => window.drawtest);
  const bad = (r?.results ?? []).filter((x) => !x.ok).map((x) => `${x.kind}${x.state ? ` (${x.state})` : ""} ${(x.differ * 100).toFixed(1)}%`);
  check(!!r && !r.error && r.results.length > 0 && !bad.length,
        `browser and Python draw every object the same (${r?.error ?? (bad.length ? "differ: " + bad.join(", ") : `${r?.results.length} looks`)})`);
  await shot("drawing-check");
} catch (e) {
  check(false, `the drawing check crashed: ${e.message}`);
}

check(errors.length === 0, `no errors in the page${errors.length ? ":\n       " + errors.join("\n       ") : ""}`);
await browser.close();
console.log(failed ? `\n${failed} check(s) failed` : "\nall checks passed");
process.exit(failed ? 1 : 0);
