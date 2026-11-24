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
Maple shortly afterwards. (This sheet first said "about 3 s". The run measured ~0.9 s average
worker hold; see Results.)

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

## Results: run of 2026-11-07 (window `listen-2`, used; can't be reopened)

**Window:** 19:15:53 → 19:20:53 worker time. Callers were connected 19:15:41 → 19:17:37.

**Usage:** total 9.842 → 11.498 min (est. $0.0758 → $0.0885 of the $1 cap). The original
window's `session_started_at` is unchanged. Only one Deepgram stream opened (Maple's).

**Phase 1, Maple → Cedar: speech reached the listener.**
- Real Deepgram recognized 27 words on Maple's stream, and 9,935 frames were delivered to Cedar.
- The author heard the speech in Cedar's window, and muting Maple stopped it.
- Masked: 0% except one 5 s interval.

**Phase 1, Cedar → Maple: failed before the server.**
- Cedar (an incognito window) connected to both rooms, but the LiveKit server never logged
  a `mediaTrack published` for Cedar in the ingest room. Maple's publication was logged.
- So the worker never subscribed, no Deepgram stream opened for Cedar, and Maple had nothing to
  play.
- Cedar's local mic meter showed input. That proves capture, not sending.
- **First failing stage: browser → LiveKit publish** (stage 1). The detector wasn't involved
  and wasn't changed. The cause isn't determined yet. The next run should use a normal
  window and confirm "Sending" before the scripted lines.

**Delay (worker hold only; excludes network and playout):**
- 5 s averages were 0.83–1.29 s; the max per interval was 1.6–3.1 s.
- This is below the configured 2.5 s holdback. Audio up to a provider-confirmed end of speech
  is released without the holdback (design §5; test R12). Only the watermark path waits the
  2.5 s. So "holdback 2.5 s" isn't the delay a listener experiences between utterances.

**Masking events:** one `mask:prefix` at 19:17:12 (masked 12% of that interval); it never
became a complete identifier. Whether it was a false positive depends on what the author said
then. To be confirmed.

**Phases 2–3 (fictional identifiers, harmless numbers):** not reached. The window expired.

## Results: run of 2026-11-23 (window `listen-3`, used; can't be reopened)

**Pre-check (free, hold mode, nothing played):** two normal Chrome windows both published
their mics (Cedar 5,228 frames, Maple 5,373, about −23 dBFS). The incognito problem from
test 2 didn't recur in normal windows.

**Usage:** 11.498 → 15.292 min (est. $0.0885 → $0.118 of the $1 cap). The original window and
`listen-2` records are unchanged. Both callers streamed, across three join/leave pairs.

**Phase 1: speech reached the listener in both directions.** The author heard voices both ways.

**Author's observation:** static over the phone numbers, and also over **every** harmless
number (age, number of dogs, any number).

**Worker events (content-free):**
- `mask:prefix` ×5 and `mask:intro` ×1 (the name).
- **No `mask:phone`**, and no `leak:` or `miss:`.
- Masked share per 5 s interval while numbers were spoken: 10–51%.

**Delay (worker hold only):** 5 s averages 0.8–1.6 s; maximum 3.1 s.

### Diagnosis (offline reconstruction; no transcript was logged)

1. **False positives come from early release at end of speech.** Deepgram (endpointing 300
   ms) can end an utterance right after a number. The end-of-speech marker releases audio up
   to that point immediately, without the 2.5 s holdback. The number is still the newest
   word at that moment, so the open-prefix rule masks it. `tests/probe_split_release.py`
   reproduces this: "i'm 28 | years old" with an end-of-speech after "28" → `mask:prefix`. With
   the old (closed) detector → nothing. Without the early release, open mode doesn't mask it
   either.
2. **Phone numbers were caught only by the prefix rule.** The simulation produces `mask:phone`
   for a number in one final and for a number split across two finals. The live run never
   logged one. So the live phone numbers were never recognized as complete numbers. The likely
   cause is a Deepgram output form the detector doesn't parse. That can't be confirmed without
   content, which is deliberately not logged. **With the old detector, these numbers would
   probably have been released unmasked.** Turning the prefix rule off to remove the false
   positives would therefore reopen that gap.
