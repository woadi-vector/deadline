# DeadLine: design pack (Kiroween 2026, Resurrection)

Revised 2026-11-30 after the phone-width walkthrough: product description, mock-only return-call shot, titles, and screen notes. Earlier revision 2026-11-28 after a harness run. Changes from the earlier pack: the title card now names the dead technology, the Kiro segment moves up to 1:20 so a judge who stops at the 2-minute mark still sees it, and the property-test shot quotes the real run-1 line.

The mechanism is **audible**, and the client UI shows no masking indicator. So the picture has to carry it: a waveform built in the video editor from the listener's actual recorded audio, and the worker's content-free `pipeline event: mask:phone` log line. Label the waveform as made in editing. Don't draw static where the recording has none.

## 1. YouTube thumbnail (1280x720)

**Frame:** a still from the take you keep. Left 45%: the real phone card mid-call ("Connected", "You hear only server-filtered audio."). Right 55%: the listener's waveform from that same take, clean speech in cream `#f3ece0`, the masked stretch as a dense rust block `#c0533a`. Background `#14110f`. Overlay across the top in a heavy serif, cream with the last word in amber `#d9a441`: **YOUR NUMBER → STATIC** (three words, legible at 320x180). Small "DeadLine" badge bottom right, no Kiro or AWS logo as the hero. Keep everything inside the central 1080 px so the gallery crop loses nothing.

**Image prompt (placeholder only, replace with the real frame once the take exists):**
> 16:9 thumbnail, near-black warm brown background #14110f. A vintage telephone handset on the left, its coiled cord running right and turning into a wide audio waveform. The waveform is cream, except one middle section that bursts into dense rust-red static #c0533a. Large heavy serif headline across the top: "YOUR NUMBER → STATIC", cream with "STATIC" in amber #d9a441. High contrast, legible at 320x180. No faces, no logos, no other text.

## 2. Devpost gallery image (3:2)

The thumbnail cropped to 1080x720 from the center (120 px off each side). The overlay and both halves of the frame survive the crop because everything sits inside the central 1080 px.

## 3. Demo video storyboard (target 2:30)

Fictional details only. The roughly 3-second hold stays uncut in the first shot, with a small on-screen counter: the hold is how the product works. Cut other waiting.

```
0:00-0:04  Cold open. Speaker window + live waveform. Spoken: "My number is five five five, zero one zero zero."
           Text: "SAID: a phone number"
0:04-0:08  Listener window, listener audio only: static. Text: "HEARD: static"      <- mechanism on screen by 0:08
0:08-0:10  Worker log line: "pipeline event: mask:phone"
0:10-0:12  Title card: "DeadLine. The 1-900 dating line, back from the dead."
0:12-0:20  Speaker: "My name is Juniper." Listener hears static on the name.        <- refusal shown twice by 0:20
0:20-0:30  Ordinary sentence comes through clearly. Text: "Everything else gets through, about 3 s later."
================ 0:30 LINE: the winning moment is complete ================
0:30-0:45  Pick up the handset, ring, connect. Narration: late-night voice personals, voices before photos.
0:45-1:05  Two-room diagram. Text: "Neither caller can reach the other's raw mic. Isolation tests 10/10."
1:05-1:20  Stop the worker mid-call. Caption written to match what the screen actually shows. "Fails closed."
1:20-1:55  Kiro, on screen in this order:
             requirements.md (the six approved refinements)
             .kiro/steering/safety-invariants.md ("Audio never fails open")
             the hook JSON, then hook-runs.log scrolling. Text: "47 hook runs. 15 failures caught."
             docs/evidence/pbt-run-1-before-fixes.txt. Text: "First property run: 2 of 8 passed."
1:55-2:15  Return call at phone width: "Talk again?", both choose Yes, demo clock, one ring.
           Then side by side: the waiting caller after a decline and after a partner who never came back, same screen.
           Text: "Mock recognizer. Demo clock. Not yet run on real recognition."
2:15-2:30  Limit card: "It can miss things. A paused email got partly through. Fictional details only."
```

**Narration after 0:30**
> Late-night voice personals let you meet someone before a photo decided anything. DeadLine brings that back, with an operator on the server. Callers publish into one room and listen in another, so a modified client can't reach the raw microphone. If the operator fails, the line holds. I built it in Kiro from a spec, with steering files for the safety rules and a save hook that runs the tests. The first property-based run passed two of eight properties; one of the failures was a phone number nothing had flagged. It isn't finished, and it can miss things.

**Before recording**
- Rehearse once on the mock (free) to set window layout and capture. The mock does not redact, and its red banner will show.
- The redaction shots need a real Deepgram window that you authorize. About $0.08 estimated per five-minute window; $0.207 of your $1 estimated cap was used as of the last pack.
- Capture the listener's audio on its own track and wear headphones, so the static in the video is what the listener heard.
- If a take leaks, record again. Don't cut the leak out and present the take as clean; the limit card stays either way.
- No music you don't have rights to.

**Describe it as** a voice-first dating prototype that withholds profile details and attempts to mask spoken identifiers. Don't call it anonymous: voice and conversation can still identify people.
**Phone-width walkthrough (2026-11-30, mock recognizer, 390x844, two sessions, production build).** Screenshots: `docs/evidence/phone-walkthrough/`. Every step from pick-up through the return call works. The waiting caller's screen is the same after a decline and after a no-show **when the no-show partner never checks in during the window**. Scope the return-call shot and caption to that case.
- **Don't claim more in the video.** A partner who chose Yes and left just before or during the window can still cause a ring, which reveals the Yes. The spec now covers it (FR-R5b, FR-R5c), but it isn't built or retested. Suggested caption for the side-by-side: "Decline or never came back: same screen. Mock recognizer."
- **Fixed in the UI pass** (all checked in the screenshots):
  - Audio check is collapsed behind its own control, so no screen scrolls at 390x844.
  - The choice rows, call controls, "Back to the line" and the ringer row are 44 px tap targets.
  - "Reset demo clock" is dark text on the yellow banner.
  - The tagline reads "Talk before you trade profiles."
  - The closing copy reads "The return window has closed."
- **Record from a production build** (`npm run build`, then `npm run start`). The dev server's "N" badge overlaps the footer.
## 4. YouTube titles

- **A (recommended):** `DeadLine - Kiroween 2026 Entry (Voice-First Dating Line, Built with Kiro)`: ranks for "Kiroween 2026" and "Kiroween entry", the searches judges and other entrants run.
- **B:** `DeadLine: Your Phone Number Turns to Static | Kiroween 2026 Resurrection`: ranks for category browsers searching "Kiroween Resurrection" and names the mechanism in the title.
- **C:** `Real-Time Speech Redaction for Voice Dating Calls | Kiro Kiroween 2026`: ranks for developers searching PII audio redaction or speech redaction.
- **D:** `Spec-Driven Development and Test Hooks in Kiro: Privacy Phone Line | Kiroween 2026`: names Kiro by function; ranks for "Kiro spec driven development" and "Kiro hooks".

## Handoff

- **Thumbnail and gallery image:** pull a still from the kept take and build the waveform from its listener track; use the prompt only as a placeholder until then.
- **Storyboard:** one authorized Deepgram window for 0:00 to 0:30, then the mock for 0:30 onward, recorded to this shot list.
- **Titles:** use A on upload; B and D are the A/B test candidates.
- **Gallery position:** submit to Devpost now and keep editing until December 4, 2:00 p.m. PT. An early entry sits nearer page 1 of the gallery.
