"""F386 probe (never merged): the D5 Juggler and core inside the candidate D4b, on the real engine.

D4b's C++ getter still answers a closed root to the service world. D5 takes that hook out, so the "sim" and "fake"
variants make the getter of the service world answer open roots only, as Mozilla's does.

Arms: base (D4b as built, core of the round), red (sim juggler, core of the round: closed roots MUST be lost), fake
(sim juggler with a stand-in core that asks chrome element by element), new (sim juggler, the new core). base, fake
and new must read the same; red proves that the old path is off.
"""
import hashlib
import json
import os
import pathlib
import shutil
import subprocess
import sys
import threading
import traceback
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from shadow_probe import BASE_SHA, read_jar

HERE = pathlib.Path(__file__).parent

# Evaluated in the service sandbox BEFORE the helpers of the new FrameTree.js: the getter as Mozilla's answers.
SIM = """(closedRootOf => {
  const native = Object.getOwnPropertyDescriptor(Element.prototype, 'shadowRoot').get;
  Object.defineProperty(Element.prototype, 'shadowRoot', {configurable: true, enumerable: true, get() {
    const root = native.call(this);
    return root && root.mode === 'open' ? root : %s;
  }});
})"""
ANCHOR = "    Cu.evalInSandbox(CLOSED_SHADOW_ROOTS_SOURCE, sandbox)("


def variant(kind):
    text = (HERE / "FrameTree.new.js").read_text(encoding="utf-8").replace("\r\n", "\n")
    if kind == "plain":
        return text
    other = {"sim": "null", "fake": "closedRootOf(this)"}[kind]
    assert text.count(ANCHOR) == 1
    line = "    Cu.evalInSandbox(%s, sandbox)(Cu.exportFunction(closedShadowRootOf, sandbox));\n" % json.dumps(SIM % other)
    return text.replace(ANCHOR, line + ANCHOR)


def patch(engine_dir, kind):
    new = variant(kind)
    done = 0
    ff = pathlib.Path(engine_dir)
    for jar in [ff / "omni.ja", ff / "browser" / "omni.ja"]:
        entries = read_jar(jar)
        hit = False
        for entry in [e for e in entries if "juggler" in e and e.rsplit("/", 1)[-1] == "FrameTree.js"]:
            text = entries[entry].decode("utf-8").replace("\r\n", "\n")
            sha = hashlib.sha256(text.encode("utf-8")).hexdigest()
            assert sha == BASE_SHA, "the packaged FrameTree.js is not the base one: %s %s" % (entry, sha)
            entries[entry] = new.encode("utf-8")
            done += 1
            hit = True
        if hit:
            with zipfile.ZipFile(jar, "w", zipfile.ZIP_STORED) as out:
                for entry, body in entries.items():
                    if not (entry.startswith("jsloader/") and "juggler" in entry):
                        out.writestr(entry, body)
    print("patched", kind, done, flush=True)
    assert done == 1


