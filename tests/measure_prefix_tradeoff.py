r"""Measure the open-prefix masking tradeoff on a FIXED, SEEDED corpus (not Hypothesis).

Hypothesis searches for counterexamples and is biased toward edge cases, so it can't give
rates. This script draws a reproducible corpus (seed 20261107) of streamed utterances and
reports, per detector mode and holdback:

  identifying cases  share of phone-number utterances where any phone sample escaped
                     unmasked, and escaped audio as a share of phone audio
  ordinary cases     share of ordinary-number utterances (ages, heights, pet counts, times,
                     counts) with any masked sample, and masked audio as a share of all audio

Result splits are random (0-3 per utterance) and so are pauses. Rates depend entirely on that
generated mix: they are NOT real-world rates and say nothing about deliberate evasion
(e.g. filler words between digits, which the detector does not join).

Run:  worker\.venv\Scripts\python.exe tests\measure_prefix_tradeoff.py
"""
import os
import random
import sys

sys.path.insert(0, os.path.dirname(__file__))
sys.argv = [sys.argv[0]]  # test_properties reads --mode; set it per run below
import test_properties as tp  # noqa: E402
from stt import Word  # noqa: E402

SEED = 20261107
N = 400  # utterances per (kind, holdback)

ORDINARY = [
    ["i'm", "twenty", "eight"], ["i'm", "thirty", "five", "years", "old"], ["i", "am", "forty"],
    ["i'm", "five", "foot", "ten"], ["i'm", "six", "feet", "two"], ["i", "have", "three", "dogs"],
    ["i", "have", "two", "or", "three", "cats"], ["i", "have", "one", "dog"],
    ["see", "you", "at", "nine"], ["see", "you", "at", "seven", "thirty"],
    ["back", "in", "five", "minutes"], ["one", "more", "thing"], ["two", "of", "us"],
    ["room", "four", "please"], ["i", "work", "nine", "to", "five"], ["top", "three"],
    ["one", "two", "three", "go"],
]


def rand_phone(r: random.Random) -> list[str]:
    digits = [r.choice("0123456789") for _ in range(r.randint(7, 11))]
    out, i = [], 0
    while i < len(digits):
        g = digits[i:i + r.randint(1, 4)]
        i += len(g)
        style = r.choice(["words", "words", "numeral", "joined"])
        if style == "words":
            out += [r.choice(tp.DIGIT_WORD[d]) for d in g]
        elif style == "numeral":
            out.append("".join(g))
        else:
            out.append("".join(g) + r.choice(["-", "."]) + "".join(r.choice("0123456789") for _ in range(2)))
    return out


def timed(r: random.Random, tokens: list[str]) -> list[Word]:
    t, words = r.uniform(0, 0.3), []
    for tok in tokens:
        t += r.choice([0.0, 0.05, 0.1, 0.2, 0.4, 0.6, 1.0])  # mostly short gaps, some pauses
        d = r.uniform(0.15, 0.4)
        words.append(Word(tok, round(t, 3), round(t + d, 3)))
        t += d
    return words


def case(r: random.Random, tokens_mid: list[str]):
    pre = [r.choice(tp.FILLER) for _ in range(r.randint(0, 3))]
    post = [r.choice(tp.FILLER) for _ in range(r.randint(0, 3))]
    words = timed(r, pre + tokens_mid + post)
    splits = sorted(r.sample(range(1, len(words)), k=min(len(words) - 1, r.randint(0, 3)))) if len(words) > 1 else []
    delays = [r.uniform(0.0, 0.6) for _ in range(5)]
    return words, (len(pre), len(pre) + len(tokens_mid)), splits, delays


def run_mode(mode: str) -> list[str]:
    tp.MODE = mode
    lines = [f"mode={mode}"]
    for hb in tp.HOLDBACKS:
        r = random.Random(f"{SEED}-{hb}")  # same corpus for both modes
        esc_cases = esc_samples = phone_samples = 0
        for _ in range(N):
            words, (i, j), splits, delays = case(r, rand_phone(r))
            released, _, _ = tp.simulate(words, splits, delays, hb, 20)
            a, b = tp.span_samples(words[i:j])
            e = tp.unmasked_in(released, a, b)
            esc_cases += e > 0
            esc_samples += e
            phone_samples += b - a
        fp_cases = fp_samples = all_samples = 0
        for _ in range(N):
            words, _, splits, delays = case(r, r.choice(ORDINARY))
            released, _, total = tp.simulate(words, splits, delays, hb, 20)
            m = tp.masked_in(released, 0, total)
            fp_cases += m > 0
            fp_samples += m
            all_samples += total
        lines.append(
            f"  holdback {hb:>5} ms | phone escaped: {esc_cases:>3}/{N} cases ({100 * esc_samples / phone_samples:5.2f}% of phone audio)"
            f" | ordinary masked: {fp_cases:>3}/{N} cases ({100 * fp_samples / all_samples:5.2f}% of all audio)")
    return lines


def main() -> int:
    print(f"Open-prefix tradeoff on a seeded corpus (seed={SEED}, {N} utterances per kind and holdback).")
    print("Simulated STT; generated mix; NOT real-world rates; evasion not covered.\n")
    for mode in ("closed", "open"):
        for ln in run_mode(mode):
            print(ln, flush=True)
        print()
    return 0


if __name__ == "__main__":
    sys.exit(main())
