"""The retail reference of the chrome-scope twins: RETAIL Firefox 162.0.2, driven by Marionette alone (no Playwright), headed on a display of its own (the wrapper's mechanism); and one driver for it and for ours.

Playwright's own Firefox is not a reference for the popups the browser chrome opens (a select dropdown, a tooltip): nothing says its build takes ``-marionette``, and it is not the
browser a user runs. The reference of these twins is the official retail build, the one the retail capture rounds measured. The chrome-scope relations (the popup against its
element, the tooltip against the pointer) are read in the same way on both sides, from chrome scope through Marionette; the page and its input are driven by one small interface (``Driver``):
``goto``, ``eval`` (a JavaScript expression of the top document, as JSON), ``move``, ``click`` (the point of the top document, CSS pixels), ``wait_for_timeout`` and ``chrome``.

WHERE THE RETAIL BINARY COMES FROM. The file named by the environment variable ``INVPW_RETAIL_FIREFOX`` (the path of ``firefox.exe`` on Windows, of ``firefox`` on Linux, where the reference is Mozilla's own Linux 162 build, fetched and verified the same way
and extracted to ``<work>/extracted/firefox/firefox``): a missing variable or file is RED ("MISSING REFERENCE, reference unavailable"), never a skip. The launcher is the same on both: no ``.exe``, the display is one of its own, made as the wrapper makes ours (``_stock_twin.OwnDisplay``: ``make_virtual_display()``, an Xvfb on Linux, the desktop of the job on Windows), not the job's: the rows run pytest without xvfb-run.
The legs of the rows ``wrapper.e2e.stock_twin.select`` and ``wrapper.e2e.stock_twin.tooltip`` put it there with the mechanism the retail captures already use, in the repository oss-invisible/core: ``scripts/retail/firefox_build.py fetch
--version 162.0.2 --work DIR`` (it downloads ``Firefox Setup 162.0.2.exe`` and SHA256SUMS and SHA256SUMS.asc from archive.mozilla.org, checks the signature against the release key committed in
``captures/runner/``, checks the installer's sha256 against SHA256SUMS, extracts it with 7z and writes DIR/build.json with the path of firefox.exe).

THE LOCALIZED BUILDS. A test of the text of a page compares with Mozilla's own build of a language (``fetch --locale de``, never a language pack): the variable ``INVPW_RETAIL_LOCALIZED`` names a folder that holds one such work folder
per language (``localized_executable``). The action ``.github/actions/retail-firefox`` fetches them when its ``locales`` input names them.

HOW IT IS LAUNCHED (what ``scripts/retail/window_geometry/run_scale.py`` does for the captures): ``firefox -no-remote -profile <empty directory> -marionette``, with ``-remote-allow-system-access`` for the
chrome scope; the profile holds only ``user.js`` with ``marionette.port`` 0 (a free port, written to ``MarionetteActivePort``) and ``layout.css.devPixelsPerPx`` (the display scale of the case, the pref
ours and stock are launched with), and the prefs that stop the first-run pages. No policy file. The browser is closed with its whole tree when the block ends.
"""
from __future__ import annotations

import configparser
import json
import operator
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Mapping, Optional, Set, Tuple

from invisible_core import make_virtual_display

import _crash_cores
from _desktop_front import FrontRecord, neighbours
from _hidden_desktop import popen_on
import _marionette
from _stock_twin import PRODUCT_FOCUS_PREFS, RETAIL_FOCUS_PREFS, SCALES_JS, BrokenControl, Chrome, OwnDisplay
from _waits import wait_until
from _window_origin import CASES, DEADLINE_S, launch_case

ENV_VARIABLE = "INVPW_RETAIL_FIREFOX"
LOCALIZED_VARIABLE = "INVPW_RETAIL_LOCALIZED"

#: What the profile of the retail browser holds besides the two prefs of the case: the first-run pages and the updater are off, nothing else.
PROFILE_PREFS = {
    "marionette.port": 0,
    "browser.shell.checkDefaultBrowser": False,
    "browser.aboutwelcome.enabled": False,
    "browser.startup.page": 0,
    "browser.startup.homepage": "about:blank",
    "startup.homepage_welcome_url": "",
    "startup.homepage_override_url": "",
    "browser.startup.homepage_override.mstone": "ignore",
    "datareporting.policy.dataSubmissionPolicyBypassNotification": True,
    "toolkit.telemetry.reportingpolicy.firstRun": False,
    "app.update.auto": False,
    "app.update.checkInstallTime": False,
    "browser.tabs.warnOnClose": False,
}

#: What the first launch of a profile of the retail browser draws before it ends, in a session that asks for it (``RetailSession.warm``): text on a canvas, read back, in the families, styles and sizes a page of text
#: uses and in several scripts. What it reads is thrown away.
WARM_UP_JS = """
const canvas = document.createElement('canvas'); canvas.width = 900; canvas.height = 1600;
const context = canvas.getContext('2d');
const text = 'Sphinx of black quartz 0123456789 \u03a9\u03b1 \u0416\u044f \u05e9\u05dc\u05d5\u05dd \u0645\u0631\u062d\u0628\u0627 \u0e44\u0e17\u0e22 \u6f22\u5b57 \ud83d\ude00';
let y = 0;
for (const family of ['Arial', '"Times New Roman"', '"Courier New"', 'Verdana', '"Segoe UI"', 'serif', 'sans-serif', 'monospace'])
  for (const style of ['', 'bold ', 'italic '])
    for (const size of [9, 13, 24]) {
      context.font = style + size + 'px ' + family;
      y += size + 1;
      context.fillText(text, 2, y);
    }
return context.getImageData(0, 0, canvas.width, canvas.height).data.length;
"""

