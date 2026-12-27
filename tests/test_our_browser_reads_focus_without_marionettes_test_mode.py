"""A launch that starts Marionette and reads focus, keys or clicks, of ours or of a reference, runs without ``focusmanager.testmode``.

Marionette sets ``focusmanager.testmode`` (``remote/shared/RecommendedPreferences.sys.mjs:347``), and in that mode the activation of a window happens in a later task
(``dom/base/nsFocusManager.cpp:3269``): a test then measures a browser no user runs. A call with ``extra_args`` that name Marionette, in a helper (its readers are elsewhere) or in a file that reads
focus or input, passes ``PRODUCT_FOCUS_PREFS`` (``_stock_twin.py``) in ``extra_prefs``, or turns all of Marionette's prefs off (``remote.prefs.recommended``). A test that needs no Marionette
starts none. A reference (retail or stock), launched with ``args=`` or by hand, has the recommended prefs of Marionette off (``RETAIL_FOCUS_PREFS``, or the pref written out), in the call or in the
functions of its module that build the prefs, or takes its keywords from ``_marionette.stock_launch``, which turns them off (``test_a_launch_with_marionette_is_born_in_one_place.py``); no file that reads focus or input asks a session to keep them (``marionette_recommended=True``). The shared references (``SHARED``) turn them off only for
a test that says it reads focus: a file that reads focus or input and uses one passes ``reads_focus=True``. A file that passes ``reads_focus=True``
also runs alone (``wall_clock`` on the module): a desktop has one foreground window. A test that does not read focus keeps the references as they are (with those prefs off, the
translations panel of retail opens on a page in another language).
"""
from __future__ import annotations

import ast
import re
from pathlib import Path

TESTS = Path(__file__).resolve().parent
READS = re.compile(r"""hasFocus|activeElement|keyboard\.|mouse\.|\.focus\(|\.click\(|["'](?:focus|blur)["'](?!:)""")
RESTORED = re.compile(r"""PRODUCT_FOCUS_PREFS|["']remote\.prefs\.recommended["']:\s*False""")
OFF = re.compile(r"""RETAIL_FOCUS_PREFS|["']remote\.prefs\.recommended["']:\s*False""")
SHARED = {"RetailSession", "run_retail_twin", "run_twin", "stock_user_prefs"}


def _offenders(name: str, source: str) -> list[int]:
    """The lines of the launches of ``source`` that start Marionette with its focus test mode on, when the file reads focus or input."""
    if not name.startswith("_") and not READS.search(source):
        return []
    tree = ast.parse(source)
    assigned: dict[str, str] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name):
                    assigned[target.id] = assigned.get(target.id, "") + ast.unparse(node.value)
    lines = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        keywords = {k.arg: k.value for k in node.keywords}
        if "extra_args" not in keywords or "marionette" not in ast.unparse(keywords["extra_args"]).lower():
            continue
        prefs = keywords.get("extra_prefs")
        text = "" if prefs is None else assigned.get(prefs.id, "") if isinstance(prefs, ast.Name) else ast.unparse(prefs)
        if not RESTORED.search(text):
            lines.append(node.lineno)
    return lines


def _reference_offenders(name: str, source: str) -> list[int]:
    """The lines of the launches of a reference that start Marionette with its recommended prefs, when the file reads focus or input."""
    reads = bool(READS.search(source))
    if not name.startswith("_") and not reads:
        return []
    tree = ast.parse(source)
    functions = {node.name: node for node in ast.walk(tree) if isinstance(node, ast.FunctionDef) and not node.name.startswith("__")}

    def closure(node: ast.AST) -> str:
        """``node`` and the functions of this module it calls, at any depth."""
        seen, texts, queue = set(), [], [node]
        while queue:
            current = queue.pop()
            texts.append(ast.unparse(current))
            for call in ast.walk(current):
                if isinstance(call, ast.Call):
                    called = getattr(call.func, "attr", None) or getattr(call.func, "id", None)
                    if called in functions and called not in seen:
                        seen.add(called)
                        queue.append(functions[called])
        return "\n".join(texts)

    lines = []
    for function in (node for node in ast.walk(tree) if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))):
        for call in (node for node in ast.walk(function) if isinstance(node, ast.Call)):
            keywords = {k.arg: k.value for k in call.keywords}
            if reads and isinstance(keywords.get("marionette_recommended"), ast.Constant) and keywords["marionette_recommended"].value is True:
                lines.append(call.lineno)
                continue
            said = keywords.get("reads_focus")
            if reads and (getattr(call.func, "attr", None) or getattr(call.func, "id", None)) in SHARED:
                if not (isinstance(said, ast.Constant) and said.value is True or isinstance(said, ast.Name) and said.id == "reads_focus"):
                    lines.append(call.lineno)
                continue
            if "extra_args" in keywords or "marionette" not in " ".join(map(ast.unparse, [*call.args, *keywords.values()])).lower():
                continue
            called = getattr(call.func, "attr", None) or getattr(call.func, "id", None)
            if called == "launch":
                if any(k.arg is None and ast.unparse(k.value).startswith("_marionette.stock_launch(") for k in call.keywords):
                    continue
                prefs = keywords.get("firefox_user_prefs")
                text = "" if prefs is None else closure(prefs)
            elif called == "Popen":
                text = closure(function)
            else:
                continue
            if not OFF.search(text):
                lines.append(call.lineno)
    return sorted(set(lines))


