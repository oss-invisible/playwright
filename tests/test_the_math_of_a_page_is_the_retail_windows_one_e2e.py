"""Every result of the math library a page can read is bit for bit the one of retail Firefox on Windows.

What it fixes: Math.*, the CSS math functions and the rotation matrices come from libm. Windows retail computes them in ucrtbase.dll, a Linux build in glibc, and the two differ in the last bit of
some results: Math.pow(29.5, -4.75) is 0x3e7c00733b7380cb on Windows and 0x3e7c00733b7380cc with glibc, so one call tells the host's system. libxul now carries ucrtbase's results itself
(gfx/idwr), and takes nothing from the host's libm that a page could tell apart.

NO NUMBER OF RETAIL IS TYPED HERE. The values are read from ``ci/retail-math.json``, which ``scripts/capture_retail_math.py`` writes by running retail Firefox 159.0 on Windows on the page of
this test (the file carries the page's sha256, the browser's version, build id and sha256, and ucrtbase.dll's version and sha256).

Red on an engine that uses glibc's libm: the witness reads ...cc, and libxul.so imports sin, pow and the others from libm.so.6.
"""
from __future__ import annotations

import hashlib
import json
import struct
import sys
import threading
from http.server import BaseHTTPRequestHandler
from pathlib import Path

import pytest

from _servers import LocalServer

pytestmark = pytest.mark.e2e

ROOT = Path(__file__).resolve().parent.parent
PAGE = (ROOT / "tests" / "data" / "math_page.html").read_bytes()
RETAIL = json.loads((ROOT / "ci" / "retail-math.json").read_text(encoding="utf-8"))
SEED = 4
DEADLINE_MS = 60_000

#: The names libxul defines itself: none of them may be in its dynamic symbol table.
NAMES = ("sin", "cos", "tan", "sinf", "cosf", "tanf", "powf", "hypot", "sincos", "sincosf", "pow", "exp", "log", "asin", "acos", "atan", "atan2", "expf", "logf", "asinf", "acosf",
         "atanf", "atan2f", "hypotf", "cbrt", "cbrtf", "log2")
#: IEEE 754 fixes these results to the last bit: every libm gives the same.
EXACT = ("ceil", "ceilf", "floor", "floorf", "fma", "fmaf", "fmod", "fmodf", "frexp", "frexpf", "ldexp", "ldexpf", "llrint", "llround", "llroundf", "lrint", "lrintf", "lround", "lroundf",
         "modf", "modff", "nearbyint", "nearbyintf", "nextafter", "nextafterf", "nexttoward", "remainder", "remainderf", "rint", "rintf", "round", "roundf", "scalbn", "scalbnf", "sqrt", "sqrtf", "trunc", "truncf")
#: No result of math: fegetround only reads the rounding mode of the processor (libxul: GetFPUControlState of nsUserCharacteristics.cpp, std::fegetround).
MODE = ("fegetround",)
#: Not ported: no caller in libxul that a page can read was found (Math.sinh and the others are SpiderMonkey's fdlibm). A new page-readable caller means porting the function.
NOT_PORTED = ("acosh", "acoshf", "asinh", "asinhf", "atanh", "atanhf", "cosh", "coshf", "exp2", "exp2f", "expm1", "expm1f", "log10", "log10f", "log1p", "log1pf", "log2f", "sinh", "sinhf",
              "tanh", "tanhf")


class _Page(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(PAGE)))
        self.end_headers()
        self.wfile.write(PAGE)


def _different(ours, retail) -> list[str]:
    """Where two readings differ: the path, ours and retail's, the first three places of each list."""
    found: list[str] = []

    def walk(a, b, path):
        if isinstance(b, dict) and isinstance(a, dict) and set(a) == set(b):
            for key in b:
                walk(a[key], b[key], "%s.%s" % (path, key))
        elif isinstance(b, list) and isinstance(a, list) and len(a) == len(b):
            places = [i for i in range(len(b)) if a[i] != b[i]]
            for i in places[:3]:
                walk(a[i], b[i], "%s[%d]" % (path, i))
            if len(places) > 3:
                found.append("%s: %d of %d differ" % (path, len(places), len(b)))
        elif a != b:
            found.append("%s: ours %r, retail %r" % (path, a, b))

    walk(ours, retail, "result")
    return found