#: How long the first launch of a session that reads pixels stays after it has drawn: the font cache service of Windows, shared by every process of the machine, redraws a glyph it was asked for only after 32 are
#: waiting or half a second (read in FntCache.dll), and what a page reads before and after that is not the same pixels.
FONT_CACHE_WAIT_S = 1.0

PAGE_SCALES_EXPR = "({devicePixelRatio: window.devicePixelRatio, inner: [innerWidth, innerHeight], screen: [screen.width, screen.height]})"


class MissingReference(AssertionError):
    """No retail binary to compare with: red, and no finding about ours."""


def retail_executable() -> str:
    path = os.environ.get(ENV_VARIABLE, "")
    if not path or not Path(path).is_file():
        raise MissingReference("MISSING REFERENCE, no finding about ours: %s names no retail Firefox 162.0.2 (%r). The leg of the rows wrapper.e2e.stock_twin.select, wrapper.e2e.stock_twin.tooltip, wrapper.e2e.stock_twin.bodies and wrapper.e2e.stock_twin.translations installs it with "
                               "oss-invisible/core scripts/retail/firefox_build.py fetch --version 162.0.2 and sets the variable to the path of firefox.exe" % (ENV_VARIABLE, path))
    return path


def retail_version(executable: str) -> Optional[str]:
    """The ``Version`` of ``[App]`` in the ``application.ini`` next to a retail ``executable``: which Firefox the run was; None when it cannot be read."""
    application = configparser.ConfigParser(interpolation=None)
    application.read(Path(executable).parent / "application.ini", encoding="utf-8")
    return application.get("App", "Version", fallback=None)


def localized_executable(language: str) -> str:
    """``firefox.exe`` of the official retail Firefox 162.0.2 BUILT in ``language``: ``<INVPW_RETAIL_LOCALIZED>/<language>`` is the work folder that ``firefox_build.py fetch --locale <language>`` wrote."""
    if language not in sys._getframe(1).f_globals.get("LOCALIZED_LANGUAGES", ()):
        raise ValueError("the test asks for the localized build %r and its module does not name it in LOCALIZED_LANGUAGES, the tuple the rows of ci/required-suites.json are checked against (their retail_locales)" % language)
    retail_executable()  # the action that fetches the localized builds fetches this one first: a job with no retail at all is told that
    root = os.environ.get(LOCALIZED_VARIABLE, "")
    build = Path(root) / language / "build.json"
    path = build.parent / json.loads(build.read_text(encoding="utf-8"))["binary"] if root and build.is_file() else None
    if path is None or not path.is_file():
        raise MissingReference("MISSING REFERENCE, no finding about ours: %s/%s holds no localized retail Firefox 162.0.2 (%r). The action .github/actions/retail-firefox fetches it when its `locales` input names %s, with "
                               "oss-invisible/core scripts/retail/firefox_build.py fetch --version 162.0.2 --locale %s" % (LOCALIZED_VARIABLE, language, root, language, language))
    return str(path)


def _user_js(prefs: Dict[str, Any]) -> str:
    return "".join("user_pref(%s, %s);\n" % (json.dumps(name), json.dumps(value)) for name, value in sorted(prefs.items()))


class Driver:
    """What a twin does with a page, on any browser. ``chrome.script(js, args)`` is chrome scope through Marionette."""

    chrome: Any
    #: Which browser this is, in the names of a record and of its evidence file.
    kind = "driver"
    #: The last ``click``, as the driver sent it: ``{"point": [x, y], "unit": ..., "device": [x, y]}`` (None before the first click).
    last_click: Optional[Dict[str, Any]] = None

    def trace(self) -> str:
        """What the driver recorded of the window's focus and clicks, for the message of a failure ("" when it records nothing)."""
        return ""

    def goto(self, url: str) -> None:
        raise NotImplementedError

    def eval(self, expression: str) -> Any:
        """The value of a JavaScript expression in the top document (a JSON-able value)."""
        raise NotImplementedError

    def eval_in_frame(self, expression: str) -> Any:
        """The value of a JavaScript expression in the document of the first frame of the top document (a JSON-able value)."""
        raise NotImplementedError

    def move(self, x: float, y: float, steps: int = 1) -> None:
        raise NotImplementedError

    def windows(self) -> int:
        """How many browser windows the browser holds, a popup that is closing included."""
        raise NotImplementedError

    def click(self, x: float, y: float) -> None:
        raise NotImplementedError

    def wait_for_timeout(self, ms: int) -> None:
        raise NotImplementedError

    def scales(self) -> Dict[str, Any]:
        """The record of the scales: the page's (declared) and the chrome's, with the real ones of the screen."""
        out = {"page": self.eval(PAGE_SCALES_EXPR)}
        out.update(self.chrome.script(SCALES_JS))
        return out


