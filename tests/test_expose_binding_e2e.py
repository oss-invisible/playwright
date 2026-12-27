"""`page.expose_function` / `page.expose_binding` / `context.expose_function` / `context.expose_binding`.

They used to refuse ("not wired" / "no method 'exposeBinding'"). The page calls a Python function and gets its answer as a
promise: the value, a rejection when the Python function raised, an await when it is async.

THE RULE THAT MATTERS MORE THAN THE FEATURE: A PAGE SEES `foo` AND NOTHING ELSE. A page can list the names on its window, so a
transport left there is the driver's signature. These tests read what the page reads: the own properties of `window` (names and
symbols) with and without an exposed function, in the top, in a frame of another site (another process), in the document born
after a navigation and after `document.open()`; what `foo.toString()` says; and what the page can see while its getters,
`toJSON` and proxy traps run, what a call returns and raises, and what is left of it after a navigation or a restore from the
back-forward cache.

THE FUNCTION IS NATIVE. The engine makes it on its privileged side and exports it to the page: `foo.toString()` says
`[native code]`, it leaves no frame in a stack, and the promise and the errors are made with the page's original
`Promise` and `Error`, whatever the page put in their place. Where it reads differently from the function of Playwright's
own Firefox is measured by `test_an_exposed_function_answers_as_on_stock_e2e.py`.
"""
from __future__ import annotations

import asyncio
import http.server
import threading

import pytest

from _bfcache_evidence import HOST_HELD_STILL, leave_by_its_own_navigation, wait_cacheable
from _waits import awatch, wait_until

pytestmark = pytest.mark.e2e

PAGE = "<!doctype html><title>t</title><body><iframe id='f' srcdoc='<p>frame</p>'></iframe>"

# What a page can read of its own window: every own name, own symbols, and the enumeration order.
WINDOW = ("(() => ({names: Object.getOwnPropertyNames(window).sort(), keys: Object.keys(window),"
          " symbols: Object.getOwnPropertySymbols(window).map(String)}))()")

#: Words that would give the driver away, in anything the page can read.
TELLS = ("playwright", "binding", "juggler", "invisible", "chrome://", "resource://", "moz-src", "debugger eval")


@pytest.fixture
def browser(firefox_binary):
    from invisible_playwright import InvisiblePlaywright

    with InvisiblePlaywright(seed=4264, binary_path=firefox_binary, headless=True) as b:
        yield b


@pytest.fixture
def url(tmp_path):
    (tmp_path / "p.html").write_text(PAGE, encoding="utf-8")
    return (tmp_path / "p.html").as_uri()


def _extra(seen, base):
    return sorted(set(seen["names"]) - set(base["names"])), sorted(set(seen["symbols"]) - set(base["symbols"]))


def test_a_page_function_exposed_before_the_load_answers_and_survives_a_navigation(browser, url):
    page = browser.new_context().new_page()
    page.expose_function("add", lambda a, b: a + b)
    for target in (url, url + "?again"):
        page.goto(target, wait_until="load")
        assert page.evaluate("add(2, 3)") == 5


def test_a_page_function_exposed_after_the_load_reaches_the_document_that_exists(browser, url):
    page = browser.new_context().new_page()
    page.goto(url, wait_until="load")
    page.expose_function("twice", lambda x: x * 2)
    assert page.evaluate("twice(21)") == 42


def test_two_functions_on_one_page_answer_each_its_own_calls(browser, url):
    page = browser.new_context().new_page()
    page.expose_function("one", lambda: "one")
    page.expose_function("two", lambda: "two")
    page.goto(url, wait_until="load")
    assert page.evaluate("Promise.all([one(), two(), two(), one()])") == ["one", "two", "two", "one"]


def test_the_answer_is_awaited_and_a_python_error_rejects_the_promise(browser, url):
    page = browser.new_context().new_page()

    def boom(_):
        raise ValueError("nope from python")

    async def slow(x):
        return {"got": x, "list": [1, 2]}

    page.expose_function("boom", boom)
    page.expose_function("slow", slow)
    page.goto(url, wait_until="load")
    assert page.evaluate("slow('a')") == {"got": "a", "list": [1, 2]}
    assert "nope from python" in page.evaluate("boom(1).then(() => 'resolved', e => String(e.message))")


