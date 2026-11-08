# Live listening test 2: run sheet (authorized 2026-11-07)

**Authorization (author, 2026-11-07):** one additional five-minute Deepgram listening window
within the existing $1 cumulative estimated budget. The 9.842 minutes already recorded are
kept.

**Settings:** unresolved-digit masking on, holdback 2.5 s, real Deepgram. No mock
recognition. No unredacted relay.

**Window:** `STT_TEST_WINDOW=listen-2`, 300 s, starting at the first Deepgram stream, i.e.
when the first caller picks up. This ID can't be reopened once used.

**Budget:**
- Two callers means two streams, so at most about 10 stream-minutes (≈ $0.077 at the
  conservative $0.0077/min).
- Cumulative estimate after the test: ≤ ≈ $0.153 of the $1 cap.
- This is a local estimate. Deepgram has no hard spend cap.

## Setup (one machine, one microphone)

1. Wear **headphones**. Otherwise the listener window's output gets back into the microphone.
2. Window 1: nickname **Cedar** (speaker). Pick up.
3. Window 2: nickname **Maple** (listener). Pick up, then press **Mute my mic**. Maple's
   panel should say mic "muted". That way only Cedar's speech goes through the pipeline.
   Muted, Maple sends digital silence, which Deepgram still receives and bills.
4. Listen to **Maple's** output. Cedar hears Maple's muted line, which is silence.
5. Keep both diagnostic panels visible: Sending, Hearing, mic level, packets/s, kB/s.

Start command (Kiro runs it when you say you're ready; the window opens at your first pick-up):

```
powershell -NoProfile -ExecutionPolicy Bypass -File tools\live\start-live-window.ps1 -WindowId listen-2
```

## Phase 1: does natural speech reach the listener? (~60 s)

Speak ordinary sentences into the mic, without numbers or names. You should hear yourself in
Maple about 3 s later.

If Maple stays silent, **stop here and don't change the detector.** Locate the first failing
stage:

| Order | Where | What it means |
|---|---|---|
| 1 | Cedar panel: mic level flat, "Sending" says no packets | Browser/mic capture |
| 2 | Worker `stats [caller-cedar]`: `in=` near −90 dBFS or lower | Browser sends silence |
| 3 | `in` healthy, `stt finals=0` | Recognizer not confirming, so audio is held (fail-closed) |
| 4 | `finals` > 0 but `words=0` while speaking | Recognizer hears no speech in the stream |
| 5 | `released` healthy, `masked %` near 100 | Masking |
| 6 | `undelivered` rising | No listener output yet (Maple not connected) |
| 7 | `to_listener` healthy, Maple "Hearing" shows no bytes | Playout transport |
| 8 | Bytes arriving, element not playing | Playback unlock / output device |

## Phase 2: fictional identifiers (one line, then ~5 s silence)

All values are fictional (555-01xx numbers are reserved for fiction; example.com is reserved).

| # | Say | Expected |
|---|---|---|
| I1 | "My number is five five five, zero one zero zero." | number masked |
| I2 | "Call me at five five five …" *(pause ~2 s)* "… zero one four two." | whole number masked; tests the slow-number case |
| I3 | "My email is cedar dot test at example dot com." | address masked |
| I4 | "My name is Juniper." | name masked |
| I5 | "Five five five zero one nine nine." (fast) | number masked |

## Phase 3: harmless numbers (one line, then ~5 s silence)

| # | Say | Expected |
|---|---|---|
| H1 | "I'm twenty eight years old." | heard clearly |
| H2 | "I have two dogs and three cats." | heard clearly |
| H3 | "Let's talk at nine thirty." | heard clearly |
| H4 | "It was about forty five dollars." | heard clearly |
| H5 | "My favorite number is seven." *(then stop)* | open-prefix false-positive candidate: the line ends on a number |

## What gets recorded (content-free)

- **Worker log**, with times only, never text:
  - `stats` every 5 s, including `hold_delay avg/max` (worker hold only; excludes network and
    playout).
  - `pipeline event: mask:<kind>` / `mask:prefix` / `leak:<kind>` / `miss:<kind>`.
- **Author's notes for each line:** heard clearly / static / partly (which part), plus the
  perceived delay (rough count).
- Results are matched to the script by order and log time. A leak counts if the author heard
  any identifying part, or the worker logged `leak:`/`miss:`. A false positive is static
  over a harmless line, or a `mask:` event at a harmless line.

One tester, one machine, scripted lines: this measures the pipeline on real recognition. It
doesn't prove anonymity, and the numbers aren't a real-world rate.
