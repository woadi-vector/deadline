"""No-network preflight for a live listening window. Prints booleans and the budget only.

Run via tools/live/start-live-window.ps1 -Preflight (sets the same env as the live run).
It reads the usage state but does not write it, and it never opens a Deepgram connection.
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "worker"))

import bridge  # noqa: E402
import detector  # noqa: E402
import stt  # noqa: E402

lim = stt.get_limiter()
auto, label = bridge._resolve_stt_mode()
checks = {
    "deepgram_key_present": bool(os.environ.get("DEEPGRAM_API_KEY")),
    "deepgram_url_override_absent": not os.environ.get("DEEPGRAM_URL"),
    "relay_flag_absent": not os.environ.get("LIVEKIT_LOCAL_TEST_RELAY"),
    "tone_test_absent": not os.environ.get("REMOTE_TONE_TEST"),
    "auto_commit_false": auto is False,
    "mode_is_live_deepgram": label.startswith("DEEPGRAM (live"),
    "window_open": lim is not None and lim.exhausted_reason() is None,
    "open_prefix_masking": detector.Detector().mask_open_prefixes is True,
    "holdback_2500ms": os.environ.get("HOLDBACK_MS") == "2500",
}
if os.environ.get("DIGIT_SHAPE_LOG") == "1":
    checks["digit_shape_log_on (lengths/timing/order only)"] = True
if os.environ.get("EMAIL_SHAPE_LOG") == "1":
    checks["email_shape_log_on (format markers/timing/order only)"] = True
for k, v in checks.items():
    print(f"{'OK  ' if v else 'FAIL'} {k}")
print("limiter:", lim.report() if lim else "none")
sys.exit(0 if all(checks.values()) else 1)
