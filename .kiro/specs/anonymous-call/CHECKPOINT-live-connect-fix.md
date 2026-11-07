# Live-Test Connect Fix Checkpoint

Symptom: both browsers stayed on "Ringing… waiting for the other caller" with no audio.

## Diagnosis
1. **Worker absent.** When diagnosed, no server, worker, or client process was running. The
   five-minute timer started at worker boot (19:28:38), so the worker had likely stopped itself
   before the callers joined. The earlier worker log was gone, so this can't be confirmed directly.
2. **Deepgram could never start.** The livekit-plugins-deepgram `stream()` needs `http_context`,
   which only exists inside an agent job. This bridge runs outside one, so every caller fell back
   to HOLD (fail-closed, no audio).
3. **Silence would stall release.** The plugin drops empty final results and gives END_OF_SPEECH
   no time, so the checked boundary couldn't advance during pauses.
4. **The budget wasn't shared.** Each caller stream built its own limiter, and both wrote the
   same file.
5. **The UI had no operator check.** "Connected" depended only on the caller's own output track.
   Ringing never ended without a worker, and identical nicknames produced identical identities
   (LiveKit disconnects the older participant when identities collide).
6. **Found during verification:** a caller already in the room when the worker started got two
   readers (one from the subscription event, one from the startup scan). That means double
   usage and duplicated audio to the partner.

## Fixes
- `worker/stt.py`: direct Deepgram WebSocket client (aiohttp). `mip_opt_out=true` is in every
  connection query. Every final result, including silent ones, carries its processed interval.
  `speech_final` sets the confirmed utterance end. Finalize keeps the boundary moving, and
  CloseStream flushes at track end.
- One shared, file-backed `UsageLimiter` per process counts seconds of audio sent across callers,
  reconnects, and retries. The test window starts at the first stream and is persisted.
  Exhaustion closes active streams, refuses new ones, and stops the worker.
- `worker/redaction.py`: detection runs before the boundary advances. Silent finals advance it.
- `worker/bridge.py`: one reader per track SID. Finalize is requested when unchecked audio
  exceeds 1.5 s. A fresh-boundary STT restart is rate-limited. The worker sends a liveness
  heartbeat (data only, worker token `can_publish_data=true`; callers still false).
  `capture_frame` errors now log their message.
- Client: identities are unique per pick-up. The token route returns 503 when no operator is
  in the playout room. The page derives state from operator alive (present + heartbeat < 3.5 s),
  partner present, and own track live. "Operator unavailable" shows after a bounded wait.

## Verification (no billable calls)
- Redaction fixtures 18/18 [SIMULATED]; mock adapter 5/5 [MOCK]; isolation 10/10 live (new H:
  exactly one reader per caller when the worker starts after callers).
- Two-browser E2E, real Chrome, fake mic, mock STT: 6/6. Ringing alone; both callers Connected
  in ~1.8–2.8 s; non-silent relayed audio (peak RMS ~0.36–0.42); worker crash mid-call →
  "Operator unavailable" on both callers; pick-up right after a crash → unavailable in ~7.1 s;
  pick-up with no worker in the room → unavailable in ~0.36 s.
- The mock never recognizes speech. These runs prove connection, relay, limits, and failure
  states only — not recognition, masking, or real latency.

## Limitations
- After a worker crash, the server keeps the dead participant until its timeout, so a caller
  joining in that window waits up to ~7 s before seeing "Operator unavailable".
- An intermittent discard/restart loop with `capture_frame` errors appeared once. It was on a
  worker that was also serving an abruptly killed E2E run. It wasn't reproduced in later runs,
  and the error message is now logged if it recurs.
- Provider-side usage for the earlier failed attempt can't be confirmed locally. The local
  counter was never created, which is consistent with no stream ever opening.
