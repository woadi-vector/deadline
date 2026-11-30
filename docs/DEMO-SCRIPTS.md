# DeadLine demo scripts

Four parts: what to record, how to render it, the judges' click-through, and the video rehearsal.
Everything here uses fictional details only. 555-01xx numbers and `example.com` are reserved for fiction.

## 1. What to record (two short clips)

Record each caller as its own file, about 15 seconds each. You can voice both, or ask a friend to
read one. Speak naturally, with no long pause inside the number or the email; a pause of about
2.5 s or more inside an identifier can let its start through (a known limit). The page publishes
these recordings, and a voice can identify a person, so only record a voice you're happy to publish.

**Cedar (`cedar.wav`)**
> Hi. This is a strange way to meet someone. My name is Juniper, by the way. If you want to keep
> talking, my number is five five five, zero one four two. Or email me, cedar dot test at example dot com.

**Maple (`maple.wav`)**
> I'm Rowan. I moved here about two years ago. I work nights, so I'm usually up around nine
> thirty. You can reach me at five five five, zero one seven three.

Maple's clip deliberately includes ordinary numbers ("two years", "nine thirty"). If recognition
splits one across a pause, it may be masked by mistake. Keep whatever happens: the demo shows the
real result, false masks and misses included.

The captions on the demo page are this text (`site/demo/demo.js`, `SCRIPT`). If you change the
wording, change it in both places.

**Recording settings (Audacity, free):** project rate 48000 Hz, mono. Record in a quiet room with
a headset mic, leaving about half a second of silence at each end. Export with **File → Export →
Export as WAV**, encoding "Signed 16-bit PCM". Windows Sound Recorder saves `.m4a`, which the
renderer can't read.

Save both files to `tools/demo/rec/` (gitignored).

## 2. Render what the other caller hears

**Rehearsal (free, local, not recognition):**
```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File tools\demo\render-mock.ps1 -In tools\demo\rec\cedar.wav,tools\demo\rec\maple.wav -Script digits
```
The scripted mock "recognizes" fixed fictional words on a timer, whatever you said, so the static
lands at scripted times. It checks that files, rendering and the page work. Output in
`tools/demo/out-mock/`. The page shows a red PLACEHOLDER banner with these files.

**The real render (billable, needs your explicit authorization for this run):**
```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File tools\live\start-live-window.ps1 -WindowId demo-render-1 -Preflight
powershell -NoProfile -ExecutionPolicy Bypass -File tools\demo\render-live.ps1 -WindowId demo-render-1 -In tools\demo\rec\cedar.wav,tools\demo\rec\maple.wav
```
- Streams each file at real-time speed through DeadLine's real pipeline (Deepgram Nova-3,
  `mip_opt_out=true`, 2.5 s holdback). About 40 s of streaming for two 15 s clips, an estimated
  $0.005 at the conservative $0.0077/min rate. The $1 cap and 300 s window are local estimates;
  Deepgram has no enforceable hard spend cap.
- Uses the persisted usage counter (`worker/.usage_state.json`), never reset.
- Output in `tools/demo/out-live/`: `<name>.heard.wav` and `<name>.heard.json` (masked and held
  time ranges, event kinds; no transcript).

Then copy into the page:
```powershell
Copy-Item tools\demo\rec\cedar.wav, tools\demo\rec\maple.wav site\demo\audio\
Copy-Item tools\demo\out-live\*.heard.* site\demo\audio\
```
The PLACEHOLDER banner disappears only when both JSON files say Deepgram.

**Listen before publishing.** Play "What Maple heard" for Cedar's clip and "What Cedar heard" for
Maple's. If an identifier got through, keep it and say so on the page, or re-record and render
again with your authorization. Never edit the output to hide a miss.

## 3. Judges' click-through (the hosted page)

The page is `site/demo/` (deploy steps in `site/demo/README.md`). It's a simulation: no microphone,
no live call, no network requests. Arrow keys or Next/Back move between steps.

