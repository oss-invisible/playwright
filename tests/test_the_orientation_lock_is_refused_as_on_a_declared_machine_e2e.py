"""``screen.orientation.lock()`` rejects as on retail Firefox for Windows on a machine that cannot rotate.

A page reads the name and message of each rejection and the order of the rejections, the microtasks and the timeouts. A Linux build refused a first lock with
NotSupportedError where Windows aborts it with AbortError when a second one follows, because it left the DOM function before reaching the platform layer.

THE SOURCE OF THE EXPECTATION is retail Firefox 159 for Windows. Its readings are in ``data/orientation_lock_retail_windows.json``, read from the official build
on a Windows runner with no rotation sensor (its ``build`` field names the installer and its sha256). On Windows the test reads retail again in the same run.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

from _fission_frames import Sites
from _waits import wait_until
from _window_origin import launch_case

# wall_clock: a reference that reads the focus has the desktop of the job alone (on Windows one desktop has one foreground window; on Linux each session has its own X display)
pytestmark = [pytest.mark.e2e, *([pytest.mark.wall_clock] if sys.platform == "win32" else [])]

RECORD = Path(__file__).parent / "data" / "orientation_lock_retail_windows.json"

PAGE = """<!doctype html><meta charset=utf-8><title>orientation</title><body style='margin:0'>
<button id=b style='position:fixed;left:0;top:0;width:300px;height:100px'>go</button><script>
const log = [];
const say = x => log.push(x);
const lock = (tag, kind) => screen.orientation.lock(kind).then(() => say(tag + ' resolved'), e => say(tag + ' ' + e.name + ': ' + e.message));
async function outside() {
  const p = lock('outside', 'portrait'); queueMicrotask(() => say('microtask after outside')); setTimeout(() => say('timeout after outside'), 0);
  await p;
}
async function inside() {
  const a = lock('first', 'portrait'), b = lock('second', 'landscape');
  queueMicrotask(() => say('microtask after two')); setTimeout(() => say('timeout after two'), 0);
  await Promise.all([a, b]);
  for (const kind of ['landscape', 'any', 'natural', 'portrait-secondary']) {
    const p = lock(kind, kind), after = new Promise(r => setTimeout(() => { say('timeout after ' + kind); r(); }, 0)); await p; await after;
  }
  try { screen.orientation.unlock(); say('unlock ok'); } catch (e) { say('unlock ' + e.name); }
  say('type ' + screen.orientation.type + ' ' + screen.orientation.angle);
  window.done = true;
}
document.getElementById('b').onclick = async () => {
  await outside();
  try { await document.documentElement.requestFullscreen(); say('fullscreen'); } catch (e) { say('no fullscreen ' + e.name); }
  await inside();
};
window.result = () => window.done ? JSON.stringify(log) : '';
</script>"""


def _read(driver, url):
    driver.goto(url)
    driver.click(100, 40)
    wait_until(lambda: driver.eval("window.result()"), 30, lambda: driver.wait_for_timeout(100))
    return json.loads(driver.eval("window.result()"))


def _ours(binary, url):
    from _retail_reference import PlaywrightDriver

    with launch_case(binary, "1920x1080-dpr1.0") as browser:
        return _read(PlaywrightDriver(browser.new_page(), None), url)


def _retail(url):
    from _retail_reference import RetailDriver, RetailSession, retail_executable

    with RetailSession(retail_executable(), 1.0, reads_focus=True) as session:
        return _read(RetailDriver(session), url)


def test_the_orientation_lock_is_refused_as_on_a_declared_machine(firefox_binary, monkeypatch):
    expected = json.loads(RECORD.read_text(encoding="utf-8"))["log"]
    with Sites() as sites:
        sites.route("A", "/o", PAGE)
        url = sites.url("A", "/o")
        if sys.platform == "win32":
            monkeypatch.setenv("MOZ_REMOTE_ALLOW_SYSTEM_ACCESS", "1")
            assert _retail(url) == expected, "the record is not what this retail build does"
        assert _ours(firefox_binary, url) == expected
