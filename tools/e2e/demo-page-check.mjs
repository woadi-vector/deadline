// Click-through demo page check (static site, local only). Serves nothing itself: point DEMO_BASE at a
// static server for site/demo/. Walks every step at desktop and phone width, takes screenshots,
// presses play on both listening boxes, and checks: no page errors, no request leaves the page's own
// origin, the placeholder banner appears exactly when the audio isn't Deepgram-rendered.
//   DEMO_BASE=http://127.0.0.1:8770/ DEMO_SHOTS=<dir> node tools/e2e/demo-page-check.mjs
import { mkdirSync } from "node:fs";
import { chromium } from "playwright-core";
const BASE = process.env.DEMO_BASE ?? "http://127.0.0.1:8770/";
const CHROME = process.env.E2E_CHROME ?? "C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe";
const SHOTS = process.env.DEMO_SHOTS;
const EXPECT_PLACEHOLDER = process.env.DEMO_EXPECT_PLACEHOLDER === "1";
if (SHOTS) mkdirSync(SHOTS, { recursive: true });
const results = [];
const check = (name, ok, detail = "") => {
  results.push(ok);
  console.log(`${ok ? "PASS" : "FAIL"} ${name}${detail ? `  (${detail})` : ""}`);
};
const browser = await chromium.launch({ executablePath: CHROME, headless: true, args: ["--autoplay-policy=no-user-gesture-required"] });
const origin = new URL(BASE).origin;
for (const vp of [{ name: "desktop", width: 1280, height: 900 }, { name: "phone", width: 390, height: 844, isMobile: true, hasTouch: true }]) {
  const ctx = await browser.newContext({ viewport: { width: vp.width, height: vp.height }, isMobile: vp.isMobile, hasTouch: vp.hasTouch });
  const page = await ctx.newPage();
  const errors = [];
  const offsite = [];
  page.on("pageerror", (e) => errors.push(e.message));
  page.on("request", (r) => { if (!r.url().startsWith(origin) && !r.url().startsWith("data:")) offsite.push(r.url()); });
  await page.goto(BASE);
  const total = Number((await page.locator("#step-count").textContent()).match(/of (\d+)/)[1]);
  const titles = [];
  for (let k = 0; k < total; k++) {
    titles.push(await page.locator("#step-title").textContent());
    if (await page.locator(".listen").count()) {
      for (const box of await page.locator(".listen").all()) {
        await box.locator('[data-play="heard"]').click();
        await page.waitForTimeout(600);
      }
    }
    if (SHOTS) await page.screenshot({ path: `${SHOTS}/${vp.name}-${String(k + 1).padStart(2, "0")}.png`, fullPage: true });
    if (k < total - 1) await page.locator("#next").click();
  }
  const statusText = await page.evaluate(() => document.body.innerText);
  check(`${vp.name}: walked all ${total} steps`, titles.length === total && new Set(titles).size === total);
  check(`${vp.name}: no page errors`, errors.length === 0, errors.slice(0, 3).join(" | "));
  check(`${vp.name}: no request leaves the page's origin`, offsite.length === 0, offsite.slice(0, 3).join(" | "));
  const banner = await page.getByText(/PLACEHOLDER AUDIO/).count();
  check(`${vp.name}: placeholder banner ${EXPECT_PLACEHOLDER ? "shown" : "absent"}`, EXPECT_PLACEHOLDER ? banner > 0 : banner === 0);
  check(`${vp.name}: simulation label present`, /SIMULATION\./.test(statusText));
  const sw = await page.evaluate(() => document.documentElement.scrollWidth);
  check(`${vp.name}: no horizontal overflow`, sw <= vp.width, `scrollWidth=${sw}`);
  // back to step 3 and confirm playback reports what it played
  await page.locator('#dots button').nth(2).click();
  await page.locator('.listen [data-play="heard"]').first().click();
  await page.waitForTimeout(800);
  const st = await page.locator(".listen [data-status]").first().textContent();
  check(`${vp.name}: playback reports the recognition mode`, /Recognition:/.test(st), st.slice(0, 120));
  await ctx.close();
}
await browser.close();
const passed = results.filter(Boolean).length;
console.log(`\n${passed}/${results.length} passed (static demo page; simulation)`);
process.exit(passed === results.length ? 0 : 1);
