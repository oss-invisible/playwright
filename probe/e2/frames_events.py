"""The events a client hears of pages with frames, popups and navigations, and what it can ask after them, with copies of the engine.

The copy ``stock`` is not a copy: Playwright as published with its own Firefox. It is launched first and every copy is
compared with it too (``compare-stock``). The scenes ``cold_*`` load each round a host never loaded before, so that the
first document of a new process is asked, and declare to the client only what each one names. A copy whose name starts
with ``gp9``, ``gp10``, ``gp11``, ``gp13``, ``gp14``, ``gp15`` or ``gp16`` runs with ``E2_ASK_FRAME`` set (ask_frame.py).

With ``E2_LISTEN=1`` every document served writes a console line and throws an error in its first scripts, and every page a
scene watches is listened to for both. The lines are compared apart, against the same references: ``lines``, which ones were
heard and how often; ``order``, for each one whether DOMContentLoaded, load and the commit of a document of its path came
before it. ``exact``, ``frame`` and ``own`` leave them out.

``frames_events.py <folder of the copies> <reference> <copy>...``. Each scene is loaded ROUNDS times with each copy. Lines: ``EVENTS <scene>
<copy> x<times> <sequence>`` for every distinct sequence, then for every copy against the reference ``SAME`` or ``DIFF`` three ways:
``exact``, the whole sequence; ``frame``, the events of each frame among those of no frame; ``own``, the events of each frame alone and
those of no frame alone. The reference is the copy of today, DOMContentLoaded included; the slow scenes add ``dcl:early`` or
``dcl:late`` and the late scene ``late:heard`` or ``late:silent``. For a copy whose ``own`` differs, ``EVENTS trace`` lines are what its parent process heard of the web progress in its first round (the file named by
``E2_TRACE``). A sequence holds numbers of frames, names, statuses and paths of the pages of this file only; of an error only its type
leaves the machine (the copies run texts that are not published).
"""
from __future__ import annotations

import itertools
import json
import os
import re
import socket
import sys
import tempfile
import threading
import time
from collections import Counter
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

#: E2_ROUNDS and E2_SCENES (names) make a short round
ROUNDS = int(os.environ.get("E2_ROUNDS") or 3)
ONLY = os.environ.get("E2_SCENES", "").split()
#: E2_LISTEN=1: every document says a line and throws, and the watched pages are listened to for both
LISTEN = os.environ.get("E2_LISTEN") == "1"
#: E2_PIPE=1: for every document of a copy, how many DOMContentLoaded and load the engine sends the client on the pipe
PIPE = os.environ.get("E2_PIPE") == "1"
SETTLE_MS = 1500
#: seconds the image of a slow scene is held
SLOW_S = 4
#: seconds a resource that never ends is held: longer than any scene waits
NEVER_S = 60
#: seconds the script of a frame is held, which holds back its DOMContentLoaded
DEFER_S = 1
HEAD = "<!doctype html><meta charset=utf-8>"
#: ms a call of a scene waits at most
WAIT_MS = 10000
AFTER_LOAD = "<script>addEventListener('load',()=>setTimeout(()=>{%s},100));</script>"
#: what names a document in its lines: the query of a cold scene holds a host that changes at every round
WHERE = "location.pathname+(location.search.startsWith('?o=')?'':location.search)"
SAYS = ("<script>console.log('L '+%s)</script><script>throw new Error('E '+%s)</script>" % (WHERE, WHERE)) if LISTEN else ""
#: what the pages of this file say; any other text stays on the machine
MINE = re.compile(r"^(?:L |E |first-|boom-|obj-|unreachable code|in-worker|late-|timer-|expected expression)")


def mine(text):
    return text if MINE.match(text) else "other"


def scenes(port):
    other = "http://127.0.0.2:%d" % port
    append = "const f=document.createElement('iframe');f.name='%s';%sdocument.body.appendChild(f);"
    return {
        "many": "".join("<iframe name=f%d src=/leaf?%d></iframe>" % (i, i) for i in range(20)),
        # the same with every request of a frame intercepted by the client
        "routed": "".join("<iframe name=f%d src=/leaf?%d></iframe>" % (i, i) for i in range(20)),
        "nested": "<iframe name=a src=/mid></iframe><iframe name=b src=/leaf></iframe><iframe name=c src='%s/mid'></iframe>" % other,
        "script": "<body><script>{%s}{%s}{%sf.remove();}</script><p>end</p>" % (
            append % ("blank", ""), append % ("sourced", "f.src='/leaf';"), append % ("gone", "f.src='/leaf';")),
        "handlers": "<iframe name=first src=/leaf></iframe><script>addEventListener('DOMContentLoaded',()=>{%s});addEventListener('load',()=>{%s});</script>" % (
            append % ("at_dcl", "f.src='/leaf';"), append % ("at_load", "f.src='/leaf';")),
        "pushed": "<iframe name=p src=/leaf></iframe><script>history.pushState({},'','/pushed');</script>",
        "hashed": "<iframe name=h src=/leaf></iframe><script>location.hash='here';</script><p>end</p>",
        "removed": "<iframe name=r1 src=/leaf></iframe><iframe name=r2 src='%s/leaf'></iframe><script>document.querySelector('[name=r1]').remove();</script><iframe name=r3 src=/leaf></iframe>" % other,
        "srcless": "<iframe name=s></iframe><iframe name=t srcdoc='<p>x</p>'></iframe><script>frames[0].document.body.textContent='written';</script>",
        "blank": "<iframe name=k src=about:blank></iframe><p>end</p>",
        "nameid": ("<iframe id=onlyid src=/leaf></iframe><iframe name=named id=other src=/leaf></iframe><iframe id=bare></iframe>"
                   "<iframe id=far src='%s/leaf'></iframe><iframe name=kept src=/leaf></iframe>" % other) + AFTER_LOAD % (
            "const k=frames.kept;k.name='changed';k.location.reload();const o=document.getElementById('onlyid');o.id='renamed';o.src='/leaf?2';"),
        # a frame and a main document whose DOMContentLoaded is seconds before their load
        "slowsub": "<iframe name=s src=/slow-leaf></iframe>",
        "slowmain": "<p>main</p><img src=/slow>",
        # a frame still loading when it is asked: its DOMContentLoaded is after DEFER_S and long before its load
        "midsub": "<iframe name=s src=/mid-leaf></iframe>",
        # a frame appended when the client asks nothing and only waits for its event
        "late": "<p>x</p><script>addEventListener('load',()=>setTimeout(()=>{%s},3000));</script>" % (append % ("late", "f.src='/leaf';")),
        "opened": "<iframe name=o src=/leaf></iframe>" + AFTER_LOAD % (
            "const d=frames[0].document;d.open();d.write('<p>again</p>');d.close();setTimeout(()=>{document.open();document.write('<p>top again</p>');document.close();},200);"),
        "nocontent": "<iframe name=n src=/leaf></iframe>" + AFTER_LOAD % "frames[0].location.href='/nothing';setTimeout(()=>{location.href='/nothing';},300);",
        "download": "<iframe name=d src=/leaf></iframe>" + AFTER_LOAD % "frames[0].location.href='/file';setTimeout(()=>{location.href='/file';},300);",
        "history": "<iframe name=b src=/leaf></iframe><p>end</p>",
        # set_content on a page, and on a frame, that have loaded
        "written": "<p>main</p>",
        "written_frame": "<iframe name=w src=/leaf></iframe><p>end</p>",
        # set_content whose load is seconds after its DOMContentLoaded
        "written_slow": "<p>main</p>",
        "popup_url": "<p>opener</p>" + AFTER_LOAD % "window.open('/leaf','win');",
        "popup_bare": "<p>opener</p>" + AFTER_LOAD % "window.open();",
        "popup_written": "<p>opener</p>" + AFTER_LOAD % ("const w=window.open();w.document.write('<p>written</p>%s');w.document.close();"
                                                        % ("<script>console.log(\\'L /written\\')<\\/script>" if LISTEN else "")),
        # window.name of a frame changed by its own script, and by its parent's, before another document of it
        "winname": "<iframe name=same src=/selfname></iframe><iframe src=/selfname></iframe><iframe src='%s/selfname'></iframe>" % other + AFTER_LOAD % (
            "const w=document.querySelector('[name=same]').contentWindow;w.name='later';w.location.reload();"),
        # frames in a page with a resource that never ends: DOMContentLoaded comes, load never does
        "never": "<iframe name=n1 src=/leaf></iframe><iframe name=n2 src='%s/leaf'></iframe><img src=/never>" % other,
        # a popup whose first document says its lines and navigates at once
        "popup_nav": "<p>opener</p>" + AFTER_LOAD % "window.open('/popnav','win');",
        # a frame that removes itself after its lines, and one of another site removed by the page when it says so
        "removed_line": ("<script>addEventListener('message',()=>{const f=document.querySelector('[name=x]');if(f)f.remove();});</script>"
                         "<iframe name=g src=/selfgone></iframe><iframe name=x src='%s/byebye'></iframe><p>end</p>" % other),
    }