3. `tests/probe_numeral_forms.py`: the detector recognizes "555 0100", "555-0100", and
   "5550100" as phones, and doesn't flag the harmless lines when they arrive as one final.
   These are guesses at Deepgram's formatting, not the actual output.

**Leaks:** none were logged, but because phones weren't recognized as complete, the
`leak:`/`miss:` accounting would also have missed them. Whether any part of a number was
audible needs the author's report.

**Author's report (2026-11-23):** no digits of the phone numbers were heard.

## Results: run of 2026-11-23 (window `listen-4`, used): end-of-speech fix + digit diagnostic

**Setup:** real Deepgram, unresolved-number masking, 2.5 s holdback, end-of-speech fix (R18–R20),
`DIGIT_SHAPE_LOG=1`. The diagnostic was first verified on the local mock
(`docs/evidence/digit-shape-mock-run.txt`).

**Usage:** 15.292 → 19.805 min (est. $0.118 → $0.153 of the $1 cap). Earlier window records are unchanged.

**Evidence:** `docs/evidence/live-test-4-digit-shapes.txt` (content-free; the full log is
local and gitignored). A scan of the full log found none of the script's words.

**Author's report:**

| Line | Heard |
|---|---|
| H1 "I'm twenty eight years old" | static (false positive) |
| H2 "two dogs and three cats" | clear ✓ (was static in test 3) |
| H4 "forty five dollars" | clear ✓ |
| H5 "my favorite number is seven" | static (expected) |
| H3 "nine thirty" | static (author "pretty sure"); matches a `_ 1` + `2` split |
| I1, I2, I5 phone numbers | whole number static, no digit heard ✓ |
| I3 email | **LEAK: everything before "at" was heard** ("cedar dot test"); the rest was static. Matches `leak:email` |
| I4 "Juniper" | static ✓. `leak:intro` was logged, but no part of the name was heard. Likely the 150 ms padding edge, not the name. |

**What the digit patterns show:**
1. **Deepgram writes spoken digits as separate one-digit tokens** (shapes like `1 1 1`), and
   splits a number across several utterances. No `!` token appeared: the comma-joined form
   seen on the mock never occurred, and every digit token was counted.
2. **Why H1 still buzzed:** "twenty eight" arrived as `_ 2` (end of speech), then `1 _`.
   Deepgram cut it into a 2-digit number and a 1-digit number at an utterance boundary.
   Joined, that's a 3-digit run, which the older closed-run rule (3–6 digits → provisional)
   masks. The end-of-speech fix held it correctly. The masking comes from the 3-digit rule
   joining the two parts.
3. **Phone numbers mostly didn't reach 7 counted digits.** The I1 region shows `1 1 1` then
   `1 1` (5 digits). Only one complete `mask:phone` appeared (after `1`, `1`, `1 1 1`). The
   apparent I5 region shows 1 + 3 + 2 = 6. So either recognition dropped digits, or some
   digits came out as non-numeric words. Either way, phone protection here rests on the
   provisional rules, not on complete-number detection.
4. **Two leak events:** `leak:email` (during I3) and `leak:intro` (around I4/I5). Part of the email
   and part of a name span went out before the rest was flagged. An earlier `mask:intro` at
   the very start, before any script line, may be a false positive on warm-up speech.

**Delay (Cedar, worker hold only):** 5 s averages 0.8–3.4 s; maximum 4.3 s. The upper end is
higher than in test 3, as expected: the end-of-speech fix holds utterances that end on a number.

## Prepared: window `listen-5` (not started; author to say when ready)

**Changes since test 4 (verified offline only):**
- End of speech never bypasses the 2.5 s holdback.
- The email local part covers spoken separators ("cedar dot test").
- Number protection unchanged; compound-number false positives accepted (option d).

