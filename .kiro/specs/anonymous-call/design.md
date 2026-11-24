# Anonymous Call — Design (Milestone 1)

> Implements the requirements in `requirements.md`. SDK behavior below was verified against current official LiveKit documentation (see §11 References). Provider pricing/latency figures are from late-2026 sources and must be re-verified before any billable call.

## 1. Architecture overview (revised: two-room isolation)

Two human callers each hold **two** LiveKit connections. A server-side worker bridges them. Audio is split across two rooms so that no caller ever shares a room in which they can both publish and subscribe to another caller's raw track.

- **Ingest room** — callers publish their microphone source tracks here. Caller tokens grant `canPublish=true`, **`canSubscribe=false`**. Only the worker (`canSubscribe=true`) subscribes to source tracks. Because a caller's token forbids subscription server-side — and tokens are server-signed and unforgeable — a modified caller cannot subscribe to the partner's mic even if the partner loosens its own publication permissions.
- **Playout room** — the worker publishes cleaned output tracks here. Caller tokens grant **`canSubscribe=true`, `canPublish=false`**. Each caller subscribes only to the cleaned track meant for them, and cannot publish (so they cannot inject fake or impersonating audio).

The worker ingests source tracks from the ingest room, runs streaming STT + detection, replaces flagged spans in the PCM domain, and publishes cleaned tracks to the playout room. Callers never share a subscribable-publish room, so there is no client-controlled path from one caller's mic to the other caller's ears.

```mermaid
flowchart LR
  subgraph ING["Ingest room (callers canSubscribe=false)"]
    A["Caller A"] -- "mic-A" --> WK["Worker (canSubscribe=true)"]
    B["Caller B"] -- "mic-B" --> WK
  end
  subgraph PLAY["Playout room (callers canPublish=false)"]
    WK -- "out-A (cleaned B) → A" --> A2["Caller A"]
    WK -- "out-B (cleaned A) → B" --> B2["Caller B"]
  end
  WK -. "process: STT + detect + replace" .- WK
```

## 2. Components

| Component | Tech | Role |
|---|---|---|
| Client | Next.js + TypeScript (browser) | Two LiveKit connections: publish mic to ingest, subscribe to the one permitted cleaned track in playout. Minimal warm ring/answer/hang-up UI + reconnecting state |
| Room server | LiveKit self-hosted OSS server (local dev) | WebRTC relay and **server-side token-grant enforcement** |
| Worker | Python, LiveKit Python RTC SDK (`livekit.rtc` / `livekit.api`) | Join both rooms; ingest source tracks; buffer; STT + detect; replace spans; publish cleaned tracks; hold on failure |
| STT | Deepgram Nova-3 streaming over a direct WebSocket client, behind a swappable interface (disabled until credentials/cap supplied) | Streaming recognition with word-level timestamps, final results with processed intervals |
| Detector | In-worker module (token rules) | Map recognized spans to flagged sample ranges |

The worker uses the LiveKit Python RTC SDK directly (`AudioStream`/`AudioSource`). The Agents framework was the original plan but isn't needed. Its Deepgram plugin only works inside an agent job (see §12).

## 3. Track isolation & permission model (FR-3, AC-2)

### Rooms × grants

| Room | Participant | canPublish | canSubscribe | Tracks |
|---|---|---|---|---|
| Ingest | Caller A | true | **false** | publishes `mic-A` |
| Ingest | Caller B | true | **false** | publishes `mic-B` |
| Ingest | Worker | false | true | subscribes `mic-A`, `mic-B` |
| Playout | Caller A | **false** | true | subscribes `out-A` only |
| Playout | Caller B | **false** | true | subscribes `out-B` only |
| Playout | Worker | true | false | publishes `out-A` (cleaned B, for A), `out-B` (cleaned A, for B) |

In playout, the worker additionally sets **publisher-side** subscription permission (worker-controlled, robust) so A subscribes only to `out-A` and B only to `out-B` — preventing a caller from hearing their own delayed cleaned voice.

### Why two rooms — the gate decision (refinement #4)

Robust isolation must survive a modified caller that loosens its own publication permissions. Verified against current LiveKit docs:

