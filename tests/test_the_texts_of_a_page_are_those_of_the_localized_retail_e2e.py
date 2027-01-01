"""Every text of the browser a page can read is that of the official Firefox of the same language.

A session in German, Japanese, Arabic, Brazilian Portuguese or Simplified Chinese: 32 readings of one page, each compared with the official build of that language of the
same Firefox release (archive.mozilla.org, ``win64/<language>/Firefox Setup <v>.exe``), launched with a new profile and no language preference of its own: the build is the
language. Ours is asked for the same language through the ``locale`` of the launch, the road of the product, never through a preference set by the test.

The readings: ``navigator.language``, ``navigator.languages``, the locale of ``Intl.DateTimeFormat``, the ``validationMessage`` of 14 form controls, the width of 11
controls whose labels are Firefox's own, the text of the ``parsererror`` of ``DOMParser``, the title of an image document in a frame, the text of a broken XML document in a
frame, and which ``<text>`` of an SVG ``<switch>`` is drawn. The one thing taken out of them is the host and port of the server, which are not the same for two servers.

A text in another script is as wide on the two roads that start the engine (the served one of `InvisiblePlaywright` and the core's `instance.launch`): the languages of the
session reach the engine's process on both (`LANG`), and a page must not tell which road started it.

THE REGIONAL FORMAT. Retail takes the format of its dates and numbers from Windows, ours takes it from what the core declares. Retail is read under the format Windows
gives the language (``_windows_culture``): a Japanese Firefox on a Japanese Windows reads ``ja-JP``, not ``ja``. The second test reads those formats one by one, in the
page, in a dedicated worker, in the frame of another site and in a new window, for three languages with no country (ja, de, ar) and two with one (it-IT, en-US).

Windows reads retail live and writes what it read into the evidence of the job (``retail_records/page_texts_retail_162_<language>.json``). Linux has no retail for
Windows: it compares ours with that record, kept in ``tests/data``, and a missing record is red.

A retail browser that answers in another language than its build, or in English, is no reference: BROKEN CONTROL, no finding about ours.

A CONTEXT WITH A LANGUAGE OF ITS OWN (``new_context(locale=...)``) holds pages of another language in the browser of the session: ``navigator.language``,
``navigator.languages``, the locale of ``Intl`` and the choice of an SVG ``<switch>`` (in the page, and in an SVG shown as an image, which no window holds) are the
context's; every text of Firefox's own stays the session's, as in a Firefox whose interface is in one language and whose pages ask for another. No official build reads
that by itself: the expected readings are the record of the session, with those four from the record of the context; the context's ``Intl`` locale is its language as
asked, because the Windows format is of the session's language (a Japanese Firefox on an Italian Windows reads ``ja``).
"""
from __future__ import annotations

import http.server
import json
import struct
import sys
import threading
import time
import zlib
from typing import Any, Callable, Dict, List

import pytest
from _retail_record import keep_reading, kept
from _retail_reference import RetailDriver, RetailSession, localized_executable, retail_executable
from _servers import LocalServer
from _settled_fallback import SETTLED_FALLBACK
from _stock_twin import BrokenControl
from _waits import wait_until
from _window_origin import CASES, DEADLINE_S, launch_case
from _windows_culture import FORMAT_OF, windows_regional_format

#: On Windows the retail reading sets the regional format of the user, which every browser started on the machine reads: the file has the machine alone there.
pytestmark = [pytest.mark.e2e] + ([pytest.mark.wall_clock] if sys.platform == "win32" else [])

CASE = "1920x1080-dpr1.0"
LANGUAGES = ("de", "ja", "ar", "pt-BR", "zh-CN")
READINGS = 32
ENGLISH_REQUIRED = "Please fill out this field."
READ = "document.getElementById('readings').textContent"
#: (the session, the context): two languages written in Latin letters, so that no width of the page depends on which of the two it speaks.
MIXED = (("de", "pt-BR"), ("pt-BR", "de"))
#: The readings that are the context's in a context with a language of its own; every other one is the session's.
OF_THE_CONTEXT = ("navigator.language", "navigator.languages", "Intl locale", "svg switch")
#: Red for German, blue for Portuguese, black for neither.
SWITCH_SVG = ('<svg xmlns="http://www.w3.org/2000/svg" width="10" height="10"><switch><rect width="10" height="10" fill="#f00" systemLanguage="de"/>'
              '<rect width="10" height="10" fill="#00f" systemLanguage="pt"/><rect width="10" height="10" fill="#000"/></switch></svg>')