class PlaywrightDriver(Driver):
    """Ours: a page of the wrapper's client, and the chrome of the engine through Marionette."""

    kind = "ours"

    def __init__(self, page, chrome: Chrome) -> None:
        self.page, self.chrome = page, chrome

    def goto(self, url: str) -> None:
        self.page.goto(url, wait_until="load", timeout=30000)

    def eval(self, expression: str) -> Any:
        return self.page.evaluate("() => (%s)" % expression)

    def eval_in_frame(self, expression: str) -> Any:
        frames = [frame for frame in self.page.frames if frame != self.page.main_frame]
        return frames[0].evaluate("() => (%s)" % expression)

    def move(self, x: float, y: float, steps: int = 1) -> None:
        self.page.mouse.move(x, y, steps=steps)

    def click(self, x: float, y: float) -> None:
        # the client sends the point in CSS pixels of the page; the device point is that times the page's (declared) scale
        try:
            scale = self.page.evaluate("() => window.devicePixelRatio")
            device: Optional[list] = [x * scale, y * scale]
        except Exception:       # noqa: BLE001  a record of the click never stops the click
            device = None
        self.last_click = {"point": [x, y], "unit": "CSS pixels of the page, as page.mouse.click sends them", "device": device}
        self.page.mouse.click(x, y)

    def windows(self) -> int:
        return len(self.page.context.pages)

    def wait_for_timeout(self, ms: int) -> None:
        self.page.wait_for_timeout(ms)


class RetailChrome:
    def __init__(self, session: "RetailSession") -> None:
        self._session = session

    def script(self, script: str, args: Tuple[Any, ...] = ()) -> Dict[str, Any]:
        return json.loads(self._session.call("chrome", "WebDriver:ExecuteScript", {"script": script, "args": list(args)})["value"])


#: Moves and presses at a point of the browser's content, from chrome, through the widget: a point of the top document (CSS pixels) plus the content area's own place in the window. Firefox 162's chrome
#: input is ``Window.synthesizeMouseEvent`` (offsets in CSS pixels of that window, a dictionary of Mozilla's fields for the event and one for the options); ``nsIDOMWindowUtils`` has no ``sendMouseEvent``
#: in 162 (tests/test_the_chrome_calls_of_the_tests_exist_in_firefox.py reads the names from Mozilla's sources). ``inputSource: 1`` is a mouse, as a user's.
#: ``isAsyncEnabled: true`` is the field of Mozilla's SynthesizeMouseEventOptions that Mozilla's own EventUtils.js sets when a test asks for ``asyncEnabled`` (EventUtils.js, synthesizeMouse, around
#: lines 784-851, passes it as ``isAsyncEnabled``). Without it (the webidl default is false) nsContentUtils::SendMouseEvent dispatches through ``widget->DispatchEvent`` and never through APZ
#: (nsContentUtils.cpp 10552-10560 at FIREFOX_159_0_RELEASE), the event has no valid layers id, and EventStateManager::DispatchCrossProcessEvent falls back to the TOP process
#: (EventStateManager.cpp 2199): a frame in another process never gets the move or the click, and the tooltip and the select of that frame fail on retail for a reason that is the driver's.
SEND_JS = """
const [type, x, y, button, clicks] = arguments;
const win = Services.wm.getMostRecentWindow("navigator:browser");
const b = win.gBrowser.selectedBrowser.getBoundingClientRect();
win.focus();
win.synthesizeMouseEvent(type, b.left + x, b.top + y, {button, clickCount: clicks, modifiers: 0, inputSource: 1}, {ignoreRootScrollFrame: false, isDOMEventSynthesized: true, isAsyncEnabled: true});
return JSON.stringify({ok: true, at: [b.left + x, b.top + y], dpr: win.devicePixelRatio});
"""


#: A window stays in the mediator until it is destroyed, which is after ``closed`` turns true in the page; until then
#: ``getMostRecentWindow`` can still answer it, and :data:`SEND_JS` would click in it.
WINDOWS_JS = """
return JSON.stringify({count: Array.from(Services.wm.getEnumerator("navigator:browser")).length});
"""


#: Asked before every click of the retail driver: the window of the click is the active one of the focus manager. A popup that closes gives the activation back later than it leaves the list of
#: windows, and a click sent in between can be lost. It waits for the window's ``activate`` event, never a fixed time: the argument only bounds a window that is never activated, and the click is sent then
#: with ``came`` "never" in the trace. Every call records the window's activation and the mouse events its document hears, for the message of a failure. With no argument it only answers the record.
FOCUS_JS = """
const [bound] = arguments;
const win = Services.wm.getMostRecentWindow("navigator:browser");
if (!win.__twinEvents) {
  win.__twinEvents = [];
  for (const type of ["activate", "deactivate", "focus", "blur", "mousedown", "mouseup", "click"])
    win.addEventListener(type, e => win.__twinEvents.push([Math.round(win.performance.now()), type, e.target === win ? "window" : String(e.target.localName || e.target.nodeName)]), true);
}
const say = came => {
  if (came) win.__twinEvents.push([Math.round(win.performance.now()), "before a click", came]);
  return JSON.stringify({came, events: win.__twinEvents.slice(-60)});
};
if (!bound) return say(null);
if (Services.focus.activeWindow === win) return say("already active");
return new Promise(resolve => {
  win.addEventListener("activate", () => resolve(say("activate")), {once: true});
  win.setTimeout(() => resolve(say("never")), bound);
  win.focus();
});
"""
#: the bound of the wait for that event, ms: under Marionette's own limit of a script (30 s)
FOCUS_BOUND_MS = 20000


SIZE_JS = """
const win = Services.wm.getMostRecentWindow("navigator:browser");
return JSON.stringify({outer: [win.outerWidth, win.outerHeight], inner: [win.innerWidth, win.innerHeight]});
"""


