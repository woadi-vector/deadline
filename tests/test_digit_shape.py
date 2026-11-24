r"""Digit-pattern diagnostic: the output must contain ONLY group lengths and markers.

Simulated input, no network. Run:  worker\.venv\Scripts\python.exe tests\test_digit_shape.py
"""
import os
import re
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "worker"))

from hypothesis import given, settings, strategies as st  # noqa: E402

from digit_shape import numeric_span, shape  # noqa: E402
from stt import Word  # noqa: E402

RESULTS = []


def check(name, cond, detail=""):
    RESULTS.append(bool(cond))
    print(("PASS " if cond else "FAIL ") + name + (f"  ({detail})" if detail and not cond else ""))


def ws(*toks):
    return [Word(t, i * 0.3, i * 0.3 + 0.3) for i, t in enumerate(toks)]


FIXED = {
    ("my", "number", "is", "555-0100"): "_ 3+4",
    ("555", "0199"): "3 4",
    ("5550100",): "7",
    ("five", "five", "five"): "1 1 1",
    ("i'm", "28", "years", "old"): "_ 2 _",
    ("talk", "at", "9:30"): "_ 1+2!",        # a clock time: digits the detector doesn't count
    ("about", "$45"): "_ 2!",
    ("555,0100",): "3+4!",                  # comma-joined: the suspected gap
    ("hello", "there"): None,
}


def fixed_cases():
    bad = {k: (shape(ws(*k)), v) for k, v in FIXED.items() if shape(ws(*k)) != v}
    check("D1 [SIMULATED]: fixed inputs map to group lengths and markers only", not bad, f"mismatches={bad}")
    span = numeric_span(ws("my", "number", "is", "555-0100"))
    check("D2 [SIMULATED]: timing covers only the numeric tokens, rounded to 0.1 s", span == (0.9, 1.2), f"{span}")


token = st.one_of(
    st.from_regex(r"\A[0-9]{1,8}([-.,:/][0-9]{1,6}){0,2}\Z", fullmatch=True),
    st.sampled_from(["five", "zero", "oh", "hello", "dogs", "years", "at", "$45", "(555)"]),
)


@settings(max_examples=400, deadline=None)
@given(st.lists(token, min_size=1, max_size=8))
def only_lengths(toks):
    out = shape(ws(*toks))
    if out is None:
        return
    pieces = out.split(" ")
    assert all(re.fullmatch(r"_|\d+(\+\d+)*!?", p) for p in pieces), out
    # every numeric piece is exactly the lengths of that token's digit groups
    nums = [p for p in pieces if p != "_"]
    expected = []
    for t in toks:
        low = t.lower()
        if low in ("five", "zero", "oh"):
            expected.append("1")
        else:
            groups = re.findall(r"\d+", low)
            if groups:
                expected.append("+".join(str(len(g)) for g in groups))
    assert [p.rstrip("!") for p in nums] == expected, (toks, out)


def property_case():
    try:
        only_lengths()
        check("D3 [PROPERTY-BASED]: output holds only group lengths for 400 random token lists", True)
    except AssertionError as e:
        check("D3 [PROPERTY-BASED]: output holds only group lengths for 400 random token lists", False, str(e)[:200])


if __name__ == "__main__":
    print("Digit-pattern diagnostic tests (simulated input)\n")
    fixed_cases()
    property_case()
    print(f"\n{sum(RESULTS)}/{len(RESULTS)} passed (SIMULATED)")
    sys.exit(0 if all(RESULTS) else 1)
