"""One launch of one browser for one block of the trials of the scenes that share a keyboard layout.

    python tests/bench/browser.py <plan.json>

The retail arm is the official Firefox, driven through Marionette for the size of its window, the load of the page and where its
content and the buttons of its toolbar stand, and through the mouse and keyboard of the system for the gestures. Every
other arm is ours, driven by the commands of the client. The broken arm is the one before it with each gesture of a family
broken on purpose, every press held longer and every scene asked for twice: the table must show the three of them.

Each stage of a launch is written in ``steps.jsonl`` of the records, and a launch still running ``stuck`` seconds after it
began leaves where each of its threads stands in ``stuck-<arm>-<block>-<layout>.txt``, before the bench kills it.
"""
from __future__ import annotations

import json
import os
import re
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]

import _stack_watchdog  # noqa: E402  of tests/: the dump of a stuck process, written holding the GIL
import scene as scenes  # noqa: E402
from hand import hand  # noqa: E402

#: Where the content of the window of the retail browser and the buttons of its toolbar stand, its size and its scale.
ORIGIN = """
const win = Services.wm.getMostRecentWindow("navigator:browser");
win.focus();
const box = win.gBrowser.selectedBrowser.getBoundingClientRect();
const middle = id => { const b = win.document.getElementById(id).getBoundingClientRect();
  return [win.mozInnerScreenX + b.left + b.width / 2 - (win.mozInnerScreenX + box.left),
          win.mozInnerScreenY + b.top + b.height / 2 - (win.mozInnerScreenY + box.top)]; };
return JSON.stringify({x: win.mozInnerScreenX + box.left, y: win.mozInnerScreenY + box.top, dpr: win.devicePixelRatio,
                       size: [box.width, box.height],
                       back: middle("back-button"), reload: middle("reload-button")});
"""
PIN = {"screen.width": 1920, "screen.height": 1080, "screen.dpr": 1.0}
SEED = 42
LOCALES = {"us": "en-US", "fr": "fr-FR"}
#: The retail browser has the user of the same layout: these are the languages of its settings. Ours is launched with the
#: locale of the layout, which gives it them.
LANGUAGES = {"us": {}, "fr": {"intl.accept_languages": "fr-FR, fr, en-US, en"}}
#: How much longer the broken form holds a press, in ms.
LATE = 60


def brief(error: BaseException) -> str:
    """The class of an error and its first line, with nothing of the text of the engine in it."""
    first = (str(error).strip().splitlines() or [""])[0][:200]
    if re.search(r"juggler|chrome://|resource://|Page\.|Runtime\.|Browser\.|tk1\.", first, re.I):
        first = "(text held back)"
    return "%s: %s" % (type(error).__name__, first)


def to_the_front() -> None:
    if sys.platform == "win32":
        from _foreign_window import browser_window, take_the_front

        window = browser_window()
        assert window and take_the_front(window), "the window of the browser did not get the front of the desktop"


class Retail:
    def __init__(self, session, url: str) -> None:
        from _retail_reference import RetailDriver

        self.session, self.points = session, {}
        self.driver = RetailDriver(session)
        self.hand = hand()
        self.driver.goto(url)  # the toolbars of a page of a site, not of the start page
        self.first = session.call("content", "WebDriver:GetWindowHandle", {})["value"]
        self.origin = self._size_the_content()
        to_the_front()
        self.at = None
        self.held: set = set()

    def _size_the_content(self) -> dict:
        """The window is sized so that the page, under its toolbars, is ``CONTENT``."""
        def read() -> dict:
            answer = self.session.call("chrome", "WebDriver:ExecuteScript", {"script": ORIGIN, "args": []})
            return json.loads(answer["value"])

        width, height = scenes.CONTENT
        asked, steady, seen = [width, height], 0, []
        self.session.set_inner_size(tuple(asked))
        for _ in range(100):
            origin = read()
            if origin["size"] == [width, height]:
                steady += 1
                if steady == 10:
                    return origin
            else:
                # the toolbars of a window under a certain height are shorter, and they change after the resize: the
                # window is corrected by what is missing until the content stays
                steady = 0
                seen.append(origin["size"])
                asked = [asked[0] + width - origin["size"][0], asked[1] + height - origin["size"][1]]
                self.session.set_inner_size(tuple(asked))
            time.sleep(0.1)
        raise AssertionError("the content of the retail browser does not stay %s: %s" % ([width, height], seen[-4:]))

    def _move(self, x: float, y: float) -> None:
        self.hand.move((self.origin["x"] + x) * self.origin["dpr"], (self.origin["y"] + y) * self.origin["dpr"])
        self.at = (x, y)

    def _glide(self, x: float, y: float) -> None:
        """A hand does not jump: twelve movements on the straight line, about 150 ms."""
        from_x, from_y = self.at
        for step in range(1, 13):
            self._move(from_x + (x - from_x) * step / 12, from_y + (y - from_y) * step / 12)
            time.sleep(0.012)

    def rest(self) -> None:
        if self.at is None:
            self._move(*scenes.REST)
        else:
            self._glide(*scenes.REST)

    def release(self) -> None:
        for code in list(self.held):
            self.up(code, "")

    def goto(self, url: str) -> None:
        self.driver.goto(url)

    def close_others(self) -> None:
        """Every tab and window but the one of the trials."""
        handles = self.session.call("content", "WebDriver:GetWindowHandles", {})
        others = [handle for handle in handles if handle != self.first]
        for handle in others:
            self.session.call("content", "WebDriver:SwitchToWindow", {"handle": handle, "focus": True})
            self.session.call("content", "WebDriver:CloseWindow", {})
        if others:
            self.session.call("content", "WebDriver:SwitchToWindow", {"handle": self.first, "focus": True})

    def _press(self, hold: int) -> None:
        self.hand.button(True)
        time.sleep(hold / 1000.0)
        self.hand.button(False)

    def click(self, name: str, hold: int) -> None:
        self._glide(*self.points[name])
        self._press(hold)

    mouseclick = frameclick = click

    def dblclick(self, name: str, hold: int) -> None:
        self._glide(*self.points[name])
        self._press(hold)
        time.sleep(hold / 1000.0)
        self._press(hold)

    def down(self, code: str, key: str) -> None:
        self.held.add(code)
        self.hand.key(code, True)

    def up(self, code: str, key: str) -> None:
        self.hand.key(code, False)
        self.held.discard(code)

    def back(self) -> None:
        self._glide(*self.origin["back"])
        self._press(80)

    def reload(self) -> None:
        self._glide(*self.origin["reload"])
        self._press(80)


