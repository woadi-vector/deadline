// DeadLine click-through demo. A SIMULATION: no microphone, no network calls, no storage.
// Screen text is copied from the app (client/app/page.tsx, client/app/ReturnPanel.tsx,
// client/lib/returnMemory.ts). Keep it in sync when the app's copy changes.
"use strict";

// ---- the fictional script (the same text as docs/DEMO-SCRIPTS.md, part 1) ----------------------
// {id} marks what the detector is expected to flag. Captions are this script, not a transcript.
const SCRIPT = {
  cedar: [
    "Hi. This is a strange way to meet someone. ",
    { id: "name", t: "My name is Juniper" }, ", by the way. If you want to keep talking, my number is ",
    { id: "phone", t: "five five five, zero one four two" }, ". Or email me, ",
    { id: "email", t: "cedar dot test at example dot com" }, ".",
  ],
  maple: [
    { id: "name", t: "I'm Rowan" }, ". I moved here about two years ago. I work nights, so I'm usually up around nine thirty. You can reach me at ",
    { id: "phone", t: "five five five, zero one seven three" }, ".",
  ],
};
// Rendered by tools/demo/render-live.ps1 (or render-mock.ps1 for a labeled placeholder).
const AUDIO = {
  cedar: { said: "audio/cedar.wav", heard: "audio/cedar.heard.wav", meta: "audio/cedar.heard.json" },
  maple: { said: "audio/maple.wav", heard: "audio/maple.heard.wav", meta: "audio/maple.heard.json" },
};

// ---- time display, as in ReturnPanel.tsx ---------------------------------------------------------
const fmtWhen = (t) => new Intl.DateTimeFormat(undefined, {
  weekday: "long", month: "long", day: "numeric", hour: "numeric", minute: "2-digit", timeZoneName: "short",
}).format(new Date(t));
const fmtTime = (t) => new Intl.DateTimeFormat(undefined, { hour: "numeric", minute: "2-digit", timeZoneName: "short" }).format(new Date(t));
const NOW = Date.now();
const RETURN_AT = NOW + 24 * 3600e3;
const WINDOW_END = RETURN_AT + 15 * 60e3;
const CHOICE_BY = NOW + 30 * 60e3;

const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));

// ---- screens (markup mirrors the app's classes and text) -----------------------------------------
const banners = ({ demo = false } = {}) =>
  `<p class="techtest" role="note">Technical test — redaction is experimental and can miss things. Use only fictional details.</p>` +
  (demo ? `<p class="demobanner">DEMO CLOCK +24 h 0 m — not real time <span class="btn ghost small demoreset">Reset demo clock</span></p>` : "");
const S = {
  landing: (nick) => banners() + `<div class="field"><label>Your nickname for this line</label><div class="fieldsim">${esc(nick)}</div>
    <p class="nick-hint">Pick a different name than the other caller.</p></div><span class="btn">Pick up the handset</span>`,
  ringing: () => banners() + `<div class="status"><div class="state"><span class="pulse"></span>Ringing… waiting for the other caller</div></div>
    <span class="btn ghost small">Mute my mic</span> <span class="btn danger">Hang up</span>`,
  connected: (who, secs) => banners() + `<div class="status"><div class="state"><span class="pulse"></span>Connected · 00:${String(secs).padStart(2, "0")}</div>
    <div class="meta">You hear only server-filtered audio.</div></div>
    <span class="btn ghost small">Mute my mic</span> <span class="btn danger">Hang up</span>` + listenBox(who),
  choose: (pick) => banners() + `<div class="status return"><div class="state">Talk again?</div>
    <p class="meta">Your choice is private. Choose by ${esc(fmtTime(CHOICE_BY))}. Once you confirm, it's final.</p>
    <div class="choice"><span class="opt ${pick === "yes" ? "picked" : ""}">Yes</span><span class="opt ${pick === "no" ? "picked" : ""}">No</span></div>
    <span class="btn">Confirm choice</span></div>`,
  instructions: (demo) => banners() + `<div class="status return"><div class="state">Your return call</div>
    <p class="meta">${esc(fmtWhen(RETURN_AT))}, until ${esc(fmtTime(WINDOW_END))}.</p>
    <p class="meta">Come back using this browser.</p>
    <p class="meta">If you both come back during that time, the line will ring.</p>
    ${demo ? `<div class="demobox"><span class="btn ghost small">DEMO — Advance to tomorrow's call time</span>
    <p class="audiocheck-note">Moves this test server's clock forward. Both callers must still choose Yes and come back.</p></div>` : ""}</div>`,
  waiting: () => banners({ demo: true }) + `<div class="status return"><div class="state">Your line is open</div>
    <p class="meta">${esc(fmtWhen(RETURN_AT))}, until ${esc(fmtTime(WINDOW_END))}.</p>
    <p class="meta">Come back using this browser.</p>
    <p class="meta">Keep this page open. If you both come back during this time, the line will ring.</p></div>`,
  returnRinging: () => banners({ demo: true }) + `<div class="status return"><div class="state"><span class="pulse"></span> Ringing</div>
    <span class="btn">Answer</span></div>`,
  returnConnected: () => banners({ demo: true }) + `<div class="status"><div class="state"><span class="pulse"></span>Connected · 00:12</div>
    <div class="meta">You hear only server-filtered audio.</div></div><span class="btn ghost small">Mute my mic</span> <span class="btn danger">Hang up</span>`,
  closedNo: () => banners() + `<div class="status return"><div class="state">Thanks. This line is closed.</div><span class="btn ghost small">Back to the line</span></div>`,
  windowClosed: () => banners({ demo: true }) + `<div class="status return"><div class="state">The return window has closed.</div><span class="btn ghost small">Back to the line</span></div>`,
  gone: () => `<div class="status"><div class="state">(Tab closed)</div><p class="meta">This caller never comes back during the window.</p></div>`,
};

