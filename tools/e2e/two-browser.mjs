// Two-browser end-to-end check (local only). Uses the installed Chrome with a fake
// microphone (synthetic beeps), so no human speech is involved and nothing is recorded.
//
// Phase 1: two callers pick up -> both must reach "Connected" and receive non-silent
//          relayed audio on their <audio> sink.
// Phase 2: after the worker is stopped (signalled by creating .worker-stopped), both
//          callers must leave "ringing/reconnecting" for "Operator unavailable", and a
//          new pick-up must show "Operator unavailable" immediately.
import { existsSync, rmSync, writeFileSync } from "node:fs";
import { chromium } from "playwright-core";

const BASE = process.env.E2E_BASE ?? "http://localhost:3000";
const CHROME = process.env.E2E_CHROME ?? "C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe";
const SIGNAL = new URL("./.worker-stopped", import.meta.url);
const results = [];
const check = (name, ok, detail = "") => {
  results.push(ok);
  console.log(`${ok ? "PASS" : "FAIL"} ${name}${detail ? `  (${detail})` : ""}`);
};

if (existsSync(SIGNAL)) rmSync(SIGNAL);

const browser = await chromium.launch({
  executablePath: CHROME,
  headless: true,
  args: [
    "--use-fake-ui-for-media-stream",
    "--use-fake-device-for-media-stream",
    "--autoplay-policy=no-user-gesture-required",
  ],
});

const consoleErrors = [];
async function caller(nickname) {
  const ctx = await browser.newContext({ permissions: ["microphone"] });
  const page = await ctx.newPage();
  page.on("console", (m) => m.type() === "error" && consoleErrors.push(`[${nickname}] ${m.text()}`));
  page.on("pageerror", (e) => consoleErrors.push(`[${nickname}] pageerror ${e.message}`));
  await page.goto(BASE);
  await page.fill("#nick", nickname);
  await page.getByRole("button", { name: /pick up the handset|try again/i }).click();
  return page;
}

async function stateText(page) {
  return (await page.locator(".status .state").first().textContent({ timeout: 2000 }).catch(() => "")) ?? "";
}

// RMS of what the page actually plays from the worker's cleaned track.
async function measureRms(page, ms) {
  return page.evaluate(async (dur) => {
    const el = document.querySelector("audio");
    if (!el || !el.srcObject) return -1;
    const ac = new AudioContext();
    await ac.resume();
    const src = ac.createMediaStreamSource(el.srcObject);
    const an = ac.createAnalyser();
    an.fftSize = 2048;
    src.connect(an);
    const buf = new Float32Array(an.fftSize);
    let max = 0;
    const end = performance.now() + dur;
    while (performance.now() < end) {
      an.getFloatTimeDomainData(buf);
      let s = 0;
      for (const v of buf) s += v * v;
      max = Math.max(max, Math.sqrt(s / buf.length));
      await new Promise((r) => setTimeout(r, 50));
    }
    await ac.close();
    return max;
  }, ms);
}

// ---- Phase 1: connect ----
const cedar = await caller("Cedar");
await cedar.getByText(/Ringing/).waitFor({ timeout: 15000 }).catch(() => {});
check("Cedar alone shows Ringing (operator present, partner absent)", /Ringing/.test(await stateText(cedar)),
  await stateText(cedar));

const maple = await caller("Maple");
const t0 = Date.now();
const ok = await Promise.all(
  [cedar, maple].map((p) => p.getByText(/Connected ·/).waitFor({ timeout: 20000 }).then(() => true, () => false)),
);
check("both callers reach Connected", ok.every(Boolean),
  `Cedar="${await stateText(cedar)}" Maple="${await stateText(maple)}" after ${Date.now() - t0}ms`);

// wait past the 2.5 s holdback, then listen for relayed (cleaned) audio
await new Promise((r) => setTimeout(r, 3500));
const [rmsC, rmsM] = await Promise.all([measureRms(cedar, 4000), measureRms(maple, 4000)]);
check("each caller receives non-silent relayed audio", rmsC > 0.005 && rmsM > 0.005,
  `peakRMS Cedar=${rmsC.toFixed(4)} Maple=${rmsM.toFixed(4)}`);

// ---- Phase 2: operator disappears ----
// If E2E_WORKER_PID is given, terminate the worker abruptly (crash-like loss);
// otherwise wait for an external .worker-stopped signal.
// On Windows a venv python.exe is a launcher with a child interpreter: pass all PIDs.
const workerPids = (process.env.E2E_WORKER_PID || "").split(",").map(Number).filter(Boolean);
if (workerPids.length) {
  for (const pid of workerPids) {
    try {
      process.kill(pid);
      console.log(`terminated worker pid ${pid}`);
    } catch (e) {
      console.log(`could not terminate pid ${pid}: ${e.message}`);
    }
  }
  writeFileSync(SIGNAL, "");
} else {
  console.log("READY_TO_STOP_WORKER");
}
const deadline = Date.now() + 600000;
while (!existsSync(SIGNAL) && Date.now() < deadline) await new Promise((r) => setTimeout(r, 250));
if (!existsSync(SIGNAL)) {
  check("worker-stop signal received", false, "timed out");
} else {
  const shown = await Promise.all(
    [cedar, maple].map((p) => p.getByText("Operator unavailable").waitFor({ timeout: 15000 }).then(() => true, () => false)),
  );
  check("mid-call worker loss ends in 'Operator unavailable' (not endless ringing)", shown.every(Boolean),
    `Cedar="${await stateText(cedar)}" Maple="${await stateText(maple)}"`);

  // Right after a crash the server may still list the dead worker; the heartbeat
  // check must still end the attempt within the bounded operator wait.
  const t1 = Date.now();
  const late = await caller("Birch");
  const lateOk = await late.getByText("Operator unavailable").waitFor({ timeout: 12000 }).then(() => true, () => false);
  check("pick-up right after a worker crash ends in 'Operator unavailable' within the bounded wait", lateOk,
    `${await stateText(late)} after ${Date.now() - t1}ms`);

  // Once the server has dropped the stale participant, the token route refuses at once.
  await new Promise((r) => setTimeout(r, 30000));
  const t2 = Date.now();
  const later = await caller("Willow");
  const laterOk = await later.getByText("Operator unavailable").waitFor({ timeout: 3000 }).then(() => true, () => false);
  check("pick-up with no worker in the room shows 'Operator unavailable' immediately", laterOk,
    `${await stateText(later)} after ${Date.now() - t2}ms`);
}

console.log(`console errors: ${consoleErrors.length}`);
for (const e of consoleErrors.slice(0, 10)) console.log(`  ${e}`);
await browser.close();
if (existsSync(SIGNAL)) rmSync(SIGNAL);
const passed = results.filter(Boolean).length;
console.log(`\n${passed}/${results.length} passed (local E2E, fake media, mock STT)`);
process.exit(passed === results.length ? 0 : 1);