#: Which of them the image draws, read from a canvas by the channel that dominates (the canvas of a session is noised by a few units).
IMAGE_SWITCH = """() => new Promise((done, fail) => {
  const image = new Image();
  image.onload = () => {
    const canvas = document.createElement('canvas');
    canvas.width = canvas.height = 10;
    const pen = canvas.getContext('2d');
    pen.drawImage(image, 0, 0);
    const [red, , blue] = pen.getImageData(5, 5, 1, 1).data;
    done(red > 128 ? 'de' : blue > 128 ? 'pt' : 'neither');
  };
  image.onerror = () => fail(new Error('the SVG image did not load'));
  image.src = '/switch.svg';
})"""

PAGE = """<!doctype html><meta charset="utf-8"><title>texts</title><body><pre id="readings" hidden></pre>
<script>
const VALIDATION = {
  required: '<input required>', email: '<input type="email" value="a">', url: '<input type="url" value="a">',
  numberMin: '<input type="number" min="5" value="1">', numberMax: '<input type="number" max="5" value="9">',
  step: '<input type="number" step="3" value="4">', pattern: '<input pattern="[0-9]+" value="a" title="t">',
  checkbox: '<input type="checkbox" required>', radio: '<input type="radio" name="r" required>',
  select: '<select required><option value="">a</option></select>', textarea: '<textarea required></textarea>',
  file: '<input type="file" required>', dateMin: '<input type="date" min="2020-05-20" value="2020-01-01">',
  timeMin: '<input type="time" min="10:00" value="09:00">',
};
const WIDTHS = {
  submit: '<input type="submit">', reset: '<input type="reset">', image: '<input type="image">', file: '<input type="file">',
  fileMany: '<input type="file" multiple>', folder: '<input type="file" webkitdirectory>',
  details: '<details style="display:inline-block"></details>', date: '<input type="date">', time: '<input type="time">',
  datetime: '<input type="datetime-local">', number: '<input type="number">',
};
function add(html) {
  const box = document.createElement('div');
  box.innerHTML = html;
  document.body.appendChild(box);
  return box;
}
const drawn = () => new Promise(done => requestAnimationFrame(() => requestAnimationFrame(done)));
const framed = src => new Promise(done => {
  const frame = document.createElement('iframe');
  frame.onload = () => done(frame.contentDocument);
  frame.src = src;
  document.body.appendChild(frame);
});
const without_server = text => text.split(location.host).join('HOST');
async function read() {
  const r = {
    'navigator.language': navigator.language,
    'navigator.languages': navigator.languages.join(','),
    'Intl locale': new Intl.DateTimeFormat().resolvedOptions().locale,
  };
  for (const [name, html] of Object.entries(VALIDATION)) {
    const box = add(html);
    r['validationMessage ' + name] = box.firstChild.validationMessage;
    box.remove();
  }
  for (const [name, html] of Object.entries(WIDTHS)) {
    const box = add(html);
    await drawn();
    r['width ' + name] = box.firstChild.getBoundingClientRect().width;
    box.remove();
  }
  const broken = new DOMParser().parseFromString('<a><b></a>', 'application/xml');
  r['parsererror'] = without_server(broken.documentElement.textContent);
  r['image document title'] = (await framed('/img.png')).title;
  r['broken XML in a frame'] = without_server((await framed('/bad.xml')).documentElement.textContent);
  const texts = ['de', 'ja', 'ar', 'pt', 'zh'].map(l => '<text y="10" systemLanguage="' + l + '">' + l + '</text>').join('');
  const svg = add('<svg><switch>' + texts + '<text y="10">en</text></switch></svg>');
  await drawn();
  r['svg switch'] = [...svg.querySelectorAll('text')].map(t => t.getBoundingClientRect().width > 0 ? 1 : 0).join('');
  return r;
}
read().then(r => JSON.stringify(r), e => JSON.stringify({error: String(e)}))
  .then(t => { document.getElementById('readings').textContent = t; });
</script>"""


