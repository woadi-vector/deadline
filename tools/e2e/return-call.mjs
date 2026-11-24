// Return-call E2E (local only): separate browser sessions, fake microphones, worker on the
// MOCK STT (no billing). Needs the client dev server with DEMO_CONTROLS=1 and a short arrival
// window (RETURN_WINDOW_MINUTES=1) so the alone-path finishes in about a minute.
//
// Path 1: both say Yes and return -> one ring -> second call completes.
//         Also checks: busy line preserves the attempt; refresh during the ring resumes the
//         same attempt (same timeout); a pick-up during the return call gets "line busy".
// Path 2: one says Yes, the other says No -> the Yes caller returns alone and sees the
//         neutral ending. Also checks the Yes caller's replies are byte-identical before and
//         after the partner's choice.
// Signal-level checks only; a headless browser can't hear.
import { chromium } from "playwright-core";

const BASE = process.env.E2E_BASE ?? "http://localhost:3000";
const CHROME = process.env.E2E_CHROME ?? "C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe";
const results = [];
const check = (name, ok, detail = "") => {
  results.push(ok);
  console.log(`${ok ? "PASS" : "FAIL"} ${name}${detail ? `  (${detail})` : ""}`);
};
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

const browser = await chromium.launch({
  executablePath: CHROME,
  headless: true,
  args: ["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream"],
});
const errors = [];

async function session(name, timezoneId = "America/Chicago") {
  const ctx = await browser.newContext({ permissions: ["microphone"], timezoneId });
  const page = await ctx.newPage();
  page.on("pageerror", (e) => errors.push(`[${name}] ${e.message}`));
  await page.goto(BASE);
  return { name, ctx, page };
}

async function pickUp(s) {
  await s.page.fill("#nick", s.name);
  await s.page.getByRole("button", { name: "Pick up the handset" }).click();
}

const text = async (p, sel) => ((await p.locator(sel).first().textContent().catch(() => "")) ?? "").trim();

/** This session's own /api/return/status reply, using its own stored line key. */
async function ownStatus(s) {
  return s.page.evaluate(async () => {
    const key = sessionStorage.getItem("deadline.activeLine");
    const r = await fetch("/api/return/status", { method: "POST", headers: { authorization: `Bearer ${key}`, "content-type": "application/json" }, body: "{}" });
    return r.json();
  });
}

async function firstCall(a, b) {
  await pickUp(a);
  await a.page.getByText(/Ringing/).waitFor({ timeout: 15000 });
  await pickUp(b);
  await Promise.all([a, b].map((s) => s.page.getByText(/Connected ·/).waitFor({ timeout: 20000 })));
  await sleep(9000); // heartbeats every 4 s; the server checks co-presence at most every 3 s
  for (const s of [a, b]) {
    await s.page.getByRole("button", { name: "Hang up" }).click();
    await s.page.getByText("Talk again?").waitFor({ timeout: 10000 });
  }
}

async function choose(s, choice) {
  await s.page.getByRole("radio", { name: choice }).check();
  // selection can change until confirmed
  await s.page.getByRole("radio", { name: choice === "Yes" ? "No" : "Yes" }).check();
  await s.page.getByRole("radio", { name: choice }).check();
  await s.page.getByTestId("confirm-choice").click();
}

// ---------------------------------------------------------------- path 1
console.log("== Path 1: both return and complete a second call");
const cedar = await session("Cedar", "America/Chicago");
const maple = await session("Maple", "Europe/Berlin");
await firstCall(cedar, maple);
check("P1 offer appears after a server-confirmed two-person call", true);

await choose(cedar, "Yes");
await choose(maple, "Yes");
await Promise.all([cedar, maple].map((s) => s.page.getByText("Your return call").waitFor({ timeout: 10000 })));
const tc = await text(cedar.page, '[data-testid="return-time"]');
const tm = await text(maple.page, '[data-testid="return-time"]');
check("P1 instructions show the local return time and 'Come back using this browser'",
  /CST|CDT|GMT-|Central/.test(tc) && /CET|CEST|GMT\+|Central European/.test(tm)
    && (await cedar.page.getByText("Come back using this browser.").isVisible()),
  `Cedar: "${tc}" | Maple: "${tm}"`);
const sc = await ownStatus(cedar), sm = await ownStatus(maple);
check("P1 both callers have the same return instant", sc.returnAt === sm.returnAt && sc.windowEnd === sm.windowEnd);