def about_blank(page, base, url):
    page.goto("about:blank")
    page.wait_for_timeout(500)
    page.goto(url)


def back_and_forward(page, base, url):
    page.goto(base + "/leaf")
    page.wait_for_timeout(300)
    page.go_back()
    page.wait_for_timeout(500)
    page.go_forward()
    page.wait_for_timeout(300)
    page.go_back()


def waited(page, url, of_frame, not_before=0.0):
    """Whether the DOMContentLoaded waited for comes long before the load, which the slow image holds back."""
    page.goto("about:blank")
    started = time.monotonic()
    page.goto(url, wait_until="domcontentloaded")
    how = ""
    if of_frame:
        while (len(page.frames) < 2 or not page.frames[-1].url.endswith("-leaf")) and time.monotonic() - started < SLOW_S:
            page.wait_for_timeout(50)
        # what the package would do before it waits for a frame: one question to it, which makes the agent of a copy
        # that has none there yet; a document past loading is answered by the question itself
        frame = page.frames[-1]
        if frame.evaluate("document.readyState") == "loading":
            frame.wait_for_load_state("domcontentloaded")
            how = ":event"
        else:
            how = ":answer"
    spent = time.monotonic() - started
    page.wait_for_load_state("load")
    return "dcl:" + ("before" if spent < not_before else "early" if spent < SLOW_S / 2 else "late") + how


def late_frame(page, base, url):
    try:
        with page.expect_event("framenavigated", timeout=5000):
            pass                                                # nothing is asked: the client only waits
    except Exception:  # noqa: BLE001
        return "late:silent"
    return "late:heard"


def frame_loads(page, base, url):
    done = 0
    for frame in page.frames[1:]:
        try:
            frame.wait_for_load_state("load", timeout=5000)
            done += 1
        except Exception:  # noqa: BLE001
            pass
    return "sub-load ok:%d of %d" % (done, len(page.frames) - 1)


def rewritten(page, base, url, of_frame=False):
    """set_content on a document that has loaded, waiting for each of the two states."""
    said = []
    for state in ("load", "domcontentloaded"):
        frame = page.frames[-1] if of_frame else page.main_frame
        try:
            frame.set_content("<p>set-%s</p>" % state, wait_until=state)
            said.append("set:%s:%s" % (state, asked(frame, "() => document.body.textContent")))
        except Exception as error:  # noqa: BLE001
            said.append("set:%s:%s" % (state, type(error).__name__))
    return " ".join(said)


def rewritten_slow(page, base, url):
    """set_content with an image the server holds: which of the two states each call returns at, and the load after."""
    said = []
    complete = "() => String(document.images[0].complete)"
    for state in ("load", "domcontentloaded"):
        started = time.monotonic()
        try:
            page.set_content("<p>s</p><img src=/slow?%s>" % state, wait_until=state)
            when = "late" if time.monotonic() - started >= SLOW_S / 2 else "early"
            said.append("set:%s:%s:complete=%s" % (state, when, asked(page.main_frame, complete)))
            if state == "domcontentloaded":
                page.wait_for_load_state("load")
                said.append("then:load:complete=%s" % asked(page.main_frame, complete))
        except Exception as error:  # noqa: BLE001
            said.append("set:%s:%s" % (state, type(error).__name__))
    return " ".join(said)


def dialog_line(browser, base, path):
    """A line written before a dialog the client has not answered: how many lines it has heard while it is open."""
    said = []
    page = browser.new_page()
    try:
        page.set_default_timeout(WAIT_MS)
        watch(page, said)
        dialogs = []
        page.on("dialog", lambda d: dialogs.append(d))
        page.goto(base + path, wait_until="commit")
        started = time.monotonic()
        while not dialogs and time.monotonic() - started < 6:
            page.wait_for_timeout(50)
        page.wait_for_timeout(SETTLE_MS)
        said.append("| open:%d lines:%d dialogs" % (sum(1 for t in said if LOG.match(t)), len(dialogs)))
        if dialogs:
            dialogs[0].accept()
        said.append("| closed:%s" % asked(page.frames[-1], "() => String(window.after)"))
        page.wait_for_timeout(SETTLE_MS)
    except Exception as error:  # noqa: BLE001
        said.append("ERROR %s" % type(error).__name__)
    finally:
        sequence = " ".join(said)
        try:
            page.close()
        except Exception:  # noqa: BLE001
            pass
    return sequence


def frame_goto(browser, base, site):
    """``frame.goto`` to the DOMContentLoaded of a document whose image the server holds; nothing is asked of the
    frame before."""
    said = []
    page = browser.new_page()
    try:
        page.set_default_timeout(WAIT_MS)
        watch(page, said)
        other = base.replace("127.0.0.1", site)
        page.goto(base + "/framegoto?" + site)
        frame = page.frames[-1]
        started = time.monotonic()
        response = frame.goto(other + "/slow-leaf", wait_until="domcontentloaded")
        spent = time.monotonic() - started
        said.append("| framegoto:%s:%s" % ("early" if spent < SLOW_S / 2 else "late",
                                           "None" if response is None else response.status))
        frame.wait_for_load_state("load")
        said.append("| then:%s" % asked(frame, "() => String(document.images[0].complete)"))
    except Exception as error:  # noqa: BLE001
        said.append("ERROR %s" % type(error).__name__)
    finally:
        sequence = " ".join(said)
        try:
            page.close()
        except Exception:  # noqa: BLE001
            pass
    return sequence


def dialog(browser, base, ask_first):
    """A dialog the client has not answered: whether the page answers a question while it is open, and after."""
    said = []
    page = browser.new_page()
    try:
        page.set_default_timeout(WAIT_MS)
        watch(page, said)
        dialogs = []
        page.on("dialog", lambda d: dialogs.append(d))   # with a listener the client does not answer by itself
        page.goto(base + "/dialog")
        if ask_first:
            said.append("| asked:%s" % asked(page.main_frame, "1"))
        started = time.monotonic()
        while not dialogs and time.monotonic() - started < 6:
            page.wait_for_timeout(50)
        if dialogs:
            try:
                page.wait_for_function("() => 1", timeout=2000)
                said.append("| open:answers")
            except Exception as error:  # noqa: BLE001
                said.append("| open:%s" % type(error).__name__)
            dialogs[0].accept()
            said.append("| closed:%s" % asked(page.main_frame, "() => String(window.after)"))
        else:
            said.append("| no dialog")
    except Exception as error:  # noqa: BLE001
        said.append("ERROR %s" % type(error).__name__)
    finally:
        sequence = " ".join(said)
        try:
            page.close()
        except Exception:  # noqa: BLE001
            pass
    return sequence


