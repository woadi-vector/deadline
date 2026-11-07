# DeadLine — Anonymous Call (Milestone 1)

A two-person anonymous phone call where the **only** audio either caller hears is server-filtered. This repository contains the first milestone: a technical test for two consenting adult testers in two browsers. It is **not** a production product.

> Built in Kiro IDE on Windows. Concept work started in ChatGPT before the build moved into Kiro. Spec lives in `.kiro/specs/anonymous-call/`; Kiro feature evidence is in `docs/KIRO-USAGE.md`.

## Provenance

- **Prior planning, outside Kiro.** An October 27, 2026 concept document (not included in this repo) preceded the build. The build brief, `DeadLine-Kiro-Start.md`, was prepared in ChatGPT/Codex, as its own header states. It contains planning text only, no application code. It is committed unchanged.
- **When it entered this workspace.** The brief's file timestamp is 2026-10-30 10:11:58 a.m. Pacific (17:11:58 UTC). The Kiro session was created at 17:11:39 UTC, so the brief arrived 19 seconds into the session. Kiro never edited it. When the brief itself was written isn't recorded here.
- **Everything else was built in Kiro.** No application code existed in this workspace before the session, which began after the build window opened (9 a.m. Pacific, Oct 30). The first Kiro output, the spec files, appears at 10:15 a.m. Pacific.
- **Version control** started on 2026-11-07. The first commit is labelled as a snapshot of earlier work, not a reconstructed history.

## What this milestone proves

1. **Server-enforced track isolation** — neither caller can reach the other's raw microphone track, and the isolation survives a modified caller client that loosens its own publication permissions.
2. **A failure hold** — if processing fails or falls behind, output is held and a reconnecting state is shown; the connection never falls back to direct audio.
3. (Next phase) **Buffered redaction** of identifying speech — added only after the isolation + failure-hold tests pass.

## Architecture: two-room token-grant isolation

LiveKit offers no server-enforced *per-track* subscribe deny that a client cannot override (publisher-side `setTrackSubscriptionPermissions` is caller-controlled; a server unsubscribe isn't persistent; `ParticipantPermission` is boolean-only). Robust isolation therefore rests on **token grants** (`canSubscribe`/`canPublish`), which are JWT-signed by the server and unforgeable. Audio is split across two rooms:

- **Ingest room** — callers publish their mic here. Caller tokens: `canPublish=true, canSubscribe=false`. The worker (`canSubscribe=true`) is the only subscriber. A caller literally cannot subscribe to the partner's mic because the token forbids it server-side.
- **Playout room** — the worker publishes cleaned tracks here. Caller tokens: `canSubscribe=true, canPublish=false`. Each caller subscribes only to the cleaned track meant for them and cannot publish.

The worker bridges ingest → (STT + detect + replace) → playout. See `.kiro/specs/anonymous-call/design.md`.

## Honest limitations

- Cross-call clues and contextual identification are not addressed by this milestone.
- The detector catches only direct identifiers (phone numbers, emails, self-introductions); it does **not** guarantee zero leaks.
- Latency and masking are measured and reported, not assumed.

## Stack (pinned)

- Client: Next.js 16 + TypeScript, `livekit-client@2.23.0`, `livekit-server-sdk@2.19.2`
- Worker: Python, `livekit-agents@1.8.10` (uses `livekit` rtc + `livekit-api`)
- STT: Deepgram behind a swappable interface — **disabled until credentials and a spending cap are supplied**
- LiveKit: self-hosted open-source server (local, no cloud charges)

## Running locally

### 1. LiveKit server (native binary — verified path)

```pwsh
# repo root — generate a secret, put it in .env (gitignored) as LIVEKIT_API_SECRET, then start the server
python -c "import secrets; print(secrets.token_hex(32))"
.\bin\livekit-server.exe --config livekit.local.yaml --node-ip 127.0.0.1
```

Docker is an alternative (`docker compose up -d` with `livekit-dev.yaml`), kept but unverified here because the Docker daemon was down during this work.

### 2. Worker (for the two-browser UI; joins the fixed call rooms)

```pwsh
cd worker
# fill in worker/.env (copy from worker/.env.example) with the same key/secret
.\.venv\Scripts\python.exe main.py
```

### 3. Client

```pwsh
cd client
# fill in client/.env.local (copy from client/.env.local.example)
npm run dev
# open http://localhost:3000 in two browsers with distinct nicknames
```

### 4. Tests

Isolation, relay, failure-hold, and own-output denial (live, against the server):

```pwsh
# repo root, with the LiveKit server running
$env:LIVEKIT_URL='ws://localhost:7880'; $env:LIVEKIT_API_KEY='devkey'
$env:LIVEKIT_API_SECRET = (Select-String -Path worker/.env -Pattern '^LIVEKIT_API_SECRET=' | ForEach-Object { ($_ -split '=',2)[1] })
worker\.venv\Scripts\python.exe tests\test_isolation.py
```

Simulated-STT redaction pipeline fixtures (deterministic transcripts; no server needed; labeled simulated — do not prove real recognition accuracy):

```pwsh
worker\.venv\Scripts\python.exe tests\test_redaction.py
```

## Secrets

All credentials live in gitignored `.env` / `.env.local` files. No secrets are committed. No paid service runs until credentials and a spending limit are supplied.

## License

MIT (see `LICENSE`).