class Ours:
    def __init__(self, page) -> None:
        self.page, self.points = page, {}
        self.held: set = set()

    def rest(self) -> None:
        self.page.mouse.move(*scenes.REST)

    def release(self) -> None:
        for key in list(self.held):
            self.up("", key)

    def goto(self, url: str) -> None:
        self.page.goto(url)

    def close_others(self) -> None:
        others = [page for page in self.page.context.pages if page is not self.page]
        for page in others:
            page.close()
        if others:
            self.page.bring_to_front()

    def click(self, name: str, hold: int) -> None:
        self.page.click("#" + name, delay=hold)

    def dblclick(self, name: str, hold: int) -> None:
        self.page.dblclick("#" + name, delay=hold)

    def mouseclick(self, name: str, hold: int) -> None:
        self.page.mouse.click(*self.points[name], delay=hold)

    def frameclick(self, name: str, hold: int) -> None:
        self.page.frame_locator("iframe").locator("#" + name).click(delay=hold)

    def down(self, code: str, key: str) -> None:
        self.held.add(key)
        self.page.keyboard.down(key)

    def up(self, code: str, key: str) -> None:
        self.page.keyboard.up(key)
        self.held.discard(key)

    def back(self) -> None:
        self.page.go_back()

    def reload(self) -> None:
        self.page.reload()


class Broken(Ours):
    """A form broken on purpose: one way per family of the scenes with ``BREAK``, and in all of them a time (every press
    held ``LATE`` ms longer) and a request (the page of the scene asked for once more)."""

    family = ""

    def goto(self, url: str) -> None:
        super().goto(url)
        if "/scene/" in url:
            self.page.evaluate("() => fetch(location.href).then(r => r.text())")

    def up(self, code: str, key: str) -> None:
        time.sleep(LATE / 1000.0)
        super().up(code, key)

    def dblclick(self, name: str, hold: int) -> None:
        self.page.click("#" + name, delay=hold + LATE, click_count=3)  # clicks: one click too many

    def down(self, code: str, key: str) -> None:
        if self.family != "keys":
            super().down(code, key)
            return
        self.page.keyboard.down("Shift")  # keys: a modifier nobody pressed
        super().down(code, key)
        self.page.keyboard.up("Shift")

    def mouseclick(self, name: str, hold: int) -> None:
        super().mouseclick(name, hold + LATE)
        if self.family == "select":  # a choice nobody made
            self.page.select_option("#" + name, index=1)

    def click(self, name: str, hold: int) -> None:
        if self.family == "navigation":  # a link that is not clicked but loaded
            self.page.goto(self.page.eval_on_selector("#" + name, "a => a.href"))
            return
        if self.family == "paint":  # a picture that is not the one drawn
            self.page.evaluate("window.red = 0")
        super().click(name, hold + LATE)

    def frameclick(self, name: str, hold: int) -> None:
        self.page.frame_locator("iframe").locator("#" + name).click(delay=hold + LATE, click_count=2)