- Per-track subscription is gated by the **publisher's** `setTrackSubscriptionPermissions`, a **client-side** (caller-controlled) API — not robust against a modified caller.
- Server-side `RoomService.updateSubscriptions(room, identity, sids, subscribe=false)` changes current subscription state, but per the tracks doc a participant "may resubscribe to it at any time" — not a persistent deny.
- `ParticipantPermission` (server, via `updateParticipant`) is **boolean-only** (`canSubscribe`, `canPublish`, `canPublishData`, `canPublishSources`, `canUpdateMetadata`, `hidden`, `recorder`); there is no per-track subscribe restriction.

Conclusion: there is no server-enforced per-track subscribe deny that a client cannot override. The only robust, unforgeable control is **token grants** (`canSubscribe`/`canPublish`), which are JWT-signed with the server secret. The two-room split rests solely on those.

### Robustness analysis

- Modified caller loosens its own publication perms in ingest → the other caller still has `canSubscribe=false` (token) → server rejects any subscribe. **No leak.**
- Modified caller attempts to subscribe to the partner's `mic-*` in ingest → token `canSubscribe=false` → rejected.
- Modified caller attempts to publish a fake/impersonating track in playout → `canPublish=false` → rejected.
- Modified caller attempts to deny the worker in ingest → breaks the worker's own subscription → safe failure hold, not a leak.
- Reconnect / track replacement → fresh token carries the same grants; source tracks exist only in ingest where callers can't subscribe → **no momentary raw-audio exposure** on republish or reconnect.

## 4. Audio pipeline (FR-4, FR-5, FR-9)

Per source track, the worker runs an independent pipeline from ingest to playout:

```mermaid
flowchart TD
  src["AudioStream from ingest (20ms PCM)"] --> buf["Holdback ring buffer"]
  src --> stt["Streaming STT (word timestamps)"]
  stt --> det["Detector → flagged sample ranges"]
  buf --> wm{"Release gate (≤ watermark W) AND (held ≥ buffer)"}
  det --> wm
  wm -- "clean / replaced span" --> out["AudioSource → playout track"]
  wm -- "behind or failed" --> hold["HOLD + reconnecting (never bypass)"]
```

1. **Ingest** — `AudioStream` delivers 20ms PCM frames from the source track; LiveKit handles resampling automatically.
2. **Holdback ring buffer** — bounded per-track buffer for the configurable holdback window (start 2.5s). Holds audio so a flagged span can be replaced before release.
3. **Streaming STT** — frames feed the recognizer; emits words with timestamps and interim hypotheses. Interim revisions are handled so a later correction re-maps the span (AC-6: recognition revisions).
4. **Detector** — converts recognized spans to flagged **sample ranges** (start/end in samples) with measured padding. Initial rules: phone numbers (digits and numbers spoken as words), emails, explicit self-introductions.
5. **Release gate** — a frame range is releasable only when (a) its end is at or below the processing watermark **W** (detection complete) and (b) it has been held at least the buffer time (absorb late revisions). Both required; the timer alone never releases.
6. **Replacement** — when releasing a range overlapping a flagged span, replace overlapping samples with telephone-band static (noise band-limited to ~300–3400 Hz) plus padding. Original samples zeroed/replaced, never overlaid.
7. **Publish** — cleaned frames go to an `AudioSource` → `LocalAudioTrack` published in playout. The other caller subscribes; the speaker never hears their own delayed voice.

An identifier **crossing chunk boundaries** (AC-6) is held until the span's end is known before the covered frames release — the holdback exists for exactly this.

> **As built (see §12):** the watermark is the provider-confirmed processed interval
> (`start + duration` of each final result, including silent ones), and detection runs before
> it advances. Partial digit prefixes are masked on release. The worker sends Finalize when
> unchecked audio exceeds 1.5 s.

## 5. Processing watermark & release gating (FR-9)

The watermark **W** is the furthest sample index for which STT has produced a **committed/final** result and the detector has run. Release rules:

- A range is releasable only if its end ≤ **W** (processed) **and** held ≥ holdback buffer (late-revision margin). The timer is a floor, not a release authority.
- **Interim (non-final) STT hypotheses do not advance W.** The frontier moves on committed results only, so a span that grows in a later revision (e.g., "five five five" → "five five five one two three") stays held until finalized.
- A revision arriving *after* a span was released under a committed result is a residual risk; the holdback absorbs most of it. Any miss is reported honestly — no zero-leak claim.

This means healthy STT connectivity alone never authorizes release: only detection-completion (committed + detector) does.