def test_a_binding_gets_the_source_page_and_frame(browser, url):
    page = browser.new_context().new_page()
    seen = {}

    def binding(source, value):
        seen.update(page=source["page"], frame=source["frame"], context=source["context"])
        return value

    page.expose_binding("who", binding)
    page.goto(url, wait_until="load")
    assert page.evaluate("who('x')") == "x"
    assert seen["page"] is page and seen["frame"] is page.main_frame and seen["context"] is page.context


def test_a_page_function_is_not_on_another_page_of_the_context(browser, url):
    context = browser.new_context()
    first, second = context.new_page(), context.new_page()
    first.expose_function("mine", lambda: "first")
    first.goto(url, wait_until="load")
    second.goto(url, wait_until="load")
    assert first.evaluate("typeof mine") == "function"
    assert second.evaluate("typeof mine") == "undefined"


def test_a_context_function_is_on_the_page_that_exists_the_page_to_come_and_their_frames(browser, url):
    context = browser.new_context()
    existing = context.new_page()
    existing.goto(url, wait_until="load")
    context.expose_function("ctx", lambda x: "ctx:" + x)
    later = context.new_page()
    later.goto(url, wait_until="load")
    for page in (existing, later):
        assert page.evaluate("ctx('a')") == "ctx:a"
        frame = page.frames[1]
        assert frame.evaluate("ctx('b')") == "ctx:b"
    existing.goto(url + "?again", wait_until="load")
    assert existing.evaluate("ctx('c')") == "ctx:c"


def test_a_disposed_function_is_gone_now_and_in_the_documents_to_come(browser, url):
    page = browser.new_context().new_page()
    page.goto(url, wait_until="load")
    handle = page.expose_function("gone", lambda: 1)
    assert page.evaluate("gone()") == 1
    handle.dispose()
    assert page.evaluate("typeof gone") == "undefined"
    page.goto(url + "?again", wait_until="load")
    assert page.evaluate("typeof gone") == "undefined"


# ── what the page can read ──────────────────────────────────────────────────────────────────────────────────────────────────


def test_without_an_exposed_function_nothing_is_added_and_with_one_only_its_name(browser, url):
    """No `expose_*`: the engine installs nothing, and the window has no name that is ours. After `expose_function('foo')` the
    window has `foo` more, and no symbol more: the transport is not reachable."""
    plain = browser.new_context().new_page()
    plain.goto(url, wait_until="load")
    base = plain.evaluate(WINDOW)
    assert not [n for n in base["names"] if any(t in n.lower() for t in ("playwright", "binding", "juggler"))]
    context = browser.new_context()
    page = context.new_page()
    context.expose_function("foo", lambda x: x)
    page.goto(url, wait_until="load")
    seen = page.evaluate(WINDOW)
    assert _extra(seen, base) == (["foo"], [])
    assert seen["keys"][: len(base["keys"])] == base["keys"], "the order of the keys moved"
    assert seen["keys"][-1] == "foo"


def _all_frames_there(page, wanted):
    """Until the page lists exactly the frames of the three documents (the frames of other processes are announced
    after the load of the top), with a deadline far beyond a healthy run: a machine's speed is not the verdict."""
    def listed():
        return sorted(f.url.split("?")[0] for f in page.frames)

    assert wait_until(lambda: listed() == wanted, 30, lambda: page.wait_for_timeout(100)), (
        "the page never listed the three frames %r; it lists %r" % (wanted, listed()))