#: Sets the outer size of the window in DEVICE pixels, from chrome scope: ``WebDriver:SetWindowRect`` takes whole CSS pixels only, and at a display scale of 2 the content area that ours declares
#: (``innerHeight`` 558.5 at 2.0) is an odd number of device pixels, which no whole CSS size of the outer window gives. ``resizeTo`` is this call after the conversion of CSS pixels to device pixels
#: (nsGlobalWindowOuter::SetOuterSize -> nsIBaseWindow.setSize), so the window is the same one.
RESIZE_JS = """
const [width, height] = arguments;
const win = Services.wm.getMostRecentWindow("navigator:browser");
const scale = win.devicePixelRatio;
win.docShell.treeOwner.QueryInterface(Ci.nsIBaseWindow).setSize(Math.round(width * scale), Math.round(height * scale), true);
return JSON.stringify({ok: true});
"""


#: Sizes the window so that its content area (``innerWidth`` x ``innerHeight`` of the chrome window, fractional CSS pixels) is the one asked, and reads the window's own frame in DEVICE pixels in the same
#: chrome read: frame = ``nsIBaseWindow.getSize`` (the whole window, device pixels) less the content area in device pixels (``inner * devicePixelRatio``, whole device pixels as the widget gives them).
#: The window is then set to the asked content area plus that frame, all in device pixels, so an odd number of device pixels (558.5 CSS = 1117 device at a scale of 2) is reachable, which no whole CSS
#: ``outerHeight`` is: ``outerWidth`` and ``outerHeight`` are whole CSS pixels (nsGlobalWindowOuter::GetOuterSize rounds, nsGlobalWindowOuter.cpp:3573), ``innerWidth`` and ``innerHeight`` are not.
CONTENT_JS = """
const [width, height] = arguments;
const win = Services.wm.getMostRecentWindow("navigator:browser");
const scale = win.devicePixelRatio;
const base = win.docShell.treeOwner.QueryInterface(Ci.nsIBaseWindow);
const w = {}, h = {};
base.getSize(w, h);
const frame = [w.value - Math.round(win.innerWidth * scale), h.value - Math.round(win.innerHeight * scale)];
const asked = [Math.round(width * scale) + frame[0], Math.round(height * scale) + frame[1]];
base.setSize(asked[0], asked[1], true);
return JSON.stringify({frame, asked, scale});
"""


#: The bound of the end of a retail session's processes: a guard against a process that does not end (the run is then red, blocked), never the pace of one that does.
SESSION_END_DEADLINE_S = 30.0


def _alive(process: Any) -> bool:
    """Whether ``process`` runs: a process that ended and is not yet reaped (a zombie) is not running."""
    import psutil

    try:
        return process.is_running() and process.status() != psutil.STATUS_ZOMBIE
    except psutil.Error:
        return False


def end_session_processes(root_pid: Optional[int], profile: Optional[str], seconds: float = SESSION_END_DEADLINE_S) -> List[int]:
    """Every process of a retail session ended, and waited for until each is gone (the event that frees what it holds: the log of the browser, the profile); the pids that are still alive after ``seconds``, none when all ended.

    The session's processes are not only the tree of the process ``Popen`` started: on Windows that process is the launcher of Firefox, which ends once it has started the browser and leaves it an orphan (``ppid`` is still its pid,
    ``_dualstack_machine_resolver.ProcessTree``), so ``psutil.Process(root_pid).children()`` finds nothing and the browser, and the log it holds open (``MOZ_LOG_FILE``), outlives the session. The set is the root, every process
    whose command line holds the directory of the profile of this session (the browser; the profile is unique to the session, made by ``mkdtemp``) and every descendant of those, to the fixed point; each is killed and waited for.

    Each number is read as the process that has it NOW. ``psutil.process_iter`` remembers every process it has listed for as long as this process lives: when the system has given the number of a process that ended to the browser,
    it yields the one of before (its command line is read by number, so it is the browser's; it is "not running", so nothing is killed) or leaves the number out of a listing, and the browser stays alive with its log open."""
    import psutil

    marker = os.path.normcase(str(profile)) if profile else None
    known: Dict[int, Any] = {}
    while True:
        found: Dict[int, Any] = {}
        try:
            if root_pid is not None:
                found[root_pid] = psutil.Process(root_pid)
        except psutil.Error:      # the launcher is gone already: the browser it started is found by the profile
            pass
        if marker is not None:
            for pid in psutil.pids():
                try:
                    process = psutil.Process(pid)
                    if any(marker in os.path.normcase(argument) for argument in process.cmdline()):
                        found[pid] = process
                except psutil.Error:
                    pass
        for process in list(found.values()):
            try:
                for child in process.children(recursive=True):
                    found.setdefault(child.pid, child)
            except psutil.Error:
                pass
        fresh = [process for pid, process in found.items() if pid not in known and _alive(process)]
        if not fresh:
            break
        for process in fresh:
            known[process.pid] = process
            try:
                process.kill()
            except psutil.Error:
                pass
    psutil.wait_procs(list(known.values()), timeout=seconds)
    return sorted(pid for pid, process in known.items() if _alive(process))