## 6. Failure hold & recovery (FR-7, AC-4, AC-5, refinement #6)

Failure inputs: detector timeout, recognizer failure, worker disconnect, queue overflow. The single rule is **never bypass to direct audio**.

- **Behind the release deadline** — if frames reach their holdback deadline before detection finalizes over them, hold them (do not release) and show a reconnecting state to the receiving caller.
- **Max-hold watermark** — delay must not grow silently. Once held audio exceeds holdback + a fixed margin, output stalls with a visible reconnecting indicator; on recovery the backlog is dropped, not replayed as growing lag.
- **Resume from a fresh boundary** — after recovery, discard stale buffered audio, restart the STT session, and release only audio that fully traverses the new pipeline. An unchecked backlog is never flushed to the listener.
- **Worker disconnect** — callers treat the worker as alive only while its one-second heartbeat arrives. Otherwise they show reconnecting, then "Operator unavailable" after a bounded wait. They never fall back to the partner's source, which isn't in playout anyway. See §12.
- **Mic-permission denial / network loss / hang-up** — distinct usable end states (FR-8); denial shows prompt/retry; network loss shows reconnecting and recovers; hang-up revokes permissions and releases worker resources.

## 7. Latency budget (NFR-1)

Start at a configurable 2.5s holdback; measure conversational usability rather than pre-judging. Report **actual end-to-end one-way latency in each direction, including processing and network**.

| Stage | Expected | Source |
|---|---|---|
| WebRTC transport (caller→ingest→worker→playout→caller) | tens of ms | LiveKit relay |
| STT committed finalization (interim→committed) | ~300ms | Deepgram Nova-3 streaming |
| Detection over a committed span | a few ms | in-process rules |
| Holdback (configurable) | start 2500ms, tune | this design |

The releasable frontier is gated by committed STT finalization (§5), so one-way latency ≈ transport + committed-finalization + buffer, measured per direction and reported honestly. The usability question reduces to: *what is the minimum holdback that preserves the coverage we need?* — answered by measurement, not assumption.

## 8. No-persistence & privacy (NFR-2, NFR-3)

- All processing in memory with **bounded** ring buffers; frames are overwritten past the holdback, never written to disk.
- No raw-audio recording, transcript logging, or storage. Neither client nor worker persists.
- **SDK/provider settings to verify (do not assume):** LiveKit recording/Egress off for room and worker; Deepgram data-retention and "train on data" flags off; agent debug logging does not dump PCM/transcripts to disk. Document each.
- Secrets via env vars / `.env` (gitignored), never in source. External STT stays disabled until credentials + spending cap are supplied.

## 9. Key sequence flows

### Join + answer
```mermaid
sequenceDiagram
  participant A as Caller A
  participant S as App server
  participant LK as LiveKit (ingest + playout)
  participant W as Worker
  participant B as Caller B
  A->>S: request join (nickname)
  S->>LK: mint short-TTL ingest token (A: pub, !sub) + playout token (A: sub, !pub)
  S-->>A: tokens + nickname
  A->>LK: connect ingest (publish mic-A), connect playout (subscribe out-A)
  LK->>W: dispatch worker to both rooms
  W->>LK: ingest: subscribe mic-A, mic-B; playout: publish out-A, out-B
  B->>LK: connect (ingest: publish mic-B), (playout: subscribe out-B)
  LK-->>A: ring (B available)
  A->>LK: answer → call active
```

### Hang-up + cleanup
```mermaid
sequenceDiagram
  participant A as Caller A
  participant LK as LiveKit
  participant W as Worker
  A->>LK: hang up
  LK->>W: participant left / room empty
  W->>W: discard buffers, stop STT, unpublish tracks
  LK->>LK: revoke permissions, close rooms
```

## 10. Security considerations

