"""Probe only, never merged: the official tests of page errors, web errors and web sockets, on our side, over the files that have them.

    python scripts/probe_official_events.py <suite> <out>
"""
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "official_suite"))
import os  # noqa: E402

import run  # noqa: E402

WANTED = "page_error or pageerror or weberror or web_error or websocket"
NAMED = re.compile(r"def test_\w*(page_error|pageerror|weberror|web_error)")


def main() -> int:
    suite, out = pathlib.Path(sys.argv[1]).resolve(), pathlib.Path(sys.argv[2]).resolve()
    out.mkdir(parents=True, exist_ok=True)
    env = dict(run.without_tokens(os.environ), PYTHONUNBUFFERED="1",
               PYTHONPATH=os.pathsep.join([str(run.HERE), str(run.HERE / "shim")]))
    names = sorted(
        path.relative_to(suite).as_posix()
        for folder in ("tests/sync", "tests/async")
        for path in (suite / folder).glob("test_*.py")
        if path.name.startswith("test_websocket") or NAMED.search(path.read_text(encoding="utf-8")))
    print("files:", " ".join(names), flush=True)
    tests, broken = {}, {}
    for name in names:
        command = [sys.executable, "-m", "pytest", name, "--browser", "firefox", "--timeout", "90", "-p", "no:rerunfailures",
                   "-p", "plugin_log", "-p", "plugin_ports", "-p", "plugin_ours", "-p", "plugin_trace", "-k", WANTED]
        results, why = run.run_file(name, command, suite, env, out)
        tests.update(results)
        if why:
            broken[name] = why
    count = {}
    for outcome, _ in tests.values():
        count[outcome] = count.get(outcome, 0) + 1
    print("PROBE TOTAL", count, "broken files:", broken)
    for test, (outcome, message) in sorted(tests.items()):
        print("PROBE", outcome, test, "" if outcome == "passed" else " ".join((message or "").split())[:300])
    return 1 if broken or any(outcome not in ("passed", "skipped") for outcome, _ in tests.values()) or not tests else 0


if __name__ == "__main__":
    sys.exit(main())