def keep_the_retail_crash(executable: str, code: Optional[int], since: float) -> Optional[Path]:
    """Linux: a retail browser that a signal ended leaves its record (``ci_crash_evidence.keep_retail_crash``) in ``invpw-evidence/retail-crash/<n>/``, the folder the
    jobs upload, and one line on stderr with the frames; the folder, or None when no signal ended it. It changes no verdict: what was red stays red. Never raises."""
    if code is None or code >= 0 or sys.platform == "win32":
        return None
    try:
        sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
        try:
            import ci_crash_evidence
        finally:
            sys.path.pop(0)
        root = _crash_cores.evidence_root().parent / "retail-crash"
        root.mkdir(parents=True, exist_ok=True)
        folder = Path(tempfile.mkdtemp(prefix="retail-%d-" % -code, dir=str(root)))
        os.chmod(folder, 0o755)
        kept = ci_crash_evidence.keep_retail_crash(executable, code, since, folder)
        print("the retail browser ended with code %d: record in %s; %s" % (code, folder, json.dumps({"record": kept["record"], "modules": (kept["modules"] or [])[:8], "said": kept["said"]})),
              file=sys.stderr, flush=True)
        return folder
    except Exception as failure:  # noqa: BLE001 - evidence never decides a run
        print("the retail browser ended with code %d and its record could not be kept: %r" % (code, failure), file=sys.stderr, flush=True)
        return None


#: The profiles of the sessions open in this process: the Firefox windows of these are the test's own, not a neighbour's.
_OPEN_PROFILES: Set[str] = set()


#: The profile of a hidden session: Windows' occlusion tracking off, as ours, which the core always launches without it (``B149``). With it on, a window of a desktop nobody sees could be
#: judged covered and the browser set aside (its page hidden, its timers slowed), and a comparison of times would read the retail as slow. The covered window that differs from retail is
#: declared and measured elsewhere. stock-test: tests/test_window_occlusion_e2e.py::test_a_covered_window_stays_visible_unless_occlusion_tracking_is_enabled
HIDDEN_PREFS = {"widget.windows.window_occlusion_tracking.enabled": False}


