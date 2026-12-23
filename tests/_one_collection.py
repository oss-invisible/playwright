"""One ``pytest --collect-only`` of ``tests/`` for the checks that count tests.

The exact rows' minimums, the unit suite's accounting and the e2e suite's accounting each ran their own collections of the same folder, one after the other in
one run. Here the folder is collected once per process, with the markers of every test, and each check asks for the part it used to collect. The child
pytest loads this module as a plugin (``-p _one_collection``), which writes the node ids and their marker names after collection.
"""
from __future__ import annotations

import functools
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from _pytest.mark.expression import Expression

import _post_publication

TESTS = Path(__file__).resolve().parent
ROOT = TESTS.parent
OUT_VAR = "INVPW_ONE_COLLECTION_OUT"
TIMEOUT_SECONDS = 900


def pytest_collection_finish(session):
    out = os.environ.get(OUT_VAR)
    if out:
        Path(out).write_text(json.dumps([[item.nodeid, sorted({m.name for m in item.iter_markers()})] for item in session.items]), encoding="utf-8")


@functools.lru_cache(maxsize=None)
def every_node():
    """``(node id, marker names)`` of every test of ``tests/``; a collection that fails is a red assertion, never a short list."""
    with tempfile.TemporaryDirectory() as folder:
        out = Path(folder) / "nodes.json"
        env = dict(os.environ, **{OUT_VAR: str(out)})
        env["PYTHONPATH"] = os.pathsep.join(filter(None, [str(TESTS), env.get("PYTHONPATH")]))
        # The post-publication files are named, so the conftest keeps their tests in this collection; `collected` leaves them out again.
        args = [sys.executable, "-m", "pytest", "--collect-only", "-q", "-p", "no:cacheprovider", "-p", "_one_collection", "-o", "addopts=", "tests"]
        args += ["tests/" + name for name in _post_publication.FILES]
        done = subprocess.run(args, cwd=ROOT, env=env, capture_output=True, text=True, timeout=TIMEOUT_SECONDS)
        assert done.returncode == 0 and out.is_file(), "the collection failed (exit %s): %s" % (done.returncode, done.stdout[-1500:] + done.stderr[-500:])
        return tuple((nodeid, frozenset(marks)) for nodeid, marks in json.loads(out.read_text(encoding="utf-8")))


def collected(marker, named=()):
    """The node ids ``-m marker`` collects (``""``: all of them) from a command line that names the files ``named``."""
    matches = Expression.compile(marker).evaluate if marker else None
    args = [str(ROOT / name) for name in named]
    found = []
    for nodeid, marks in every_node():
        if matches is not None and not matches(lambda name, marks=marks, **kwargs: name in marks):
            continue
        if "e2e" in marks and _post_publication.is_left_out(ROOT / nodeid.split("::", 1)[0], args):
            continue
        found.append(nodeid)
    return found
