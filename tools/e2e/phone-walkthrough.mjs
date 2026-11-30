// Phone-width two-session walkthrough (local only). Separate browser contexts at 390x844 with touch,
// fake microphones, worker on the MOCK STT (no billing). Needs the client dev server with
// DEMO_CONTROLS=1 and RETURN_WINDOW_MINUTES=1, plus the mock Deepgram and mock worker running.
//
// A: both callers join, hang up, choose Yes privately, and return at the scheduled time (screenshots).
// B: one Yes caller waits while the partner DECLINED (said No).
// C: one Yes caller waits while the partner said Yes but NEVER RETURNED (no-show).
// The waiting caller's views are recorded in B and C over the same window and compared: copy,
// timing, controls, tab title, notifications, ring tones, and the status replies the page receives.
// Screens and state only. A headless browser can't hear anything.
import { mkdirSync, writeFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { chromium } from "playwright-core";
const BASE = process.env.E2E_BASE ?? "http://localhost:3000";
const CHROME = process.env.E2E_CHROME ?? "C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe";
const OUT = fileURLToPath(new URL("../../docs/evidence/phone-walkthrough/", import.meta.url));
mkdirSync(OUT, { recursive: true });
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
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
const issues = new Map(); // phone-width findings, deduplicated
const flag = (k, v) => issues.has(k) || issues.set(k, v);

async function session(name, timezoneId = "America/Chicago") {
  const ctx = await browser.newContext({
    permissions: ["microphone"], timezoneId,
    viewport: { width: 390, height: 844 }, deviceScaleFactor: 2, isMobile: true, hasTouch: true,
  });
  await ctx.addInitScript(() => {
    window.__probe = { osc: 0, notif: 0, vib: 0 };
    const AC = window.AudioContext;
    if (AC) {
      const co = AC.prototype.createOscillator;
      AC.prototype.createOscillator = function () { window.__probe.osc++; return co.apply(this, arguments); };
    }
    window.Notification = class { constructor() { window.__probe.notif++; } static requestPermission() { return Promise.resolve("denied"); } static get permission() { return "denied"; } };
    navigator.vibrate = () => { window.__probe.vib++; return true; };
  });
  const page = await ctx.newPage();
  const s = { name, ctx, page, replies: [], n: 0 };
  page.on("pageerror", (e) => errors.push(`[${name}] ${e.message}`));
  page.on("response", async (r) => {
    if (!r.url().includes("/api/return/status")) return;
    try { s.replies.push({ t: Date.now(), body: await r.json() }); } catch { /* ignore */ }
  });
  await page.goto(BASE);
  return s;
}
async function view(s) {
  return s.page.evaluate(() => {
    const vis = (e) => { const r = e.getBoundingClientRect(); const c = getComputedStyle(e); return r.width > 0 && r.height > 0 && c.visibility !== "hidden"; };
    const btns = [...document.querySelectorAll("button,input,[role=radio]")].filter(vis).map((e) => ({
      n: (e.innerText || e.getAttribute("aria-label") || e.id || e.type || "").trim().replace(/\s+/g, " "),
      d: !!e.disabled, h: Math.round(e.getBoundingClientRect().height), b: Math.round(e.getBoundingClientRect().bottom),
    }));
    return {
      title: document.title, text: ([...document.querySelectorAll(".status")].map((e) => e.innerText).join(" | ").replace(/\s+/g, " ").trim()) || document.body.innerText.replace(/\s+/g, " ").trim(), btns,
      sw: document.documentElement.scrollWidth, iw: innerWidth, ph: document.documentElement.scrollHeight, ih: innerHeight,
      probe: { ...window.__probe },
    };
  });
}
/** Screenshot and log what the caller sees, and note phone-width problems. */
async function snap(sc, s, label) {
  const v = await view(s);
  const file = `${sc}-${s.name}-${String(++s.n).padStart(2, "0")}-${label}.png`;
  await s.page.screenshot({ path: OUT + file, fullPage: true });
  console.log(`  [${sc}/${s.name}] ${label}: "${v.text.slice(0, 160)}"`);
  console.log(`      buttons: ${v.btns.map((b) => `${b.n || "?"}${b.d ? "(disabled)" : ""}`).join(" | ")}`);
  if (v.sw > v.iw) flag(`${sc}/${s.name}/${label}`, `horizontal overflow: content ${v.sw}px wide in a ${v.iw}px viewport`);
  for (const b of v.btns) if (b.h < 44 && b.n) flag(`tap:${b.n}`, `"${b.n}" is ${b.h}px tall (guideline 44px)`);
  if (v.ph > v.ih) flag(`${sc}/${s.name}/${label}`, `page is ${v.ph}px tall in an ${v.ih}px viewport (scrolls)`);
  const below = v.btns.filter((b) => b.n && b.b > v.ih);
  if (below.length) flag(`fold:${sc}/${label}`, `${below.map((b) => b.n).join(", ")} below the first screen at ${sc}/${s.name}/${label}`);
  return v;
}
async function pickUp(s) {
  await s.page.fill("#nick", s.name);
  await s.page.getByRole("button", { name: "Pick up the handset" }).click();
}
async function choose(s, choice) {
  await s.page.getByRole("radio", { name: choice }).check();
  await s.page.getByTestId("confirm-choice").click();
}
async function firstCall(sc, a, b, shots) {
  if (shots) { await snap(sc, a, "landing"); await snap(sc, b, "landing"); }
  await pickUp(a);
  await a.page.getByText(/Ringing/).waitFor({ timeout: 15000 });
  if (shots) await snap(sc, a, "ringing-alone");
  await pickUp(b);
  await Promise.all([a, b].map((s) => s.page.getByText(/Connected \u00b7/).waitFor({ timeout: 20000 })));
  if (shots) { await snap(sc, a, "connected"); await snap(sc, b, "connected"); }
  await sleep(9000); // heartbeats every 4 s; the server checks co-presence at most every 3 s
  for (const s of [a, b]) {
    await s.page.getByRole("button", { name: "Hang up" }).click();
    await s.page.getByText("Talk again?").waitFor({ timeout: 10000 });
    if (shots) await snap(sc, s, "after-hangup-talk-again");
  }
}
const keyOf = (v) => JSON.stringify({
  t: v.title,
  x: v.text.replace(/\d+/g, "#"),
  b: v.btns.map((b) => `${b.n.replace(/\d+/g, "#")}:${b.d ? 1 : 0}`),
  p: v.probe,
});

// ---------------------------------------------------------------- A
console.log("== A: both callers join, hang up, choose Yes, return at the scheduled time (390x844, touch)");
{
  await demoClock("/api/demo/reset");
  const cedar = await session("Cedar", "America/Chicago");
  const maple = await session("Maple", "Europe/Berlin");
  await firstCall("A", cedar, maple, true);
  await cedar.page.getByRole("radio", { name: "Yes" }).check();
  await snap("A", cedar, "choice-selected-not-confirmed");
  await cedar.page.getByTestId("confirm-choice").click();
  await maple.page.getByRole("radio", { name: "Yes" }).check();
  await maple.page.getByTestId("confirm-choice").click();
  await Promise.all([cedar, maple].map((s) => s.page.getByText("Your return call").waitFor({ timeout: 10000 })));
  const ci = await snap("A", cedar, "choice-confirmed-instructions");
  const mi = await snap("A", maple, "choice-confirmed-instructions");
  check("A: each caller's confirmation shows the return time in their own time zone",
    /CST|CDT/.test(ci.text) && /GMT\+|CET|CEST/.test(mi.text));
  await cedar.page.getByTestId("demo-advance").click();
  // With both callers present and the line free, the ring can arrive at once, or after a short "line is open".
  await Promise.all([cedar, maple].map((s) => s.page.getByText("Your line is open").or(s.page.getByTestId("answer")).first().waitFor({ timeout: 20000 })));
  await snap("A", cedar, "scheduled-time-first-screen");
  await Promise.all([cedar, maple].map((s) => s.page.getByTestId("answer").waitFor({ timeout: 20000 })));
  await snap("A", cedar, "return-ringing");
  await snap("A", maple, "return-ringing");
  await cedar.page.getByTestId("answer").click();
  await maple.page.getByTestId("answer").click();
  await Promise.all([cedar, maple].map((s) => s.page.getByText(/Connected \u00b7/).waitFor({ timeout: 25000 })));
  await snap("A", cedar, "return-call-connected");
  await sleep(4000);
  await cedar.page.getByRole("button", { name: "Hang up" }).click();
  await cedar.page.getByText("Call ended.").waitFor({ timeout: 15000 });
  await maple.page.getByText("Call ended.").waitFor({ timeout: 20000 });
  await snap("A", cedar, "return-call-ended");
  await snap("A", maple, "return-call-ended");
  check("A: both callers reach the return call and see it end", true);
  await cedar.page.getByRole("button", { name: "Reset demo clock" }).click().catch(() => {});
  await cedar.ctx.close(); await maple.ctx.close();
}

// ---------------------------------------------------------------- B and C
/** The waiting caller says Yes; the partner then declines (B) or says Yes and never returns (C). */
const closedText = "Tonight\u2019s return window has closed.";
async function demoClock(path) { return (await fetch(BASE + path, { method: "POST" })).json(); }
async function waiting(sc, waiterName, partnerName, partnerChoice) {
  await demoClock("/api/demo/reset");
  const c0 = await demoClock("/api/demo/clock");
  check(`${sc}: demo clock starts at real time`, c0.demo?.offsetMs === 0, `offsetMs=${c0.demo?.offsetMs}`);
  console.log(`== ${sc}: waiting caller ${waiterName}; partner ${partnerName} ${partnerChoice === "No" ? "DECLINES" : "says Yes and NEVER RETURNS"}`);
  const w = await session(waiterName);
  const p = await session(partnerName, "Europe/Berlin");
  await firstCall(sc, w, p, false);
  await choose(w, "Yes");
  await w.page.getByText("Your return call").waitFor({ timeout: 10000 });
  const beforeIdx = w.replies.length;
  const before = await snap(sc, w, "waiter-after-own-choice");
  await sleep(1500);
  await choose(p, partnerChoice);
  if (partnerChoice === "No") {
    await p.page.getByText("Thanks. This line is closed.").waitFor({ timeout: 10000 });
    await snap(sc, p, "decliner-screen");
  } else {
    await p.page.getByText("Your return call").waitFor({ timeout: 10000 });
    await snap(sc, p, "no-show-partner-before-leaving");
  }
  await sleep(6000); // let the waiter's page poll after the partner's choice
  const afterChoice = await snap(sc, w, "waiter-after-partner-choice");
  await p.ctx.close(); // the partner is gone either way
  // Heartbeats count as presence for 15 s (RETURN_PRESENCE_SECONDS). A partner who closed a moment ago is still
  // "present", which would ring the line. Wait it out so this models a partner who really is not there.
  await sleep(18000);
  const T0 = Date.now();
  const marks = [];
  let last = "";
  await w.page.getByTestId("demo-advance").click();
  let closedAt = 0;
  let first = true;
  while (Date.now() - T0 < 150000) {
    const v = await view(w);
    const k = keyOf(v);
    if (k !== last) {
      marks.push({ at: Date.now() - T0, k, text: v.text, btns: v.btns.map((b) => b.n), probe: v.probe, title: v.title });
      last = k;
      if (first) first = false;
    }
    if (v.text.includes(closedText)) { closedAt = Date.now() - T0; break; }
    await sleep(400);
  }
  const finalV = await snap(sc, w, "waiter-window-closed");
  await w.page.reload();
  await w.page.getByText(closedText).waitFor({ timeout: 10000 });
  const reloaded = await view(w);
  const replies = w.replies.slice(beforeIdx).map((r) => r.body);
  await w.page.getByRole("button", { name: "Reset demo clock" }).click().catch(() => {});
  await w.ctx.close();
  return { sc, before, afterChoice, marks, closedAt, finalV, reloaded, replies };
}
const norm = (b) => { const { lineNow, demo, ...rest } = b; return rest; };
const B = await waiting("B", "Juniper", "Aspen", "No");
const C = await waiting("C", "Linden", "Willow", "Yes");

// ---------------- comparison of the waiting caller's experience
console.log("== B vs C: what the waiting caller can observe");
const seq = (r) => r.marks.map((m) => ({ at: m.at, text: m.text.replace(/\d+/g, "#"), btns: m.btns, title: m.title, probe: m.probe }));
const sB = seq(B), sC = seq(C);
const show = (r) => r.marks.map((m) => `    +${(m.at / 1000).toFixed(1)}s "${m.text.replace(/\d+/g, "#").slice(0, 110)}" buttons=[${m.btns.join("|")}] osc=${m.probe.osc} notif=${m.probe.notif} vib=${m.probe.vib}`).join("\n");
console.log(`  B (decline) transitions:\n${show(B)}\n  C (no-show) transitions:\n${show(C)}`);
console.log(`  window closed after: B ${(B.closedAt / 1000).toFixed(1)}s, C ${(C.closedAt / 1000).toFixed(1)}s from the demo advance`);
const sameCopy = JSON.stringify(sB.map((m) => [m.text, m.btns, m.title])) === JSON.stringify(sC.map((m) => [m.text, m.btns, m.title]));
check("B vs C: same sequence of copy, controls and tab title for the waiting caller", sameCopy);
const maxDrift = Math.max(...sB.map((m, i) => (sC[i] ? Math.abs(m.at - sC[i].at) : 99999)), Math.abs(B.closedAt - C.closedAt));
check("B vs C: same timing (transitions within 1.5 s; polling resolution 0.4 s)", sB.length === sC.length && maxDrift <= 1500, `max drift ${maxDrift} ms`);
const pB = B.marks.at(-1).probe, pC = C.marks.at(-1).probe;
check("B vs C: same ring tones, notifications and vibrations (none in either)",
  JSON.stringify(pB) === JSON.stringify(pC) && pB.notif === 0 && pB.vib === 0, `B ${JSON.stringify(pB)} C ${JSON.stringify(pC)}`);
const strip = (rs) => rs.map(norm).map((b) => JSON.stringify(Object.fromEntries(Object.entries(b).filter(([k]) => !/At$|End$|returnAt|windowEnd|deleteAt|expires/i.test(k)))));
const setB = [...new Set(strip(B.replies))].sort(), setC = [...new Set(strip(C.replies))].sort();
check("B vs C: the status replies the waiting caller's page receives have the same fields and values (times removed)",
  JSON.stringify(setB) === JSON.stringify(setC), `distinct B=${setB.length} C=${setC.length}`);
if (JSON.stringify(setB) !== JSON.stringify(setC)) { console.log(`    B: ${setB.join("\n       ")}\n    C: ${setC.join("\n       ")}`); }
check("B vs C: the waiting caller's screen right after the partner's choice is the same (copy, controls)",
  JSON.stringify([B.afterChoice.text.replace(/\d+/g, "#"), B.afterChoice.btns.map((b) => b.n)]) ===
  JSON.stringify([C.afterChoice.text.replace(/\d+/g, "#"), C.afterChoice.btns.map((b) => b.n)]));
check("B vs C: final screen and its controls are the same", B.finalV.text.replace(/\d+/g, "#") === C.finalV.text.replace(/\d+/g, "#")
  && JSON.stringify(B.finalV.btns.map((b) => b.n)) === JSON.stringify(C.finalV.btns.map((b) => b.n)));
check("B and C: a refresh after the window restores the same ending",
  [B, C].every((r) => r.reloaded.text.includes(closedText)));

console.log("== Phone-width findings (390x844)");
if (issues.size === 0) console.log("  none");
for (const [, v] of issues) console.log(`  - ${v}`);
console.log(`page errors: ${errors.length}`);
for (const e of errors.slice(0, 6)) console.log(`  ${e}`);
writeFileSync(OUT + "b-vs-c-timeline.json", JSON.stringify({ B: seq(B), C: seq(C), closedAt: { B: B.closedAt, C: C.closedAt } }, null, 1));
await browser.close();
const passed = results.filter(Boolean).length;
console.log(`\n${passed}/${results.length} passed (phone width, separate sessions, fake mic, mock STT; screens and state, not audibility)`);
process.exit(passed === results.length ? 0 : 1);

