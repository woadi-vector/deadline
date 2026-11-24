r"""Email-format diagnostic: output must contain ONLY format markers (no token text).

Simulated input, no network. Run:  worker\.venv\Scripts\python.exe tests\test_email_shape.py
"""
import os
import re
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "worker"))

from hypothesis import given, settings, strategies as st  # noqa: E402

from email_shape import marker_span, shape  # noqa: E402
from stt import Word  # noqa: E402

RESULTS = []
PIECE = re.compile(r"^(_|A|D|T|@|@?\.t?)$")


def check(name, cond, detail=""):
    RESULTS.append(bool(cond))
    print(("PASS " if cond else "FAIL ") + name + (f"  ({detail})" if detail and not cond else ""))


def ws(*toks):
    return [Word(t, i * 0.3, i * 0.3 + 0.3) for i, t in enumerate(toks)]


FIXED = {
    ("my", "email", "is", "cedar", "dot", "test", "at", "example", "dot", "com"): "_ D _ A _ D T",
    ("at", "example.com"): "A .t",
    ("cedar.test@example.com",): "@.t",
    ("cedar", "@example.com"): "_ @.t",
    ("cedar", "@", "example.com"): "_ @ .t",
    ("i'm", "at", "home"): "_ A _",
    ("it", "costs", "2.50"): "_ .",
    ("hello", "there"): None,
}


def fixed_cases():
    bad = {k: (shape(ws(*k)), v) for k, v in FIXED.items() if shape(ws(*k)) != v}
    check("M1 [SIMULATED]: fixed inputs map to format markers only", not bad, f"mismatches={bad}")
    check("M2 [SIMULATED]: timing covers only marker tokens, rounded to 0.1 s",
          marker_span(ws("say", "at", "example.com")) == (0.3, 0.9), f"{marker_span(ws('say', 'at', 'example.com'))}")


token = st.one_of(
    st.from_regex(r"\A[a-z0-9]{1,10}(@[a-z0-9]{1,8})?(\.[a-z0-9]{1,6}){0,3}\Z", fullmatch=True),
    st.from_regex(r"\A@[a-z]{1,8}\.[a-z]{2,4}\Z", fullmatch=True),
    st.sampled_from(["at", "dot", "com", "org", "@", "cedar", "juniper", "hello", "2.50"]),
)


@settings(max_examples=500, deadline=None)
@given(st.lists(token, min_size=1, max_size=10))
def only_markers(toks):
    out = shape(ws(*toks))
    if out is None:
        return
    assert all(PIECE.match(p) for p in out.split(" ")), out
    # no token text survives: nothing longer than a marker, and no letters other than the markers
    assert not re.search(r"[a-su-zB-CE-SU-Z0-9]", out), out


def property_case():
    try:
        only_markers()
        check("M3 [PROPERTY-BASED]: output holds only format markers for 500 random token lists", True)
    except AssertionError as e:
        check("M3 [PROPERTY-BASED]: output holds only format markers for 500 random token lists", False, str(e)[:200])


if __name__ == "__main__":
    print("Email-format diagnostic tests (simulated input)\n")
    fixed_cases()
    property_case()
    print(f"\n{sum(RESULTS)}/{len(RESULTS)} passed (SIMULATED)")
    sys.exit(0 if all(RESULTS) else 1)
