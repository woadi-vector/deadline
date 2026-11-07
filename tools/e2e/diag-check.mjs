// Stage diagnostics check (local only): two real Chrome windows with fake microphones
// (synthetic beeps), normal autoplay policy, worker on the MOCK STT (no billing). Confirms each
// stage the panel reports: mic capture -> sending -> receiving -> incoming level -> playback,
// and the plain-language verdicts. Signal only; a headless browser cannot hear.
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
async function caller(nick) {
  const ctx = await browser.newContext({ permissions: ["microphone"] });
  const page = await ctx.newPage();
  page.on("console", (m) => m.type() === "error" && errors.push(`[${nick}] ${m.text()}`));
  page.on("pageerror", (e) => errors.push(`[${nick}] pageerror ${e.message}`));
  await page.goto(BASE);
  await page.fill("#nick", nick);
  await page.getByRole("button", { name: "Pick up the handset" }).click();
  return page;
}
const t = async (p, id) => ((await p.locator(`[data-testid="${id}"]`).first().textContent().catch(() => "")) ?? "").trim();

const cedar = await caller("Cedar");
await cedar.getByText(/Ringing/).waitFor({ timeout: 15000 });
const maple = await caller("Maple");
await Promise.all([cedar, maple].map((p) => p.getByText(/Connected ·/).waitFor({ timeout: 20000 })));
await new Promise((r) => setTimeout(r, 7000)); // past the 2.5 s holdback; panel refreshes each second

// The mock STT recognizes nothing, so the worker must flag audio as unredacted.
for (const [name, p] of [["Cedar", cedar], ["Maple", maple]]) {
  const banner = await p.getByText(/RELAY TEST — audio is unredacted/).isVisible().catch(() => false);
  check(`${name}: unredacted banner shown with mock STT`, banner);
}

for (const [name, p] of [["Cedar", cedar], ["Maple", maple]]) {
  const snap = {
    mic: await t(p, "mic-state"), micLevel: Number(await t(p, "mic-level")),
    sent: await t(p, "sent-rate"), recv: await t(p, "recv-rate"),
    incoming: Number(await t(p, "remote-level")), element: await t(p, "remote-element"),
    vMic: await t(p, "verdict-mic"), vLine: await t(p, "verdict-line"),
  };
  const sentN = parseInt(snap.sent, 10);
  check(`${name}: mic capturing`, snap.mic === "live" && snap.micLevel > 0.003, `mic=${snap.mic} level=${snap.micLevel}`);
  check(`${name}: sending packets`, sentN > 10, snap.sent);
  check(`${name}: receiving bytes`, parseFloat(snap.recv) > 0.5, snap.recv);
  check(`${name}: incoming relayed audio non-silent`, snap.incoming > 0.003, `level=${snap.incoming}`);
  check(`${name}: element playing`, /playing · advancing/.test(snap.element), snap.element);
  check(`${name}: verdicts name no stopped stage`,
    /being sent/.test(snap.vMic) && /arriving and playing/.test(snap.vLine), `"${snap.vMic}" / "${snap.vLine}"`);
}
console.log(`console errors: ${errors.length}`);
for (const e of errors.slice(0, 6)) console.log(`  ${e}`);
await browser.close();
const passed = results.filter(Boolean).length;
console.log(`\n${passed}/${results.length} passed (fake mic, mock STT; signal not audibility)`);
process.exit(passed === results.length ? 0 : 1);
