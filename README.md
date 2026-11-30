# DeadLine

A late-night phone line for anonymous dating calls. Two callers talk by voice; the only audio either one hears has been filtered by a server worker that holds the speech briefly and replaces phone numbers, email addresses, and self-introduced names with telephone-style static. After a call, each caller can privately choose to talk again; if both say yes and both come back at the scheduled time, the line rings for a return call.

**Status: a working technical prototype for consenting adult testers, not a production service.** Redaction is experimental and can miss things. Nothing here makes anyone anonymous; voice and conversation content can still identify people. Use only fictional details when testing.

> Built in Kiro IDE on Windows. Concept work started in ChatGPT before the build moved into Kiro. Specs: `.kiro/specs/anonymous-call/` (milestone 1) and `.kiro/specs/return-call/` (milestone 2). Kiro feature evidence: `docs/KIRO-USAGE.md`.

## Provenance

- **Prior planning, outside Kiro.** An October 27, 2026 concept document (not included in this repo) preceded the build. The build brief, `DeadLine-Kiro-Start.md`, was written in ChatGPT/Codex, not Kiro. Its header says "Prepared October 30, 2026". It contains planning text only, no application code. It is committed unchanged.
- **When its contents were authored.** That happened in ChatGPT/Codex, and that conversation history is the record of authorship. Nothing in this repository or on the build machine records when the text was written, so no authoring time is claimed here beyond the header's date.
- **What the file timestamps do show (arrival, not authorship).**
  - A Windows "Recent files" entry for a file named `DeadLine-Kiro-Start` was first created at 10:06:04 a.m. Pacific (17:06:04 UTC) on Oct 30. A copy existed on this machine by then, at a location not recorded.
  - The copy in this workspace was created at 10:11:58 a.m. Pacific (17:11:58 UTC), with identical created and modified times. It was placed here already finished, 19 s after the Kiro session was created (17:11:39 UTC).
  - Kiro never edited it.
- **Everything else was built in Kiro.** No application code existed in this workspace before the session, which began after the build window opened (9 a.m. Pacific, Oct 30). The first Kiro output, the spec files, appears at 10:15 a.m. Pacific.
- **Version control** started on 2026-11-07. The first commit is labelled as a snapshot of earlier work, not a reconstructed history.

## What works, and how it was checked

| Feature | Evidence | Scope |
|---|---|---|
| Server-enforced isolation: neither caller can reach the other's raw microphone, including with a modified client | `tests/test_isolation.py` 10/10 | Live local LiveKit |
| Fail-closed audio: if recognition fails, falls behind, or is missing, audio is held, never passed through | isolation test D; redaction tests | Simulated and live local |
| Buffered redaction on real speech recognition (Deepgram Nova-3) | Six live listening tests, 2026-11-07 to 11-24 (`.kiro/specs/anonymous-call/LIVE-TEST-2-runsheet.md`) | One tester, one machine, scripted fictional lines |
| Return call: private choice, identical instructions for every Yes, one ring on mutual yes plus mutual presence, identical outcome for a decline and a no-show when the other caller never checks in | 13 unit tests; two-path browser test 13/13; demo-off test 11/11; phone-width walkthrough 11/11 (`docs/evidence/return-call-*.txt`, `docs/evidence/phone-walkthrough.txt`) | Local, with the **mock** recognizer. Stale-presence gap below. |

**Measured on real speech** (one tester; not a real-world rate): the worker holds audio about 2.6–3.5 s. Phone numbers and a spoken name were masked. Emails were masked when spoken without a pause. With a pause of about 2.5 s or more inside an email, the start of the address was heard (recorded as a leak). Some ordinary numbers that Deepgram splits across a pause ("twenty eight", "nine thirty") are masked by mistake.

## Honest limitations

- Detection covers direct identifiers only: phone numbers, emails, and explicit self-introductions. Contextual clues (employer, neighborhood, schedule) aren't detected. Zero leaks is not claimed.
- A fixed 2.5 s buffer can't protect an identifier whose end arrives more than about 2.5 s after its start.
- A missing leak event doesn't prove nothing escaped: the worker can only report identifiers it recognized.
- One shared line: one pair at a time; other callers get "line busy".
- The return call must be resumed in the same browser profile.
- Not yet tested with two people on two devices.

## Try it locally

Requirements: Windows (the verified path), Node 24, Python 3.12, Chrome. You need a LiveKit API key and secret of your choice (local server) and, for real redaction, a Deepgram key with a spending limit you're comfortable with.

1. **LiveKit server** (repo root): put a generated secret in `.env` and `livekit.local.yaml` (both gitignored), then start `bin\livekit-server.exe --config livekit.local.yaml --node-ip 127.0.0.1`.
2. **Worker**: copy `worker/.env.example` to `worker/.env` and fill it in.
   - Real recognition: `tools\live\start-live-window.ps1 -WindowId <new-id>`. It enforces a usage cap and a five-minute test window.
   - No cost: run `tests\mock_deepgram.py --port 8765` with the worker's Python, then `tools\live\start-mock-worker.ps1`. The mock recognizes nothing, so audio is effectively **unredacted**, and a red banner says so.
3. **Client**: copy `client/.env.local.example` to `client/.env.local`, then in `client/` run `npm install` and `npm run dev`. Open the local URL in two browser sessions (for example a normal window and a second browser profile), pick distinct nicknames, and pick up.

### Return call and the demo clock (for judges)