| Step | Click | What you see |
|---|---|---|
| 1 | — | Both phones on the landing screen: nickname and "Pick up the handset" |
| 2 | Next | Cedar ringing alone: "Ringing… waiting for the other caller" |
| 3 | Next, then "What Cedar said" and "What Maple heard" | Both connected. The waveform's red stretches mark where static replaced Cedar's name, number and email |
| 4 | Next, then the two buttons on Maple's phone | The other direction; watch "two years" and "nine thirty" |
| 5 | Next | Both on "Talk again?" with Yes selected |
| 6 | Next | "Your return call" with the time in your own time zone, and the demo-clock control |
| 7 | Next | Both ringing: one ring per pair |
| 8 | Next | The return call connected |
| 9 | Next | The partner declined: closing message on one phone, "Your line is open" on Cedar's |
| 10 | Next | The partner never came back: Cedar sees the same "The return window has closed." |
| 11 | Next | What's real, what's simulated, what's verified, what isn't claimed |

The same text, as a short paragraph for the Devpost "Try it" field:
> Open the demo link and press Next. It's a click-through simulation of two phones, with no
> microphone or live call. On step 3, press "What Cedar said", then "What Maple heard": the red
> stretches show where DeadLine's real pipeline replaced a fictional name, phone number and email
> with static. Steps 9 and 10 show that a decline and a no-show look the same to the person waiting.

## 4. Video rehearsal (local stack)

This matches the storyboard in `docs/DESIGN-PACK.md` §3. Start the stack as in the README ("Try it
locally"), with the client as a production build (`npm run build`, `npm run start`,
`DEMO_CONTROLS=1`). Use two Chrome sessions, a normal window and a second profile, at 390x844
(DevTools device toolbar). Wear headphones.

**Rehearsal pass (free).** Run the mock Deepgram with `--script digits` so static appears on a
timer. This is for timing, layout and capture only; footage from it is labeled simulated.

| Time | Do | Say or show |
|---|---|---|
| 0:00–0:12 | Cold open on the redaction shot. **Real footage needs a live window; rehearse it on the scripted mock.** | Caption "SAID: a phone number" / "HEARD: static" |
| 0:12–0:30 | Name, then an ordinary sentence | "Everything else gets through, about 3 s later." |
| 0:30–0:45 | Session A: nickname "Cedar", pick up (ringing). Session B: "Maple", pick up | Voices before photos |
| 0:45–1:05 | Cut to the two-room diagram | "Neither caller can reach the other's raw mic. Isolation tests 10/10." |
| 1:05–1:20 | Stop the mock worker window (Ctrl+C) mid-call | Both phones show "Operator unavailable". "Fails closed." |
| 1:20–1:55 | Kiro segment: `requirements.md`, `.kiro/steering/safety-invariants.md`, the hook JSON and `hook-runs.log`, `docs/evidence/pbt-run-1-before-fixes.txt` | "47 hook runs. 15 failures caught." / "First property run: 2 of 8 passed." |
| 1:55–2:15 | Restart the worker. New call, hang up, both choose Yes, Confirm, "DEMO — Advance", both Answer | "Mock recognizer. Demo clock. Not yet run on real recognition." |
| 2:15–2:30 | Limit card | "It can miss things. A paused email got partly through. Fictional details only." |

**Reset between takes:** hang up both, "Reset demo clock", reload both sessions. If the line stays
"busy", stop the client, move `client\.data\return-calls.json` out of the folder, start the client again.

**For a decline vs no-show shot:** close the partner's tab and wait at least 15 s before pressing
Advance. Otherwise the stale-presence gap can ring the line (spec FR-R5b, not built).

**Recording pass:** the 0:00–0:30 redaction shots need one live Deepgram window that you
authorize (`tools\live\start-live-window.ps1`). If a take leaks, record it again; don't cut the
leak out. Everything after 0:30 can be recorded on the plain mock, with the red banner visible.