// ---- the listening box: "said" vs "heard", from the rendered files --------------------------------
function listenBox(who) {
  const other = who === "cedar" ? "Maple" : "Cedar";
  const name = who === "cedar" ? "Cedar" : "Maple";
  return `<div class="listen" data-who="${who}"><h2>${name} speaks. What does ${other} hear?</h2>
    <div class="row"><button class="btn ghost small" type="button" data-play="said">What ${name} said</button>
    <button class="btn small" type="button" data-play="heard">What ${other} heard</button></div>
    <canvas width="600" height="70" aria-hidden="true"></canvas>
    <p class="legend"><i style="background:#f3ece0"></i>speech<i style="background:#c0533a"></i>replaced with static<i style="background:#5a58a0"></i>held, never released</p>
    <p class="script" data-script>${scriptHtml(who)}</p>
    <p class="legend">Caption: the script, not a transcript. Dashed outline: what the script expects the detector to flag. Only the waveform shows what was actually replaced.</p>
    <p class="pending" data-status></p></div>`;
}
const scriptHtml = (who) => SCRIPT[who].map((p) => (typeof p === "string" ? esc(p) : `<span class="id" title="${p.id}">${esc(p.t)}</span>`)).join("");

const loaded = {};
let ctx = null;
let playing = null;
async function load(who) {
  if (loaded[who]) return loaded[who];
  const a = AUDIO[who];
  const get = async (u, kind) => {
    const r = await fetch(u);
    if (!r.ok) throw new Error(`missing ${u}`);
    return kind === "json" ? r.json() : r.arrayBuffer();
  };
  ctx = ctx || new AudioContext();
  const [said, heard, meta] = await Promise.all([get(a.said), get(a.heard), get(a.meta, "json")]);
  loaded[who] = { said: await ctx.decodeAudioData(said), heard: await ctx.decodeAudioData(heard), meta };
  return loaded[who];
}
function draw(box, buf, meta, playhead) {
  const c = box.querySelector("canvas");
  const g = c.getContext("2d");
  const W = c.width, H = c.height, d = buf.getChannelData(0), step = Math.max(1, Math.floor(d.length / W));
  g.clearRect(0, 0, W, H);
  const span = (ranges, color) => { g.fillStyle = color; for (const [s, e] of ranges) g.fillRect((s / meta.duration_s) * W, 0, ((e - s) / meta.duration_s) * W, H); };
  span(meta.held, "rgba(90,88,160,0.55)");
  span(meta.masked, "rgba(192,83,58,0.85)");
  g.fillStyle = "#f3ece0";
  for (let x = 0; x < W; x++) {
    let m = 0;
    for (let i = x * step; i < (x + 1) * step && i < d.length; i++) m = Math.max(m, Math.abs(d[i]));
    const h = Math.max(1, m * H * 0.9);
    g.fillRect(x, (H - h) / 2, 1, h);
  }
  if (playhead != null) { g.fillStyle = "#d9a441"; g.fillRect(playhead * W, 0, 2, H); }
}
async function play(box, which) {
  const who = box.dataset.who;
  const status = box.querySelector("[data-status]");
  let L;
  try {
    L = await load(who);
  } catch {
    status.textContent = "Recording not added yet. Run tools/demo/render-live.ps1 and copy the files into site/demo/audio/.";
    return;
  }
  if (ctx.state === "suspended") await ctx.resume();
  if (playing) { playing.src.stop(); playing = null; }
  const buf = L[which];
  const src = ctx.createBufferSource();
  src.buffer = buf;
  src.connect(ctx.destination);
  const t0 = ctx.currentTime;
  playing = { src };
  const ev = L.meta.event_counts || {};
  status.textContent = `${which === "heard" ? "Heard" : "Said"}. Recognition: ${L.meta.stt}. ` +
    `Masked stretches: ${L.meta.masked.length}. Pipeline events: ${Object.keys(ev).map((k) => `${k} ×${ev[k]}`).join(", ") || "none"}. ` +
    "Timeline aligned; on a call this arrives about 3 s later.";
  src.start();
  const tick = () => {
    if (!playing || playing.src !== src) return;
    const p = (ctx.currentTime - t0) / buf.duration;
    draw(box, buf, L.meta, Math.min(1, p));
    if (p < 1) requestAnimationFrame(tick);
  };
  tick();
  src.onended = () => { if (playing && playing.src === src) playing = null; };
}
async function prime(box) {
  try {
    const L = await load(box.dataset.who);
    draw(box, L.heard, L.meta, null);
    if (/MOCK/.test(L.meta.stt)) box.querySelector("[data-status]").textContent =
      `PLACEHOLDER: ${L.meta.stt}. Not real recognition; replace before publishing.`;
  } catch {
    box.querySelector("[data-status]").textContent = "Recording not added yet.";
  }
}

