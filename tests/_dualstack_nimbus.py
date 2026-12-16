"""The retail browser that comes back (the model profile of the dual-stack lab), without the browser: the copy of a profile, the preferences of the first launch taken out of it, and what Nimbus enrolled in it.

A user's Firefox that has run before has already been enrolled by Nimbus in the rollouts of the record of the day: its next start begins with their preferences (Happy Eyeballs among them), while a browser
that starts on a new profile receives them seconds after it starts. The lab's retail reference is the first kind. A first launch on a new profile (``_dualstack_cells.prepare_nimbus_model``) lets Nimbus
update from the lab's server and ends cleanly; the profile it leaves is the MODEL, and each launch that is measured begins on a copy of it.

The functions here are those of the model that need no browser, so that they are tested without one:

* ``copy_profile_model``: the copy, without the files that belong to the process that ran in the profile (its lock, the port of Marionette). A copy that carried the lock would make the next launch think
  another browser is using the profile; a copy that carried the port would make the client connect to a browser that is gone.
* ``strip_prefs``: the first launch writes the preferences of its ``user.js`` into ``prefs.js`` as every Firefox does; those of the case that is measured are written by its own ``user.js``, and a
  preference the first launch had and the measured one has not must not stay behind in the model (the address of the lab's server first of all). What Nimbus and the browser wrote stays.
* ``read_enrolled_slugs``: the active enrollments of the two stores Nimbus writes (``ExperimentStoreData.json`` and the ``NimbusEnrollments`` table of ``<storeID>.sqlite``), which are the same set in a
  profile that was closed cleanly.
"""
from __future__ import annotations

import json
import re
import shutil
import sqlite3
import tempfile
from pathlib import Path
from typing import Any, Dict, Iterable, List

#: What a profile holds of the process that ran in it: ``parent.lock`` (Windows), ``lock`` and ``.parentlock`` (Linux), and the port Marionette wrote when it listened.
PROFILE_RUNTIME_FILES = ("lock", "parent.lock", ".parentlock", "MarionetteActivePort")
#: The environment variable that lets a release build use another Remote Settings server than Mozilla's (``services/settings/Utils.sys.mjs``).
SERVER_OVERRIDE_VARIABLE = "MOZ_REMOTE_SETTINGS_DEVTOOLS"
#: The preference of the server, and the one Nimbus's loader sets when its update has ended (``RemoteSettingsExperimentLoader.sys.mjs``: set once ``updateRecipes`` has gone through every recipe).
SERVER_PREF = "services.settings.server"
UPDATE_DONE_PREF = "app.update.lastUpdateTime.rs-experiment-loader-timer"
STORE_FILE = "ExperimentStoreData.json"
_STORE_DATABASE = re.compile(r"[0-9a-f]{8}\.sqlite")
_USER_PREF = re.compile(r'^user_pref\("((?:[^"\\]|\\.)*)",.*\);\s*$')


def copy_profile_model(model: Path, profile: Path) -> Path:
    """The files of ``model`` in ``profile`` (made if it is not there), but for ``PROFILE_RUNTIME_FILES`` at any depth; an existing file of ``profile`` is replaced. Returns ``profile``."""
    if not Path(model).is_dir():
        raise FileNotFoundError("the model profile %s is not a directory" % model)
    shutil.copytree(model, profile, ignore=shutil.ignore_patterns(*PROFILE_RUNTIME_FILES), dirs_exist_ok=True, symlinks=False)
    return Path(profile)


def strip_prefs(prefs_js: Path, names: Iterable[str]) -> List[str]:
    """``prefs_js`` without the ``user_pref`` lines of ``names``; the names that were taken out, sorted. Every other line stays as it is."""
    wanted = set(names)
    kept: List[str] = []
    removed = set()
    for line in Path(prefs_js).read_text(encoding="utf-8").splitlines(keepends=True):
        found = _USER_PREF.match(line)
        if found:
            name = json.loads('"%s"' % found.group(1))
            if name in wanted:
                removed.add(name)
                continue
        kept.append(line)
    Path(prefs_js).write_text("".join(kept), encoding="utf-8", newline="")
    return sorted(removed)


def read_enrolled_slugs(profile: Path) -> Dict[str, List[str]]:
    """The active enrollments of ``profile``, by store: ``{"json": [...], "sqlite": [...]}``, each sorted (empty where the store is not there). Rollouts and experiments alike."""
    profile = Path(profile)
    out: Dict[str, List[str]] = {"json": [], "sqlite": []}
    store = profile / STORE_FILE
    if store.is_file():
        data = json.loads(store.read_text(encoding="utf-8"))
        out["json"] = sorted(slug for slug, enrollment in data.items() if isinstance(enrollment, dict) and enrollment.get("active"))
    databases = sorted(p for p in profile.glob("*.sqlite") if _STORE_DATABASE.fullmatch(p.name))
    if databases:
        database = databases[0]
        scratch = Path(tempfile.mkdtemp(prefix="nimbus-db-"))
        try:
            for suffix in ("", "-wal", "-shm"):
                source = Path(str(database) + suffix)
                if source.exists():
                    shutil.copy2(source, scratch / (database.name + suffix))
            connection = sqlite3.connect(str(scratch / database.name))
            try:
                out["sqlite"] = sorted(row[0] for row in connection.execute("SELECT slug FROM NimbusEnrollments WHERE active"))
            finally:
                connection.close()
        finally:
            shutil.rmtree(scratch, ignore_errors=True)
    return out


def enrolment_problems(slugs: Dict[str, List[str]]) -> List[str]:
    """What is wrong with the enrollments a model holds: none at all (the update did not enrol anything, so the browser that comes back is no different from a new one), or the two stores that
    disagree (the browser was not closed cleanly)."""
    found: List[str] = []
    if not slugs["json"] and not slugs["sqlite"]:
        found.append("the model profile holds no active enrollment: Nimbus enrolled nothing from the lab's record")
    elif set(slugs["json"]) != set(slugs["sqlite"]):
        only_json, only_db = sorted(set(slugs["json"]) - set(slugs["sqlite"])), sorted(set(slugs["sqlite"]) - set(slugs["json"]))
        found.append("the two stores of Nimbus disagree (only in %s: %s; only in the table: %s)" % (STORE_FILE, ", ".join(only_json) or "none", ", ".join(only_db) or "none"))
    return found