MAIN = """<!doctype html><meta charset=utf-8><body>
<div id=c1></div><div id=o1></div><div id=cov></div><div id=late></div><div id=latehost></div><div id=slotted><button id=b9>C9</button></div>
<input type=date id=date><input type=time id=time><video id=vid controls></video><audio id=aud controls></audio>
<marquee id=mq>m</marquee><details><summary>s</summary>x</details>
<iframe name=cross src="http://localhost:PORT/child"></iframe><iframe name=same src="/child"></iframe>
<script>(() => {
const rec = e => document.documentElement.setAttribute('data-c',
  (document.documentElement.getAttribute('data-c') || '') + e.currentTarget.id + ':' + e.isTrusted + ';');
const put = (host, mode, html) => {
  const r = host.attachShadow({mode});
  r.innerHTML = html;
  r.querySelectorAll('button').forEach(b => b.onclick = rec);
  return r;
};
const $ = id => document.getElementById(id);
const c1 = put($('c1'), 'closed', '<button id=b1>C1</button><span class=t>closed-one</span><div id=c2></div><div id=o3></div>'
  + '<label>Name <input id=in1></label><span id=lbl>Lbl</span><button id=b6 aria-labelledby=lbl></button>'
  + '<iframe name=inroot src="/child"></iframe>');
put(c1.getElementById('c2'), 'closed', '<button id=b2>C2</button><span class=t>closed-two</span>');
put(c1.getElementById('o3'), 'open', '<button id=b3>C3</button><span class=t>open-in-closed</span>');
const o1 = put($('o1'), 'open', '<div id=c4></div>');
put(o1.getElementById('c4'), 'closed', '<button id=b4>C4</button><span class=t>closed-in-open</span>');
put($('cov'), 'closed', '<div style="position:relative;width:200px;height:40px"><button id=under>under</button>'
  + '<div style="position:absolute;inset:0;background:#888">over</div></div>');
put($('slotted'), 'closed', '<slot></slot>');
$('b9').onclick = rec;
document.addEventListener('p-late', () => setTimeout(() => put($('late'), 'closed', '<button id=b5>C5</button>'), 900));
document.addEventListener('p-latehost', () => setTimeout(() => {
  const d = document.createElement('div');
  $('latehost').appendChild(d);
  put(d, 'closed', '<button id=b8>C8</button>');
}, 900));
const d1 = document.createElement('div');
d1.attachShadow({mode: 'closed'}).innerHTML = '<b class=dt>detached</b>';
const d2 = document.createElement('section');
d2.innerHTML = '<div></div>';
d2.firstChild.attachShadow({mode: 'closed'}).innerHTML = '<b class=dt>detached-deep</b>';
window.d1 = d1;
window.d2 = d2;
})()</script>"""

CHILD = """<!doctype html><meta charset=utf-8><body><div id=k></div><script>(() => {
const rec = e => document.documentElement.setAttribute('data-c',
  (document.documentElement.getAttribute('data-c') || '') + e.currentTarget.id + ':' + e.isTrusted + ';');
const r = document.getElementById('k').attachShadow({mode: 'closed'});
r.innerHTML = '<button id=cb1>CB1</button><div></div>';
const s = r.querySelector('div').attachShadow({mode: 'closed'});
s.innerHTML = '<button id=cb2>CB2</button><span>child-deep</span>';
r.querySelector('button').onclick = rec;
s.querySelector('button').onclick = rec;
})()</script>"""


class Pages(BaseHTTPRequestHandler):
    def do_GET(self):
        path = self.path.split("?")[0]
        html = {"/": MAIN, "/next": MAIN, "/child": CHILD}.get(path)
        data = (html or "").replace("PORT", str(self.server.server_address[1])).encode("utf-8")
        self.send_response(200 if html else 404)
        self.send_header("Content-Type", "text/html")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


