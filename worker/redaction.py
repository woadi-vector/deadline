"""Bounded audio buffer + release scheduler gated by completed detection.

RELEASE MODEL (2026-11-23):
  drain() releases only up to watermark - holdback. The watermark is the end of the
  provider-confirmed processed interval, and detection has already run on it. END_OF_SPEECH
  doesn't release anything early. (It used to release up to the utterance end, which let
  an email's local part out before "at" arrived in the next utterance; live test 4.)
  Silent final results keep advancing the watermark, so the last words of an utterance
  release once the holdback has passed.

LIMITATION (fixed buffer):
  An identifier completed more than one holdback after its first part (e.g. the speaker
  pauses longer than 2.5 s mid-email) can still escape. The first part was already released
  as ordinary speech. The pipeline records this as leak:/miss: but can't undo it. The
  holdback reduces exposure; it doesn't guarantee protection across longer pauses.

PROVISIONAL PREFIX PROTECTION (item 4):
  A run of digit-words that reaches potential_min (default 3) but not min_digits
  (default 7) is a "potential prefix" — it might become a phone number. The
  detector returns these as FlaggedSpan(potential=True). The pipeline stores them
  in _provisional_flags, recomputed on each push_result. On release, frames
  overlapping a provisional prefix are masked (replaced with static) rather than
  released unchanged. If the next commit completes the identifier, the permanent
  flag covers the full span. If it does not, the provisional is cleared and
  subsequent releases are unmasked (false positive, fail-safe).

LEAK DETECTION (item 5):
  When a new flagged span partially overlaps already-released audio (start <
  released_frontier < end), a "leak:{kind}" event is recorded. A full overlap
  (end <= released_frontier) is a "miss:{kind}". Neither event contains text,
  timestamps, or audio — only the span kind.

DIAGNOSTICS POLICY: events contain only "miss:{kind}", "leak:{kind}", "mask:{kind}",
  "mask:prefix", or "hold:discard_backlog". No spoken text, word timestamps, or raw audio.
"""
from __future__ import annotations

import collections
import logging
from typing import Optional

from audio import telephone_static
from detector import Detector, _digit_count
from stt import Word, STTResult

log = logging.getLogger("redaction")

_CONTEXT_WINDOW_SEC = 8.0
# How long to remember which released audio went out unmasked (> context window).
_UNMASKED_HISTORY_SEC = 20.0


