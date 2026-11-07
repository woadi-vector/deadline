"""Telephone-band static for sample-domain replacement.

Band-limited noise (~300-3400 Hz, the classic telephone band), generated as 16-bit
mono PCM. Deterministic for a given (length, sample_rate, seed) so tests can assert
exact replaced bytes. This is replacement, not overlay: callers overwrite the
original speech samples with these bytes.
"""
from __future__ import annotations

import math
import random


def telephone_static(n_samples: int, sample_rate: int = 48000, seed: int = 0) -> bytes:
    if n_samples <= 0:
        return b""
    rng = random.Random(seed)
    # one-pole low-pass at 3400 Hz, one-pole high-pass at 300 Hz
    a_lp = 1.0 - math.exp(-2.0 * math.pi * 3400.0 / sample_rate)
    b_hp = math.exp(-2.0 * math.pi * 300.0 / sample_rate)
    out = bytearray(n_samples * 2)
    lp = 0.0
    hp = 0.0
    x_prev = 0.0
    for i in range(n_samples):
        x = rng.gauss(0.0, 1.0)
        lp = lp + a_lp * (x - lp)          # low-pass
        y = b_hp * (hp + lp - x_prev)      # high-pass on the low-passed signal
        x_prev = lp
        hp = y
        v = int(max(-30000, min(30000, y * 18000)))
        out[i * 2:i * 2 + 2] = v.to_bytes(2, "little", signed=True)
    return bytes(out)