Start the client with `DEMO_CONTROLS=1`.
1. Make a first call, then hang up in both sessions.
2. Each caller answers "Talk again?", then presses **Confirm choice**.
3. A Yes caller sees **"DEMO — Advance to tomorrow's call time"**. It moves the server's clock forward to the return time, and a yellow banner shows the clock is not real time.
4. The line rings once only if both chose Yes and both are on the page. Otherwise, at the end of the arrival window, the caller who came back sees "The return window has closed." It's the same whether the other caller declined or never came back. Known gap: a partner who chose Yes and left just before or during the window can still cause a ring (see "Not verified" below).

To record the demo, use a production build (`npm run build`, then `npm run start` with the same environment) so the Next.js dev badge isn't on screen.

Timing is configurable: `RETURN_CHOICE_MINUTES` (30), `RETURN_DELAY_MINUTES` (1440), `RETURN_WINDOW_MINUTES` (15), `RETURN_RING_SECONDS` (45). Demo mode isn't private: its banner is visible to everyone on the test server.
#### Return-call status (what is and isn't verified)
The return call is a **local prototype checked on the mock recognizer**. The mock recognizes nothing, so the audio in these runs was unredacted and the red banner was showing. It has **not** run with real speech recognition.
| Check | Result | Scope |
|---|---|---|
| Return-call rules, injected clocks (`client/tests/returnLogic.test.mts`) | 13/13 | Unit |
| Two browser sessions, both paths (`tools/e2e/return-call.mjs`): both return and complete a second call; one returns alone and sees the neutral ending | 13/13 | Mock recognizer, fake microphones |
| Demo mode off (`tools/e2e/return-demo-off.mjs`): demo endpoints return 404, no control or banner, a real-time ring works, and decoded return-call token grants equal the first-call grants | 11/11 | Mock recognizer |
| Isolation after the change (`tests/test_isolation.py`) | 10/10 | Live local LiveKit |
| First-call browser checks after the change (`diag-check.mjs`, `two-browser.mjs`) | 16/16, 6/6 | Mock recognizer |
| Phone-width walkthrough (`tools/e2e/phone-walkthrough.mjs`, 390x844, two sessions, production build): every step from pick-up to the return call; the waiting caller after a decline vs a no-show | 11/11 (same copy, timing within 2 ms, buttons, status replies; no ring, notification or vibration in either) | Mock recognizer; the no-show partner never checks in during the window |
| **One live mutual-yes return call on real recognition** | **Pending** | Needs the author's explicit authorization. It makes billable Deepgram calls, so it hasn't run. |
Not verified, so don't read the table as more than it says:
- A passing browser check shows signals and page states. It doesn't show that anyone heard the call.
- **Stale presence (known gap, specified, not built).** A partner who chose Yes and closed the tab less than 15 s before the window opened still counts as present, so the line can ring for the waiting caller alone. A decliner can never cause a ring, so that ring reveals the partner chose Yes. A partner who leaves after the ring starts reveals the same. The spec now requires a fresh check-in from both callers after the window opens (FR-R5b) and a neutral ending for an interrupted ring (FR-R5c). Until those are built and retested, "decline and no-show look the same" holds only when the other caller never checks in.
- Unit tests only (not in a browser): a ring that starts in minute 14 and is answered after the window.
- Not run: the corrupt-store check, timing measurement, and a refresh while waiting.
- Not tested with two people on two devices. The return call must be resumed in the same browser profile.
Full evidence and the acceptance-test table: `docs/evidence/return-call-prototype.txt`, `docs/evidence/return-call-demo-off-and-grants.txt`, `.kiro/specs/return-call/tasks.md`, and `.kiro/specs/return-call/CHECKPOINT-prototype.md`.

## Tests

| Command | What |
|---|---|
| `tests\run_fast.py` (worker Python) | Redaction fixtures, email recognition, mock-Deepgram adapter, diagnostics guards, property-based tests (also run by the Kiro save hook) |
| `tools\live\run-isolation.ps1` | Isolation and failure-hold against the local LiveKit server |
| `node --test tests/returnLogic.test.mts` (in `client/`) | Return-call rules, with injected clocks |
| `diag-check.mjs`, `return-call.mjs`, `return-demo-off.mjs` (in `tools/e2e/`) | Browser checks with fake microphones against the mock worker; each file's header lists the client settings it needs |

## Architecture: two-room token-grant isolation

LiveKit has no server-enforced per-track subscribe restriction that a client can't override, so isolation rests on **token grants**, which the server signs:

- **Ingest room:** callers publish their microphone (`canPublish=true, canSubscribe=false`). Only the worker subscribes.
- **Playout room:** the worker publishes one cleaned track per caller. Callers can only subscribe (`canPublish=false, canSubscribe=true, canPublishData=false`).

The worker bridges ingest → speech recognition → detection → static replacement → playout. Return calls use the same rooms and identical grants (verified by decoding issued tokens). Details: `.kiro/specs/anonymous-call/design.md`, `.kiro/specs/return-call/design.md`.

## Stack (pinned)

- Client: Next.js 16.4.6, React 19.3, `livekit-client` 2.23.0, `livekit-server-sdk` 2.19.2
- Worker: Python, `livekit` 1.1.21, `livekit-api` 1.2.2, `aiohttp` 3.14.5, `numpy` 2.5.4 (tests: `hypothesis` 6.170.15)
- Speech recognition: Deepgram Nova-3 streaming, `mip_opt_out=true` on every connection
- LiveKit: self-hosted open-source server 1.13.11

## Privacy and secrets

- No audio, transcripts, or detector output are stored. Diagnostics are content-free (counts, levels, span kinds).
- The return call stores only opaque IDs, choices, the schedule, and an expiry, and deletes them when the opportunity ends.
- Credentials live in gitignored env files. Deepgram has no hard spending cap; the worker enforces a local estimate and a test window.

## License

MIT (see `LICENSE`).
