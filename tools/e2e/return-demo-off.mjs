// Return call with demo mode OFF (local only, mock STT). Needs the client dev server WITHOUT
// DEMO_CONTROLS and with a short real delay, e.g. RETURN_DELAY_MINUTES=0.25, RETURN_WINDOW_MINUTES=1.
//
// Checks: (1) every demo endpoint returns 404; (2) the demo control and banner are absent;
// (3) a real-time return ring happens without the demo clock; (4) the grants of the issued
// return-call tokens equal the first-call grants and the intended permissions.
// TOKENS STAY PRIVATE: they're decoded in memory; only grant fields are printed.
import { chromium } from "playwright-core";

const BASE = process.env.E2E_BASE ?? "http://localhost:3000";
const CHROME = process.env.E2E_CHROME ?? "C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe";
const results = [];
const check = (name, ok, detail = "") => {
  results.push(ok);
  console.log(`${ok ? "PASS" : "FAIL"} ${name}${detail ? `  (${detail})` : ""}`);
};
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

// (1) demo endpoints
for (const ep of ["clock", "advance", "reset"]) {
  const r = await fetch(`${BASE}/api/demo/${ep}`, { method: "POST" });
  check(`DEMO OFF: /api/demo/${ep} returns 404`, r.status === 404, `status=${r.status}`);
}

/** Only the permission fields of a LiveKit JWT. The token itself is never kept or printed. */
function grants(jwt) {
  const payload = JSON.parse(Buffer.from(jwt.split(".")[1], "base64url").toString("utf8"));
  const v = payload.video ?? {};
  return {
    room: v.room,
    roomJoin: v.roomJoin === true,
    canPublish: v.canPublish === true,
    canSubscribe: v.canSubscribe === true,
    canPublishData: v.canPublishData === true,
    ttlSeconds: payload.exp && payload.nbf ? payload.exp - payload.nbf : null,
  };
}

const browser = await chromium.launch({
  executablePath: CHROME,
  headless: true,
  args: ["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream"],
});
const captured = { first: [], ret: [] };
async function session(name) {
  const ctx = await browser.newContext({ permissions: ["microphone"] });
  const page = await ctx.newPage();
  page.on("response", async (res) => {
    const path = new URL(res.url()).pathname;
    if ((path === "/api/token" || path === "/api/return/answer") && res.ok()) {
      try {
        const body = await res.json();
        const g = { ingest: grants(body.ingestToken), playout: grants(body.playoutToken) };
        (path === "/api/token" ? captured.first : captured.ret).push(g);
      } catch {
        /* not a token reply */
      }
    }
  });
  await page.goto(BASE);
  return { name, ctx, page };
}

const a = await session("Cedar");
const b = await session("Maple");
for (const s of [a, b]) {
  await s.page.fill("#nick", s.name);
  await s.page.getByRole("button", { name: "Pick up the handset" }).click();
  await sleep(2500);
}
await Promise.all([a, b].map((s) => s.page.getByText(/Connected ·/).waitFor({ timeout: 20000 })));
await sleep(9000);
for (const s of [a, b]) {
  await s.page.getByRole("button", { name: "Hang up" }).click();
  await s.page.getByText("Talk again?").waitFor({ timeout: 10000 });
  await s.page.getByRole("radio", { name: "Yes" }).check();
  await s.page.getByTestId("confirm-choice").click();
}
await Promise.all([a, b].map((s) => s.page.getByText(/Your return call|Your line is open/).waitFor({ timeout: 10000 })));

// (2) no demo control or banner anywhere
const controls = (await a.page.getByTestId("demo-advance").count()) + (await b.page.getByTestId("demo-advance").count());
const banners = (await a.page.getByTestId("demo-banner").count()) + (await b.page.getByTestId("demo-banner").count());
check("DEMO OFF: the 'Advance to tomorrow' control is not rendered", controls === 0, `count=${controls}`);
check("DEMO OFF: the demo clock banner is not rendered", banners === 0, `count=${banners}`);

// (3) a real-time ring, no demo clock
await Promise.all([a, b].map((s) => s.page.getByTestId("answer").waitFor({ timeout: 90000 })));
check("DEMO OFF: the line rings at the real return time", true);
await a.page.getByTestId("answer").click();
await b.page.getByTestId("answer").click();
await Promise.all([a, b].map((s) => s.page.getByText(/Connected ·/).waitFor({ timeout: 25000 })));
check("DEMO OFF: the return call connects", true);
await sleep(3000);
await a.page.getByRole("button", { name: "Hang up" }).click();
await a.page.getByText("Call ended.").waitFor({ timeout: 15000 });
await b.page.getByText("Call ended.").waitFor({ timeout: 20000 });

// (4) grant comparison
const INTENDED = {
  ingest: { roomJoin: true, canPublish: true, canSubscribe: false, canPublishData: false },
  playout: { roomJoin: true, canPublish: false, canSubscribe: true, canPublishData: false },
};
const perms = (g) => ({ roomJoin: g.roomJoin, canPublish: g.canPublish, canSubscribe: g.canSubscribe, canPublishData: g.canPublishData });
console.log("\nGrant comparison (permission fields only; tokens not recorded):");
console.log("| token | room | roomJoin | canPublish | canSubscribe | canPublishData | ttl s |");
console.log("|---|---|---|---|---|---|---|");
for (const [kind, list] of [["first call", captured.first], ["return call", captured.ret]]) {
  for (const [i, g] of list.entries()) {
    for (const r of ["ingest", "playout"]) {
      const x = g[r];
      console.log(`| ${kind} #${i + 1} ${r} | ${x.room} | ${x.roomJoin} | ${x.canPublish} | ${x.canSubscribe} | ${x.canPublishData} | ${x.ttlSeconds} |`);
    }
  }
}
check("GRANTS: tokens captured for both callers, first call and return call",
  captured.first.length === 2 && captured.ret.length === 2, `first=${captured.first.length} return=${captured.ret.length}`);
const allMatch = (list) =>
  list.every((g) =>
    JSON.stringify(perms(g.ingest)) === JSON.stringify(INTENDED.ingest) &&
    JSON.stringify(perms(g.playout)) === JSON.stringify(INTENDED.playout));
check("GRANTS: first-call tokens match the intended permissions", allMatch(captured.first));
check("GRANTS: return-call tokens match the intended permissions", allMatch(captured.ret));
const sameRooms = captured.ret.every((g) => g.ingest.room === captured.first[0].ingest.room && g.playout.room === captured.first[0].playout.room);
check("GRANTS: return-call tokens use the same two rooms and TTL as the first call",
  sameRooms && captured.ret.every((g) => g.ingest.ttlSeconds === captured.first[0].ingest.ttlSeconds));

await browser.close();
const passed = results.filter(Boolean).length;
console.log(`\n${passed}/${results.length} passed (demo off, separate sessions, fake mic, mock STT)`);
process.exit(passed === results.length ? 0 : 1);
