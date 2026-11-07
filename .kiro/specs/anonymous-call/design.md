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
| Worker | LiveKit Agents Framework (Python — supported programmatic-participant path) | Join both rooms; ingest source tracks; buffer; STT + detect; replace spans; publish cleaned tracks; hold on failure |
| STT | Deepgram Nova-3 streaming behind a swappable interface (disabled until credentials/cap supplied) | Streaming recognition with word-level timestamps and interim→committed results |
| Detector | In-worker module (regex + format + intent rules) | Map recognized spans to flagged sample ranges |

The worker language follows the selected SDK's supported path: the LiveKit Agents Framework is the canonical way to build a programmatic participant that taps WebRTC sessions and processes audio via `AudioStream`/`AudioSource`.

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
- **Worker disconnect** — the playout client loses the worker track, shows reconnecting, and re-subscribes only to the worker track on return (never the partner's source, which isn't in playout anyway).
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
- **Secrets:** `.env` + `.gitignore`; no keys in repo; pre-commit/CI secret guard during scaffolding.

## 11. References (verified during design)

- LiveKit — `ParticipantPermission` (boolean-only: `canSubscribe`, `canPublish`, `canPublishData`, `canPublishSources`, `canUpdateMetadata`, `hidden`, `recorder`): no per-track subscribe restriction.
- LiveKit — `LocalParticipant.setTrackSubscriptionPermissions`: publisher-side, caller-controlled (not robust).
- LiveKit — tracks doc: a participant may "resubscribe at any time" → server unsubscribe is not a persistent deny.
- LiveKit — `RoomServiceClient`: `updateParticipant(..., permission)`, `updateSubscriptions(room, identity, sids, subscribe)` (server API, API-key auth).
- LiveKit — token `VideoGrant`: `canSubscribe`, `canPublish` (JWT-signed, unforgeable) — the robust control used here.
- LiveKit — *Processing raw media tracks*: `AudioStream` async iterator → process → `AudioSource`/`LocalAudioTrack` publish back.
- LiveKit — *Agents Framework*: supported path for programmatic participants dispatched to rooms.
- STT — Deepgram Nova-3 streaming (sub-300ms, word timestamps, interim→committed). Pricing/retention re-verified before any billable call.