**Expect:**
- The worker hold is now about 2.5–3 s for all speech, up from about 1 s.
- The email should be static from "cedar" on, provided "at example dot com" follows without a long pause.
- "Twenty eight" and "nine thirty" will probably still be static (accepted).

**Same script and setup as test 4.** Add one line:

| # | Say | Expected |
|---|---|---|
| I3b | "My email is cedar dot test" *(pause about 4 s)* "at example dot com." | **Known limitation:** the local part will likely be heard, and the worker should log `leak:email`. This demonstrates the limitation; it isn't a pass condition. |

**Start command** (Kiro runs it when the author is ready):

```
powershell -NoProfile -ExecutionPolicy Bypass -File tools\live\start-live-window.ps1 -WindowId listen-5 -DigitShape -LogFile tools\live\live-test-5.log
```

**Budget:** 19.805 min used (est. $0.153). This window adds at most about $0.077, for at most about $0.23 of the $1 cap. It's a local estimate; Deepgram has no hard cap.

## Results: run of 2026-11-23 (window `listen-5`, used): holdback always applied

**Usage:** 19.805 → 23.642 min (est. $0.153 → $0.182 of the $1 cap). Earlier window records unchanged.
**Evidence:** `docs/evidence/live-test-5-digit-shapes.txt` (content-free). A raw-content scan of
the full log matched only a frame count (`released=10199`), no script words or digits.
**Delay (Cedar, worker hold only):** 5 s averages 3.2–3.5 s, maximum 4.2 s. That's up from
about 1 s, as expected with no early release.

**Author's report:** "$45" static; "favorite number" static; **the whole email was heard with the
4-second pause (I3b)**. Other lines weren't reported individually.

**From the log (matched by order and timing):**

| Line | Log | Reading |
|---|---|---|
| I1 phone | `1 1`, `1 1`, `1 1` → `mask:prefix` | masked by the partial-number rule (6 digits counted) |
| I2 phone (slow) | `_ 1`, `1 1`, `1 1`, `1 1` → `mask:prefix`, `mask:phone` | complete number recognized |
| I3 email (no pause) | `mask:email` | detected and masked |
| **I3b email (4 s pause)** | **no email event at all**; masked 0% through that stretch | **silent miss**: never detected, not recorded |
| I4 name | `mask:intro` | masked |
| I5 phone | `1`, `1 1 1`, `1 1 1` → `mask:phone` | complete; the `leak:intro` next to it is at the name/number boundary |
| H1 twenty eight | `_ 2` \| `1 _` → `mask:prefix` | false positive (compound split; accepted, option d) |
| H2 pets | `_ 1 _` \| `1 _` | no mask |
| H3 nine thirty | `_ 1` \| `2` → `mask:prefix` | false positive (accepted) |
| H4 forty five | `_ 2` \| `1 _` → `mask:prefix` | **false positive** (same compound split: "40" \| "5 dollars"; clear in test 4) |
| H5 favorite seven | `_ 1` → `mask:prefix` | expected static |

**Finding: the paused email (I3b) was a silent miss, not the documented limitation.** The limitation
(R23) predicts that the local part escapes and `leak:email` is recorded, while the domain is
still masked once the email is detected. Here the detector never recognized the email at all, so
nothing was masked and nothing was recorded. Likely cause: after a pause, the recognizer formatted
"at example dot com" in a form the detector doesn't parse, e.g. a joined "example.com" token or a
leading "@". Not confirmed, because no transcript is logged. The digit diagnostic doesn't cover
emails. Leak accounting only sees identifiers the detector recognizes, so an absent event is not
evidence of safety.

## Prepared: window `listen-6` (not started; author to say when ready)

**Changes since test 5 (verified offline and on the local mock only):**
- The detector accepts joined, mixed and "@" email forms across utterances (`tests/test_email_detection.py`, 22/22).
- Audio-protection tests R25–R28.
- Opt-in email-format diagnostic: markers `A D T @ . t _`, timing and order only.
- Holdback 2.5 s, never bypassed. Number rules unchanged.