// Busy line: a third caller occupies the line before the window opens.
const birch = await session("Birch");
await pickUp(birch);
await birch.page.getByText(/Ringing/).waitFor({ timeout: 15000 });
await cedar.page.getByTestId("demo-advance").click();
await cedar.page.getByTestId("demo-banner").waitFor({ timeout: 10000 });
await Promise.all([cedar, maple].map((s) => s.page.getByText("Your line is open").waitFor({ timeout: 15000 })));
await sleep(8000);
const busyC = await ownStatus(cedar);
check("BUSY line: both present in the window but no ring while another call holds the line; attempt not used",
  busyC.view === "waiting", `view=${busyC.view}`);
await birch.page.getByRole("button", { name: "Hang up" }).click();
await Promise.all([cedar, maple].map((s) => s.page.getByTestId("answer").waitFor({ timeout: 15000 })));
check("BUSY line: the line rings once it frees up", true);

// Refresh during the ring resumes the same attempt with its original timeout.
const before = await ownStatus(maple);
await maple.page.reload();
await maple.page.getByTestId("answer").waitFor({ timeout: 10000 });
const after = await ownStatus(maple);
check("REFRESH during ring: same attempt, same timeout",
  before.view === "ringing" && after.view === "ringing" && before.ringEndsAt === after.ringEndsAt,
  `ringEndsAt ${before.ringEndsAt} -> ${after.ringEndsAt}`);

await cedar.page.getByTestId("answer").click();
await maple.page.getByTestId("answer").click();
await Promise.all([cedar, maple].map((s) => s.page.getByText(/Connected ·/).waitFor({ timeout: 25000 })));
check("P1 second call connects through the worker", true);

// A pick-up while the return call holds the line is refused.
const fir = await session("Fir");
await pickUp(fir);
await fir.page.getByText(/line is busy/).waitFor({ timeout: 10000 });
check("BUSY line: a pick-up during the return call gets 'line busy'", true);

await sleep(4000);
await cedar.page.getByRole("button", { name: "Hang up" }).click();
await cedar.page.getByText("Call ended.").waitFor({ timeout: 15000 });
await maple.page.getByText("Call ended.").waitFor({ timeout: 20000 });
check("P1 both see 'Call ended.' after the second call", true);
await cedar.page.getByRole("button", { name: "Reset demo clock" }).click().catch(() => {});
for (const s of [cedar, maple, birch, fir]) await s.ctx.close();

// ---------------------------------------------------------------- path 2
console.log("== Path 2: one returns alone and sees the neutral ending");
const juniper = await session("Juniper");
const aspen = await session("Aspen");
await firstCall(juniper, aspen);
await choose(juniper, "Yes");
await juniper.page.getByText("Your return call").waitFor({ timeout: 10000 });
const strip = (r) => JSON.stringify({ ...r, lineNow: 0 });
const beforePartner = strip(await ownStatus(juniper));
await choose(aspen, "No");
await aspen.page.getByText("Thanks. This line is closed.").waitFor({ timeout: 10000 });
const afterPartner = strip(await ownStatus(juniper));
check("P2 the Yes caller's reply is byte-identical before and after the partner declines", beforePartner === afterPartner);
await aspen.ctx.close(); // the decliner is gone

await juniper.page.getByTestId("demo-advance").click();
await juniper.page.getByText("Your line is open").waitFor({ timeout: 15000 });
check("P2 the lone caller waits; no ring", !(await juniper.page.getByTestId("answer").isVisible()));
await juniper.page.getByText("Tonight\u2019s return window has closed.").waitFor({ timeout: 120000 });
check("P2 the lone caller sees 'Tonight's return window has closed.' at the window end", true);
await juniper.page.reload();
await juniper.page.getByText("Tonight\u2019s return window has closed.").waitFor({ timeout: 10000 });
check("P2 refresh after the window restores the same ending", true);
await juniper.page.getByRole("button", { name: "Reset demo clock" }).click().catch(() => {});
await juniper.ctx.close();

console.log(`page errors: ${errors.length}`);
for (const e of errors.slice(0, 6)) console.log(`  ${e}`);
await browser.close();
const passed = results.filter(Boolean).length;
console.log(`\n${passed}/${results.length} passed (separate sessions, fake mic, mock STT; signal not audibility)`);
process.exit(passed === results.length ? 0 : 1);