class RetailSession:
    """Retail Firefox 162 with Marionette, headed, one profile; closed with its whole tree."""

    def __init__(self, executable: str, dpr: float, prefs: Optional[Dict[str, Any]] = None,
                 reads_focus: bool = False, hidden: bool = False) -> None:
        """``prefs``: what this case needs of the profile besides :data:`PROFILE_PREFS`.

        ``hidden``: on Windows the browser stands on a desktop of its own with occlusion tracking off (:data:`HIDDEN_PREFS`), as ours with ``headless=True`` does. For a test that compares the times of the two: on the desktop of
        the job one window lies over the other. On Linux nothing changes, the display of a session is already its own. A hidden desktop has no foreground window, so a session
        that reads the focus cannot be hidden."""
        if hidden and reads_focus:
            raise ValueError("a session that reads the focus stays on the desktop of the job: a hidden desktop has no foreground window")
        self.hidden = hidden
        self._desktop: Optional[Any] = None
        self.executable, self.dpr, self.reads_focus = executable, dpr, reads_focus
        self.prefs: Dict[str, Any] = dict(prefs or {})       # of the profile, on top of PROFILE_PREFS
        #: True: the session is the SECOND launch of its profile. A retail browser draws some texts on its first launch as it does not on the later ones, so a reference of what a page draws is never a first launch.
        self.warm = False
        #: Of a warm session: what its first launch also does, for a test that reads pixels (the glyphs, sizes and weights it will read are the ones asked there first).
        self.first_launch_reads: Optional[Callable[["RetailSession"], Any]] = None
        #: Of two readings of :attr:`first_launch_reads` in a row: True when the second says nothing the first did not. A test whose readings hold parts that change by themselves says which do not.
        self.first_launch_holds: Callable[[Any, Any], bool] = operator.eq
        #: Of the launch the session is on: True once ``_font_loader.load_fonts`` saw the font loader start in it.
        self.font_loader_ran = False
        self._context: Optional[str] = None
        self._process: Optional[subprocess.Popen] = None
        self._profile: Optional[str] = None
        self._marionette = None
        self._display: Optional[OwnDisplay] = None
        self._since = time.time()
        self._crash_kept = False
        self._front: Optional[FrontRecord] = None
        _crash_cores.lift_the_core_limit_of_the_session()      # a script that runs outside pytest leaves no core without it

    def _keep_crash(self, code: Optional[int]) -> None:
        if not self._crash_kept and code is not None and code < 0:
            self._crash_kept = True
            keep_the_retail_crash(self.executable, code, self._since)

    def __enter__(self) -> "RetailSession":
        import webfont_probe

        try:
            self._profile = tempfile.mkdtemp(prefix="invpw-retail-")
            _OPEN_PROFILES.add(self._profile)
            self._display = OwnDisplay().__enter__()
            if self.hidden and sys.platform == "win32":
                self._desktop = make_virtual_display()
                self._desktop.start()
            env = self._display.environ(dict(self._base_environment(), MOZ_REMOTE_ALLOW_SYSTEM_ACCESS="1", MOZ_CRASHREPORTER_DISABLE="1"))
            if self.reads_focus and sys.platform == "win32":
                found = neighbours(_OPEN_PROFILES)
                if found:     # one desktop has one foreground window: with a neighbour the reference reads the focus of the neighbour's acts
                    raise RuntimeError("blocked: a Firefox window of another run is on the desktop of the job and this reference reads the focus: %s" % "; ".join(found))
            if self.warm:
                self._launch_and_end_once(env)
            if self.reads_focus and sys.platform == "win32":
                self._front = FrontRecord(_OPEN_PROFILES).start()      # of the launch the session reads, not of the one before it
            self._launch(env)
        except BaseException:
            self.__exit__(None, None, None)
            raise
        return self

    def _base_environment(self) -> Mapping[str, str]:
        """The environment the browser is started with, before the display and Marionette add theirs."""
        return os.environ

    def _profile_prefs(self, prefs: Dict[str, Any]) -> Dict[str, Any]:
        """The preferences the command line writes in the ``user.js`` of the profile."""
        return prefs

    def _ready_environment(self, env: Dict[str, str]) -> Dict[str, str]:
        """The environment of one launch. It is asked for after the command line has written the ``user.js``, so what a session adds to that file is there before the browser reads it."""
        return env

    def _launch(self, env: Dict[str, str], extra: Tuple[str, ...] = ()) -> None:
        """One launch of the browser on the profile of the session, with the session's ``user.js``, up to a Marionette session."""
        import webfont_probe

        prefs = dict(PROFILE_PREFS, **(RETAIL_FOCUS_PREFS if self.reads_focus else {}))
        if self._desktop is not None:
            prefs.update(HIDDEN_PREFS)
        prefs.update(self.prefs)
        prefs["layout.css.devPixelsPerPx"] = str(self.dpr)
        self.font_loader_ran = False      # a new process has not run its font loader
        prefs = self._profile_prefs(prefs)
        log = webfont_probe.open_launch_log(self._profile, self.executable, env)
        try:
            if self._desktop is not None:
                self._process = popen_on(self._desktop.name, _marionette.command(self.executable, self._profile, prefs, *extra), self._ready_environment(env), log)
            else:
                self._process = subprocess.Popen(_marionette.command(self.executable, self._profile, prefs, *extra), env=self._ready_environment(env), stdout=log, stderr=log)
        finally:
            log.close()
        port = webfont_probe.marionette_active_port(Path(self._profile), timeout=120)
        self._marionette = webfont_probe._Marionette(port)
        self._marionette.call("WebDriver:NewSession", {"capabilities": {"alwaysMatch": {}}})

    def _launch_and_end_once(self, env: Dict[str, str]) -> None:
        """The first launch of the profile, when the session is for the second (:attr:`warm`): it draws :data:`WARM_UP_JS`, ends as a user's browser does (the profile is written and unlocked) and leaves nothing running.

        On Windows the process ``Popen`` starts is the launcher of Firefox: ``-wait-for-browser`` keeps it until the browser ends, so the wait of :meth:`quit` is the wait for the browser."""
        self._launch(env, ("-wait-for-browser",) if sys.platform == "win32" else ())
        drawn = self.call("content", "WebDriver:ExecuteScript", {"script": WARM_UP_JS, "args": []})["value"]
        if not drawn:
            raise RuntimeError("blocked: the first launch of the retail profile drew nothing")
        if self.first_launch_reads is not None:
            self._first_launch_reads_until_they_hold()
        self.quit()
        self._marionette.close()
        self._marionette = None
        stuck = end_session_processes(None, self._profile, SESSION_END_DEADLINE_S)
        if stuck:
            raise RuntimeError("blocked: the first launch of the retail profile left the processes %s running" % (stuck,))
        self._process, self._context = None, None
        Path(self._profile, "MarionetteActivePort").unlink(missing_ok=True)      # the port of the launch that ended is not the port of the next

    def _first_launch_reads_until_they_hold(self) -> None:
        """Reads what the first launch reads (:attr:`first_launch_reads`, thrown away) until two readings in a row hold (:attr:`first_launch_holds`), each one
        :data:`FONT_CACHE_WAIT_S` or more after the one before, so what the font cache redraws is behind the launch that is measured. The deadline is a guard against a hang."""
        read = [self.first_launch_reads(self)]

        def pause() -> None:
            time.sleep(FONT_CACHE_WAIT_S)

        def held() -> bool:
            pause()
            read.append(self.first_launch_reads(self))
            return self.first_launch_holds(read[-2], read[-1])

        if not wait_until(held, 120, lambda: None):
            raise RuntimeError("blocked: what the first launch of the retail profile reads never held over %d readings" % len(read))

    def call(self, context: str, command: str, params: Dict[str, Any]) -> Any:
        if self._context != context:
            self._marionette.call("Marionette:SetContext", {"value": context})
            self._context = context
        return self._marionette.call(command, params)

    def set_window_size(self, outer: Tuple[float, float]) -> Dict[str, Any]:
        """Sets the window's outer size to ``outer`` (CSS pixels of the chrome) and reads back the sizes the chrome window answers. The first call also puts it at the origin of the screen.

        Whole numbers go through Marionette (``WebDriver:SetWindowRect``, which takes only those); a size with a fraction (a content area of an odd number of device pixels at a scale of 2) is set
        from chrome scope in device pixels (``RESIZE_JS``)."""
        if all(float(v).is_integer() for v in outer):
            self.call("content", "WebDriver:SetWindowRect", {"x": 0, "y": 0, "width": int(outer[0]), "height": int(outer[1])})
        else:
            self.call("chrome", "WebDriver:ExecuteScript", {"script": RESIZE_JS, "args": [outer[0], outer[1]]})
        read = SIZE_JS
        out: Dict[str, Any] = {}
        for _ in range(int(DEADLINE_S * 10)):
            out = json.loads(self.call("chrome", "WebDriver:ExecuteScript", {"script": read, "args": []})["value"])
            if out["outer"] == [outer[0], outer[1]]:
                break
            time.sleep(0.1)
        return out

    def set_inner_size(self, inner: Tuple[float, float]) -> Dict[str, Any]:
        """Sets the window so that its content area is ``inner`` (CSS pixels of the chrome, fractions allowed) and reads back what the chrome window answers. The window is put at the origin of the screen.

        The frame is read in device pixels through the chrome (``CONTENT_JS``) and the window is set to ``inner`` plus that frame in device pixels. The answer has ``outer`` and ``inner`` (CSS pixels, as
        the window reads them: ``outer`` is whole), ``frame_device`` and ``asked_outer`` (device pixels, and the same in CSS pixels, the last fractional)."""
        self.call("content", "WebDriver:SetWindowRect", {"x": 0, "y": 0})
        asked = json.loads(self.call("chrome", "WebDriver:ExecuteScript", {"script": CONTENT_JS, "args": [inner[0], inner[1]]})["value"])
        out: Dict[str, Any] = {}
        for _ in range(int(DEADLINE_S * 10)):
            out = json.loads(self.call("chrome", "WebDriver:ExecuteScript", {"script": SIZE_JS, "args": []})["value"])
            if out["inner"] == [inner[0], inner[1]]:
                break
            time.sleep(0.1)
        out.update({"frame_device": asked["frame"], "asked_outer_device": asked["asked"], "asked_outer": [asked["asked"][i] / asked["scale"] for i in range(2)]})
        return out

    def quit(self, seconds: float = 90.0) -> int:
        """Ends the browser the way a user's ends: ``Marionette:Quit`` with ``eAttemptQuit`` (the windows are closed, the profile is written and unlocked), then waits for the process to exit. The exit code is returned;
        a browser still running after ``seconds`` is a ``RuntimeError`` (``__exit__`` then ends its tree, which is the old way). The session is not usable afterwards."""
        if self._marionette is None or self._process is None:
            raise RuntimeError("the retail session is not open")
        try:
            self._marionette.call("Marionette:Quit", {"flags": ["eAttemptQuit"]})
        except OSError:      # the browser closed the connection before it answered: it is going
            pass
        try:
            code = self._process.wait(seconds)
            self._keep_crash(code)
            return code
        except subprocess.TimeoutExpired as failure:
            raise RuntimeError("the retail browser did not end in %.0f s after Marionette:Quit" % seconds) from failure

    def __exit__(self, *exc) -> None:
        if self._front is not None:
            self._front.stop(red=bool(exc) and exc[0] is not None)     # before the session is killed: the windows are still there
            self._front = None
        if self._marionette is not None:
            self._marionette.close()
        stuck: List[int] = []
        if self._process is not None:
            self._keep_crash(self._process.poll())      # ended by itself, before we kill what is left of the session
            stuck = end_session_processes(self._process.pid if self._process.poll() is None else None, self._profile, SESSION_END_DEADLINE_S)
            try:
                self._process.wait(SESSION_END_DEADLINE_S)
            except Exception:
                pass
        if self._display is not None:
            self._display.__exit__(None, None, None)
            self._display = None
        if self._desktop is not None:
            self._desktop.stop()
            self._desktop = None
        if self._profile is not None:
            shutil.rmtree(self._profile, ignore_errors=True)
            _OPEN_PROFILES.discard(self._profile)
            import webfont_probe

            webfont_probe.remove_launch_log(self._profile)
        if stuck:      # a process the session started that does not end holds files (the log of the browser among them): the run is red with its name, never a verdict of the comparison
            raise RuntimeError("blocked: the retail session could not end its processes %s in %.0f s" % (stuck, SESSION_END_DEADLINE_S))