def run(arm, binary):
    from invisible_playwright import InvisiblePlaywright

    server = ThreadingHTTPServer(("127.0.0.1", 0), Pages)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    port = str(server.server_address[1])
    base = "http://127.0.0.1:" + port
    out = {}
    folder = pathlib.Path(os.environ["PROBE_OUT"])
    folder.mkdir(parents=True, exist_ok=True)

    def note(name, make):
        try:
            out[name] = make()
        except Exception as error:  # a probe: every failure is a reading
            out[name] = "ERR %s: %s" % (type(error).__name__, str(error).split("\n")[0][:160])
        print("%s %s = %s" % (arm, name, str(out[name])[:300]), flush=True)
        (folder / (arm + ".json")).write_text(json.dumps(out, indent=1))

    with InvisiblePlaywright(seed=42, binary_path=binary, humanize=False, headless=True) as browser:
        page = browser.new_page()
        page.set_default_timeout(5000)
        client = page._impl_obj._connection._transport._server

        def world(expression):
            dispatcher = client._objects[page.main_frame._impl_obj._guid]
            return dispatcher.page.injected.evaluate(dispatcher.frame_id, expression)

        def send(event):
            page.evaluate("name => { document.dispatchEvent(new Event(name)); }", event)

        def clicked(frame=None):
            return (frame or page).locator("html").get_attribute("data-c")

        def click(selector):
            page.locator(selector).click(timeout=5000)
            return "clicked"

        def normal(text):
            return text.replace(port, "PORT")

        def covered():
            try:
                page.locator("#under").click(timeout=2500)
            except Exception as error:
                return "blocked: " + str(error).split("Last reason: ")[-1].split("\n")[0][:160]
            return "clicked"

        def detached(name):
            handle = page.evaluate_handle("window." + name).as_element()
            return [e.text_content() for e in handle.query_selector_all(".dt")]

        def content_flags():
            html = page.content()
            return {k: k in html for k in ("closed-one", "closed-two", "open-in-closed", "closed-in-open", "videocontrols",
                                           "datetime-input", "datetime-reset", "shadowrootmode")}

        page.goto(base + "/")
        page.wait_for_load_state("load")

        note("world_getter", lambda: world("String(document.getElementById('c1').shadowRoot)"))
        note("world_roots", lambda: world(
            "typeof closedShadowRoots === 'function' ? [...closedShadowRoots().keys()].map(h => h.id || h.localName).join() : 'no-helper'"))
        note("world_ua", lambda: world(
            "typeof openOrClosedShadowRoot === 'function' ? ['date','time','vid','aud','mq'].map(i => "
            "openOrClosedShadowRoot(document.getElementById(i)) ? 'root' : 'null').join() : 'no-helper'"))
        note("count_button", lambda: page.locator("button").count())
        note("count_input", lambda: page.locator("input").count())
        note("count_in_c1", lambda: page.locator("#c1 button").count())
        note("count_in_o1", lambda: page.locator("#o1 button").count())
        note("query_selector_all", lambda: len(page.query_selector_all("button")))
        note("eval_on_all", lambda: page.eval_on_selector_all("button", "els => els.length"))
        note("texts", lambda: page.locator("span.t").all_text_contents())
        note("text_deep", lambda: page.locator("#b2").text_content())
        note("visible_deep", lambda: page.locator("#b2").is_visible())
        note("role_count", lambda: page.get_by_role("button").count())
        note("role_labelled", lambda: page.get_by_role("button", name="Lbl").count())
        note("role_slotted", lambda: page.get_by_role("button", name="C9").count())
        note("by_text_two", lambda: page.get_by_text("closed-two").count())
        note("by_text_in_open", lambda: page.get_by_text("closed-in-open").count())
        note("has_text", lambda: page.locator("div", has_text="closed-two").count())
        note("has", lambda: page.locator("#c1", has=page.locator("#b2")).count())
        note("label_fill", lambda: (page.get_by_label("Name").fill("typed"), page.locator("#in1").input_value())[1])
        for ident in ("b1", "b2", "b3", "b4", "b6", "b9"):
            note("click_" + ident, lambda ident=ident: click("#" + ident))
        note("click_handle", lambda: (page.query_selector("#b2").click(), "clicked")[1])
        note("click_covered", covered)

        def late(event, selector):
            before = page.locator(selector).count()
            send(event)
            page.locator(selector).click(timeout=8000)
            return "before %d, clicked, after %d" % (before, page.locator(selector).count())

        note("late_root", lambda: late("p-late", "#b5"))
        note("late_host_and_root", lambda: late("p-latehost", "#b8"))
        note("clicked", clicked)
        for ident in ("date", "time", "vid", "aud", "mq"):
            note("ua_" + ident, lambda ident=ident: page.locator(
                "#%s button, #%s input, #%s span, #%s div" % (ident, ident, ident, ident)).count())
        note("detached", lambda: detached("d1"))
        note("detached_deep", lambda: detached("d2"))
        note("content_flags", content_flags)
        note("content_sha", lambda: hashlib.sha256(normal(page.content()).encode()).hexdigest()[:16])
        note("aria", lambda: normal(page.locator("body").aria_snapshot()))

        for name, frame_selector in (("cross", "iframe[name=cross]"), ("same", "iframe[name=same]"),
                                     ("inroot", "#c1 iframe[name=inroot]")):
            inner = page.frame_locator(frame_selector)
            note(name + "_count", lambda: inner.locator("button").count())
            note(name + "_click", lambda: (inner.locator("#cb2").click(timeout=5000), "clicked")[1])
            note(name + "_clicked", lambda: clicked(page.frame(name=name)))
            note(name + "_content", lambda: "child-deep" in page.frame(name=name).content())

        def removed():
            handle = page.query_selector("#cov")
            handle.evaluate("e => e.remove()")
            return [len(handle.query_selector_all("button")), handle.query_selector("#under").text_content()]

        note("removed_host", removed)

        def again(step):
            step()
            page.wait_for_load_state("load")
            count = page.locator("button").count()
            page.locator("#b2").click(timeout=5000)
            page.locator("#b4").click(timeout=5000)
            return [count, clicked(), "closed-two" in page.content()]

        note("after_navigation", lambda: again(lambda: page.goto(base + "/next")))
        note("after_reload", lambda: again(page.reload))
        note("after_back", lambda: again(page.go_back))
    server.shutdown()


