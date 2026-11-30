// Audio playback check (local only). Chrome with its NORMAL autoplay policy (no
// autoplay override); a fake microphone; the worker in REMOTE_TONE_TEST mode, which
// sends a generated tone and relays no caller audio. Measures, separately:
//   1. local test tone generated and sent to the output (Web Audio, no LiveKit)
//   2. ringtone generated while ringing
//   3. remote audio as played by the <audio> element (captureStream = element output)
// A headless browser cannot hear: these prove signal at each stage, not audibility.
import { chromium } from "playwright-core";

const BASE = process.env.E2E_BASE ?? "http://localhost:3000";
const CHROME = process.env.E2E_CHROME ?? "C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe";
const results = [];
const check = (name, ok, detail = "") => {
  results.push(ok);
  console.log(`${ok ? "PASS" : "FAIL"} ${name}${detail ? `  (${detail})` : ""}`);
};

const browser = await chromium.launch({
  executablePath: CHROME,
  headless: true,
  args: ["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream"],
});

const errors = [];
async function openPage(tag) {
  const ctx = await browser.newContext({ permissions: ["microphone"] });
  const page = await ctx.newPage();
  page.on("console", (m) => m.type() === "error" && errors.push(`[${tag}] ${m.text()}`));
  page.on("pageerror", (e) => errors.push(`[${tag}] pageerror ${e.message}`));
  await page.goto(BASE);
  return page;
}

// Peak level of the page's local tone graph over `ms`.
const localPeak = (page, ms) =>
  page.evaluate(async (dur) => {
    const a = window.__deadlineAudio;
    let p = 0;
    const end = performance.now() + dur;
    while (performance.now() < end) {
      p = Math.max(p, a.outputLevel());
      await new Promise((r) => setTimeout(r, 30));
    }
    return { peak: p, state: a.contextState() };
  }, ms);

// Peak level of what the <audio> element is actually outputting.
const elementPeak = (page, ms) =>
  page.evaluate(async (dur) => {
    const el = document.querySelector("audio");
    if (!el || !el.srcObject) return { peak: -1, paused: true };
    const stream = el.captureStream();
    const ac = new AudioContext();
    await ac.resume();
    const an = ac.createAnalyser();
    ac.createMediaStreamSource(stream).connect(an);
    const buf = new Float32Array(an.fftSize);
    let p = 0;
    const end = performance.now() + dur;
    while (performance.now() < end) {
      an.getFloatTimeDomainData(buf);
      let s = 0;
      for (const v of buf) s += v * v;
      p = Math.max(p, Math.sqrt(s / buf.length));
      await new Promise((r) => setTimeout(r, 50));
    }
    await ac.close();
    return { peak: p, paused: el.paused };
  }, ms);

const text = async (page, sel) => ((await page.locator(sel).first().textContent().catch(() => "")) ?? "").trim();

// 1. Local test tone (no LiveKit, no Deepgram)
const solo = await openPage("Solo");
await solo.locator("summary", { hasText: "Audio check" }).click(); // diagnostics are collapsed by default
await solo.getByRole("button", { name: "Test sound" }).click();
const tone = await localPeak(solo, 1300);
check("1. local test tone generated and sent to output", tone.peak > 0.02 && tone.state === "running",
  `peak=${tone.peak.toFixed(3)} engine=${tone.state}`);

// 2. Ringtone while waiting for the partner
const cedar = await openPage("Cedar");
await cedar.fill("#nick", "Cedar");
await cedar.getByRole("button", { name: "Pick up the handset" }).click();
await cedar.getByText(/Ringing/).waitFor({ timeout: 15000 });
const ring = await localPeak(cedar, 2500);
check("2. ringtone generated while Ringing", ring.peak > 0.02, `peak=${ring.peak.toFixed(3)} engine=${ring.state}`);

// 3. Remote audio as played by the element
const maple = await openPage("Maple");
await maple.fill("#nick", "Maple");
await maple.getByRole("button", { name: "Pick up the handset" }).click();
await Promise.all([cedar, maple].map((p) => p.getByText(/Connected ·/).waitFor({ timeout: 20000 })));
const ringAfter = await localPeak(cedar, 1500);
check("2b. ringtone stops once connected", ringAfter.peak < 0.005, `peak=${ringAfter.peak.toFixed(3)}`);
await new Promise((r) => setTimeout(r, 4500)); // let the tone queue fill and the panel update
for (const [name, p] of [["Cedar", cedar], ["Maple", maple]]) {
  const el = await elementPeak(p, 2500);
  const blocked = await text(p, '[data-testid="remote-blocked"]');
  const state = await text(p, '[data-testid="remote-element"]');
  const level = await text(p, '[data-testid="remote-level"]');
  check(`3. ${name}: remote audio playing from the <audio> element`,
    el.peak > 0.02 && !el.paused && blocked === "allowed",
    `element_peak=${el.peak.toFixed(3)} paused=${el.paused} panel="${state}" playback=${blocked} incoming=${level}`);
}

console.log(`console errors: ${errors.length}`);
for (const e of errors.slice(0, 8)) console.log(`  ${e}`);
await browser.close();
const passed = results.filter(Boolean).length;
console.log(`\n${passed}/${results.length} passed (signal at each stage; audibility needs a human)`);
process.exit(passed === results.length ? 0 : 1);