// ---- steps ------------------------------------------------------------------------------------
const STEPS = [
  {
    title: "Two strangers pick up the same late-night line",
    body: `<p>DeadLine is a voice-first dating prototype that withholds profile details and attempts to mask spoken identifiers. There are no photos, profiles or directory. Each caller picks a nickname.</p>
      <p>On the right are the two callers' phones, Cedar and Maple, at phone width. In the real app these are two separate browsers.</p>`,
    a: () => S.landing("Cedar"), b: () => S.landing("Maple"),
  },
  {
    title: "Cedar picks up first",
    body: `<p>Cedar's phone rings until a second caller joins. Behind the screen, Cedar's microphone goes into a room where Cedar's own token forbids listening. Only the server-side operator can hear it.</p>`,
    a: () => S.ringing(), b: () => S.landing("Maple"),
  },
  {
    title: "Connected: Cedar speaks, Maple hears it about 3 s later",
    body: `<p>Neither caller hears the other directly. The operator holds each voice about 2.5 to 3.5 s, runs speech recognition, and replaces phone numbers, emails and self-introduced names with telephone static before release.</p>
      <p><strong>Try it:</strong> on Cedar's phone, press "What Cedar said", then "What Maple heard". The red stretches on the waveform are where static replaced speech. If recognition fails or falls behind, audio is held, never passed through raw.</p>
      <p>Cedar's script mentions a name, a phone number and an email. All are fictional.</p>`,
    a: () => S.connected("cedar", 18), b: () => S.connected("maple", 18).replace(/<div class="listen"[\s\S]*$/, ""),
    after: () => document.querySelectorAll(".listen").forEach(prime),
  },
  {
    title: "And Maple answers",
    body: `<p>Same pipeline, other direction. Maple's script also includes ordinary numbers ("two years", "nine thirty") to show the cost: when recognition splits a number across a pause, it can be masked by mistake.</p>
      <p><strong>Known misses</strong> from six live listening tests on real recognition: with a pause of about 2.5 s or more inside an email, the start of the address got through. One paused email was missed entirely.</p>`,
    a: () => S.connected("cedar", 34).replace(/<div class="listen"[\s\S]*$/, ""), b: () => S.connected("maple", 34),
    after: () => document.querySelectorAll(".listen").forEach(prime),
  },
  {
    title: "They hang up. Each chooses privately: talk again?",
    body: `<p>Each caller sees the same question and can change the selection until they press Confirm choice. Neither learns what the other picked.</p>
      <p>In this run, both choose Yes.</p>`,
    a: () => S.choose("yes"), b: () => S.choose("yes"),
  },
  {
    title: "Every Yes gets the same instructions",
    body: `<p>The return time is shown in each caller's own time zone, 24 hours after the first call, with a 15-minute window. Every Yes caller gets these same instructions, whatever the partner chose.</p>
      <p>The demo control moves the test server's clock forward so you don't wait a day. It's off in a normal build.</p>`,
    a: () => S.instructions(true), b: () => S.instructions(true),
  },
  {
    title: "Both came back: the line rings once",
    body: `<p>The line rings only if both chose Yes and both are on the page inside the window. There's one ring attempt per pair. A refresh resumes the same ring; it never starts a second one.</p>`,
    a: () => S.returnRinging(), b: () => S.returnRinging(),
  },
  {
    title: "The return call goes through the same operator",
    body: `<p>Answering issues credentials for the same two-room, fail-closed path as the first call, with identical token grants. Nothing about the first call carries over except the scheduled time.</p>`,
    a: () => S.returnConnected(), b: () => S.returnConnected(),
  },
  {
    title: "Other ending, part 1: the partner declines",
    labelB: "Partner's phone",
    body: `<p>Rewind: Cedar chose Yes, the partner chose No. The partner sees a closing message right away. Cedar comes back at the return time and waits.</p>
      <p>Cedar's screen sequence: <strong>"Your return call"</strong> → <strong>"Your line is open"</strong> → at the window end, <strong>"The return window has closed."</strong></p>`,
    a: () => S.waiting(), b: () => S.closedNo(),
  },
  {
    title: "Other ending, part 2: the partner never comes back",
    labelB: "Partner's phone",
    body: `<p>Same Cedar, but this time the partner chose Yes and never returned. Cedar sees exactly the same sequence as after a decline:</p>
      <div class="compare"><span><span class="t">+0.0 s</span> "Your line is open"</span><span><span class="t">+62.3 s</span> "The return window has closed."</span></div>
      <p>In the walkthrough (two browser sessions, phone width, mock recognizer, 1-minute window) the decline and the no-show matched in copy, buttons and status replies, with transitions 2 ms apart. Neither one rang.</p>
      <p><strong>Known gap:</strong> a partner who chose Yes and closed the tab less than 15 s before the window opened still counts as present, so the line can ring, which gives the Yes away. The fix is specified, not built.</p>`,
    a: () => S.windowClosed(), b: () => S.gone(),
  },
  {
    title: "What's real here",
    body: `<ul>
      <li><strong>Real:</strong> the screen text (copied from the app), and the audio: a fictional script recorded once and run once through DeadLine's actual pipeline on Deepgram Nova-3. The waveform marks come from comparing that recording with the pipeline's output.</li>
      <li><strong>Simulated:</strong> everything else on this page. There's no live call, microphone, server or network, and the clicks are scripted.</li>
      <li><strong>Verified locally</strong> (mock recognizer unless noted): isolation 10/10 on a live local LiveKit server, return-call rules 13/13, browser tests 13/13 and 6/6, the phone-width walkthrough 11/11, and six live listening tests on real recognition.</li>
      <li><strong>Not claimed:</strong> anonymity or zero leaks. Redaction covers direct identifiers only, and voice and context can still identify people. The return call hasn't run on real recognition yet.</li>
    </ul>`,
    a: () => S.returnConnected(), b: () => S.returnConnected(),
  },
];