# What base has to read for the comparison to mean something.
BASE_WANT = {
    "count_button": 7, "count_in_c1": 4, "count_in_o1": 1, "text_deep": "C2", "role_labelled": 1,
    "label_fill": "typed",
    "clicked": "b1:true;b2:true;b3:true;b4:true;b6:true;b9:true;b2:true;b5:true;b8:true;",
    "detached": ["detached"], "detached_deep": ["detached-deep"],
    "cross_count": 2, "same_count": 2, "inroot_count": 2, "cross_clicked": "cb2:true;",
}
# Readings that are not compared between arms: they say which world and path answered.
OWN = ("world_getter", "world_roots", "world_ua")


def judge(folder, arms):
    read = {arm: json.loads((pathlib.Path(folder) / (arm + ".json")).read_text()) for arm in arms}
    base = read["base"]
    red = 0
    for key, want in BASE_WANT.items():
        if base.get(key) != want:
            print("BASE NOT AS WANTED: %s = %s, wanted %s" % (key, str(base.get(key))[:300], want))
            red += 1
    if not str(base.get("click_covered")).startswith("blocked: "):
        print("BASE NOT AS WANTED: the covered button was clicked:", base.get("click_covered"))
        red += 1
    print("BASE click_covered:", base.get("click_covered"))
    for arm in arms:
        if arm == "base":
            continue
        differ = [k for k in base if k not in OWN and read[arm].get(k) != base[k]]
        print("ARM %s: %d readings, %d differ from base, %d errors; getter=%s roots=%s ua=%s" % (
            arm, len(read[arm]), len(differ), sum(str(v).startswith("ERR") for v in read[arm].values()),
            read[arm].get("world_getter"), read[arm].get("world_roots"), read[arm].get("world_ua")))
        for key in differ:
            print("DIFF %s %s: %s | base %s" % (arm, key, str(read[arm].get(key))[:200], str(base[key])[:200]))
        if arm == "red":
            if not differ or read[arm].get("world_getter") != "null":
                print("RED ARM DID NOT GO RED")
                red += 1
        else:
            red += len(differ)
            if (read[arm].get("world_getter") == "null") != (arm == "new"):
                print("ARM %s: the getter of the service world is not the expected one" % arm)
                red += 1
    print("BASE ARM: getter=%s roots=%s ua=%s errors=%s" % (
        base.get("world_getter"), base.get("world_roots"), base.get("world_ua"),
        [k for k, v in base.items() if str(v).startswith("ERR")]))
    print("VERDICT:", "OK" if not red else "%d problems" % red)
    return 1 if red else 0


ARMS = {"base": (None, ""), "red": ("sim", ""), "fake": ("fake", ""), "new": ("sim", "CORE_NEW")}


def drive(arms):
    work = pathlib.Path(os.environ["RUNNER_TEMP"]) / "f386-d5"
    out = work / "out"
    ff = pathlib.Path(os.environ["FF"])
    for arm in arms:
        kind, core = ARMS[arm]
        binary = ff
        if kind:
            folder = work / ("ff-" + arm)
            shutil.copytree(ff.parent, folder, symlinks=True)
            patch(folder, kind)
            binary = folder / ff.name
        env = dict(os.environ, PROBE_OUT=str(out))
        env["PYTHONPATH"] = os.pathsep.join(([os.environ[core]] if core else []) + [str(HERE)])
        subprocess.run([sys.executable, "-u", "-c",
                        "import sys, invisible_core; print('core of this arm', invisible_core.__file__)"], env=env, check=True)
        code = subprocess.run([sys.executable, "-u", str(HERE / "d5_probe.py"), "run", arm, str(binary)],
                              env=env, timeout=240).returncode
        print("arm", arm, "exit", code, flush=True)
    return judge(out, [a for a in arms])


if __name__ == "__main__":
    if sys.argv[1] == "run":
        run(sys.argv[2], sys.argv[3])
    else:
        sys.exit(drive(sys.argv[2:]))
