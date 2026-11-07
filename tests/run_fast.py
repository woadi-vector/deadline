r"""Fast, local-only regression suites for the worker (used by the Kiro save hook).

Runs the simulated-STT redaction fixtures, the mock-Deepgram adapter tests, and the
property-based tests (Hypothesis). Needs no
LiveKit server and makes no external or billable calls: Deepgram credentials are removed from
the child environment so nothing can reach the real provider, and the real usage counter is
never touched (the mock tests use temporary state files).

Run:  worker\.venv\Scripts\python.exe tests\run_fast.py
Exit code is non-zero if any suite fails.
"""
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
SUITES = ["test_redaction.py", "test_stt_mock.py", "test_properties.py"]


def main() -> int:
    env = dict(os.environ)
    for k in ("DEEPGRAM_API_KEY", "STT_SPENDING_CAP_USD", "DEEPGRAM_URL", "USAGE_STATE_FILE",
              "LIVEKIT_LOCAL_TEST_RELAY"):
        env.pop(k, None)
    env["PYTHONIOENCODING"] = "utf-8"

    failed = []
    for suite in SUITES:
        t0 = time.monotonic()
        proc = subprocess.run([sys.executable, os.path.join(HERE, suite)], env=env,
                              capture_output=True, text=True, encoding="utf-8", errors="replace")
        out = (proc.stdout or "") + (proc.stderr or "")
        summary = [ln for ln in out.splitlines() if ln.startswith("FAIL") or "passed" in ln]
        status = "OK  " if proc.returncode == 0 else "FAIL"
        print(f"{status} {suite} ({time.monotonic() - t0:.1f}s): {summary[-1] if summary else 'no summary'}")
        if proc.returncode != 0:
            failed.append(suite)
            for ln in summary[:-1]:
                print(f"     {ln}")
    print("fast suites: " + ("all passed" if not failed else f"FAILED -> {', '.join(failed)}"))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