class RetailDriver(Driver):
    kind = "retail"

    def __init__(self, session: RetailSession) -> None:
        self.session = session
        self.chrome = RetailChrome(session)

    def goto(self, url: str) -> None:
        self.session.call("content", "WebDriver:Navigate", {"url": url})
        wait_until(lambda: self.eval("document.readyState") == "complete", DEADLINE_S, lambda: self.wait_for_timeout(100))

    def eval(self, expression: str) -> Any:
        value = self.session.call("content", "WebDriver:ExecuteScript", {"script": "return JSON.stringify(%s);" % expression, "args": []})["value"]
        return json.loads(value) if value is not None else None

    def eval_in_frame(self, expression: str) -> Any:
        """Through Marionette: the first frame element becomes the context of the script, and the top document is the context again when the read ends."""
        found = self.session.call("content", "WebDriver:FindElement", {"using": "css selector", "value": "iframe"})["value"]
        self.session.call("content", "WebDriver:SwitchToFrame", {"id": found})
        try:
            value = self.session.call("content", "WebDriver:ExecuteScript", {"script": "return JSON.stringify(%s);" % expression, "args": []})["value"]
        finally:
            self.session.call("content", "WebDriver:SwitchToParentFrame", {})
        return json.loads(value) if value is not None else None

    def _send(self, kind: str, x: float, y: float, button: int = 0, clicks: int = 0) -> Dict[str, Any]:
        return self.chrome.script(SEND_JS, (kind, x, y, button, clicks))

    def move(self, x: float, y: float, steps: int = 1) -> None:
        # the pointer comes to the point in ``steps`` moves from the last one it made (a move to the point it is on makes no event, as on every browser)
        last = getattr(self, "_at", (x - 1, y - 1))
        for i in range(1, steps + 1):
            self._send("mousemove", last[0] + (x - last[0]) * i / steps, last[1] + (y - last[1]) * i / steps)
        self._at = (x, y)

    def trace(self) -> str:
        return "the retail window's events [ms, event, target]: %s" % json.dumps(self.chrome.script(FOCUS_JS, (0,))["events"])

    def click(self, x: float, y: float) -> None:
        self.chrome.script(FOCUS_JS, (FOCUS_BOUND_MS,))
        self.move(x, y)
        down = self._send("mousedown", x, y, 0, 1)
        self._send("mouseup", x, y, 0, 1)
        # the point goes to the window's widget in CSS pixels of the chrome (the content area's place added); the device point is that times the chrome's scale
        at, scale = down.get("at"), down.get("dpr")
        self.last_click = {"point": at, "unit": "CSS pixels of the chrome window, as Window.synthesizeMouseEvent takes them",
                           "device": [at[0] * scale, at[1] * scale] if at and scale else None}

    def windows(self) -> int:
        return self.chrome.script(WINDOWS_JS)["count"]

    def wait_for_timeout(self, ms: int) -> None:
        time.sleep(ms / 1000.0)