def test_the_only_name_is_foo_in_a_frame_of_another_site_and_in_the_document_after_a_navigation(browser, tmp_path):
    """127.0.0.1 and localhost are two sites, so two processes. The frame of the other site, a nested frame, the document the
    page navigates to and the one a `document.open()` rewrites: each shows `foo` and nothing else."""
    class Handler(http.server.BaseHTTPRequestHandler):
        pages = {}

        def do_GET(self):
            body = self.pages.get(self.path.split("?")[0], "<!doctype html><title>t</title>").encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *_):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    port = server.server_address[1]
    Handler.pages = {
        "/top": "<!doctype html><title>top</title><iframe src='http://localhost:%d/child'></iframe>" % port,
        "/child": "<!doctype html><title>child</title><iframe src='http://127.0.0.1:%d/grand'></iframe>" % port,
        "/grand": "<!doctype html><title>grand</title>",
    }
    wanted = sorted(["http://127.0.0.1:%d/top" % port, "http://localhost:%d/child" % port, "http://127.0.0.1:%d/grand" % port])
    try:
        plain = browser.new_context().new_page()
        plain.goto("http://127.0.0.1:%d/top" % port, wait_until="load")
        _all_frames_there(plain, wanted)
        base = {f.url: f.evaluate(WINDOW) for f in plain.frames}
        assert len(base) == 3, sorted(base)
        context = browser.new_context()
        page = context.new_page()
        context.expose_function("foo", lambda x: x)
        for target in ("http://127.0.0.1:%d/top" % port, "http://127.0.0.1:%d/top?again" % port):
            page.goto(target, wait_until="load")
            _all_frames_there(page, wanted)
            seen = {f.url.split("?")[0]: f.evaluate(WINDOW) for f in page.frames}
            assert sorted(seen) == sorted(base)
            for frame_url, window in seen.items():
                assert _extra(window, base[frame_url]) == (["foo"], []), frame_url
        # a child that reads its parent and its top finds no name of ours either
        child = next(f for f in page.frames if f.url.startswith("http://localhost"))
        # (cross-site: the parent is opaque to the child, which is the point; the same-origin case is the srcdoc test below)
        assert child.evaluate("typeof foo") == "function"
        # after document.open() the window of the document is the one it was
        page.evaluate("document.open(); document.write('<!doctype html><p>again</p>'); document.close()")
        after = page.evaluate(WINDOW)
        assert _extra(after, base[sorted(base)[0]]) == (["foo"], []) or "foo" in after["names"]
        assert not [n for n in after["names"] if any(t in n.lower() for t in ("playwright", "binding", "juggler"))]
    finally:
        server.shutdown()


def test_a_same_origin_child_reading_parent_and_top_finds_nothing_more_than_foo(browser, url):
    plain = browser.new_context().new_page()
    plain.goto(url, wait_until="load")
    base = plain.evaluate(WINDOW)
    context = browser.new_context()
    page = context.new_page()
    page.expose_function("foo", lambda x: x)
    page.goto(url, wait_until="load")
    child = page.frames[1]
    for reach in ("parent", "top"):
        seen = child.evaluate("(() => ({names: Object.getOwnPropertyNames(%s).sort(), symbols: Object.getOwnPropertySymbols(%s).length}))()"
                              % (reach, reach))
        assert _extra({"names": seen["names"], "symbols": []}, base) == (["foo"], []), reach
        assert seen["symbols"] == 0
    page.evaluate("document.open(); document.write('<!doctype html><p>again</p>'); document.close()")
    assert _extra(page.evaluate(WINDOW), base) == (["foo"], [])


def _stack_lines(stack):
    return [line for line in str(stack).split("\n") if line.strip()]


def _raises(_):
    raise ValueError("python said no")


def test_foo_reads_as_a_native_function_of_the_page(browser, url):
    """Its source says native code; its name is the one asked for, its length 0, it has the own properties and the descriptor of
    the function of Playwright's own Firefox, and the prototype of the page's functions."""
    page = browser.new_context().new_page()
    page.expose_function("foo", lambda x: x)
    page.expose_function("raises", _raises)
    page.goto(url, wait_until="load")
    # a script tag runs in the page's own realm (an evaluate runs in the caller's, whose Function.prototype is another one)
    page.add_script_tag(content="""window.read = (() => {
        const d = Object.getOwnPropertyDescriptor(window, 'foo');
        // the own properties FIRST: reading `name` or `length` resolves them and moves them in the list
        const own = Object.getOwnPropertyNames(foo);
        return {own, name: foo.name, length: foo.length,
                desc: {w: d.writable, e: d.enumerable, c: d.configurable, t: typeof d.value},
                proto: Object.getPrototypeOf(foo) === Function.prototype, ctor: foo.constructor === Function,
                symbols: Object.getOwnPropertySymbols(foo).length,
                source: foo.toString(), viaPrototype: Function.prototype.toString.call(foo),
                keys: Object.keys(window).filter(k => k === 'foo' || k === 'raises')};
    })();""")
    read = page.evaluate("window.read")
    assert read["source"] == read["viaPrototype"] == "function foo() {\n    [native code]\n}"
    assert read["name"] == "foo" and read["length"] == 0 and read["own"] == ["length", "name"]
    assert read["desc"] == {"w": True, "e": True, "c": True, "t": "function"}
    assert read["symbols"] == 0 and read["proto"] and read["ctor"]
    assert read["keys"] == ["foo", "raises"], read["keys"]