- **Threat model:** a caller may modify their own client (remove UI restrictions, attempt direct subscription or fake publication). Server-side token grants are the control; the client cannot forge or override them.
- **Bypass prohibition:** no code path routes source tracks to a caller, including every error/fallback path. Covered by the failure-hold tests (AC-4).
- **Honest limitations:** cross-call clues, contextual identification, and any identifier the detector misses are documented as known limitations — no "zero leaks" claim.
- **Fixed-buffer limitation (verified offline, 2026-11-23):** audio is released one holdback (2.5 s) after the watermark passes it. An identifier is masked in full only if the result that completes it (e.g. the "dot com" of an email) is recognized within about one holdback of the identifier's first word. Longer pauses, or a long spelled-out identifier, let the first part out as ordinary speech. It's recorded as `leak:`/`miss:` but can't be undone (R23; `docs/evidence/split-identifier-probe.txt`: with a 3.5 s pause, all of "cedar dot test" escapes, and at 1.5 s the first 0.2 s does). Names didn't escape in these cases, because the name word itself comes last. Digit prefixes stay masked past the holdback through the partial-number rules. A longer buffer narrows this gap at the cost of delay; no fixed buffer closes it. When an identifier is recognized late, the audio already released can't be recovered, but the still-buffered remainder is masked (R26, R27). The detector's context window is 8 s, so after a pause longer than about 6 s the beginning of an address may be trimmed before the end arrives, and the address may not be recognized at all.
- **Missing `leak:` events do not establish that nothing escaped.** Leak/miss accounting only covers identifiers the detector recognized. An identifier it never recognizes produces no event of any kind. Live test 5: an email after a 4 s pause was heard in full with no email event, most likely a joined domain form ("example.com") the old detector didn't parse. Only the listener's report, or a known fictional script checked against recognition, shows what escaped. The email-format diagnostic (opt-in, markers only) exists to find such forms.
- **Secrets:** `.env` + `.gitignore`; no keys in repo. An automated pre-commit/CI secret guard is still open (tasks T0.2). A manual scan checked every committed file before the first commit.

## 11. References (verified during design)

- LiveKit — `ParticipantPermission` (boolean-only: `canSubscribe`, `canPublish`, `canPublishData`, `canPublishSources`, `canUpdateMetadata`, `hidden`, `recorder`): no per-track subscribe restriction.
- LiveKit — `LocalParticipant.setTrackSubscriptionPermissions`: publisher-side, caller-controlled (not robust).
- LiveKit — tracks doc: a participant may "resubscribe at any time" → server unsubscribe is not a persistent deny.
- LiveKit — `RoomServiceClient`: `updateParticipant(..., permission)`, `updateSubscriptions(room, identity, sids, subscribe)` (server API, API-key auth).
- LiveKit — token `VideoGrant`: `canSubscribe`, `canPublish` (JWT-signed, unforgeable) — the robust control used here.
- LiveKit — *Processing raw media tracks*: `AudioStream` async iterator → process → `AudioSource`/`LocalAudioTrack` publish back.
- LiveKit — *Agents Framework*: supported path for programmatic participants dispatched to rooms.
- STT — Deepgram Nova-3 streaming (sub-300ms, word timestamps, interim→committed). Pricing/retention re-verified before any billable call.

## 12. Changes since the initial design (as built, 2026-11-07)

Each change came from a test failure, a verified SDK/provider fact, or the author's review.
The checkpoint listed has the details.