def _imports_of_libm(path: Path):
    """[(name, defined, library)] of an ELF64 little-endian library's .dynsym; library is the file a version of an imported symbol comes from."""
    b = path.read_bytes()
    assert b[:6] == b"\x7fELF\x02\x01", "BROKEN CONTROL, no finding about ours: %s is not ELF64 little-endian" % path
    shoff, = struct.unpack_from("<Q", b, 0x28)
    shentsize, shnum = struct.unpack_from("<HH", b, 0x3A)
    sections = [struct.unpack_from("<IIQQQQIIQQ", b, shoff + i * shentsize) for i in range(shnum)]
    by_type = {s[1]: s for s in reversed(sections)}
    dynsym, versym, verneed = by_type[11], by_type[0x6FFFFFFF], by_type[0x6FFFFFFE]

    def text(section, offset):
        start = section[4] + offset
        return b[start:b.index(b"\0", start)].decode()

    library_of = {}
    offset = verneed[4]
    for _ in range(verneed[7]):
        _, count, file, aux, following = struct.unpack_from("<HHIII", b, offset)
        at = offset + aux
        for _ in range(count):
            _, _, index, _, further = struct.unpack_from("<IHHII", b, at)
            library_of[index] = text(sections[verneed[6]], file)
            at += further
        offset += following
    symbols = []
    for i in range(dynsym[5] // 24):
        name, _, _, section, _, _ = struct.unpack_from("<IBBHQQ", b, dynsym[4] + i * 24)
        version = struct.unpack_from("<H", b, versym[4] + 2 * i)[0] & 0x7FFF
        symbols.append((text(sections[dynsym[6]], name), section != 0, library_of.get(version, "")))
    return symbols


def test_every_math_result_a_page_reads_is_the_retail_windows_one(firefox_binary):
    from invisible_playwright import InvisiblePlaywright

    served = hashlib.sha256(PAGE).hexdigest()
    assert served == RETAIL["page_sha256"], "BROKEN CONTROL, no finding about ours: the page served is %s and the page of the capture is %s" % (served, RETAIL["page_sha256"])
    with LocalServer(("127.0.0.1", 0), _Page) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            with InvisiblePlaywright(seed=SEED, binary_path=firefox_binary, headless=True) as browser:
                page = browser.new_context().new_page()
                page.goto("http://127.0.0.1:%d/math.html" % server.server_address[1], timeout=DEADLINE_MS)
                page.wait_for_function("window.__result !== null", timeout=DEADLINE_MS)
                result = page.evaluate("window.__result")
        finally:
            server.shutdown()
    retail = RETAIL["result"]
    assert result["math"]["witness"] == retail["math"]["witness"], "Math.pow(29.5, -4.75) is %s, on retail Windows %s" % (result["math"]["witness"], retail["math"]["witness"])
    assert result["worker"] == retail["worker"], "Math.pow(29.5, -4.75) in a worker is %s, on retail Windows %s" % (result["worker"], retail["worker"])
    different = _different(result, retail)
    assert not different, "%d readings differ from retail Windows:\n%s" % (len(different), "\n".join(different[:40]))


def test_with_the_rebuilt_libraries_off_the_math_is_the_hosts(firefox_binary):
    # zoom.stealth.libraries.enabled off means the system's libraries, the math too: glibc on Linux, whose pow differs from retail Windows in the witness, ucrtbase on Windows.
    # stock-test: tests/test_the_math_of_a_page_is_the_retail_windows_one_e2e.py::test_with_the_rebuilt_libraries_off_the_math_is_the_hosts
    from invisible_playwright import InvisiblePlaywright

    with LocalServer(("127.0.0.1", 0), _Page) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            with InvisiblePlaywright(seed=SEED, binary_path=firefox_binary, headless=True, extra_prefs={"zoom.stealth.libraries.enabled": False}) as browser:
                page = browser.new_context().new_page()
                page.goto("http://127.0.0.1:%d/math.html" % server.server_address[1], timeout=DEADLINE_MS)
                page.wait_for_function("window.__result !== null", timeout=DEADLINE_MS)
                result = page.evaluate("window.__result")
        finally:
            server.shutdown()
    retail = RETAIL["result"]["worker"]
    page_reads, worker_reads = result["math"]["witness"][0], result["worker"]
    if sys.platform.startswith("linux"):
        assert page_reads != retail and worker_reads != retail, "with the rebuilt libraries off Math.pow(29.5, -4.75) is still ucrtbase's: %s in the page, %s in a worker" % (page_reads, worker_reads)
    else:
        assert page_reads == retail, "Math.pow(29.5, -4.75) is %s with the system's ucrtbase, on retail Windows %s" % (page_reads, retail)


def test_libxul_takes_no_math_of_the_host_a_page_could_read(firefox_binary):
    # Only a Linux engine has a libxul.so and a host libm behind it; a Windows engine uses the system's ucrtbase, as retail does.
    if not sys.platform.startswith("linux"):
        return
    symbols = _imports_of_libm(Path(firefox_binary).resolve().parent / "libxul.so")
    assert any(library.startswith("libm.so") for _, defined, library in symbols if not defined), "BROKEN CONTROL, no finding about ours: no import of libm read, the table was not parsed"
    bad = ["%s is %s" % (name, "exported" if defined else "imported: a reference binds to the host libm") for name, defined, _ in symbols if name in NAMES]
    bad += ["%s is imported from %s and is neither exact nor listed as unread by a page" % (name, library)
            for name, defined, library in symbols if not defined and library.startswith("libm.so") and name not in NAMES + EXACT + MODE + NOT_PORTED]
    assert not bad, "\n".join(sorted(bad))
