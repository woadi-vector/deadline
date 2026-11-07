# Audio Playback Checkpoint

Symptom: in the live Deepgram test, the author heard neither ringing nor conversation audio,
even though both windows showed "Connected".

## Findings
- "Ringing" was text only; no ringtone existed.
- Remote audio played through a hidden autoplay `<audio>` element. A blocked play() was never
  detected, and there was no way to unlock playback.
- The earlier E2E "audible audio" check ran with autoplay restrictions disabled and measured
  the incoming stream before the element. It did not prove element playback. (Kiro corrected
  its own earlier claim.)
- The live run reached the worker (both mics subscribed, two Deepgram streams, no discards),
  but the worker didn't log release or delivery, so the cause of the silent conversation could
  not be determined from that session.

## Changes
- `client/lib/phoneAudio.ts`: Web Audio test tone (350+440 Hz) and ringback ringtone
  (440+480 Hz, 2 s on / 4 s off), both generated locally after a click.
- Page: Test sound button, ringer toggle, output-device picker (`setSinkId`), "Turn on call
  sound" when the browser blocks playback, and a diagnostics panel (sound engine state, element
  playing/advancing, blocked/allowed, incoming level). The panel labels the meter as received
  signal, not audibility.
- Worker: content-free per-caller stats every 5 s (frames in/released/delivered, dBFS, STT
  final/word counts, flags, discards). `REMOTE_TONE_TEST=1` mode sends a 440 Hz tone and
  never reads or relays caller audio.

## Verification
- Headless Chrome with the normal autoplay policy (`tools/e2e/audio-check.mjs`), 5/5: test
  tone generated (peak 0.165); ringtone while Ringing (0.142) and stopped on connect (0.000);
  each `<audio>` element playing remote tone audio (peak 0.131, playback allowed). This proves
  signal at each stage, not audibility.
- **Author listening test, real headphones (2026-11-07):**
  1. Local test tone: **audible** in each browser.
  2. Ringtone: **audible**.
  3. Remote tone through LiveKit, both windows: **audible**.

## Conclusion and next step
Worker → LiveKit → browser → headphones playback works. The silent live conversation was
upstream of playback: browser mic capture, or the worker not releasing or delivering audio.
The next authorized live run will show which through the new stats. The five-minute window is
used up (9.842 min, est. $0.0758); a new window needs the author's authorization, and the
usage counter has not been reset.
