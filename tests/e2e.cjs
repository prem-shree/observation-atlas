// End-to-end checks in a real browser against a running Atlas.
// node tests/e2e.cjs [url]   The web build needs NEXT_PUBLIC_TEST_HOOKS=1. Set ADMIN_TOKEN to include the admin checks.
const { chromium } = require("playwright");
const assert = require("node:assert/strict");
const URL_ = process.argv[2] ?? "http://127.0.0.1:3000";
const args = ["--use-gl=angle", "--use-angle=swiftshader", "--enable-unsafe-swiftshader", "--ignore-gpu-blocklist"];
const query = (p) => new URLSearchParams(new URL(p.url()).search);
const ready = (p) => p.waitForSelector("[data-ready]", { timeout: 25000 });
const visible = (p, t) => p.getByText(t).first().waitFor({ timeout: 10000 });

const tests = {
  async "loads, clusters and counts observations"(p) {
    await p.goto(URL_); await ready(p);
    await p.waitForFunction(() => window.__map.querySourceFeatures("obs").length > 20);
    assert.match(await p.getByTestId("visible-count").innerText(), /[\d,]+ in view/);
    assert.ok(await p.evaluate(() => window.__map.queryRenderedFeatures({ layers: ["clusters"] }).length > 5));
  },
  async "turning a layer off removes it from the map and the link"(p) {
    await p.goto(`${URL_}/?v=51.5,-0.12,10`); await ready(p);
    await p.waitForFunction(() => window.__map.queryRenderedFeatures({ layers: ["clusters", "points"] }).length > 10);
    for (const l of ["Public Webcams", "Airports & Aviation", "Maritime & Ports", "Weather Stations", "Satellite Tracking"]) await p.getByRole("switch", { name: `Show ${l}` }).click();
    await p.waitForFunction(() => /l=traffic_camera(&|$)/.test(location.search));
    await p.getByRole("switch", { name: "Show Traffic Cameras" }).click();
    await visible(p, "Every layer is off");
    await p.waitForFunction(() => window.__map.queryRenderedFeatures({ layers: ["clusters", "points"] }).length === 0);
  },
  async "search flies to an airport and opens it"(p) {
    await p.goto(URL_); await ready(p);
    await p.keyboard.press("/"); await p.keyboard.type("jfk"); await visible(p, "John F. Kennedy International Airport"); await p.keyboard.press("Enter");
    await p.getByRole("heading", { name: "John F. Kennedy International Airport" }).waitFor();
    await p.waitForFunction(() => /s=ourairports/.test(location.search) && /v=40\.6/.test(location.search));
    await visible(p, "Public domain");
  },
  async "clicking a marker opens its details; Escape closes them"(p) {
    await p.goto(`${URL_}/?v=51.6007,-0.0159,15&l=traffic_camera`); await ready(p);
    await p.waitForFunction(() => window.__map.queryRenderedFeatures({ layers: ["points"] }).length > 0);
    const at = await p.evaluate(() => { const m = window.__map, f = m.queryRenderedFeatures({ layers: ["points"] })[0], q = m.project(f.geometry.coordinates), r = m.getCanvas().getBoundingClientRect(); return [q.x + r.x, q.y + r.y]; });
    await p.mouse.click(...at);
    await visible(p, "Transport for London"); await visible(p, "Snapshot");
    await p.waitForFunction(() => { const i = document.querySelector("aside img"); return i && i.naturalWidth > 100; }, null, { timeout: 20000 });
    await p.keyboard.press("Escape"); await p.waitForFunction(() => !document.querySelector("aside"));
  },
  async "replay shows recorded history and says cameras have none"(p) {
    await p.goto(`${URL_}/?v=60,24.8,7`); await ready(p);
    await p.getByTitle("Show or hide the timeline").click();
    const s = p.getByRole("slider", { name: "Replay time" }), b = await s.boundingBox();
    await p.mouse.click(b.x + b.width - 8, b.y + 10);
    await p.waitForFunction(() => /t=\d{4}/.test(location.search)); await visible(p, "no archive");
    await p.getByRole("button", { name: "Back to now" }).click(); await p.waitForFunction(() => !/[?&]t=/.test(location.search));
  },
  async "globe, 3D and saved places survive a reload"(p) {
    await p.goto(`${URL_}/?v=35,20,3`); await ready(p);
    await p.getByRole("button", { name: "Globe" }).click(); await p.waitForFunction(() => window.__map.getProjection().type === "globe");
    await p.waitForFunction(() => window.__map.queryRenderedFeatures({ layers: ["clusters"] }).length > 5, null, { timeout: 8000 });
    await p.getByRole("button", { name: /Saved Locations/ }).click(); await p.fill("#save-name", "Test place"); await p.getByRole("button", { name: "Save", exact: true }).click();
    await p.waitForFunction(() => /g=1/.test(location.search)); await p.reload(); await ready(p);
    await p.waitForFunction(() => window.__map.getProjection().type === "globe"); await p.getByRole("button", { name: /Saved Locations/ }).click(); await visible(p, "Test place");
    assert.equal(query(p).get("g"), "1");
  },
  async "a server fault is explained and the app stays usable"(p) {
    await p.route("**/api/v1/observations/viewport**", (r) => r.fulfill({ status: 503, body: "{}" }));
    await p.goto(URL_); await ready(p); await p.getByRole("button", { name: "Retry" }).waitFor({ timeout: 15000 });
    await p.unroute("**/api/v1/observations/viewport**"); await p.getByRole("button", { name: "Retry" }).click();
    await p.waitForFunction(() => window.__map.querySourceFeatures("obs").length > 20);
  },
  async "stays usable when the tile and font server is unreachable"(p) {
    await p.route(/tiles\.openfreemap\.org|amazonaws\.com|gibs\.earthdata/, (r) => r.abort());
    await p.goto(URL_); await p.waitForSelector("[data-ready]", { timeout: 25000 });
    await p.waitForFunction(() => { const m = window.__map; return m.queryRenderedFeatures({ layers: ["land"] }).length > 0 && m.queryRenderedFeatures({ layers: ["clusters"] }).length > 5; }, null, { timeout: 15000 });
    if (process.env.SHOT) await p.screenshot({ path: process.env.SHOT });
  },
  async "hostile links are ignored"(p) {
    let popped = false; p.on("dialog", () => { popped = true; });
    await p.goto(`${URL_}/?v=<img src=x onerror=alert(1)>&s="><script>alert(1)</script>&l=__proto__&t=zzz`); await ready(p);
    assert.equal(popped, false); assert.equal(await p.locator("aside").count(), 0);
  },
  async "fits a phone without sideways scroll"(p) {
    await p.setViewportSize({ width: 375, height: 720 }); await p.goto(`${URL_}/?v=51.5,-0.12,11&s=tfl_jamcams:JamCams_00001.07450`); await ready(p); await visible(p, "Piccadilly Circus");
    assert.ok(await p.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
    await p.getByRole("button", { name: "Layers and menu" }).click(); await p.getByRole("switch", { name: "Show Weather Stations" }).click(); await p.waitForFunction(() => !/weather/.test(new URLSearchParams(location.search).get("l") ?? "weather"));
  },
  ...(process.env.ADMIN_TOKEN ? { async "admin sign-in is checked and sources are listed"(p) {
    await p.goto(`${URL_}/admin`); await p.fill("#token", "wrong-token"); await p.getByRole("button", { name: "Sign in" }).click(); await visible(p, "Invalid admin token");
    await p.fill("#token", process.env.ADMIN_TOKEN); await p.getByRole("button", { name: "Sign in" }).click(); await visible(p, "CelesTrak Orbital Elements");
  } } : {}),
};

(async () => {
  const browser = await chromium.launch({ args }), queue = Object.entries(tests); let failed = 0;
  // Software rendering is CPU-bound, so three pages at a time.
  await Promise.all([0, 1, 2].map(async () => {
    for (let t; (t = queue.shift());) {
      const ctx = await browser.newContext({ viewport: { width: 1280, height: 800 } }), p = await ctx.newPage(), bad = [];
      p.on("pageerror", (e) => bad.push(e.message)); p.on("console", (m) => { if (/Content Security Policy|Hydration/i.test(m.text())) bad.push(m.text()); });
      try { await t[1](p); assert.deepEqual(bad, [], "page errors"); console.log("ok  ", t[0]); }
      catch (e) { failed++; console.log("FAIL", t[0], "\n    ", e.message.split("\n").slice(0, 6).join("\n     ")); }
      await ctx.close();
    }
  }));
  await browser.close(); console.log(failed ? `${failed} failed` : "all passed"); process.exit(failed ? 1 : 0);
})();