let i = 0;
const $ = (id) => document.getElementById(id);
function render() {
  const s = STEPS[i];
  $("step-count").textContent = `Step ${i + 1} of ${STEPS.length}`;
  $("step-title").textContent = s.title;
  $("step-body").innerHTML = s.body;
  $("phone-a").innerHTML = s.a();
  $("phone-b").innerHTML = s.b();
  $("label-b").textContent = s.labelB || "Maple's phone";
  $("back").disabled = i === 0;
  $("next").textContent = i === STEPS.length - 1 ? "Start over" : "Next";
  [...$("dots").querySelectorAll("button")].forEach((d, k) => (k === i ? d.setAttribute("aria-current", "step") : d.removeAttribute("aria-current")));
  if (playing) { playing.src.stop(); playing = null; }
  if (s.after) s.after();
}
$("dots").innerHTML = STEPS.map((s, k) => `<li><button type="button" aria-label="Step ${k + 1}: ${esc(s.title)}">${k + 1}</button></li>`).join("");
$("dots").addEventListener("click", (e) => { const b = e.target.closest("button"); if (!b) return; i = [...$("dots").querySelectorAll("button")].indexOf(b); render(); });
$("next").addEventListener("click", () => { i = (i + 1) % STEPS.length; render(); });
$("back").addEventListener("click", () => { if (i > 0) { i--; render(); } });
document.addEventListener("click", (e) => { const b = e.target.closest("[data-play]"); if (b) play(b.closest(".listen"), b.dataset.play); });
document.addEventListener("keydown", (e) => { if (e.key === "ArrowRight") $("next").click(); if (e.key === "ArrowLeft") $("back").click(); });
render();

// A page whose audio is missing or mock-rendered must say so at the top, on every step.
(async () => {
  const notes = [];
  for (const who of Object.keys(AUDIO)) {
    try {
      const r = await fetch(AUDIO[who].meta);
      if (!r.ok) throw new Error("missing");
      const m = await r.json();
      if (!/Deepgram/.test(m.stt)) notes.push(`${who}: ${m.stt}`);
    } catch {
      notes.push(`${who}: recording not added`);
    }
  }
  if (notes.length) {
    const p = document.createElement("p");
    p.className = "relaybanner";
    p.setAttribute("role", "alert");
    p.textContent = `PLACEHOLDER AUDIO, not real recognition (${notes.join("; ")}). Don't publish this build.`;
    document.querySelector(".demohead").appendChild(p);
  }
})();
