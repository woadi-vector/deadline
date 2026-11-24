r"""Fast, local-only regression suites for the worker (used by the Kiro save hook).

Runs the simulated-STT redaction fixtures, the mock-Deepgram adapter tests, and the
property-based tests (Hypothesis). Needs no
LiveKit server and makes no external or billable calls: Deepgram credentials are removed from
the child environment so nothing can reach the real provider, and the real usage counter is
never touched (the mock tests use temporary state files).

Run:  worker\.venv\Scripts\python.exe tests\run_fast.py
Exit code is non-zero if any suite fails.
"""
import json
import os
import subprocess
import sys
import threading
import time
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
# Evidence log of real hook runs. HOOK_LOG_PATH exists only to test the logging itself
# without writing a fake "hook ran" line into the real evidence log.
HOOK_LOG = os.environ.get("HOOK_LOG_PATH") or os.path.join(HERE, "..", ".kiro", "hook-runs.log")


def _read_hook_stdin(timeout: float = 1.0) -> dict:
    """Kiro passes hook context as JSON on stdin. Read it without blocking forever."""
    box: dict = {}

    def reader():
        try:
            data = sys.stdin.read()
            box["data"] = json.loads(data) if data.strip() else {}
        except Exception:
            box["data"] = {}

    t = threading.Thread(target=reader, daemon=True)
    t.start()
    t.join(timeout)
    return box.get("data", {}) if isinstance(box.get("data"), dict) else {}


def _find_path(obj) -> str:
    """Best-effort: the saved file path from the hook context (paths only, no content)."""
    if isinstance(obj, dict):
        for k, v in obj.items():
            if isinstance(v, str) and k.lower() in ("path", "file", "filepath", "file_path", "uri"):
                return v
            found = _find_path(v)
            if found:
                return found
    elif isinstance(obj, list):
        for v in obj:
            found = _find_path(v)
            if found:
                return found
    return ""


REPO = os.path.normcase(os.path.abspath(os.path.join(HERE, "..")))


def _repo_relative(path: str) -> str:
    """Sanitize: log only the repo-relative path (no user name or local directory)."""
    if not path:
        return "unknown"
    p = path[len("file:///"):] if path.lower().startswith("file:///") else path
    full = os.path.normcase(os.path.abspath(p))
    if full.startswith(REPO + os.sep):
        return full[len(REPO) + 1:].replace("\\", "/")
    return "outside-repo"


def _log_hook_run(ctx: dict, ok: bool, summary: str) -> None:
    line = (f"{datetime.now().isoformat(timespec='seconds')} hook=worker-fast-tests-on-save "
            f"file={_repo_relative(_find_path(ctx))} result={'pass' if ok else 'FAIL'} {summary}\n")
    os.makedirs(os.path.dirname(HOOK_LOG), exist_ok=True)
    with open(HOOK_LOG, "a", encoding="utf-8") as f:
        f.write(line)
SUITES = ["test_redaction.py", "test_email_detection.py", "test_stt_mock.py", "test_digit_shape.py",
          "test_email_shape.py", "test_properties.py"]


def main() -> int:
    from_hook = "--from-hook" in sys.argv
    hook_ctx = _read_hook_stdin() if from_hook else {}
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
    if from_hook:
        _log_hook_run(hook_ctx, not failed, "failed=" + (",".join(failed) or "none"))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