class RedactionPipeline:
    def __init__(
        self,
        sample_rate: int,
        *,
        holdback_ms: int = 2500,
        max_hold_ms: int = 4000,
        pad_ms: int = 150,
        detector: Detector | None = None,
        auto_commit: bool = False,
        static_seed: int = 0,
    ):
        self.sr = sample_rate
        self.holdback = int(holdback_ms * sample_rate / 1000)
        self.max_hold = int(max_hold_ms * sample_rate / 1000)
        self.pad = int(pad_ms * sample_rate / 1000)
        self.detector = detector or Detector()
        self.auto_commit = auto_commit
        self.static_seed = static_seed

        self._buf: collections.deque[tuple[int, bytes]] = collections.deque()
        self._cursor = 0
        self._watermark = 0
        self._origin = 0
        self._flags: list[tuple[int, int]] = []           # permanent (complete identifiers)
        self._provisional_flags: list[tuple[int, int]] = []  # potential prefixes (recomputed)
        self._flag_kinds: dict[tuple[int, int], str] = {}  # permanent span -> kind (no text)
        self._announced: set = set()                        # spans already reported as masked
        self._released_frontier = 0
        self._confirmed_boundary = 0   # provider-confirmed release point (EOS)
        self._unmasked: list[tuple[int, int]] = []  # released ranges that went out unmasked
        self.masked_samples = 0  # diagnostics: count only, no content
        self._word_ctx: list[Word] = []
        self.events: list[str] = []

    @staticmethod
    def _n(pcm: bytes) -> int:
        return len(pcm) // 2

    def _trim_context(self, latest_end_sec: float) -> None:
        """Drop words older than the window, but never cut into a digit run that reaches
        the retained context: a number spoken slowly over many seconds must still be seen
        whole by later detection."""
        cutoff = latest_end_sec - _CONTEXT_WINDOW_SEC
        keep = 0
        while keep < len(self._word_ctx) and self._word_ctx[keep].end < cutoff:
            keep += 1
        while 0 < keep < len(self._word_ctx) and _digit_count(self._word_ctx[keep]) > 0 \
                and _digit_count(self._word_ctx[keep - 1]) > 0:
            keep -= 1
        if keep:
            self._word_ctx = self._word_ctx[keep:]

    # -- ingestion --------------------------------------------------------
    def push_frame(self, pcm: bytes) -> None:
        n = self._n(pcm)
        self._buf.append((self._cursor, bytes(pcm)))
        self._cursor += n
        if self.auto_commit:
            self._watermark = self._cursor

    def push_result(self, result: STTResult) -> None:
        if result.is_end_of_speech:
            # End of speech NEVER releases audio early (author decision, 2026-11-23).
            # It used to release up to the utterance end without the holdback. Live test 4
            # showed the cost: an email split across utterances ("cedar dot test" | "at
            # example dot com") released its local part before "at" arrived. Every release
            # now waits watermark - holdback, so an identifier completed by a later utterance
            # within the holdback is masked in full. Beyond the holdback it can still escape
            # (recorded as leak:/miss:). A fixed buffer reduces exposure; it can't guarantee it.
            return

        if not result.committed:
            return

        # Provider-confirmed processed boundary for this final result. Silent finals
        # (no words) still carry processed_end, so silence advances the boundary.
        end_candidates = [w.end for w in result.words]
        if result.processed_end is not None:
            end_candidates.append(result.processed_end)
        if not end_candidates:
            return
        end_sec = max(end_candidates)
        w_end = self._origin + int(round(end_sec * self.sr))

        if not result.words:
            # Nothing new to detect; existing provisional prefixes stay in effect.
            if w_end > self._watermark:
                self._watermark = w_end
            return

        self._word_ctx.extend(result.words)

        # Detection runs BEFORE the boundary advances, over the full context including
        # every word of this result. (Trimming first silently dropped the start of a number
        # in results longer than the window; found by tests/measure_prefix_tradeoff.py.)
        # Recompute provisional flags (potential prefixes) on each commit.
        self._provisional_flags.clear()

        new_spans = self.detector.detect(self._word_ctx)
        for span in new_spans:
            s = self._origin + int(round(span.start * self.sr)) - self.pad
            e = self._origin + int(round(span.end * self.sr)) + self.pad
            s = max(0, s)
            abs_span = (s, e)

            if getattr(span, "potential", False):
                # Unresolved/partial prefix: mask on release but don't store permanently
                self._provisional_flags.append(abs_span)
            elif abs_span not in self._flags:
                # Leak accounting counts only audio that actually went out UNMASKED.
                # Released audio that a provisional prefix already masked is not a leak.
                escaped = self._unmasked_overlap(s, e)
                if escaped > 0 and e <= self._released_frontier:
                    self.events.append(f"miss:{span.kind}")   # whole span already out
                elif escaped > 0:
                    self.events.append(f"leak:{span.kind}")   # part escaped; mask the rest
                    self._flags.append(abs_span)
                    self._flag_kinds[abs_span] = span.kind
                elif e > self._released_frontier:
                    self._flags.append(abs_span)
                    self._flag_kinds[abs_span] = span.kind

        # Trim old context only after detection, and never into an open digit run.
        self._trim_context(end_sec)

        # Only now advance the checked boundary.
        if w_end > self._watermark:
            self._watermark = w_end

    # -- release ----------------------------------------------------------
    def drain(self) -> list[tuple[int, bytes]]:
        """Return (start_sample, cleaned_pcm) for all now-releasable frames.

        Release limit = watermark - holdback, always. End of speech no longer shortens it
        (see push_result). Audio past the limit remains held.
        """
        out: list[tuple[int, bytes]] = []
        limit = self._watermark - self.holdback
        while self._buf:
            start, pcm = self._buf[0]
            end = start + self._n(pcm)
            if end > limit:
                break
            self._buf.popleft()
            cleaned, masked = self._replace(pcm, start, end)
            if masked:
                self._announce_masks(start, end)
            self._record_unmasked(start, end, masked)
            self.masked_samples += sum(b - a for a, b in masked)
            out.append((start, cleaned))
            if end > self._released_frontier:
                self._released_frontier = end
        return out

    def _replace(self, pcm: bytes, start: int, end: int) -> tuple[bytes, list[tuple[int, int]]]:
        """Overwrite flagged and provisional spans with telephone-band static.
        Returns the cleaned PCM and the merged masked ranges (absolute samples)."""
        ranges = sorted(
            (max(s, start), min(e, end))
            for (s, e) in self._flags + self._provisional_flags
            if min(e, end) > max(s, start)
        )
        if not ranges:
            return pcm, []
        merged: list[tuple[int, int]] = []
        for a, b in ranges:
            if merged and a <= merged[-1][1]:
                merged[-1] = (merged[-1][0], max(merged[-1][1], b))
            else:
                merged.append((a, b))
        arr = bytearray(pcm)
        for a, b in merged:
            arr[(a - start) * 2:(b - start) * 2] = telephone_static(b - a, self.sr, self.static_seed)
        return bytes(arr), merged

    def _announce_masks(self, start: int, end: int) -> None:
        """Emit one content-free event per masked span the first time its audio is released:
        "mask:<kind>" for a complete identifier, "mask:prefix" for a provisional prefix only.
        Lets a tester match maskings to their script by order and log time (no content)."""
        if len(self._announced) > 2000:  # bound memory on long calls (old spans are long gone)
            self._announced.clear()
        for (s, e) in self._flags:
            if min(e, end) > max(s, start) and (s, e) not in self._announced:
                self._announced.add((s, e))
                self.events.append(f"mask:{self._flag_kinds.get((s, e), 'identifier')}")
        for (s, e) in self._provisional_flags:
            if min(e, end) > max(s, start) and not any(
                    min(fe, e) > max(fs, s) for (fs, fe) in self._flags):
                key = ("prefix", s)  # provisional bounds grow between commits; key on start
                if key not in self._announced:
                    self._announced.add(key)
                    self.events.append("mask:prefix")

    def _record_unmasked(self, start: int, end: int, masked: list[tuple[int, int]]) -> None:
        """Remember released audio that went out unmasked (for honest leak accounting)."""
        pos = start
        for a, b in masked + [(end, end)]:
            if a > pos:
                if self._unmasked and self._unmasked[-1][1] == pos:
                    self._unmasked[-1] = (self._unmasked[-1][0], a)
                else:
                    self._unmasked.append((pos, a))
            pos = max(pos, b)
        horizon = self._cursor - int(_UNMASKED_HISTORY_SEC * self.sr)
        while self._unmasked and self._unmasked[0][1] < horizon:
            self._unmasked.pop(0)

    def _unmasked_overlap(self, s: int, e: int) -> int:
        return sum(max(0, min(b, e) - max(a, s)) for a, b in self._unmasked)

    # -- failure ----------------------------------------------------------
    def check_failure(self) -> Optional[str]:
        depth = self._cursor - self._watermark
        if depth > self.max_hold:
            self._buf.clear()
            self._flags.clear()
            self._flag_kinds.clear()
            self._announced.clear()
            self._provisional_flags.clear()
            self._unmasked.clear()
            self._word_ctx.clear()
            self._confirmed_boundary = 0
            self._origin = self._cursor
            self._watermark = self._cursor
            self.events.append("hold:discard_backlog")
            return "hold"
        return None

    @property
    def cursor(self) -> int:
        """Sample index the next pushed frame will start at."""
        return self._cursor

    @property
    def buffered_depth(self) -> int:
        return self._cursor - self._watermark

    @property
    def buffer_frames(self) -> int:
        return len(self._buf)

    @property
    def watermark(self) -> int:
        return self._watermark

    @property
    def confirmed_boundary(self) -> int:
        return self._confirmed_boundary

    @property
    def context_words(self) -> int:
        return len(self._word_ctx)

    @property
    def provisional_count(self) -> int:
        return len(self._provisional_flags)