def size_by_content(session: Any, ours_inner: Any) -> Tuple[list, Dict[str, Any]]:
    """``(asked, got)``: the retail window sized so that its content area (``inner``) is the one of ours, whatever its frame is.

    Ours declares a frame of its own (the one of a Windows window), and the retail window has the one of its system and display (none on Xvfb without a window manager, 8x4 CSS pixels at a scale of 2 on
    a Windows runner), so the same OUTER size is not the same content area. The frame is read in exact device pixels through the chrome (``RetailSession.set_inner_size``) and the window is asked
    ours' inner size plus that frame. ``asked`` is the outer size asked (CSS pixels, fractional when the device pixels are odd at the scale), ``got`` what the window answers to it. The outer size the
    window reads back is not compared with ``asked``: ``outerWidth`` and ``outerHeight`` are whole CSS pixels (nsGlobalWindowOuter::GetOuterSize rounds, nsGlobalWindowOuter.cpp:3573), ``innerWidth``
    and ``innerHeight`` are fractional, so a content area of an odd number of device pixels at a scale of 2 has no outer size that reads back as asked."""
    got = session.set_inner_size((ours_inner[0], ours_inner[1]))
    return list(got["asked_outer"]), got


def run_retail_twin(case: str, firefox_binary: str, measure: Callable[[Driver], Dict[str, Any]],
                    prefs: Optional[Dict[str, Any]] = None, reads_focus: bool = False, warm_measure: bool = False,
                    warm_holds: Callable[[Any, Any], bool] = operator.eq) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """(retail's record, ours): the same ``measure(driver)`` on our engine and on the retail reference, one browser at a time. Needs MOZ_REMOTE_ALLOW_SYSTEM_ACCESS=1 for ours.

    Ours goes first, for its window: the retail window is given the SAME content area as ours (the maximized window of the case's declared screen, as ``launch_case`` makes it, read from the chrome
    window's ``innerWidth`` and ``innerHeight``) by ``size_by_content``: ours' inner size plus the frame the retail window shows, read in device pixels. The inner sizes both chrome windows answer are
    compared before anything is measured: when they differ the verdict is BROKEN CONTROL, not a finding about ours. The outer size the retail window reads back is not a condition (it is whole CSS
    pixels). Both sizes are in each record (``scales.chrome_outer``, ``scales.chrome_inner``), with the outer size the retail window was asked (``scales.window_asked_outer``).

    The retail reference is the SECOND launch of its profile (``RetailSession.warm``): its first launch draws text and ends before the session that is measured starts, because a retail browser draws some texts on its first launch as it
    does not on the later ones. ``warm_measure``: the first launch also runs ``measure``, for a test whose readings are pixels of the glyphs it asks for, again until two readings in a row hold (``warm_holds``, :data:`FONT_CACHE_WAIT_S`)."""
    executable = retail_executable()
    prefs = dict(prefs or {})       # of both browsers, on top of what the twin needs
    with launch_case(firefox_binary, case, **_marionette.launch({**PRODUCT_FOCUS_PREFS, **prefs})) as browser:
        page = browser.new_page()       # first: the window the session below waits for
        chrome = Chrome(page)
        try:
            ours = measure(PlaywrightDriver(page, chrome))
        finally:
            chrome.close()
    reference = RetailSession(executable, CASES[case][0], reads_focus=reads_focus)
    reference.prefs = dict(prefs or {})
    reference.warm = True       # the reference is the second launch of its profile, never the first
    if warm_measure:
        reference.first_launch_reads = lambda session: measure(RetailDriver(session))
        reference.first_launch_holds = warm_holds
    with reference as session:
        asked, got = size_by_content(session, ours["scales"]["chrome_inner"])
        if got.get("inner") != ours["scales"]["chrome_inner"]:
            raise BrokenControl("BROKEN CONTROL, no finding about ours: the retail window was asked the outer size %r (the content area of ours %r plus its own frame; the outer size of ours is %r) and answers outer %r and inner %r; "
                                "ours has inner %r (case %s)"
                                % (asked, ours["scales"]["chrome_inner"], ours["scales"]["chrome_outer"], got.get("outer"), got.get("inner"), ours["scales"]["chrome_inner"], case))
        retail = measure(RetailDriver(session))
    retail["scales"]["window_asked_outer"] = asked
    return retail, ours