#: what a page reads of itself when it is asked
FIRST = ("() => JSON.stringify([location.href, document.readyState, document.visibilityState, document.hasFocus(), "
         "history.length, navigator.userActivation.isActive])")


def waited_new(page, said, what):
    for state in ("domcontentloaded", "load"):
        try:
            page.wait_for_load_state(state)
            said.append("| %s waited:%s" % (what, state))
        except Exception as error:  # noqa: BLE001
            said.append("| %s %s:%s" % (what, state, type(error).__name__))
    said.append("| %s url:%s read:%s" % (what, path_of(page.url), asked(page.main_frame, FIRST).replace(url_root(page), "")))


def url_root(page):
    parts = urlsplit(page.url)
    return "%s://%s" % (parts.scheme, parts.netloc) if parts.scheme == "http" else "\0"


def newborn(browser, base):
    """A page asked about the moment it is born, a new page of the client and a window.open() with no address."""
    said = []
    step = "new page"
    page = browser.new_page()
    try:
        page.set_default_timeout(WAIT_MS)
        watch(page, said)
        step = "born"
        waited_new(page, said, "born")
        step = "set_content"
        page.set_content("<p>set</p>")
        said.append("| set:%s" % asked(page.main_frame, "() => document.body.textContent"))
        step = "goto"
        page.goto(base + "/leaf")
        waited_new(page, said, "after goto")
        for call in ("window.open()", "window.open('about:blank')"):
            step = call
            with page.expect_popup() as info:
                page.evaluate("() => { %s; }" % call)
            popup = info.value
            popup.set_default_timeout(WAIT_MS)
            waited_new(popup, said, call)
            popup.goto(base + "/leaf")
            waited_new(popup, said, call + " after goto")
            popup.close()
    except Exception as error:  # noqa: BLE001
        said.append("ERROR %s in %s" % (type(error).__name__, step))
    finally:
        sequence = " ".join(said)
        try:
            page.close()
        except Exception:  # noqa: BLE001
            pass
    return sequence


def newborn_init(browser, base):
    """set_content on the first document of a new page of a context that declared a script, and of its window.open()."""
    said = []
    step = "new context"
    context = None
    try:
        context = browser.new_context()
        context.add_init_script("window.__init = 'init'")
        step = "new page"
        page = context.new_page()
        page.set_default_timeout(WAIT_MS)
        watch(page, said)
        step = "set_content"
        page.set_content("<p>set</p>")
        said.append("| set:%s" % asked(page.main_frame, "() => document.body.textContent + ':' + window.__init"))
        step = "window.open()"
        with page.expect_popup() as info:
            page.evaluate("() => { window.open(); }")
        popup = info.value
        popup.set_default_timeout(WAIT_MS)
        step = "set_content of the popup"
        popup.set_content("<p>pop</p>")
        said.append("| popup:%s" % asked(popup.main_frame, "() => document.body.textContent + ':' + window.__init"))
    except Exception as error:  # noqa: BLE001
        said.append("ERROR %s in %s" % (type(error).__name__, step))
    sequence = " ".join(said)
    if context is not None:
        told(context.close)
    return sequence


def at(latitude, longitude):
    return {"latitude": latitude, "longitude": longitude, "accuracy": 10}


#: [what the first script of the top read, how often its watch was told, the last it was told, the same of the frame]
READ_AT = "() => JSON.stringify([window.top_at || null, window.watched, window.watch_at || null, window.sub.slice().sort()])"


def position(browser, base):
    """The position of a context, asked by the first script of a page and of its frame of another site and watched by both,
    read before and after a first question wakes anything, moved while the page watches, read by the next document."""
    said = []
    step = "new context"
    context = None
    try:
        context = browser.new_context(geolocation=at(45.4642, 9.19), permissions=["geolocation"])
        page = context.new_page()
        page.set_default_timeout(WAIT_MS)
        step = "goto"
        page.goto(cold_url(base, "position"))
        page.wait_for_timeout(SETTLE_MS)
        for step in ("first", "woken"):     # a position given again after the first question would be told to the watch
            said.append("| %s:%s" % (step, asked(page.main_frame, READ_AT)))
            page.wait_for_timeout(SETTLE_MS)
        step = "move"
        context.set_geolocation(at(41.9028, 12.4964))
        page.wait_for_timeout(SETTLE_MS)
        said.append("| moved:%s" % asked(page.main_frame, READ_AT))
        step = "after"
        page.goto(cold_url(base, "position"))
        page.wait_for_timeout(SETTLE_MS)
        said.append("| after:%s" % asked(page.main_frame, READ_AT))
    except Exception as error:  # noqa: BLE001
        said.append("ERROR %s in %s" % (type(error).__name__, step))
    if context is not None:
        told(context.close)
    return " ".join(said)


#: a number for every host a scene has not loaded yet
HOSTS = itertools.count()