| Change | Why | Evidence |
|---|---|---|
| **Direct Deepgram WebSocket client** replaces `livekit-plugins-deepgram` | The plugin needs an agent-job HTTP context, so it could not start in this worker. It also drops empty final results and gives end-of-speech no time. | `CHECKPOINT-live-connect-fix.md`; tests S1–S5 |
| **Release bounded by provider-confirmed processed interval** | Every final result, including silent ones, carries `start + duration`. Detection runs before the boundary advances. An endpoint releases only up to its utterance's confirmed end, never the cursor. | `CHECKPOINT-eos-correction.md`; R12, R14, S2 |
| **Finalize when unchecked audio exceeds 1.5 s** | Keeps the checked boundary moving during long speech, so backlog doesn't reach the discard limit | `worker/bridge.py` |
| **Provisional prefix masking + leak/miss accounting** | A pause mid-number could release the first digits. Runs of 3+ digit words are masked until resolved. Any overlap with released audio is counted (`leak:`/`miss:`, kind only). | R13, R15, R16 |
| **Fail-closed by default** | Missing STT used to default to unredacted relay. Now only `LIVEKIT_LOCAL_TEST_RELAY=1` enables relay, and it shows a red banner. | `CHECKPOINT-phase2h.md`; R11 |
| **One shared, persistent usage limiter + test window** | Per-caller limiters broke the aggregate budget. The window now starts at the first stream, not at worker boot. Exhaustion stops active streams. | S3–S5 |
| **One reader per source track (keyed by SID)** | A caller present at worker start got two readers: double usage, duplicated audio | isolation H |
| **Operator heartbeat + "Operator unavailable"** | Callers rang forever with no worker. A crashed worker lingers in the room until the server times it out. | `tools/e2e/two-browser.mjs` (6/6) |
| **Unique caller identities** | Identical nicknames collided, and LiveKit disconnects the older participant | `client/lib/livekit.ts` |
| **Client audio: ringback, test tone, playback unlock, output picker, diagnostics; worker tone-test mode** | "Ringing" was text-only, and blocked playback was never detected. The tone-test mode separates the playback path from the pipeline. | `CHECKPOINT-audio-playback.md`; author confirmed all three audible |
| **Open-prefix masking (experiment, default on)** | A number whose first final result ended on fewer than 3 digits could be released before the rest arrived. A digit run ending at the newest committed word is now masked until resolved. Chosen over a longer holdback (delay) and masking all lone digits (more false positives). More ordinary numbers get masked; not a guarantee against pauses or evasion. | `CHECKPOINT-prefix-and-diagnostics.md`; property groups; `tests/measure_prefix_tradeoff.py` |
| **Leak accounting from audio actually released unmasked** | The frontier-based rule reported leaks for audio a provisional mask had already covered | l1, l2 |
| **Detect before trimming detector context** | Trimming the 8 s context first could cut a digit run in a long final result, which was then released unmasked and unrecorded (a silent escape) | run 5 → run 6 |
| **Stage diagnostics (client + worker)** | The live run gave no way to tell where speech stopped. The panel and the content-free worker stats now name the stage. | `tools/e2e/diag-check.mjs` (14/14, mock) |
| **End of speech never bypasses the holdback** (supersedes the end-of-speech release in "Release bounded by provider-confirmed processed interval" and the trailing-number row below) | Live test 4: an email split across utterances ("cedar dot test" \| "at example dot com") leaked its local part, because end of speech released audio without waiting for the holdback. Removed entirely (author decision). Cost: the worker hold is now about the holdback (2.5 s) for all speech, instead of about 1 s. The last ≤ 2.5 s of speech before a hang-up is dropped, never flushed unchecked. | R12, R21–R23; `docs/evidence/split-identifier-probe.txt` |
| **Email local part covers spoken separators** | The span started at the one word before "at", so "cedar dot" of "cedar dot test" was outside it. With early release removed, that would have escaped silently. | R24 |
| **Emails in joined and mixed forms** | Live test 5: a paused email produced no detection at all. The detector now accepts joined addresses ("cedar.test@example.com"), joined domains ("at example.com"), "@domain" tokens and a bare "@", across utterances. Domains must end in a known TLD, so ordinary "at" and dotted numbers aren't emails. | `tests/test_email_detection.py` (22; 5 fail on the old detector); R25–R28 |
| **Opt-in email-format diagnostic** | To learn the recognizer's email formats without logging them | `worker/email_shape.py`; M1–M3; `docs/evidence/email-shape-mock-run.txt` |
| *(superseded)* **End of speech holds an unresolved trailing number** | Live test 3: Deepgram often ended an utterance right after a number, and the early release masked every such number ("I'm 28", "2 dogs"). The early release now stops before a provisional prefix, which waits for the next words (released unmasked if harmless) or the holdback (masked). The cost is extra delay, only on utterances that end in a number. | R18–R20; `docs/evidence/eos-trailing-number-probe.txt` |
| **Heartbeat `unredacted` flag** | The mock STT recognizes nothing, so it effectively relays unredacted audio. Callers now see the red relay banner in that mode as well as in auto-commit. | diag-check banner checks |

### Test layers (none prove real-speech accuracy)
- Simulated STT fixtures: `tests/test_redaction.py`
- Mock Deepgram protocol and budget tests: `tests/test_stt_mock.py`
- Property-based tests (generated inputs): `tests/test_properties.py`
- Live LiveKit isolation/relay: `tests/test_isolation.py`
- Seeded tradeoff measurement (generated corpus): `tests/measure_prefix_tradeoff.py`
- Real-browser E2E with fake media: `tools/e2e/two-browser.mjs`, `tools/e2e/audio-check.mjs`, `tools/e2e/diag-check.mjs`
- Fast local suites (run by the Kiro save hook): `tests/run_fast.py`