def _png(width: int = 40, height: int = 30) -> bytes:
    """A red rectangle: the title of its image document says its type and size."""
    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)

    rows = b"".join(b"\x00" + b"\xff\x00\x00" * width for _ in range(height))
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b"")


#: One text per script, and the same Han text with no `lang` (the page's language is then the session's).
SCRIPTS_PAGE = """<!doctype html><meta charset="utf-8"><title>scripts</title><body><script>
const TEXTS = {'': '直骨角 Hello 123', ja: '日本語の直骨角テキスト Hello 123', 'zh-CN': '中文直骨角文本 Hello 123', 'zh-TW': '繁體中文直骨角 Hello 123',
  ko: '한국어 텍스트 Hello 123', th: 'ภาษาไทยทดสอบ Hello 123', ar: 'اللغة العربية Hello 123', he: 'טקסט בעברית Hello 123'};
const drawn = () => new Promise(done => requestAnimationFrame(() => requestAnimationFrame(done)));
function widths() {
  const out = {};
  for (const [lang, text] of Object.entries(TEXTS)) for (const family of ['serif', 'sans-serif', 'monospace']) {
    const span = document.createElement('span');
    if (lang) span.lang = lang;
    span.style.font = '32px ' + family;
    span.textContent = text;
    document.body.appendChild(span);
    out[(lang || 'no lang') + ' ' + family] = span.getBoundingClientRect().width;
    span.remove();
  }
  return out;
}
(async () => {
  widths();
  await drawn();
  await fetch('/widths', {method: 'POST', body: JSON.stringify(widths())});
})();
</script>"""
SCRIPT_READINGS = 24

#: What the default locale of a page formats, read in every kind of global (no DOM: a worker runs it too).
FORMATS_JS = """function readFormats() {
  const moment = new Date(Date.UTC(2026, 11, 27, 13, 5, 9)), utc = {timeZone: 'UTC'};
  const locale = new Intl.DateTimeFormat().resolvedOptions().locale;
  const tag = new Intl.Locale(locale);
  const plural = new Intl.PluralRules();
  return {
    'DateTimeFormat locale': locale,
    'hour cycle': new Intl.DateTimeFormat(undefined, {hour: 'numeric'}).resolvedOptions().hourCycle,
    'toLocaleString': moment.toLocaleString(undefined, utc),
    'toLocaleDateString': moment.toLocaleDateString(undefined, utc),
    'toLocaleDateString full': moment.toLocaleDateString(undefined, {dateStyle: 'full', timeZone: 'UTC'}),
    'toLocaleTimeString': moment.toLocaleTimeString(undefined, utc),
    'NumberFormat locale': new Intl.NumberFormat().resolvedOptions().locale,
    'numbering system': new Intl.NumberFormat().resolvedOptions().numberingSystem,
    'number': (1234567.891).toLocaleString(),
    'currency': new Intl.NumberFormat(undefined, {style: 'currency', currency: 'EUR'}).format(-1234.5),
    'week': JSON.stringify(tag.getWeekInfo ? tag.getWeekInfo() : tag.weekInfo),
    'PluralRules': plural.resolvedOptions().locale + ' ' + [0, 1, 2, 3, 11, 100].map(n => plural.select(n)).join(),
    'Collator locale': new Intl.Collator().resolvedOptions().locale,
    'Collator order': ['z', 'ä', 'a', 'ö', 'ß', 'ss', 'ア', 'あ', '阿', 'ا', 'ب', '10', '9'].sort(new Intl.Collator().compare).join(' '),
    'RelativeTimeFormat': new Intl.RelativeTimeFormat().format(-2, 'day'),
    'ListFormat': new Intl.ListFormat().format(['a', 'b', 'c']),
  };
}
"""
#: The page reads itself and the widths of its date and time controls, then gathers what a worker, the frame of another site and a new window read.
FORMATS_PAGE = """<!doctype html><meta charset="utf-8"><title>formats</title><body><pre id="readings" hidden></pre>
<script src="/formats.js"></script>
<script>
const got = {};
function keep(who, reading) {
  got[who] = reading;
  if (Object.keys(got).length === 4) document.getElementById('readings').textContent = JSON.stringify(got);
}
addEventListener('message', e => keep(e.data.who, e.data.reading));
new Worker('/formats_worker.js').onmessage = e => keep('worker', e.data);
const frame = document.createElement('iframe');
frame.src = 'http://127.0.0.2:' + location.port + '/formats_frame';
document.body.appendChild(frame);
const page = readFormats();
const inputs = ['date', 'time', 'number', 'datetime-local'].map(kind => {
  const input = document.createElement('input');
  input.type = kind;
  document.body.appendChild(input);
  return input;
});
requestAnimationFrame(() => requestAnimationFrame(() => {
  for (const input of inputs) page['width ' + input.type] = input.getBoundingClientRect().width;
  keep('page', page);
  window.open('/formats_popup');       // last: a new tab in front would stop the frames of this one
}));
</script>"""
FRAME_PAGE = """<!doctype html><meta charset="utf-8"><script src="/formats.js"></script>
<script>parent.postMessage({who: 'frame', reading: readFormats()}, '*');</script>"""
POPUP_PAGE = """<!doctype html><meta charset="utf-8"><script src="/formats.js"></script>
<script>opener.postMessage({who: 'popup', reading: readFormats()}, '*');</script>"""
WORKER_JS = "importScripts('/formats.js'); postMessage(readFormats());"
FORMAT_LANGUAGES = ("ja", "de", "ar", "it-IT", "en-US")
FORMAT_READINGS = 16
#: Mozilla's build of a language of the formats, where its name is not the language: the Italian one is ``it``.
FORMAT_BUILD = {"it-IT": "it"}
#: the localized builds the file asks for (en-US is the job's own retail): the rows list them in retail_locales
LOCALIZED_LANGUAGES = LANGUAGES + tuple(FORMAT_BUILD.get(language, language) for language in FORMAT_LANGUAGES if language != "en-US" and FORMAT_BUILD.get(language, language) not in LANGUAGES)
CONTROL_WIDTHS = 4
#: The page opens its new window with no click, in both browsers.
POPUP_PREFS = {"dom.disable_open_during_load": False}