def cold_url(base, name):
    """``/cold-<name>`` on a host of 127.1/16 never loaded before, with the host of another such site in the query."""
    port = urlsplit(base).port
    a, b = next(HOSTS), next(HOSTS)
    host, other = ["127.1.%d.%d" % (n // 250 + 1, n % 250 + 1) for n in (a, b)]
    return "http://%s:%d/cold-%s?o=%s" % (host, port, name, other)


def cold_page(path, query, port):
    """The documents of the cold scenes; None for any other path."""
    other = "http://%s:%d" % (parse_qs(query).get("o", ["127.0.0.2"])[0], port)
    framed = lambda name: "<iframe name=s src='%s/%s'></iframe>" % (other, name)
    noisy = "<script>console.log('first-%s');</script><script>throw new Error('boom-%s');</script><p>n</p>"
    socket = "<script>new WebSocket('ws://'+location.host+'/socket-%s');</script><p>w</p>"
    worker = "<script>new Worker('/worker.js');</script><p>k</p>"
    at_of = "const at=p=>p.coords.latitude.toFixed(4)+','+p.coords.longitude.toFixed(4);"
    return {
        "/cold-leaf": "<p>leaf</p>",
        # a frame of another site that replaces itself with a third one at once after its load
        "/cold-frame-moves": framed("cold-moves-sub?to=" + other.split("//")[1].split(":")[0].replace("127.1.", "127.2.")),
        "/cold-moves-sub": ("<script>addEventListener('load',()=>setTimeout(()=>location.replace('http://'+"
                            "new URLSearchParams(location.search).get('to')+':'+location.port+'/cold-leaf'),0))"
                            "</script><p>m</p>"),
        "/cold-selector": ("<script>window.got=[];const saw=n=>{if(!window.got.includes(n))window.got.push(n)};"
                           "addEventListener('message',e=>saw(e.data));</script>"
                           "<button id=b onclick=\"saw('click')\">b</button>"
                           "<div id=h onmouseover=\"saw('over')\" style='width:80px;height:30px'>h</div>"
                           "<input id=c type=checkbox onchange=\"saw('checked')\">"
                           "<div id=d ondblclick=\"saw('dbl')\" style='width:80px;height:30px'>d</div>"
                           "<iframe name=s style='width:200px;height:100px;border:0' src='%s/cold-selector-sub'></iframe>" % other),
        "/cold-selector-sub": "<button id=b onclick=\"parent.postMessage('sub-click','*')\">sub</button>",
        "/cold-reads": "<script>document.title='saw-'+window.__init;</script>" + framed("cold-reads-sub"),
        "/cold-reads-sub": "<script>document.title='saw-'+window.__init;</script><p>sub</p>",
        "/cold-noisy": noisy % ("top", "top") + framed("cold-noisy-sub"),
        "/cold-noisy-sub": noisy % ("sub", "sub"),
        "/cold-socket": socket % "top" + framed("cold-socket-sub"),
        "/cold-socket-sub": socket % "sub",
        "/cold-slowframe": framed("slow-leaf"),
        "/cold-midframe": framed("mid-leaf"),
        "/cold-worker": worker + framed("cold-worker-sub"),
        "/cold-worker-sub": worker,
        "/cold-object": "<script>console.log('obj-top',{a:1,b:[2]});</script>" + framed("cold-object-sub"),
        "/cold-object-sub": "<script>console.log('obj-sub',{a:1,b:[2]});</script><p>o</p>",
        "/cold-syntax": "<script>a = ;</script>" + framed("cold-syntax-sub"),
        "/cold-syntax-sub": "<script>a = ;</script><p>x</p>",
        "/cold-wlines": "<script>new Worker('/worker-lines.js');</script><p>k</p>" + framed("cold-wlines-sub"),
        "/cold-wlines-sub": "<script>new Worker('/worker-lines.js');</script><p>k</p>",
        "/cold-left": ("<iframe name=a src='/cold-left-sub?who=a'></iframe><iframe name=b src='/cold-left-sub?who=b'></iframe>"
                       "<iframe name=c src='%s/cold-left-sub?who=c'></iframe>"
                       "<script>addEventListener('load',()=>setTimeout(()=>{const f=n=>document.querySelector('[name='+n+']');"
                       "f('a').remove();f('b').src='/cold-left-other';f('c').remove()},500))</script>" % other),
        "/cold-gone": ("<iframe name=a src='/cold-left-sub?who=a'></iframe><iframe name=b src='/cold-left-sub?who=b'></iframe>"
                       "<iframe name=c src='%s/cold-left-sub?who=c'></iframe>" % other),
        "/cold-left-sub": ("<script>{const who=new URLSearchParams(location.search).get('who');console.log('late-line-'+who);"
                           "addEventListener('pagehide',()=>{console.log('late-hide-'+who);throw new Error('boom-hide-'+who)});}</script>"
                           "<script>throw new Error('boom-'+new URLSearchParams(location.search).get('who'))</script>"),
        "/cold-left-other": "<p>other</p>",
        "/cold-warn": ("<script>console.log('L w-before')</script><script>function f(){return;\n1}</script>"
                       # 5 ms of work before the line: the warning of the script before is a millisecond older than it
                       "<script>{const t=performance.now();while(performance.now()-t<5);}console.log('L w-after');"
                       "throw new Error('boom-w')</script>"),
        # the warning comes from a later task than the first line, and the last line from a later one still
        "/cold-warn-late": ("<script>console.log('L w-one');setTimeout(()=>{eval('(function g(){return;\\n2})')},100);"
                            "setTimeout(()=>console.log('L w-two'),300);</script>"),
        "/cold-timer": "<script>setTimeout(()=>console.log('timer-top'),3000);</script>" + framed("cold-timer-sub"),
        "/cold-timer-sub": "<script>setTimeout(()=>console.log('timer-sub'),3000);</script><p>t</p>",
        "/cold-position": ("<script>window.watched=0;window.sub=[];addEventListener('message',e=>{window.sub.push(e.data)});" + at_of +
                           "navigator.geolocation.getCurrentPosition(p=>{window.top_at=at(p)},e=>{window.top_at='err'+e.code},{timeout:5000});"
                           "navigator.geolocation.watchPosition(p=>{window.watched++;window.watch_at=at(p)});</script>"
                           "<iframe name=s allow=geolocation src='%s/cold-position-sub'></iframe>" % other),
        "/cold-position-sub": ("<script>const say=w=>parent.postMessage(w,'*');" + at_of +
                               "navigator.geolocation.getCurrentPosition(p=>say('at '+at(p)),e=>say('err'+e.code),{timeout:5000});"
                               "navigator.geolocation.watchPosition(p=>say('watch '+at(p)));</script>"),
        "/cold-clicked": ("<script>addEventListener('message',e=>{window.clicked=e.data});</script>"
                          "<iframe name=s style='position:absolute;left:0;top:0;width:200px;height:200px;border:0' "
                          "src='%s/cold-clicked-sub'></iframe>" % other),
        "/cold-clicked-sub": ("<body style='margin:0;height:200px'><script>addEventListener('mousedown',()=>parent.postMessage('down','*'));"
                              "addEventListener('click',()=>parent.postMessage('click','*'));</script>"),
    }.get(path)


def told(of):
    """What a call returns, or the type of its error."""
    try:
        return str(of())
    except Exception as error:  # noqa: BLE001
        return type(error).__name__


def cold(body):
    """One scene on a new page: ``body(page, base, said)`` writes what it saw."""
    def scene(browser, base):
        said = []
        try:
            page = browser.new_page()
            try:
                page.set_default_timeout(WAIT_MS)
                body(page, base, said)
            finally:
                try:
                    page.close()
                except Exception:  # noqa: BLE001
                    pass
        except Exception as error:  # noqa: BLE001
            said.append("ERROR %s" % type(error).__name__)
        return " ".join(said)
    return scene


def cold_init(page, base, said):
    page.add_init_script("window.__init = 'init'")
    page.goto(cold_url(base, "reads"))
    said.append("title:%s" % told(page.title))
    said.append("read:%s" % told(lambda: page.evaluate("String(window.__init)")))
    page.wait_for_timeout(SETTLE_MS)
    for frame in page.frames[1:]:
        said.append("sub-title:%s" % told(frame.title))


def cold_eval(page, base, said):
    page.goto(cold_url(base, "leaf"))
    said.append("sum:%s" % told(lambda: page.evaluate("1 + 1")))
    said.append("title:[%s]" % told(page.title))
    said.append("content:%s" % ("leaf" in told(page.content)))


def cold_heard(what):
    """Only ``what`` is listened to, from before the goto: what the two documents say in their first lines."""
    def body(page, base, said):
        heard = []
        if what == "console":
            page.on("console", lambda message: heard.append("console:%s:%s" % (message.type, mine(message.text))))
        elif what == "pageerror":
            page.on("pageerror", lambda error: heard.append("pageerror:%s" % mine(error.message)))
        else:
            def socket(ws):
                path = urlsplit(ws.url).path
                heard.append("websocket:%s" % path)
                ws.on("close", lambda *_: heard.append("closed:%s" % path))
            page.on("websocket", socket)
        page.goto(cold_url(base, {"console": "noisy", "pageerror": "noisy", "websocket": "socket"}[what]))
        page.wait_for_timeout(SETTLE_MS)
        said.extend(sorted(heard) or ["silent"])
    return body


def cold_frame_dcl(name, not_before, how):
    """The DOMContentLoaded of a frame of another site the client asked nothing of, waited for while its image is held."""
    def body(page, base, said):
        url = cold_url(base, name)
        started = time.monotonic()
        page.goto(url, wait_until="domcontentloaded")
        while (len(page.frames) < 2 or not page.frames[-1].url.endswith("-leaf")) and time.monotonic() - started < SLOW_S:
            page.wait_for_timeout(50)
        frame = page.frames[-1]
        if how == "state":
            frame.wait_for_load_state("domcontentloaded")
        else:
            frame.wait_for_url(frame.url, wait_until="domcontentloaded")
        spent = time.monotonic() - started
        said.append("dcl:%s" % ("before" if spent < not_before else "early" if spent < SLOW_S / 2 else "late"))
        frame.wait_for_load_state("load")
        said.append("loaded:%s" % ("late" if time.monotonic() - started >= SLOW_S / 2 else "early"))
    return body


def cold_viewport(page, base, said):
    size = "[innerWidth, innerHeight]"
    page.set_viewport_size({"width": 800, "height": 600})
    said.append("unused:%s" % told(lambda: page.evaluate(size)))
    page.goto(cold_url(base, "leaf"))
    page.set_viewport_size({"width": 640, "height": 480})
    said.append("loaded:%s" % told(lambda: page.evaluate(size)))
    context = page.context.browser.new_context()
    try:
        context.new_page()
        second = context.new_page()
        second.set_default_timeout(WAIT_MS)
        second.goto(cold_url(base, "leaf"))
        second.set_viewport_size({"width": 700, "height": 500})
        said.append("second:%s" % told(lambda: second.evaluate(size)))
    finally:
        context.close()


def cold_worker(listening):
    def body(page, base, said):
        heard = []
        if listening:
            page.on("worker", lambda worker: heard.append(urlsplit(worker.url).path))
        page.goto(cold_url(base, "worker"))
        page.wait_for_timeout(SETTLE_MS)
        said.append("heard:%d workers:%d" % (len(heard), len(page.workers)))
    return body


def cold_click(page, base, said):
    page.goto(cold_url(base, "clicked"))
    page.wait_for_timeout(SETTLE_MS)
    said.append("click:%s" % told(lambda: page.mouse.click(100, 100)))
    said.append("got:%s" % asked(page.main_frame, "() => window.clicked === 'click' && window.clicked"))


def cold_selector(page, base, said):
    """The actions by selector on a document that was loaded before the first of them."""
    page.goto(cold_url(base, "selector"))
    page.wait_for_timeout(SETTLE_MS)
    said.append("click:%s" % told(lambda: page.click("#b")))
    said.append("hover:%s" % told(lambda: page.hover("#h")))
    said.append("check:%s" % told(lambda: page.check("#c")))
    said.append("dblclick:%s" % told(lambda: page.dblclick("#d")))
    said.append("sub:%s" % told(lambda: page.frame_locator("iframe[name=s]").locator("#b").click()))
    page.wait_for_timeout(SETTLE_MS)
    said.append("got:%s" % asked(page.main_frame, "() => window.got.slice().sort().join(',') || 'none'"))


def hear(page, heard, tag=""):
    """Writes the console lines and the errors ``page`` is told of in ``heard``."""
    page.on("console", lambda m: heard.append("%sconsole:%s:%s" % (tag, m.type, mine(m.text))))
    page.on("pageerror", lambda e: heard.append("%spageerror:%s" % (tag, mine(e.message))))


def cold_object(page, base, said):
    """The arguments of a line, read as values after it was heard."""
    heard = []
    page.on("console", lambda m: heard.append(m))
    page.goto(cold_url(base, "object"))
    page.wait_for_timeout(SETTLE_MS)
    for message in sorted((m for m in heard if m.text.startswith("obj-")), key=lambda m: m.text):
        said.append("%s:%s" % (mine(message.args[0].json_value()), told(lambda: message.args[1].json_value()).replace(" ", "")))
    said.append("heard:%d" % len(heard))


def cold_lines(name):
    def body(page, base, said):
        heard = []
        hear(page, heard)
        page.goto(cold_url(base, name))
        page.wait_for_timeout(SETTLE_MS)
        said.extend(sorted(heard) or ["silent"])
    return body


def cold_timer(page, base, said):
    """Listened to after the load, and nothing asked of any frame: the lines come from timers of the documents."""
    heard = []
    page.goto(cold_url(base, "timer"))
    hear(page, heard)
    page.wait_for_timeout(4000)
    said.extend(sorted(heard) or ["silent"])


def cold_buffered(page, base, said):
    """Nothing listened to while the two documents say their first lines: what the client keeps, then hears."""
    page.goto(cold_url(base, "noisy"))
    page.wait_for_timeout(SETTLE_MS)
    said.append("kept:%s" % told(lambda: sorted(mine(m.text) for m in page.console_messages())).replace(" ", ""))
    said.append("errors:%s" % told(lambda: sorted(mine(e.message) for e in page.page_errors())).replace(" ", ""))
    heard = []
    hear(page, heard)
    for frame in page.frames:
        told(lambda: frame.evaluate("() => { console.log('late-' + (window === top ? 'top' : 'sub')); }"))
    page.wait_for_timeout(SETTLE_MS)
    said.extend(sorted(heard) or ["silent"])


def cold_two(page, base, said):
    """Two pages of one context on one site, only the first listened to."""
    context = page.context.browser.new_context()
    try:
        first, second = context.new_page(), context.new_page()
        for one in (first, second):
            one.set_default_timeout(WAIT_MS)
        heard = []
        hear(first, heard)
        url = cold_url(base, "noisy")
        second.goto(url)
        first.goto(url)
        first.wait_for_timeout(SETTLE_MS)
        said.extend(sorted(heard) or ["silent"])
        said.append("second-kept:%s" % told(lambda: sorted(mine(m.text) for m in second.console_messages())).replace(" ", ""))
    finally:
        context.close()


def kept_now(page, said, **how):
    """What the client is told when it asks, of lines and errors nobody listened to."""
    said.append("kept:%s" % told(lambda: sorted(mine(m.text) for m in page.console_messages(**how))).replace(" ", ""))
    said.append("errors:%s" % told(lambda: sorted(mine(e.message) for e in page.page_errors(**how))).replace(" ", ""))


def cold_left(page, base, said):
    """Two frames removed and one navigated by the page itself, which stays: asked afterwards."""
    page.goto(base + "/cold-left")
    page.wait_for_timeout(2 * SETTLE_MS)
    kept_now(page, said)


def cold_gone(page, base, said):
    """The page leaves with its three frames: asked afterwards, of every document."""
    page.goto(base + "/cold-gone")
    page.wait_for_timeout(SETTLE_MS)
    page.goto(base + "/cold-leaf")
    page.wait_for_timeout(SETTLE_MS)
    kept_now(page, said, filter="all")


def cold_ends(path, leave):
    """The same ends, heard by a client that listens from the start."""
    def body(page, base, said):
        lines, errors = [], []
        page.on("console", lambda m: lines.append(mine(m.text)))
        page.on("pageerror", lambda e: errors.append(mine(e.message)))
        page.goto(base + path)
        page.wait_for_timeout(2 * SETTLE_MS)
        if leave:
            page.goto(base + "/cold-leaf")
            page.wait_for_timeout(SETTLE_MS)
        said.append("lines:%s" % str(sorted(lines)).replace(" ", ""))
        said.append("errors:%s" % str(sorted(errors)).replace(" ", ""))
    return body


def cold_warn(leave, path="/cold-warn", listen=False):
    """A warning of the engine between two lines of the page, in the order the client keeps them; with ``listen``, also
    in the order a client that listens from the start hears them."""
    def body(page, base, said):
        heard = []
        if listen:
            page.on("console", lambda m: heard.append("%s/%s" % (m.type, mine(m.text))))
        page.goto(base + path)
        page.wait_for_timeout(SETTLE_MS)
        how = {}
        if leave:
            page.goto(base + "/cold-leaf")
            page.wait_for_timeout(SETTLE_MS)
            how = {"filter": "all"}
        said.append("all:%s" % told(lambda: ["%s/%s" % (m.type, mine(m.text)) for m in page.console_messages(**how)]).replace(" ", "_"))
        said.append("errors:%s" % told(lambda: sorted(mine(e.message) for e in page.page_errors(**how))).replace(" ", ""))
        if listen:
            said.append("heard:%s" % str(heard).replace(" ", "_"))
    return body


def whole(message):
    """The message of a goto, whole, without the port of this run and without a line that names a file of the engine."""
    lines = ["[withheld]" if any(at in line for at in ("chrome://", "resource://", ".js:", ".mjs:")) else line.strip()
             for line in message.splitlines() if line.strip()]
    return re.sub(r"127\.0\.0\.1:\d+", "127.0.0.1:PORT", " | ".join(lines))[:600]


def refused(browser, base):
    """From a page that has loaded, a goto of a port nobody listens on and one of ``/empty`` (the server closes the
    connection without a byte): first one after the other, then ``/empty`` from a loaded page again."""
    closed = socket.socket()
    closed.bind(("127.0.0.1", 0))
    nobody = "http://127.0.0.1:%d/" % closed.getsockname()[1]
    closed.close()
    said = []
    page = browser.new_page()
    try:
        page.set_default_timeout(WAIT_MS)
        for what, address in (("leaf", base + "/leaf"), ("closed", nobody), ("empty-after-closed", base + "/empty"),
                              ("leaf-again", base + "/leaf"), ("empty", base + "/empty")):
            try:
                page.goto(address)
                said.append("%s:ok" % what)
            except Exception as error:  # noqa: BLE001
                said.append("%s:%s[%s]" % (what, type(error).__name__, whole(str(error))))
    finally:
        page.close()
    return " ".join(said)


def cold_frame_moves(page, base, said):
    """The first read of a frame right after the goto, while the frame replaces itself with a document of another site."""
    page.goto(cold_url(base, "frame-moves"))
    frame = page.frames[1] if len(page.frames) > 1 else None
    if frame is None:
        said.append("noframe")
        return
    started = time.monotonic()
    got = told(lambda: frame.locator("body").count())
    said.append("count:%s within5s:%s" % ("answered" if got.isdigit() else got, time.monotonic() - started <= 5))


#: the scenes that drive the browser by themselves
ALONE = {"refused": refused, "dialog_line": lambda browser, base: dialog_line(browser, base, "/dialogline"),
         "dialog_line_sub": lambda browser, base: dialog_line(browser, base, "/dialogline-framed"),
         "frame_goto": lambda browser, base: frame_goto(browser, base, "127.0.0.1"),
         "frame_goto_cross": lambda browser, base: frame_goto(browser, base, "127.0.0.2"),
         "newborn": newborn, "newborn_init": newborn_init, "position": position, "dialog_asked": lambda browser, base: dialog(browser, base, True),
         "dialog_unasked": lambda browser, base: dialog(browser, base, False),
         "cold_init": cold(cold_init), "cold_eval": cold(cold_eval), "cold_console": cold(cold_heard("console")),
         "cold_pageerror": cold(cold_heard("pageerror")), "cold_websocket": cold(cold_heard("websocket")),
         "cold_dcl_state": cold(cold_frame_dcl("slowframe", 0.0, "state")),
         "cold_dcl_url": cold(cold_frame_dcl("slowframe", 0.0, "url")),
         "cold_dcl_mid": cold(cold_frame_dcl("midframe", DEFER_S, "state")),
         "cold_viewport": cold(cold_viewport), "cold_worker": cold(cold_worker(True)),
         "cold_worker_unheard": cold(cold_worker(False)), "cold_click": cold(cold_click), "cold_selector": cold(cold_selector),
         "cold_object": cold(cold_object), "cold_syntax": cold(cold_lines("syntax")), "cold_wlines": cold(cold_lines("wlines")),
         "cold_timer": cold(cold_timer), "cold_buffered": cold(cold_buffered), "cold_two": cold(cold_two),
         "cold_left": cold(cold_left), "cold_gone": cold(cold_gone),
         "cold_left_heard": cold(cold_ends("/cold-left", False)), "cold_gone_heard": cold(cold_ends("/cold-gone", True)),
         "cold_warn": cold(cold_warn(False)), "cold_warn_gone": cold(cold_warn(True)),
         "cold_warn_heard": cold(cold_warn(False, listen=True)), "cold_warn_late": cold(cold_warn(False, "/cold-warn-late")), "cold_frame_moves": cold(cold_frame_moves)}


#: scene -> what the client does after the first goto has settled; a scene without one only waits
ACTIONS = {"never": frame_loads, "blank": about_blank, "history": back_and_forward, "late": late_frame,
           "written_slow": rewritten_slow, "written": rewritten, "written_frame": lambda page, base, url: rewritten(page, base, url, True),
           "slowsub": lambda page, base, url: waited(page, url, True),
           "slowmain": lambda page, base, url: waited(page, url, False),
           "midsub": lambda page, base, url: waited(page, url, True, DEFER_S)}


def site():
    pages = {}

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            path = urlsplit(self.path).path
            document = cold_page(path, urlsplit(self.path).query, self.server.server_port)
            if document is not None or path in ("/worker.js", "/worker-lines.js"):
                script = b"console.log('in-worker');" if path == "/worker-lines.js" else b"postMessage(1);"
                body = (HEAD + SAYS + document).encode() if document is not None else script
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8" if document is not None else "text/javascript")
                self.send_header("Cache-Control", "no-store")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            if path in ("/nothing", "/file"):
                self.send_response(204 if path == "/nothing" else 200)
                self.send_header("Cache-Control", "no-store")
                if path == "/file":
                    self.send_header("Content-Type", "application/octet-stream")
                    self.send_header("Content-Disposition", "attachment; filename=probe.bin")
                    self.send_header("Content-Length", "1")
                self.end_headers()
                if path == "/file":
                    self.wfile.write(b"x")
                return
            if path == "/empty":
                self.close_connection = True
                return
            if path == "/never":
                time.sleep(NEVER_S)
                return
            if path == "/slow":
                time.sleep(SLOW_S)
                self.send_response(200)
                self.send_header("Content-Type", "image/png")
                self.send_header("Cache-Control", "no-store")
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            if path == "/defer":
                time.sleep(DEFER_S)
                self.send_response(200)
                self.send_header("Content-Type", "text/javascript")
                self.send_header("Cache-Control", "no-store")
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            body = {"/dialog": HEAD + "<script>addEventListener('load',()=>setTimeout(()=>{alert('d');window.after=1},2000));</script>",
                    "/leaf": HEAD + "<p>leaf</p>", "/mid": HEAD + "<iframe name=m src=/leaf></iframe>",
                    "/slow-leaf": HEAD + "<p>leaf</p><img src=/slow>",
                    "/framegoto": HEAD + ("<body><script>const f=document.createElement('iframe');f.name='s';"
                                          "f.src='http://'+location.search.slice(1)+':'+location.port+'/leaf';"
                                          "document.body.appendChild(f);</script>"),
                    "/popnav": HEAD + "<script>location.href='/leaf';</script>",
                    "/selfgone": HEAD + "<script>parent.document.querySelector('[name=g]').remove();</script>",
                    "/byebye": HEAD + "<script>parent.postMessage(1,'*');</script>",
                    "/dialogline": HEAD + "<script>console.log('first-dialog');alert('d');window.after=1</script><p>end</p>",
                    "/dialogline-framed": HEAD + "<iframe name=s src=/dialogline></iframe>",
                    "/mid-leaf": HEAD + "<p>leaf</p><img src=/slow><script defer src=/defer></script>",
                    "/selfname": HEAD + "<script>if(!location.search){window.name='own';location.search='?2';}</script><p>s</p>"}.get(path)
            if body is None:
                body = pages.get(path)
            if body is not None:
                body = body.replace(HEAD, HEAD + SAYS, 1)
            self.send_response(200 if body is not None else 404)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len((body or "").encode())))
            self.end_headers()
            self.wfile.write((body or "").encode())

    server = ThreadingHTTPServer(("0.0.0.0", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    for name, body in scenes(server.server_port).items():
        pages["/" + name] = HEAD + body
    return server, "http://127.0.0.1:%d" % server.server_port, list(scenes(server.server_port))


def path_of(url):
    parts = urlsplit(url)
    if parts.scheme != "http":
        return url[:20]
    return ("b:" if parts.hostname == "127.0.0.2" else "") + parts.path + ("#" + parts.fragment if parts.fragment else "")


def watch(page, said, tag=""):
    """Writes the events of ``page`` in ``said``; returns the number of one of its frames."""
    numbers = {}

    def number(frame):
        if frame == page.main_frame:
            return tag + "top"
        return numbers.setdefault(frame, "%sf%d" % (tag, len(numbers)))

    page.on("frameattached", lambda f: said.append("+" + number(f)))
    page.on("framenavigated", lambda f: said.append("n:%s:%s" % (number(f), path_of(f.url))))
    page.on("framedetached", lambda f: said.append("-" + number(f)))
    page.on("domcontentloaded", lambda _: said.append(tag + "DCL"))
    page.on("load", lambda _: said.append(tag + "LOAD"))
    page.on("download", lambda d: said.append(tag + "DOWNLOAD:" + path_of(d.url)))

    def network(kind, request, extra=""):
        try:
            who = number(request.frame)
        except Exception:  # noqa: BLE001  a navigation of a popup has no frame yet
            who = tag + "noframe"
        said.append("%s:%s%s" % (kind, who, extra))

    page.on("request", lambda r: network("rq", r, ":" + path_of(r.url)))
    page.on("response", lambda r: network("rs", r.request, ":%d" % r.status))
    page.on("requestfinished", lambda r: network("fin", r))
    page.on("requestfailed", lambda r: network("fail", r))
    if LISTEN:
        page.on("console", lambda m: said.append(tag + "log:c:" + mine(m.text).replace(" ", "_")))
        page.on("pageerror", lambda e: said.append(tag + "log:e:" + mine(e.message).replace(" ", "_")))
    return number


def asked(frame, expression):
    """What ``frame`` answers, or the type of the error: an evaluate alone waits for ever on a frame with no context."""
    try:
        return frame.wait_for_function(expression, timeout=WAIT_MS).json_value()
    except Exception as error:  # noqa: BLE001
        return type(error).__name__


def visit(browser, base, scene, times=None):
    url = "%s/%s" % (base, scene)
    page = browser.new_page()
    page.set_default_timeout(WAIT_MS)
    said, popups = [], []
    number = watch(page, said)

    def opened(popup):
        popup.set_default_timeout(WAIT_MS)
        said.append("POPUP")
        popups.append((popup, watch(popup, said, "p%d." % (len(popups) + 1))))

    page.on("popup", opened)
    step = "goto"
    routed = []

    def handle(route):
        routed.append(time.monotonic())
        route.continue_()

    try:
        if scene == "routed":
            page.route("**/leaf*", handle)
        started = time.monotonic()
        page.goto(url, wait_until="domcontentloaded" if scene == "never" else "load")
        loaded = time.monotonic()
        there_at_once, routed_at_once = len(page.frames), len(routed)
        if scene == "routed" and times is not None and routed:
            times.append("ms first=%d last=%d goto=%d" % (
                (routed[0] - started) * 1000, (routed[-1] - started) * 1000, (loaded - started) * 1000))
        at_once = []
        step = "at once"
        for frame in page.frames:           # asked right after the goto: a frame the client was told of answers
            got = asked(frame, "1")
            at_once.append("ok" if got == 1 else str(got))
        page.wait_for_timeout(SETTLE_MS)
        if scene in ACTIONS:
            step = "action"
            said.append("| action")
            answered = ACTIONS[scene](page, base, url)
            page.wait_for_timeout(SETTLE_MS)
            if answered:
                said.append("| " + answered)
        step = "after"
        said.append("| url:" + path_of(page.url))
        said.append("| at once:%d frames " % there_at_once + ",".join("%s=%d" % kind for kind in sorted(Counter(at_once).items())))
        if scene == "routed":
            said.append("| routed:%d at goto, %d in all" % (routed_at_once, len(routed)))
        for shown, numbered in [(page, number)] + popups:
            for frame in shown.frames:
                there = asked(frame, "() => location.href")
                parent = frame.parent_frame
                said.append("| %s[%s]<%s %s=%s" % (numbered(frame), frame.name, "-" if parent is None else numbered(parent),
                                                  path_of(frame.url), path_of(there)))
        if scene.startswith("popup"):
            said.append("| popups:%d pages:%d" % (len(popups), len(page.context.pages)))
        for scene_path in ("/pushed", "/hashed"):
            if scene_path == "/" + scene:
                page.wait_for_url(lambda u: path_of(u) in ("/pushed", "/hashed#here"), timeout=5000)
                said.append("| wait_for_url ok")
    except Exception as error:  # noqa: BLE001
        said.append("ERROR %s in %s" % (type(error).__name__, step))
    finally:
        sequence = " ".join(said)           # before the close, which says events of its own
        try:
            page.close()
        except Exception:  # noqa: BLE001
            pass
    return sequence


#: the frame a token of a sequence speaks of
EVENT = re.compile(r"^(?:[+-]|n:|rq:|rs:|fin:|fail:)((?:p\d+\.)?(?:f\d+|top))(?=:|$)")


def by_frame(sequence, among):
    """``sequence`` frame by frame: the events of each one, with those of no frame among them when ``among``."""
    events, _, state = sequence.partition(" | url:")
    tagged = []
    for token in events.split(" "):
        found = EVENT.match(token)
        tagged.append((token, found.group(1) if found else None))
    names = sorted({who for _, who in tagged if who})
    frames = tuple((name, " ".join(t for t, who in tagged if who == name or (among and who is None))) for name in names)
    return frames + (("none", " ".join(t for t, who in tagged if who is None)), ("state", state))


COMPARED = (("exact", lambda s: s), ("frame", lambda s: by_frame(s, True)), ("own", lambda s: by_frame(s, False)))


#: a token of a console line or an error of a watched page
LOG = re.compile(r"(?:p\d+\.)?log:")


def without_lines(sequence):
    return " ".join(t for t in sequence.split(" ") if not LOG.match(t))


def lines_of(sequence):
    return tuple(sorted(t for t in sequence.split(" ") if LOG.match(t)))


def order_of(sequence):
    """For each line: whether DOMContentLoaded, load and as many commits of its path as lines of it came before."""
    commits, seen, done, found = Counter(), Counter(), set(), []
    for token in sequence.split(" "):
        if token.endswith(("DCL", "LOAD")) and not LOG.match(token):
            done.add(token)
        elif token.startswith("n:"):
            commits[token.split(":", 2)[2].partition("#")[0]] += 1
        elif LOG.match(token):
            path = token.rpartition("_")[2].partition("?")[0]
            seen[token] += 1
            found.append((token, "DCL" in done, "LOAD" in done, commits[path] >= seen[token]))
    return tuple(sorted(found))


class Pipe:
    """What the engine sends the client of one of our copies about its documents: a row per document with its path and,
    in order, D for DOMContentLoaded, L for load, A for a navigation that ended in nothing."""

    METHODS = ("Page.navigationCommitted", "Page.navigationAborted", "Page.eventFired")

    def __init__(self):
        self.lock, self.frames = threading.Lock(), {}

    def take_event(self, key, method, params):
        with self.lock:
            documents = self.frames.setdefault(key, [])
            if method == "Page.navigationCommitted":
                navigation = params.get("navigationId")
                if navigation is not None and (not documents or documents[-1][0] != navigation):
                    documents.append([navigation, urlsplit(params.get("url") or "").path, []])
                return
            if not documents:
                documents.append([None, "first", []])
            if method == "Page.navigationAborted":
                documents[-1][2].append("A")
            elif params.get("name") in ("DOMContentLoaded", "load"):
                documents[-1][2].append("D" if params["name"] == "DOMContentLoaded" else "L")

    def take(self):
        with self.lock:
            frames, self.frames = self.frames, {}
        return Counter((path, "".join(tokens) or "-") for documents in frames.values() for _, path, tokens in documents)


def watch_pipe():
    """Every event the client of the package takes from the pipe passes here first, unchanged."""
    from invisible_core.juggler.connection import Connection

    pipe, carried = Pipe(), Connection.dispatch_event

    def dispatch_event(connection, method, params, session):
        if method in Pipe.METHODS:
            pipe.take_event((id(connection), session, params.get("frameId")), method, params)
        return carried(connection, method, params, session)

    Connection.dispatch_event = dispatch_event
    return pipe


def say(line):
    print("EVENTS " + line, flush=True)


def trace_of(path, scene):
    """The lines the parent wrote in the first round of ``scene``."""
    try:
        lines = Path(path).read_text("utf-8", "replace").splitlines()
    except OSError as error:
        return [type(error).__name__]
    marker = "== %s 0" % scene
    if marker not in lines:
        return []
    at = lines.index(marker) + 1
    found = []
    while at < len(lines) and not lines[at].startswith("== "):
        found.append(lines[at])
        at += 1
    return found


PREFS = {"dom.disable_open_during_load": False}


@contextmanager
def launched(copy, folder, exe):
    """The browser of one copy, or of Playwright as published for ``stock``."""
    os.environ.pop("E2_ASK_FRAME", None)
    if copy == "stock":
        from playwright.sync_api import sync_playwright

        with sync_playwright() as playwright:
            browser = playwright.firefox.launch(headless=True, firefox_user_prefs=dict(PREFS))
            try:
                yield browser
            finally:
                browser.close()
        return
    from invisible_playwright import InvisiblePlaywright

    copy = {"gp18t": "gp18", "gp20t": "gp20"}.get(copy, copy)
    os.environ["INVISIBLE_SEAL_FILE"] = str(folder / ("%s.seal.json" % copy))
    if copy.startswith(("gp9", "gp10", "gp11", "gp13", "gp14", "gp15", "gp16")):
        os.environ["E2_ASK_FRAME"] = "1"
    with InvisiblePlaywright(seed=4321, binary_path=str(folder / copy / exe), headless=True,
                             extra_prefs=dict(PREFS)) as browser:
        yield browser


#: the copies run with the trace of the engine's JavaScript on
TRACED = ("gp17t", "gp18t", "gp20t")


def had_it(folder, seen):
    """The lines of the page errors added to the trace since the last call: (what, message, the other fields)."""
    found = []
    for path in sorted(Path(folder).glob("juggler-*.jsonl")):
        with open(path, "rb") as trace:
            trace.seek(seen.get(path.name, 0))
            data = trace.read()
        data = data[:data.rfind(b"\n") + 1]
        seen[path.name] = seen.get(path.name, 0) + len(data)
        for line in data.decode("utf-8", "replace").splitlines():
            try:
                record = json.loads(line)
            except ValueError:
                continue
            if record.get("where") != "e1":
                continue
            detail = dict(record.get("detail") or {})
            message = mine(re.sub(r"^\w*Error: ", "", str(detail.pop("m", "")))).replace(" ", "_")
            inner = detail.pop("i", None)
            detail.pop("f", None)
            flags = ",".join("%s=%s" % (key, int(value) if isinstance(value, bool) else value) for key, value in sorted(detail.items()))
            found.append((record["what"], message, inner, flags))
    return found


def say_who(name, copy, rounds):
    """The first round line by line, in the order the parent got them; then every chain of one error and how often."""
    chains = Counter()
    for round_, found in enumerate(rounds):
        inners, by_message = {}, {}
        for number, (what, message, inner, flags) in enumerate(found):
            step = "%s(%s)" % (what, flags) if flags else what
            by_message.setdefault(message, []).append(step)
            if round_ == 0:
                who = "d%d" % inners.setdefault(inner, len(inners)) if inner is not None else "-"
                say("who %s %s #%d %s %s %s" % (name, copy, number, who, message, step))
        for message, steps in by_message.items():
            chains[message, ">".join(steps)] += 1
    for (message, steps), times in sorted(chains.items()):
        say("chain %s %s x%d %s %s" % (name, copy, times, message, steps))


def main():
    folder, copies = Path(sys.argv[1]), sys.argv[2:]
    exe = "firefox.exe" if sys.platform == "win32" else "firefox"
    server, base, names = site()
    heard, traces = {}, {}
    pipe = watch_pipe() if PIPE else None
    for copy in sorted(copies, key=lambda c: c != "stock"):
        handle, traces[copy] = tempfile.mkstemp(prefix="e2-trace-", suffix=".log")
        os.close(handle)
        os.environ["E2_TRACE"] = traces[copy]           # read by the parent process of a copy that writes a trace
        juggler_trace, seen = None, {}
        os.environ.pop("INVISIBLE_JUGGLER_TRACE_DIR", None)
        if copy in TRACED:
            juggler_trace = os.environ["INVISIBLE_JUGGLER_TRACE_DIR"] = tempfile.mkdtemp(prefix="e1-trace-")
        try:
            with launched(copy, folder, exe) as browser:
                for name in [n for n in names + list(ALONE) if not ONLY or n in ONLY]:
                    times_of = heard[name, copy] = Counter()
                    measured = []
                    errors_of_rounds = []
                    piped = Counter()
                    if pipe:
                        pipe.take()
                    for round_ in range(ROUNDS):
                        with open(traces[copy], "a", encoding="utf-8") as out:
                            out.write("== %s %d\n" % (name, round_))
                        try:
                            times_of[ALONE[name](browser, base) if name in ALONE else visit(browser, base, name, measured)] += 1
                        except Exception as error:  # noqa: BLE001
                            times_of["ERROR %s in new page" % type(error).__name__] += 1
                        if juggler_trace:
                            time.sleep(0.3)
                            errors_of_rounds.append(had_it(juggler_trace, seen))
                        if pipe:
                            piped.update(pipe.take())
                    for sequence, times in times_of.most_common():
                        say("%s %s x%d %s" % (name, copy, times, sequence))
                    for line in measured:
                        say("%s %s %s" % (name, copy, line))
                    say_who(name, copy, errors_of_rounds)
                    for (path, tokens), times in sorted(piped.items()):
                        say("pipe %s %s x%d %s %s" % (name, copy, times, path, tokens))
        except Exception as error:  # noqa: BLE001
            say("launch %s %s" % (copy, type(error).__name__))
    for name in [n for n in names + list(ALONE) if not ONLY or n in ONLY]:
        for word, against, others in (("compare", copies[0], copies[1:]),
                                      ("compare-stock", "stock", [c for c in copies if c != "stock"])):
            if against not in copies:
                continue
            reference = heard.get((name, against), ())
            for copy in others:
                side_of_copy = heard.get((name, copy), ())
                said = []
                own = False
                ways = [(way, lambda s, seen=seen: seen(without_lines(s))) for way, seen in COMPARED]
                if LISTEN:
                    ways += [("lines", lines_of), ("order", order_of)]
                for way, seen in ways:
                    sides = [{seen(s) for s in side} for side in (reference, side_of_copy)]
                    same = sides[0] == sides[1] and bool(sides[0])
                    own = same if way == "own" else own
                    said.append("%s=%s" % (way, "SAME" if same else "DIFF"))
                say("%s %s %s %s" % (word, name, copy, " ".join(said)))
                if not own and word == "compare":
                    for line in trace_of(traces[copy], name)[:60]:
                        say("trace %s %s %s" % (name, copy, line[:200]))
    server.shutdown()
    sys.stdout.flush()
    os._exit(0)


if __name__ == "__main__":
    main()
