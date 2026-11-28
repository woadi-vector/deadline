// Waitlist page check (local only). Serves site/ itself; nothing leaves the machine.
// The "live" case swaps in a config pointing at a fake form address that is intercepted.
import { createServer } from "node:http";
import { readFile } from "node:fs/promises";
import { extname, join, normalize } from "node:path";
import { fileURLToPath } from "node:url";
import { chromium } from "playwright-core";

const SITE = fileURLToPath(new URL("../../site/", import.meta.url));
const CHROME = process.env.E2E_CHROME ?? "C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe";
const TYPES = { ".html": "text/html", ".css": "text/css", ".js": "text/javascript" };
const results = [];
const check = (name, ok, detail = "") => {
  results.push(ok);
  console.log(`${ok ? "PASS" : "FAIL"} ${name}${detail ? `  (${detail})` : ""}`);
};

const server = createServer(async (req, res) => {
  const path = normalize(decodeURIComponent(new URL(req.url, "http://x").pathname)).replace(/^([/\\])+/, "");
  try {
    const body = await readFile(join(SITE, path || "index.html"));
    res.writeHead(200, { "content-type": TYPES[extname(path || "index.html")] ?? "application/octet-stream" });
    res.end(body);
  } catch {
    res.writeHead(404).end();
  }
});
await new Promise((r) => server.listen(0, "127.0.0.1", r));
const BASE = `http://127.0.0.1:${server.address().port}`;

const FAKE_ACTION = "https://forms.example.invalid/formResponse";
const LIVE_CONFIG = `window.WAITLIST_CONFIG = { PRODUCT_LABEL: "A late-night voice line", FORM_ACTION: "${FAKE_ACTION}",
  FIELDS: { email: "entry.1", city: "entry.2", region: "entry.3", country: "entry.4", interests: "entry.5",
  interests_other: "entry.6", source: "entry.7", adult: "entry.8", consent: "entry.9" } };`;

const browser = await chromium.launch({ executablePath: CHROME, headless: true });

async function open(query = "", live = false) {
  const ctx = await browser.newContext();
  const page = await ctx.newPage();
  const external = [];
  const posts = [];
  await page.route("**/*", async (route) => {
    const url = route.request().url();
    if (live && url.endsWith("/config.js")) return route.fulfill({ contentType: "text/javascript", body: LIVE_CONFIG });
    if (url.startsWith(FAKE_ACTION)) {
      posts.push(route.request().postData() ?? "");
      return route.fulfill({ status: 200, body: "" });
    }
    if (!url.startsWith(BASE)) {
      external.push(url);
      return route.abort();
    }
    return route.continue();
  });
  await page.goto(`${BASE}/index.html${query}`);
  return { ctx, page, external, posts };
}

async function fill(page, interests = ["Music", "Books"]) {
  await page.fill("#email", "tester@example.com");
  await page.fill("#city", "Springfield");
  await page.fill("#region", "IL");
  await page.selectOption("#country", "United States");
  for (const i of interests) await page.getByLabel(i, { exact: true }).check();
  await page.check("#adult");
  await page.check("#consent");
}

// 1. Preview mode
{
  const { ctx, page, external, posts } = await open("?src=fb");
  check("PREVIEW: banner shown when no form is connected", await page.locator("#preview").isVisible());
  check("SOURCE: ?src=fb recorded as facebook", (await page.evaluate(() => window.__waitlist.source)) === "facebook");
  await page.click("#submit");
  const errs = await page.locator(".error:not([hidden])").count();
  check("VALIDATION: an empty submit shows the email, location, interest, and confirmation errors", errs === 4, `errors=${errs}`);
  for (const i of ["Music", "Books", "Travel", "Games", "Tech"]) await page.getByLabel(i, { exact: true }).check();
  const sixthDisabled = await page.getByLabel("Pets", { exact: true }).isDisabled();
  check("INTERESTS: after five picks the rest are disabled", sixthDisabled);
  await page.getByLabel("Tech", { exact: true }).uncheck();
  check("INTERESTS: unpicking one re-enables the rest", !(await page.getByLabel("Pets", { exact: true }).isDisabled()));
  await page.getByLabel("Books", { exact: true }).uncheck();
  await page.getByLabel("Travel", { exact: true }).uncheck();
  await page.getByLabel("Games", { exact: true }).uncheck();
  await page.getByLabel("Music", { exact: true }).uncheck();
  await fill(page);
  await page.click("#submit");
  await page.locator("#thanks").waitFor({ state: "visible", timeout: 5000 });
  check("PREVIEW: a valid submit shows the thank-you screen and says nothing was sent",
    await page.locator("#thanks-preview").isVisible() && posts.length === 0);
  check("PRIVACY: no request leaves the page's own origin", external.length === 0, `external=${external.length}`);
  await ctx.close();
}

// 2. Source values
for (const [q, want] of [["?src=linkedin", "linkedin"], ["?src=x", "x"], ["?src=ig", "instagram"], ["?src=weird", "other"], ["", "direct"]]) {
  const { ctx, page } = await open(q);
  const got = await page.evaluate(() => window.__waitlist.source);
  check(`SOURCE: "${q || "(none)"}" recorded as ${want}`, got === want, `got=${got}`);
  await ctx.close();
}

// 3. Live mode, against the intercepted fake form
{
  const { ctx, page, external, posts } = await open("?src=linkedin", true);
  check("LIVE: no preview banner when a form is connected", !(await page.locator("#preview").isVisible()));
  await fill(page, ["Outdoors", "Food and cooking"]);
  await page.fill("#interests_other", "board games");
  await page.click("#submit");
  await page.locator("#thanks").waitFor({ state: "visible", timeout: 5000 });
  const sent = new URLSearchParams(posts[0] ?? "");
  const want = {
    "entry.1": ["tester@example.com"], "entry.2": ["Springfield"], "entry.3": ["IL"], "entry.4": ["United States"],
    "entry.5": ["Food and cooking", "Outdoors"] /* page order, not click order */, "entry.6": ["board games"], "entry.7": ["linkedin"],
    "entry.8": ["Yes"], "entry.9": ["Yes"],
  };
  const exact = posts.length === 1 && Object.entries(want).every(([k, v]) => JSON.stringify(sent.getAll(k)) === JSON.stringify(v))
    && [...new Set(sent.keys())].length === Object.keys(want).length;
  check("LIVE: exactly one submission, carrying only the configured fields and the chosen values", exact,
    `posts=${posts.length} ` + Object.keys(want).filter((k) => JSON.stringify(sent.getAll(k)) !== JSON.stringify(want[k])).map((k) => `${k}=${JSON.stringify(sent.getAll(k))}`).join(" "));
  check("LIVE: nothing else leaves the page", external.length === 0, `external=${external.length}`);
  await ctx.close();
}

// 4. Spam trap
{
  const { ctx, page, posts } = await open("", true);
  await fill(page);
  await page.evaluate(() => { document.querySelector('input[name="website"]').value = "http://spam.example"; });
  await page.click("#submit");
  await page.locator("#thanks").waitFor({ state: "visible", timeout: 5000 });
  check("SPAM TRAP: a filled trap field shows thanks but sends nothing", posts.length === 0);
  await ctx.close();
}

await browser.close();
server.close();
const passed = results.filter(Boolean).length;
console.log(`\n${passed}/${results.length} passed (local page; fake form intercepted; nothing sent)`);
process.exit(passed === results.length ? 0 : 1);