def test_no_launch_of_ours_reads_focus_under_marionettes_test_mode():
    found = {path.name: _offenders(path.name, path.read_text(encoding="utf-8")) for path in sorted(TESTS.glob("*.py")) if path != Path(__file__).resolve()}
    offenders = {name: lines for name, lines in found.items() if lines}
    assert not offenders, "launches of ours with Marionette's focus test mode on: %r" % offenders


def test_the_check_sees_a_launch_that_keeps_the_test_mode():
    launch = 'with launch_case(b, c, extra_args=MARIONETTE_ARGS, extra_prefs=PREFS) as browser:\n    browser.new_page().keyboard.press("Enter")\n'
    assert _offenders("test_x.py", 'PREFS = {"marionette.port": 0}\n' + launch) == [2]
    assert _offenders("test_x.py", 'PREFS = {**PRODUCT_FOCUS_PREFS, "marionette.port": 0}\n' + launch) == []
    assert _offenders("test_x.py", 'PREFS = {"remote.prefs.recommended": False}\n' + launch) == []
    assert _offenders("_helper.py", "launch(extra_args=['-marionette'])\n") == [1]
    assert _offenders("test_x.py", "launch(extra_args=['-marionette'])\n") == []


def _shared_desktop(source: str) -> bool:
    """A file whose reference reads the focus and that runs beside other browsers: it lacks ``wall_clock`` on the module."""
    tree = ast.parse(source)
    reads = any(k.arg == "reads_focus" and isinstance(k.value, ast.Constant) and k.value.value is True for n in ast.walk(tree) if isinstance(n, ast.Call) for k in n.keywords)
    alone = any(isinstance(n, ast.Assign) and any(getattr(t, "id", None) == "pytestmark" for t in n.targets) and "wall_clock" in ast.unparse(n.value) for n in tree.body)
    return reads and not alone


def test_every_reference_that_reads_focus_has_the_desktop_of_the_job_alone():
    found = [path.name for path in sorted(TESTS.glob("test_*_e2e.py")) if _shared_desktop(path.read_text(encoding="utf-8"))]
    assert not found, "a foreground window is one per desktop; these files read the focus of a reference and run beside other browsers (mark the module wall_clock): %r" % found


def test_the_check_sees_a_reference_that_shares_the_desktop():
    body = "def test_x(b):\n    run_retail_twin(CASE, b, measure, reads_focus=True)\n"
    assert _shared_desktop("pytestmark = pytest.mark.e2e\n" + body)
    assert not _shared_desktop("pytestmark = [pytest.mark.e2e, pytest.mark.wall_clock]\n" + body)


def test_no_reference_reads_focus_under_marionettes_recommended_prefs():
    found = {path.name: _reference_offenders(path.name, path.read_text(encoding="utf-8")) for path in sorted(TESTS.glob("*.py")) if path != Path(__file__).resolve()}
    offenders = {name: lines for name, lines in found.items() if lines}
    assert not offenders, "launches of a reference with Marionette's recommended prefs on: %r" % offenders


def test_the_check_sees_a_reference_that_keeps_the_recommended_prefs():
    by_hand = 'def start(self):\n    write(self.prefs())\n    subprocess.Popen([exe] + MARIONETTE_ARGS)\n'
    assert _reference_offenders("_r.py", 'def prefs():\n    return {"a": 1}\n' + by_hand) == [5]
    assert _reference_offenders("_r.py", 'def prefs():\n    return dict(BASE, **RETAIL_FOCUS_PREFS)\n' + by_hand) == []
    stock = 'def on_stock(p):\n    p.firefox.launch(args=MARIONETTE_ARGS, firefox_user_prefs=prefs())\n'
    assert _reference_offenders("_s.py", 'def prefs():\n    return {"marionette.port": 0}\n' + stock) == [4]
    assert _reference_offenders("_s.py", 'def prefs():\n    return {"remote.prefs.recommended": False}\n' + stock) == []
    born = 'def on_stock(p):\n    p.firefox.launch(headless=False, **_marionette.stock_launch(prefs()))\n'
    assert _reference_offenders("_s.py", born) == []
    assert _reference_offenders("_s.py", born.replace("_marionette.stock_launch", "marionette_by_hand")) == [2]
    kept = 'def test_x(page):\n    Session(exe, marionette_recommended=True)\n    page.keyboard.press("Enter")\n'
    assert _reference_offenders("test_x.py", kept) == [2]
    assert _reference_offenders("test_x.py", kept.replace("keyboard.press", "goto")) == []
    shared = 'def test_x(page):\n    run_twin(case, binary, measure)\n    page.keyboard.press("Enter")\n'
    for use in ("run_twin(case, binary, measure)", "run_retail_twin(case, binary, measure)", "retail.RetailSession(exe, 1.0)", "stock_user_prefs(case)"):
        silent = shared.replace("run_twin(case, binary, measure)", use)
        assert _reference_offenders("test_x.py", silent) == [2], use
        assert _reference_offenders("test_x.py", silent.replace(use, use[:-1] + ", reads_focus=True)")) == [], use
        assert _reference_offenders("test_x.py", silent.replace(use, use[:-1] + ", reads_focus=False)")) == [2], use
        assert _reference_offenders("test_x.py", silent.replace("keyboard.press", "goto")) == [], use