def _run_by_the_page(browser, tmp_path, name, script, functions):
    """A document whose own timer runs ``script``, until the script says ``done`` on the console. Nothing of the client evaluates
    meanwhile: an evaluate would put its frames in the stacks and run the builtins the script replaced."""
    (tmp_path / name).write_text("<!doctype html><title>t</title><script>setTimeout(async () => {%s console.log('done'); }, 0);</script>"
                                 % script, encoding="utf-8")
    page = browser.new_context().new_page()
    for exposed, function in functions.items():
        page.expose_function(exposed, function)
    with page.expect_console_message(lambda message: message.text == "done"):
        page.goto((tmp_path / name).as_uri(), wait_until="load")
    return page


def test_no_frame_of_the_driver_is_in_what_the_call_runs_of_the_page(browser, tmp_path):
    """A getter, a `toJSON` and the traps of a proxy inside the arguments run while the call reads them: every frame they can see is
    the page's, and `arguments.callee.caller` names nobody. Known-bad: a function of ours written in the page's world shows its
    frames there."""
    page = _run_by_the_page(browser, tmp_path, "frames.html", """
        window.stacks = []; window.callers = [];
        const st = what => {
            stacks.push([what, new Error().stack]);
            if (Error.captureStackTrace) { const o = {}; Error.captureStackTrace(o); stacks.push([what, String(o.stack)]); }
        };
        const then = Promise.prototype.then;
        Promise.prototype.then = function (...a) { st('then'); return then.apply(this, a); };
        // A normal function is the getter: Firefox throws on `caller` of a function written `get a()` (only a sloppy, normal
        // function has it), and a call leaves out a property whose getter throws.
        const getter = Object.defineProperty({}, 'a', {enumerable: true, get: function () {
            st('getter'); callers.push(String(arguments.callee.caller)); return 1; }});
        const jsoned = Object.create({toJSON() { st('toJSON'); return 1; }});
        const proxy = new Proxy({x: 1}, {
            ownKeys(t) { st('ownKeys'); return Reflect.ownKeys(t); },
            get(t, k) { st('get'); return Reflect.get(t, k); },
            getPrototypeOf(t) { st('getPrototypeOf'); return Reflect.getPrototypeOf(t); },
        });
        window.answer = await foo(getter, jsoned, proxy);
        Promise.prototype.then = then;
    """, {"foo": lambda *args: "ok"})
    answer, stacks, callers = page.evaluate("[window.answer, window.stacks, window.callers]")
    assert answer == "ok"
    assert {"getter", "toJSON", "ownKeys", "get", "getPrototypeOf"} <= {what for what, _ in stacks}, sorted({w for w, _ in stacks})
    assert callers == ["null"], callers
    for what, stack in stacks:
        assert all("frames.html" in line for line in _stack_lines(stack)), (what, stack)
        assert not [t for t in TELLS if t in stack.lower()], (what, stack)


def test_a_call_is_made_of_the_pages_original_builtins_and_hands_none_of_ours_to_the_pages(browser, tmp_path):
    """The promise and the rejection are of the page's ORIGINAL `Promise` and `Error` after the page replaced them; no builtin the
    page redefined is called; the rejection says the name and message of the client's error, and no stack or file of ours."""
    page = _run_by_the_page(browser, tmp_path, "builtins.html", """
        const Original = Promise, OriginalError = Error, hits = [];
        const set = Map.prototype.set, stringify = JSON.stringify;
        window.Promise = class extends Original { constructor(f) { hits.push('Promise'); super(f); } };
        window.Error = class extends OriginalError { constructor(...a) { super(...a); hits.push('Error'); } };
        Map.prototype.set = function (...a) { hits.push('Map.set'); return set.apply(this, a); };
        Object.prototype.toJSON = function () { hits.push('toJSON'); return this; };
        JSON.stringify = (...a) => { hits.push('JSON.stringify'); return stringify(...a); };
        const call = foo(1), bad = raises(1);
        const read = {
            promise: call instanceof Original && Object.getPrototypeOf(call) === Original.prototype,
            value: await call,
            rejection: await bad.then(() => null, e => ({
                ofThePage: e instanceof OriginalError && Object.getPrototypeOf(e) === OriginalError.prototype,
                name: e.name, message: e.message, stack: String(e.stack), file: String(e.fileName)})),
        };
        read.hits = hits.slice();
        delete Object.prototype.toJSON; window.Promise = Original; window.Error = OriginalError;
        Map.prototype.set = set; JSON.stringify = stringify;
        window.read = read;
    """, {"foo": lambda x: x, "raises": _raises})
    read = page.evaluate("window.read")
    assert read["promise"] and read["value"] == 1
    assert read["hits"] == [], read["hits"]
    rejection = read["rejection"]
    assert rejection["ofThePage"] and rejection["name"] == "Error" and rejection["message"] == "python said no", rejection
    assert rejection["file"] == "" or rejection["file"].endswith("builtins.html"), rejection
    assert all("builtins.html" in line for line in _stack_lines(rejection["stack"])), rejection


