"""Bounded audio buffer + release scheduler gated by completed detection.

CORRECTED EOS MODEL (items 1-2):
  An END_OF_SPEECH event bounds release to the provider-confirmed utterance end,
  NOT to the current audio cursor. The event carries eos_end_time (the last
  committed word's end). We set _confirmed_boundary = that timestamp. drain()
  releases up to max(watermark - holdback, confirmed_boundary). Audio buffered
  after the confirmed boundary (newer, unchecked speech) remains held. This
  prevents an endpoint for utterance A from releasing utterance B that was
  already in the buffer.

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

DIAGNOSTICS POLICY: events contain only "miss:{kind}", "leak:{kind}", or
  "hold:discard_backlog". No spoken text, word timestamps, or raw audio.
"""
from __future__ import annotations

import collections
import logging
from typing import Optional

from audio import telephone_static
from detector import Detector
from stt import Word, STTResult

log = logging.getLogger("redaction")

_CONTEXT_WINDOW_SEC = 8.0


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
        self._released_frontier = 0
        self._confirmed_boundary = 0   # provider-confirmed release point (EOS)
        self._word_ctx: list[Word] = []
        self.events: list[str] = []

    @staticmethod
    def _n(pcm: bytes) -> int:
        return len(pcm) // 2

    def _trim_context(self, latest_end_sec: float) -> None:
        cutoff = latest_end_sec - _CONTEXT_WINDOW_SEC
        self._word_ctx = [w for w in self._word_ctx if w.end >= cutoff]

    # -- ingestion --------------------------------------------------------
    def push_frame(self, pcm: bytes) -> None:
        n = self._n(pcm)
        self._buf.append((self._cursor, bytes(pcm)))
        self._cursor += n
        if self.auto_commit:
            self._watermark = self._cursor

    def push_result(self, result: STTResult) -> None:
        if result.is_end_of_speech:
            # Item 1: bound release to the provider-confirmed utterance end, NOT cursor.
            # eos_end_time is the last committed word's end time from the STT provider.
            # Newer audio buffered after this point remains held until checked.
            eos_sample = self._origin + int(round(result.eos_end_time * self.sr))
            if eos_sample > self._confirmed_boundary:
                self._confirmed_boundary = eos_sample
            log.debug("EOS: confirmed_boundary=%d (cursor=%d, watermark=%d)",
                      self._confirmed_boundary, self._cursor, self._watermark)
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
        self._trim_context(end_sec)

        # Detection runs BEFORE the boundary advances.
        # Recompute provisional flags (potential prefixes) on each commit.
        self._provisional_flags.clear()

        new_spans = self.detector.detect(self._word_ctx)
        for span in new_spans:
            s = self._origin + int(round(span.start * self.sr)) - self.pad
            e = self._origin + int(round(span.end * self.sr)) + self.pad
            s = max(0, s)
            abs_span = (s, e)

            if getattr(span, "potential", False):
                # Item 4: potential prefix — mask on release but don't store permanently
                self._provisional_flags.append(abs_span)
            elif abs_span not in self._flags:
                # Item 5: leak detection — count any overlap with released audio
                if e <= self._released_frontier:
                    # Entire span already released — can't undo; record miss
                    self.events.append(f"miss:{span.kind}")
                elif s < self._released_frontier:
                    # Partial overlap — prefix leaked; record leak AND flag the
                    # remaining portion so the suffix is still redacted
                    self.events.append(f"leak:{span.kind}")
                    self._flags.append(abs_span)
                else:
                    self._flags.append(abs_span)

        # Only now advance the checked boundary.
        if w_end > self._watermark:
            self._watermark = w_end

    # -- release ----------------------------------------------------------
    def drain(self) -> list[tuple[int, bytes]]:
        """Return (start_sample, cleaned_pcm) for all now-releasable frames.

        Release limit = max(watermark - holdback, confirmed_boundary).
        - watermark - holdback: normal path (committed with late-revision margin)
        - confirmed_boundary: EOS-confirmed audio (no holdback needed; no revisions coming)
        Audio after both remains held.
        """
        out: list[tuple[int, bytes]] = []
        limit = max(self._watermark - self.holdback, self._confirmed_boundary)
        while self._buf:
            start, pcm = self._buf[0]
            end = start + self._n(pcm)
            if end > limit:
                break
            self._buf.popleft()
            cleaned = self._replace(pcm, start, end)
            out.append((start, cleaned))
            if end > self._released_frontier:
                self._released_frontier = end
        return out

    def _replace(self, pcm: bytes, start: int, end: int) -> bytes:
        """Overwrite flagged and provisional spans with telephone-band static."""
        all_flags = self._flags + self._provisional_flags
        if not all_flags:
            return pcm
        arr = bytearray(pcm)
        for (s, e) in all_flags:
            a = max(s, start)
            b = min(e, end)
            if b <= a:
                continue
            seg = telephone_static(b - a, self.sr, self.static_seed)
            arr[(a - start) * 2:(b - start) * 2] = seg
        return bytes(arr)

    # -- failure ----------------------------------------------------------
    def check_failure(self) -> Optional[str]:
        depth = self._cursor - self._watermark
        if depth > self.max_hold:
            self._buf.clear()
            self._flags.clear()
            self._provisional_flags.clear()
            self._word_ctx.clear()
            self._confirmed_boundary = 0
            self._origin = self._cursor
            self._watermark = self._cursor
            self.events.append("hold:discard_backlog")
            return "hold"
        return None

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
