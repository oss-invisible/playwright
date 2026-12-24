"""Probe, not a test: in which order the focus of a window and a key of the other window reach the page's process."""
import glob, os, shutil, sys, tempfile, zipfile, subprocess

MODE = sys.argv[1]

if MODE == "patch":
    # Juggler lives in omni.ja: dumps that mark the order, on the candidate's own files.
    root, defer = sys.argv[2], sys.argv[3] == "defer"
    jar = os.path.join(root, "omni.ja")
    work = tempfile.mkdtemp()
    try:
        zipfile.ZipFile(jar).extractall(work)
    except zipfile.BadZipFile as e:
        print("PROBE zipfile cannot read the jar:", e)
        subprocess.run(["7z", "x", "-y", "-o" + work, jar])
    def edit(suffix, old, new):
        path = [p for p in glob.glob(work + "/**/" + os.path.basename(suffix), recursive=True) if p.replace("\\", "/").endswith(suffix)]
        assert len(path) == 1, (suffix, path)
        text = open(path[0], encoding="utf-8", newline="").read()
        assert text.count(old) == 1, (suffix, old, text.count(old))
        open(path[0], "w", encoding="utf-8", newline="").write(text.replace(old, new))
    edit("juggler/TargetRegistry.js", "        this._window.focus();\n",
         "        dump(`PROBE P focus() ask target=${this.id().slice(-4)} awaited=${!!activated}\\n`);\n"
         "        this._window.addEventListener('activate', () => dump(`PROBE P activate event target=${this.id().slice(-4)}\\n`), {once: true, capture: true});\n"
         "        this._window.focus();\n"
         "        dump(`PROBE P focus() returned\\n`);\n")
    edit("juggler/TargetRegistry.js", "      try {\n        await callback(activate);",
         ("      if (activate) await new Promise(r => Services.tm.dispatchToMainThread(r));\n" if defer else "") +
         "      dump(`PROBE P callback target=${this.id().slice(-4)}\\n`);\n"
         "      try {\n        await callback(activate);")
    edit("juggler/content/PageAgent.js", "  async _dispatchKeyEvent({type, keyCode, code, key, repeat, location, text, latency, stroke, at, behind}) {\n",
         "  async _dispatchKeyEvent({type, keyCode, code, key, repeat, location, text, latency, stroke, at, behind}) {\n"
         "    dump(`PROBE C ${type} pid=${Services.appinfo.processID} hasFocus=${this._frameTree.mainFrame().domWindow().document.hasFocus()}\\n`);\n")
    os.remove(jar)
    with zipfile.ZipFile(jar, "w", zipfile.ZIP_STORED) as z:
        for dirpath, _, names in os.walk(work):
            for name in names:
                full = os.path.join(dirpath, name)
                z.write(full, os.path.relpath(full, work).replace("\\", "/"))
    shutil.rmtree(work)
    sys.exit(0)

from invisible_core.juggler import connection
from invisible_playwright import InvisiblePlaywright


def pump(self):
    for raw in iter(self._stream.readline, b""):
        text = raw.decode("utf-8", "replace").rstrip()
        if "PROBE" in text or "D/Focus" in text and any(w in text for w in ("Raised", "Lowered", "<<", ">>", "SetActive", "ActivateOrDeactivate", "Focus called", "Element ", "Sending", "SetFocused")):
            sys.stdout.write(text[:200] + "\n")
        with self._cv:
            self._lines.append(text)
            if connection._READY in text:
                self._ready = True
                self._cv.notify_all()
    with self._cv:
        self._eof = True
        self._cv.notify_all()


connection.ProcessOutput._pump = pump
os.environ["MOZ_LOG"] = "sync,Focus:5"
TESTMODE = sys.argv[2:] == ["marionette"]

PAGE = """<button id=b>go</button><script>
window.__keys = []; window.__clicks = 0; window.__log = [];
const b = document.getElementById('b');
b.addEventListener('keydown', () => { window.__keys.push(document.hasFocus()); window.__log.push('keydown:' + document.hasFocus()); });
b.addEventListener('click', () => window.__clicks++);
for (const type of ['focus', 'blur']) window.addEventListener(type, () => window.__log.push(type));
</script>"""
ROUND_TRIP = "() => new Promise(done => requestAnimationFrame(() => requestAnimationFrame(done)))"
READ = "() => ({keys: window.__keys, clicks: window.__clicks, log: window.__log.join(' ')})"

prefs = {"browser.dom.window.dump.enabled": True, "devtools.console.stdout.chrome": True}
extra = {}
if TESTMODE:
    os.environ["MOZ_REMOTE_ALLOW_SYSTEM_ACCESS"] = "1"
    prefs["marionette.port"] = 0
    extra["extra_args"] = ["-marionette", "-remote-allow-system-access"]
with InvisiblePlaywright(seed=42, binary_path=os.environ["FF"], headless=True, humanize=False, extra_prefs=prefs, **extra) as browser:
    one = browser.new_context()
    for arm in ("two-contexts",):
        pages = []
        for name in ("first", "second"):
            page = browser.new_page() if arm == "two-contexts" else one.new_page()
            page.set_content(PAGE)
            page.focus("#b")
            pages.append(page)
        for page in pages:
            page.keyboard.press("Enter")
        for page in pages:
            page.evaluate(ROUND_TRIP)
            page.evaluate("() => { window.__keys = []; window.__clicks = 0; window.__log = []; }")
        print("PROBE ---- %s %s marionette=%s: presses" % (MODE, arm, TESTMODE), flush=True)
        for change in range(4):
            pages[change % 2].keyboard.press("Enter")
        for page in pages:
            page.evaluate(ROUND_TRIP)
        for i, page in enumerate(pages):
            print("PROBE RESULT %s marionette=%s page%d %r" % (MODE, TESTMODE, i, page.evaluate(READ)), flush=True)