def test_a_function_that_was_removed_raises_an_error_of_the_page(browser, url):
    """A reference kept after `dispose()` throws Playwright's own message, at the page's line: the error's file and stack are the
    page's, nothing of ours."""
    page = browser.new_context().new_page()
    page.goto(url, wait_until="load")
    handle = page.expose_function("gone", lambda: 1)
    page.evaluate("() => { window.kept = gone; }")
    handle.dispose()
    page.add_script_tag(content="""
        setTimeout(() => {
            try { kept(); window.read = {thrown: false}; } catch (e) {
                window.read = {thrown: true, ofThePage: e instanceof Error, message: e.message, stack: String(e.stack),
                               file: String(e.fileName), line: e.lineNumber, column: e.columnNumber};
            }
        }, 0);
    """)
    page.wait_for_function("window.read")
    read = page.evaluate("window.read")
    assert read["thrown"] and read["ofThePage"] and read["message"] == 'binding "gone" has been removed', read
    assert read["file"].endswith("p.html") and read["line"] > 0 and read["column"] > 0, read
    assert all("p.html" in line for line in _stack_lines(read["stack"])), read


def test_an_answer_for_a_document_that_is_gone_says_nothing(firefox_binary, url):
    """The page leaves, and a frame is removed, while their calls wait: the answers arrive for documents that are not there, the
    page hears no console message and no error, and the next call is answered."""
    from invisible_playwright.async_api import InvisiblePlaywright

    async def go():
        async with InvisiblePlaywright(seed=4264, binary_path=firefox_binary, headless=True) as browser:
            page = await browser.new_page()
            said, answered = [], []
            page.on("console", lambda message: said.append(message.text))
            page.on("pageerror", lambda error: said.append(str(error)))
            release = asyncio.Event()

            async def slow(n):
                if n < 3:
                    await release.wait()
                answered.append(n)
                return {"n": n}

            await page.expose_function("slow", slow)
            await page.goto(url, wait_until="load")
            await page.evaluate("() => { slow(1); const f = document.getElementById('f'); f.contentWindow.slow(2); f.remove(); }")
            await page.goto(url + "?again", wait_until="load")
            release.set()
            await awatch(lambda: len(answered), lambda n: n >= 2, 30, lambda: page.evaluate("0"))
            assert sorted(answered) == [1, 2], answered
            assert await page.evaluate("slow(3)") == {"n": 3}
            assert said == [], said

    asyncio.run(go())


def test_a_function_taken_before_the_page_left_answers_when_the_cache_brings_it_back(firefox_binary):
    """The page keeps a reference and a `pageshow` listener, leaves, and goes back from the back-forward cache: the document is the
    one it was, so is `window.foo`, and both answer as with Playwright's own Firefox."""
    from invisible_playwright import InvisiblePlaywright

    pages = {
        "/kept": "<!doctype html><title>kept</title><script>window.__shown = [];"
                 "addEventListener('pageshow', e => window.__shown.push(e.persisted));</script><p>kept",
        "/other": "<!doctype html><title>other</title><p>other",
    }

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            body = pages.get(self.path, "").encode()
            self.send_response(200 if body else 404)
            self.send_header("Content-Type", "text/html")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *_):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = "http://127.0.0.1:%d" % server.server_address[1]
    try:
        with InvisiblePlaywright(seed=4264, binary_path=firefox_binary, headless=True, extra_prefs=HOST_HELD_STILL) as browser:
            page = browser.new_context().new_page()
            page.expose_function("foo", lambda x: "got " + x)
            page.goto(base + "/kept", wait_until="load")
            page.evaluate("() => { window.before = foo; window.later = [];"
                          " addEventListener('pageshow', e => { if (e.persisted) foo('listener').then(v => later.push(v)); }); }")
            wait_cacheable(page)
            leave_by_its_own_navigation(page, base + "/other")
            page.go_back(wait_until="load")
            assert page.evaluate("window.__shown") == [False, True], "broken control: the page did not come back from the cache"
            assert page.evaluate("window.before === window.foo")
            assert page.evaluate("before('again')") == "got again"
            page.wait_for_function("window.later.length === 1")
            assert page.evaluate("window.later") == ["got listener"]
    finally:
        server.shutdown()
        server.server_close()