ANSWERS = {"/": (PAGE.encode("utf-8"), "text/html; charset=utf-8"), "/img.png": (_png(), "image/png"), "/bad.xml": (b"<a><b></a>", "application/xml"),
           "/scripts": (SCRIPTS_PAGE.encode("utf-8"), "text/html; charset=utf-8"), "/switch.svg": (SWITCH_SVG.encode("utf-8"), "image/svg+xml"),
           "/formats": (FORMATS_PAGE.encode("utf-8"), "text/html; charset=utf-8"), "/formats.js": (FORMATS_JS.encode("utf-8"), "text/javascript; charset=utf-8"),
           "/formats_frame": (FRAME_PAGE.encode("utf-8"), "text/html; charset=utf-8"), "/formats_popup": (POPUP_PAGE.encode("utf-8"), "text/html; charset=utf-8"),
           "/formats_worker.js": (WORKER_JS.encode("utf-8"), "text/javascript; charset=utf-8")}


class _Site(http.server.BaseHTTPRequestHandler):
    posted: List[bytes] = []

    def do_POST(self):  # noqa: N802
        self.posted.append(self.rfile.read(int(self.headers.get("Content-Length") or 0)))
        self.send_response(200)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_GET(self):  # noqa: N802
        if self.path not in ANSWERS:
            self.send_error(404)
            return
        body, kind = ANSWERS[self.path]
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


@pytest.fixture(scope="module")
def site():
    with LocalServer(("127.0.0.1", 0), _Site) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            yield "http://127.0.0.1:%d/" % server.server_port
        finally:
            server.shutdown()


@pytest.fixture(scope="module")
def two_sites():
    """The same server on every loopback address: 127.0.0.1 and 127.0.0.2 are two sites for the browser."""
    with LocalServer(("0.0.0.0", 0), _Site) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            yield "http://127.0.0.1:%d/" % server.server_port
        finally:
            server.shutdown()


def _retail_reads(executable: str, url: str, prefs: Dict[str, Any] | None = None) -> Dict[str, Any]:
    with RetailSession(executable, CASES[CASE][0], prefs=dict(SETTLED_FALLBACK, **(prefs or {}))) as session:
        driver = RetailDriver(session)
        driver.goto(url)
        if not wait_until(lambda: driver.eval(READ), DEADLINE_S, lambda: driver.wait_for_timeout(100)):
            raise BrokenControl("BROKEN CONTROL, no finding about ours: the page of retail read nothing in %d s" % DEADLINE_S)
        return json.loads(driver.eval(READ))