**Purpose:** see how Deepgram actually formats spoken emails, especially after a pause, and
whether they're now recognized. **Missing `leak:` events don't establish that nothing escaped**;
only your report shows that.

**Setup:** same as before. Headphones; two normal Chrome windows; Cedar speaks; Maple muted and
listening. Expect about 3 s of delay.

| # | Say | Expect |
|---|---|---|
| E1 | "My email is cedar dot test at example dot com." | static from "cedar" on |
| E2 | "My email is cedar dot test" *(pause about 4 s)* "at example dot com." | **known limitation:** "cedar dot test" likely heard; "at example dot com" should now be static, with `leak:email` logged |
| E3 | "Write to juniper at example dot org." | static from "juniper" on |
| E4 | "My email is cedar" *(pause about 4 s)* "at example dot com." | "cedar" likely heard (limitation); the domain should be static |
| F1 | "I'm at home right now." | clear |
| F2 | "Let's meet at noon." | clear |
| F3 | "Look at the dog." | clear |
| N1 | "My number is five five five, zero one zero zero." | static (regression check) |
| N2 | "My name is Juniper." | static (regression check) |

For each line, note **clear**, **static** or **partly** (which words).

**Start command** (Kiro runs it when the author is ready):

```
powershell -NoProfile -ExecutionPolicy Bypass -File tools\live\start-live-window.ps1 -WindowId listen-6 -DigitShape -EmailShape -LogFile tools\live\live-test-6.log
```

**Budget:** 23.642 min used (est. $0.182). This window adds at most about $0.077, for at most about $0.26 of the $1 cap. It's a local estimate; Deepgram has no hard cap.

## Results: run of 2026-11-24 (window `listen-6`, used): email formats

**Usage:** 23.642 → 26.845 min (est. $0.182 → $0.207 of the $1 cap). The original window record is unchanged.
**Evidence:** `docs/evidence/live-test-6-format-markers.txt` (content-free). A raw-content scan of the
full log found no script words. Every "cedar" is the caller label `caller-cedar`.
**Delay (Cedar, worker hold only):** 5 s averages 2.6–3.5 s; maximum 4.3 s.

### Observed: author's report
- "cedar" heard, then **the rest of the email address static from there**, including on the pause lines.
- Other lines weren't reported individually.

### Observed: worker log (matched to the script by order)

| Line | Format markers | Events |
|---|---|---|
| E1 no pause | `D _ A _`, `D T` | `mask:email` (no leak) |
| E2 4 s pause before "at" | `_ D` … `A _ D T` | `leak:email`, `mask:email` |
| E3 "…at example dot org" | `A _ D T` | `mask:email` (no leak) |
| E4 "cedar" … 4 s … "at example dot com" | `A`, `_ D T` | `leak:email`, `mask:email` |
| F1–F3 harmless "at" | `_ A _` ×3 | none |
| N1 phone | `1 1 1`, `1 1`, `1 1` | `mask:prefix`, `mask:phone` |
| N2 name | — | `leak:intro`, `mask:intro` |

**No email in this run contained "@" or a joined dotted token.** Every address came through as
separate words ("at", "dot", TLD).

### Inferred (not observed)
- The two pause lines behaved as the documented limitation predicts: the start of the address
  went out before the domain arrived, recorded as `leak:email`, and the buffered remainder masked.
  That's consistent with "cedar heard, rest static".
- E1 and E3 were probably masked in full (no leak event inside a recognized span), so the
  "cedar" heard most likely came from E2 or E4. **Unconfirmed.**

**Closed 2026-11-24 by the author** with the listening report as recorded above. Which email
line "cedar" was heard on, and the individual outcomes for F1–F3, N1 and N2, are left
**unconfirmed**. They aren't reported as passes.
- **The earlier explanation for test 5's silent miss (a joined "example.com") isn't supported
  by this run.** Spoken forms across a 4 s pause were already recognized by the old detector.
  The cause of test 5's miss remains unexplained. The joined-form support is extra coverage,
  not a demonstrated fix.
- `leak:intro` beside `mask:intro` was a 1-sample edge in earlier analyses; not measured here.