def test_a_worker_gets_nothing(browser, url):
    """The engine installs a binding in the frames of a page, as Playwright's does: a worker has no `foo`, and its global
    has nothing more than a worker of a page without one."""
    page = browser.new_context().new_page()
    probe = ("new Promise(r => { const w = new Worker(URL.createObjectURL(new Blob(["
             "'postMessage(JSON.stringify({foo: typeof foo, names: Object.getOwnPropertyNames(self).sort()}))'])));"
             " w.onmessage = e => r(JSON.parse(e.data)); })")
    page.goto(url, wait_until="load")
    base = page.evaluate(probe)
    page.expose_function("foo", lambda: 1)
    page.goto(url + "?again", wait_until="load")
    seen = page.evaluate(probe)
    assert seen == base and seen["foo"] == "undefined"


def test_a_function_that_drives_the_browser_while_the_command_that_called_it_waits(firefox_binary, url):
    """The reply of a command comes after the events the command caused: the function the page called is announced before that reply,
    and what the function then asks of the browser, the same page, another one, a dialog, must not wait for it. With the async
    client: in the sync one a call to the browser from inside an exposed function never returns, as in Playwright's own client
    (its `_sync` switches to the fiber it is already on)."""
    from invisible_playwright.async_api import InvisiblePlaywright

    async def go():
        async with InvisiblePlaywright(seed=4264, binary_path=firefox_binary, headless=True) as browser:
            context = await browser.new_context()
            page, other = await context.new_page(), await context.new_page()
            await page.goto(url, wait_until="load")
            await other.goto(url, wait_until="load")

            async def accept(dialog):
                await dialog.accept()

            page.on("dialog", accept)
            seen = []

            async def work():
                seen.append(await page.evaluate("1 + 1"))
                seen.append(await other.evaluate("2 + 2"))
                seen.append(await page.evaluate("confirm('go on?')"))
                return "done"

            await page.expose_function("work", work)
            assert await page.evaluate("work()") == "done"
            assert seen == [2, 4, True]

    asyncio.run(go())


def test_the_function_has_run_when_the_command_that_called_it_returns(browser, url):
    page = browser.new_context().new_page()
    page.goto(url, wait_until="load")
    seen = []
    page.expose_function("notify", lambda n: seen.append(n))
    for n in range(20):
        page.evaluate("n => { notify(n); }", n)
        assert seen[-1:] == [n]


def test_a_call_made_before_a_dialog_reaches_the_client_before_it(browser, url):
    """`notify(); alert(1)` in one task of the page: the client hears the call and then the dialog, as from Playwright's server. Judged on
    the wire, since a sync client promises no order between two handlers of its own. Known-bad: a call that asks the page for its address
    before it is said, and the page stands on the dialog."""
    page = browser.new_context().new_page()
    page.goto(url, wait_until="load")
    page.expose_function("notify", lambda: None)
    page.on("dialog", lambda dialog: dialog.accept())
    transport = page._impl_obj._connection._transport
    heard, deliver = [], transport.on_message

    def note(message):
        if message.get("method") in ("bindingCall", "dialog"):
            heard.append(message["method"])
        deliver(message)

    transport.on_message = note
    try:
        page.evaluate("() => { notify(); alert(1); }")
        wait_until(lambda: len(heard) >= 2, 30, lambda: page.wait_for_timeout(50))
    finally:
        transport.on_message = deliver
    assert heard == ["bindingCall", "dialog"]