def _ours_reads(firefox_binary: str, language: str, url: str, **extra: Any) -> Dict[str, Any]:
    extra["extra_prefs"] = dict(SETTLED_FALLBACK, **extra.get("extra_prefs", {}))
    with launch_case(firefox_binary, CASE, locale=language, **extra) as browser:
        page = browser.new_page()
        page.goto(url)
        page.wait_for_function(READ, timeout=DEADLINE_S * 1000, polling=100)     # not on frames: a new tab in front stops them
        return json.loads(page.evaluate(READ))


def _check_the_reference(language: str, retail: Dict[str, Any]) -> None:
    if (len(retail) != READINGS or retail.get("navigator.language") != language or retail.get("validationMessage required") in (None, "", ENGLISH_REQUIRED)):
        raise BrokenControl("BROKEN CONTROL, no finding about ours: the retail of %s does not read %d texts in its language: %r" % (language, READINGS, retail))


@pytest.mark.parametrize("language", LANGUAGES)
def test_the_texts_of_a_page_are_those_of_the_localized_retail(firefox_binary, site, language):
    record = "page_texts_retail_162_" + language
    if sys.platform == "win32":
        executable = localized_executable(language)
        with windows_regional_format(FORMAT_OF[language]):
            retail = _retail_reads(executable, site)
        _check_the_reference(language, retail)
        keep_reading(record, {}, retail, executable)        # before ours is read: a red run leaves the record in its evidence too
    else:
        retail = _kept_retail(language)

    ours = _ours_reads(firefox_binary, language, site)

    differing = ["%s: retail %r, ours %r" % (name, retail.get(name), ours.get(name)) for name in sorted(set(retail) | set(ours)) if retail.get(name) != ours.get(name)]
    assert not differing, "%d of the %d readings in %s are not those of retail:\n%s" % (len(differing), READINGS, language, "\n".join(differing))
    assert len(ours) == READINGS, "ours read %d texts, not %d: %r" % (len(ours), READINGS, ours)
    if sys.platform == "win32":
        stale = kept(record)
        assert stale is None or stale["reading"] == retail, "tests/data/%s.json is not what retail reads here: take the file of this run's evidence" % record


def _kept(record: str) -> Dict[str, Any]:
    stored = kept(record)
    if stored is None:
        raise BrokenControl("BROKEN CONTROL, no finding about ours: tests/data/%s.json is not there; a Windows leg of this test writes it in its evidence" % record)
    return stored["reading"]


def _kept_retail(language: str) -> Dict[str, Any]:
    reading = _kept("page_texts_retail_162_" + language)
    _check_the_reference(language, reading)
    return reading


def _without_widths(reading: Dict[str, Any]) -> Dict[str, Any]:
    return {name: value for name, value in reading.items() if not name.startswith("width ")}


def _check_the_formats_of_the_reference(language: str, retail: Dict[str, Any]) -> None:
    page = retail.get("page") or {}
    others = [retail.get(who) for who in ("worker", "frame", "popup")]
    if (len(page) != FORMAT_READINGS + CONTROL_WIDTHS or any(other != _without_widths(page) for other in others)
            or str(page.get("DateTimeFormat locale")).split("-")[0] != language.split("-")[0]):
        raise BrokenControl("BROKEN CONTROL, no finding about ours: the retail of %s does not read the %d formats of its language in all four globals: %r" % (language, FORMAT_READINGS, retail))


def _retail_of(language: str) -> str:
    """The official build in ``language``: the job's own for en-US, and Mozilla's build of FORMAT_BUILD else."""
    return retail_executable() if language == "en-US" else localized_executable(FORMAT_BUILD.get(language, language))