def mark(plan: dict, what: str) -> None:
    """Where a launch has got to."""
    line = {"arm": plan["arm"], "block": plan["block"], "layout": plan["layout"], "step": what, "at": time.time()}
    with (Path(plan["records"]) / "steps.jsonl").open("a", encoding="utf-8") as file:
        file.write(json.dumps(line) + "\n")


def trials(gestures, plan, wanted: dict) -> None:
    out = Path(plan["records"]) / "trials.jsonl"
    site = "http://127.0.0.1:%d" % plan["port"]
    for name, module in wanted.items():
        gestures.points = module.POINTS
        gestures.family = getattr(module, "BREAK", "")
        for number, draws in scenes.trials(name, module, plan["machine"], plan["block"]):
            key = "%s.%s.%s.%s.%d" % (plan["os"], name, plan["arm"], plan["machine"], number)
            record = {"key": key, "os": plan["os"], "scene": name, "arm": plan["arm"], "block": plan["block"],
                      "error": None, "t0": None, "t1": None}
            mark(plan, "%s %d" % (name, number))
            try:
                gestures.rest()
                gestures.goto("%s/scene/%s?key=%s" % (site, name, key))
                time.sleep(0.25)
                if getattr(module, "BEFORE", None):
                    scenes.play(module.BEFORE, [], gestures)
                    time.sleep(0.25)
                record["t0"] = time.time() * 1000
                scenes.play(module.STEPS, draws, gestures)
                time.sleep(0.45)
                record["t1"] = time.time() * 1000  # what comes after is the bench leaving the page
            except Exception as error:  # noqa: BLE001  one trial that fails is a row of the table, not the end of the block
                record["error"] = brief(error)
            with out.open("a", encoding="utf-8") as file:
                file.write(json.dumps(record) + "\n")
            # the page is left, and hands over what it heard, before the pointer goes back to rest
            try:
                gestures.release()
                gestures.goto(site + "/end")
            except Exception as error:  # noqa: BLE001
                print("::warning::%s: %s" % (name, brief(error)))
            # a tab or a window that a trial leaves in front takes the gestures of the next ones; closed only now that the
            # page has handed over what it heard: the closing is no part of the measure
            try:
                gestures.close_others()
            except Exception as error:  # noqa: BLE001
                print("::warning::%s: %s" % (name, brief(error)))
    time.sleep(0.5)


def main() -> None:
    plan = json.loads(Path(sys.argv[1]).read_text("utf-8"))
    stuck = Path(plan["records"]) / ("stuck-%s-%d-%s.txt" % (plan["arm"], plan["block"], plan["layout"]))
    with stuck.open("w", encoding="utf-8") as threads:
        _stack_watchdog.arm(stuck.stem, plan["stuck"], file=threads, announce=False)
        try:
            launch(plan)
        finally:
            _stack_watchdog.cancel()
    if not stuck.stat().st_size:
        stuck.unlink()


def launch(plan: dict) -> None:
    mark(plan, "launch")
    wanted = scenes.load(plan["scenes"])
    layout = plan["layout"]
    if plan["kind"] == "retail":
        import _stock_twin
        from _retail_reference import RetailSession, retail_executable

        _stock_twin.on_linux = lambda: False  # every browser of the bench stands on the display of the job
        with RetailSession(retail_executable(), 1.0, prefs=LANGUAGES[layout]) as session:
            mark(plan, "the session is up")
            gestures = Retail(session, "http://127.0.0.1:%d/end" % plan["port"])
            mark(plan, "the window is ready")
            if layout != "us":
                gestures.hand.layout(layout)
            try:
                trials(gestures, plan, wanted)
            finally:
                if layout != "us":
                    gestures.hand.layout("us")
    else:
        from invisible_playwright import InvisiblePlaywright

        engine = plan["engine"]  # the arm whose engine, core and package this one runs on
        os.environ["INVISIBLE_SEAL_FILE"] = os.environ["SEAL_" + engine]
        # out of the window of ours: the mouse of the system must not speak to it
        hand().move(1915, 1075)
        with InvisiblePlaywright(seed=SEED, pin=PIN, locale=LOCALES[layout], binary_path=os.environ["EXE_" + engine],
                                 headless=False) as browser:
            page = browser.new_page(viewport={"width": scenes.CONTENT[0], "height": scenes.CONTENT[1]})
            mark(plan, "the session is up")
            page.goto("http://127.0.0.1:%d/end" % plan["port"])
            to_the_front()
            mark(plan, "the window is ready")
            trials((Broken if plan["kind"] == "broken" else Ours)(page), plan, wanted)


if __name__ == "__main__":
    try:
        main()
    except BaseException as error:  # noqa: BLE001  the traceback of a launch can carry the text of the engine
        print("BLOCK FAILED %s" % brief(error))
        sys.exit(1)