@pytest.mark.parametrize("language", FORMAT_LANGUAGES)
def test_the_formats_of_a_page_are_those_of_the_localized_retail_in_every_global(firefox_binary, two_sites, language):
    record = "page_formats_retail_162_" + language
    url = two_sites + "formats"
    if sys.platform == "win32":
        executable = _retail_of(language)
        with windows_regional_format(FORMAT_OF[language]):
            retail = _retail_reads(executable, url, prefs=POPUP_PREFS)
        _check_the_formats_of_the_reference(language, retail)
        keep_reading(record, {}, retail, executable)
    else:
        retail = _kept(record)
        _check_the_formats_of_the_reference(language, retail)

    ours = _ours_reads(firefox_binary, language, url, extra_prefs=POPUP_PREFS)

    page = ours["page"]
    differing = ["%s: retail %r, ours %r" % (name, retail["page"].get(name), page.get(name))
                 for name in sorted(set(retail["page"]) | set(page)) if retail["page"].get(name) != page.get(name)]
    assert not differing, "%d of the %d formats and widths in %s are not those of retail:\n%s" % (len(differing), FORMAT_READINGS + CONTROL_WIDTHS, language, "\n".join(differing))
    for who in ("worker", "frame", "popup"):
        assert ours[who] == _without_widths(page), "the %s of a %s session does not format as its page: %r, page %r" % (who, language, ours[who], page)
    if sys.platform == "win32":
        stale = kept(record)
        assert stale is None or stale["reading"] == retail, "tests/data/%s.json is not what retail reads here: take the file of this run's evidence" % record


@pytest.mark.parametrize("session, context", MIXED)
def test_a_context_with_a_language_of_its_own_reads_it_beside_the_texts_of_the_session(firefox_binary, site, session, context):
    of_the_context = _kept_retail(context)
    expected = dict(_kept_retail(session), **{name: of_the_context[name] for name in OF_THE_CONTEXT})
    expected["Intl locale"] = context       # the Windows format is of the session's language: the context's language formats by itself

    with launch_case(firefox_binary, CASE, locale=session, extra_prefs=SETTLED_FALLBACK) as browser:
        page = browser.new_context(locale=context).new_page()
        page.goto(site)
        page.wait_for_function(READ, timeout=DEADLINE_S * 1000)
        ours = json.loads(page.evaluate(READ))
        image = page.evaluate(IMAGE_SWITCH)

    differing = ["%s: expected %r, ours %r" % (name, expected.get(name), ours.get(name)) for name in sorted(set(expected) | set(ours)) if expected.get(name) != ours.get(name)]
    assert not differing, "%d of the %d readings of a %s context in a %s session are not those expected:\n%s" % (len(differing), READINGS, context, session, "\n".join(differing))
    assert image == context.split("-")[0], "an SVG shown as an image in a %s context of a %s session draws %r" % (context, session, image)


def _widths(goto: Callable[[str], Any], site: str) -> Dict[str, float]:
    _Site.posted.clear()
    goto(site + "scripts")
    if not wait_until(lambda: _Site.posted, DEADLINE_S, lambda: time.sleep(0.1)):
        raise BrokenControl("BROKEN CONTROL, no finding about ours: the page posted no widths in %d s" % DEADLINE_S)
    return json.loads(_Site.posted[0])


@pytest.mark.parametrize("language", ("en-US", "ja"))
def test_a_text_in_any_script_is_as_wide_on_the_direct_road_as_on_the_served_one(firefox_binary, site, language):
    from invisible_core.juggler import instance

    session = launch_case(firefox_binary, CASE, locale=language, extra_prefs=SETTLED_FALLBACK)
    with session as browser:
        served = _widths(browser.new_page().goto, site)
        # The direct road gets what the session handed the served one: the same prefs, the same environment (so the same hidden screen) and a window.
        prefs = session._build_prefs()
        direct_browser = instance.launch(firefox_binary, prefs=prefs, env=session._build_env(prefs), headless=False, exit=None, seed=session.seed)
        try:
            page = direct_browser.new_context().new_page()
            direct = _widths(lambda url: page.lifecycle.goto(url, until="load", timeout=DEADLINE_S), site)
        finally:
            direct_browser.close()

    assert len(served) == len(direct) == SCRIPT_READINGS, (served, direct)
    differing = ["%s: served %r, direct %r" % (name, served[name], direct.get(name)) for name in sorted(served) if served[name] != direct.get(name)]
    assert not differing, "%d of the %d widths of a %s session differ between the two roads:\n%s" % (len(differing), SCRIPT_READINGS, language, "\n".join(differing))
