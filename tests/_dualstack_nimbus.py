"""The retail browser that comes back (the model profile of the dual-stack lab), without the browser: the copy of a profile, the preferences of the first launch taken out of it, and what Nimbus enrolled in it.

A user's Firefox that has run before has already been enrolled by Nimbus in the rollouts of the record of the day: its next start begins with their preferences (Happy Eyeballs among them), while a browser
that starts on a new profile receives them seconds after it starts. The lab's retail reference is the first kind. A first launch on a new profile (``_dualstack_cells.prepare_nimbus_model``) lets Nimbus
update from the lab's server and ends cleanly; the profile it leaves is the MODEL, and each launch that is measured begins on a copy of it.

The functions here are those of the model that need no browser, so that they are tested without one:

* ``copy_profile_model``: the copy, without the files that belong to the process that ran in the profile (its lock, the port of Marionette). A copy that carried the lock would make the next launch think
  another browser is using the profile; a copy that carried the port would make the client connect to a browser that is gone.
* ``strip_prefs``: the first launch writes the preferences of its ``user.js`` into ``prefs.js`` as every Firefox does; those of the case that is measured are written by its own ``user.js``, and a
  preference the first launch had and the measured one has not must not stay behind in the model (the lab answers the production names of Remote Settings itself, so no preference names a server of the lab). What Nimbus and the browser wrote stays.
* ``read_enrolled_slugs``: the active enrollments of the stores Nimbus writes. Firefox 162 writes one, the ``NimbusEnrollments`` table of ``<storeID>.sqlite`` (its ``SharedDataMap.sys.mjs`` has no ``JSONFile``);
  where a profile also has ``ExperimentStoreData.json``, the two are the same set in a profile that was closed cleanly.
"""
from __future__ import annotations

import json
import re
import shutil
import sqlite3
import tempfile
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

#: What a profile holds of the process that ran in it: ``parent.lock`` (Windows), ``lock`` and ``.parentlock`` (Linux), and the port Marionette wrote when it listened.
PROFILE_RUNTIME_FILES = ("lock", "parent.lock", ".parentlock", "MarionetteActivePort")
#: The preference the loader of Nimbus sets when its first update has ended (``RemoteSettingsExperimentLoader.sys.mjs``: ``updateRecipes`` sets it to true once ``updateImpl`` is over). Not the pref of the update
#: timer: ``UpdateTimerManager`` writes that one at the tick that starts the update (UpdateTimerManager.sys.mjs:289-294: the callback is left to ``idleDispatch``), with the update still to run. There is no pref and no variable here that
#: names a server of Remote Settings: the browser of the model asks the production names, which the lab's DNS answers (``_dualstack_mozilla``).
UPDATE_DONE_PREF = "nimbus.firstUpdateComplete"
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


def user_pref_names(prefs_file: Path) -> List[str]:
    """The names of the ``user_pref`` lines of a ``user.js`` or ``prefs.js``, in the order of the file (each once). A file that is not there is a ``RuntimeError``: the names a launch wrote are then not known."""
    try:
        text = Path(prefs_file).read_text(encoding="utf-8")
    except OSError as failure:
        raise RuntimeError("the prefs file %s of the launch cannot be read (%s): the names of the prefs it wrote are not known" % (prefs_file, failure)) from failure
    names: List[str] = []
    for line in text.splitlines():
        found = _USER_PREF.match(line)
        if found:
            name = json.loads('"%s"' % found.group(1))
            if name not in names:
                names.append(name)
    return names


def pref_in_prefs_js(prefs_js: Path, name: str) -> bool:
    """Whether the ``prefs.js`` on disk holds the pref ``name``. A file that cannot be read now (the browser is writing it, or it is not there yet) is False: not yet."""
    try:
        return name in user_pref_names(prefs_js)
    except (RuntimeError, ValueError):
        return False


_USER_PREF_VALUE = re.compile(r'^user_pref\("((?:[^"\\]|\\.)*)",\s*(.*)\);\s*$')


def pref_value_in_prefs_js(prefs_js: Path, name: str) -> Any:
    """The value of the pref ``name`` in the ``prefs.js`` on disk (the last ``user_pref`` line of that name; the value is read as JSON, and as the text of the line when it is not JSON): None where the file cannot be read now
    or has no such line. Data for a report, and what ``update_done_in_prefs_js`` reads to decide that a model of ours is done."""
    try:
        text = Path(prefs_js).read_text(encoding="utf-8")
    except (OSError, ValueError):      # not readable now (the browser is writing it), or cut in the middle of a character
        return None
    found: Any = None
    for line in text.splitlines():
        match = _USER_PREF_VALUE.match(line)
        if not match:
            continue
        try:
            if json.loads('"%s"' % match.group(1)) != name:
                continue
        except ValueError:
            continue
        try:
            found = json.loads(match.group(2))
        except ValueError:
            found = match.group(2)
    return found


def update_done_in_prefs_js(prefs_js: Path) -> bool:
    """Whether the ``prefs.js`` on disk says that the first update of Nimbus is over: ``UPDATE_DONE_PREF`` is true, the state retail waits for (``getBoolPref(name, false)``, ``prepare_nimbus_model``). Anything but
    the bool true is not that, and a file that cannot be read now is False: not yet."""
    return pref_value_in_prefs_js(prefs_js, UPDATE_DONE_PREF) is True


def _store_database(profile: Path) -> Optional[Path]:
    databases = sorted(p for p in profile.glob("*.sqlite") if _STORE_DATABASE.fullmatch(p.name))
    return databases[0] if databases else None


def _query_database(database: Path, query: str) -> List[Tuple[Any, ...]]:
    """The rows of ``query`` on a copy of ``database`` and of its journal files: the profile is not touched."""
    scratch = Path(tempfile.mkdtemp(prefix="nimbus-db-"))
    try:
        for suffix in ("", "-wal", "-shm"):
            source = Path(str(database) + suffix)
            if source.exists():
                shutil.copy2(source, scratch / (database.name + suffix))
        connection = sqlite3.connect(str(scratch / database.name))
        try:
            return connection.execute(query).fetchall()
        finally:
            connection.close()
    finally:
        shutil.rmtree(scratch, ignore_errors=True)


def _enrollments(profile: Path) -> Any:
    """The enrollments of ``profile``, active or not, by slug and in the shape of an entry of ``ExperimentStoreData.json`` (``slug``, ``active``, ``isRollout``, ``branch``, ``prefs``): the content of that file
    where the profile has it, else the rows of the ``NimbusEnrollments`` table, read as ``Enrollments.sys.mjs`` of Firefox 162 reads them (``branch`` is the branch ``branchSlug`` of ``recipe``, ``prefs`` is
    ``setPrefs``). None: the profile has neither."""
    store = profile / STORE_FILE
    if store.is_file():
        return json.loads(store.read_text(encoding="utf-8"))
    database = _store_database(profile)
    if database is None:
        return None
    found: Dict[str, Any] = {}
    for slug, branch_slug, active, recipe, set_prefs in _query_database(database, "SELECT slug, branchSlug, active, json(recipe), json(setPrefs) FROM NimbusEnrollments"):
        recipe = json.loads(recipe) if recipe else {}
        branch = next((b for b in recipe.get("branches") or [] if isinstance(b, dict) and b.get("slug") == branch_slug), None)
        found[slug] = {"slug": slug, "active": bool(active), "isRollout": recipe.get("isRollout"), "branch": branch, "prefs": json.loads(set_prefs) if set_prefs else []}
    return found


def enrollment_report(profile: Path) -> List[Dict[str, Any]]:
    """Every enrollment of ``profile`` (``_enrollments``), active or not, as data for a report: ``slug``, ``active``, ``isRollout``, ``branch_slug``, ``feature_ids`` (the ``featureId`` of each entry of
    ``branch.features``) and ``prefs`` (``name``, ``branch``, ``featureId``, ``variable`` of each entry, as Nimbus wrote it). No store is ``[]``; a store that cannot be read, or an entry that is not an object, is a
    line with ``error``. It never raises: it is read to say why a model is not one."""
    try:
        data = _enrollments(Path(profile))
        if data is None:
            return []
        if not isinstance(data, dict):
            return [{"error": "%s is not an object of enrollments" % STORE_FILE}]
        report: List[Dict[str, Any]] = []
        for slug, enrollment in sorted(data.items()):
            if not isinstance(enrollment, dict):
                report.append({"slug": slug, "error": "the entry is not an object"})
                continue
            branch = enrollment.get("branch") if isinstance(enrollment.get("branch"), dict) else {}
            features = [f.get("featureId") for f in branch.get("features") or [] if isinstance(f, dict)]
            prefs = [{key: entry.get(key) for key in ("name", "branch", "featureId", "variable")} for entry in enrollment.get("prefs") or [] if isinstance(entry, dict)]
            report.append({"slug": enrollment.get("slug", slug), "active": enrollment.get("active"), "isRollout": enrollment.get("isRollout"), "branch_slug": branch.get("slug"), "feature_ids": features, "prefs": prefs})
        return report
    except (OSError, ValueError, AttributeError, TypeError, sqlite3.Error) as failure:
        return [{"error": "%s cannot be read: %s: %s" % (STORE_FILE if (Path(profile) / STORE_FILE).is_file() else "the NimbusEnrollments table", type(failure).__name__, failure)}]


def enrolled_pref(profile: Path, name: str) -> Tuple[str, str, Any]:
    """``(name, branch, value)`` of the pref ``name`` as the ACTIVE enrollment of the model in ``profile`` (``_enrollments``) sets it: the branch is the one the enrollment writes it on (``default`` for a rollout),
    the value is the one of its branch for the feature and variable the pref is bound to (``branch.features[featureId].value[variable]``). A store with no active enrollment that sets ``name``, an entry that does not say
    its feature, or two enrollments that give it different values are a ``RuntimeError``: a model that cannot say what the browser that comes back will be given is no model."""
    data = _enrollments(Path(profile))
    if data is None:
        raise RuntimeError("the model profile has no %s and no NimbusEnrollments table: no enrollment of Nimbus sets %s" % (STORE_FILE, name))
    found: Dict[str, Tuple[str, str, Any]] = {}
    for slug, enrollment in sorted(data.items()):
        if not isinstance(enrollment, dict) or not enrollment.get("active"):
            continue
        for entry in enrollment.get("prefs") or []:
            if not isinstance(entry, dict) or entry.get("name") != name:
                continue
            feature_id, variable, branch = entry.get("featureId"), entry.get("variable"), entry.get("branch")
            features = (enrollment.get("branch") or {}).get("features") or []
            values = [f.get("value") for f in features if isinstance(f, dict) and f.get("featureId") == feature_id and isinstance(f.get("value"), dict) and variable in f["value"]]
            if not branch or not values:
                raise RuntimeError("the enrollment %s of the model sets %s but its store entry does not say the value (branch %r, feature %r, variable %r)" % (slug, name, branch, feature_id, variable))
            found[slug] = (name, str(branch), values[0][variable])
    if not found:
        raise RuntimeError("the model profile holds no active enrollment that sets %s: the browser that comes back would not be given it" % name)
    if len({json.dumps(item, sort_keys=True) for item in found.values()}) > 1:
        raise RuntimeError("active enrollments of the model set %s to different values: %s" % (name, "; ".join("%s: %r on %s" % (slug, item[2], item[1]) for slug, item in sorted(found.items()))))
    return next(iter(found.values()))


def read_enrolled_slugs(profile: Path) -> Dict[str, List[str]]:
    """The active enrollments of ``profile``, by store: ``{"json": [...], "sqlite": [...]}``, each sorted (empty where the store is not there). A profile that has the table and no ``ExperimentStoreData.json``, as
    Firefox 162 leaves it, has no ``"json"``: there is one store to read. Rollouts and experiments alike."""
    profile = Path(profile)
    out: Dict[str, List[str]] = {"json": [], "sqlite": []}
    store = profile / STORE_FILE
    if store.is_file():
        data = json.loads(store.read_text(encoding="utf-8"))
        out["json"] = sorted(slug for slug, enrollment in data.items() if isinstance(enrollment, dict) and enrollment.get("active"))
    database = _store_database(profile)
    if database is not None:
        if not store.is_file():
            del out["json"]
        out["sqlite"] = sorted(row[0] for row in _query_database(database, "SELECT slug FROM NimbusEnrollments WHERE active"))
    return out


def enrolment_problems(slugs: Dict[str, List[str]]) -> List[str]:
    """What is wrong with the enrollments a model holds: none at all (the update did not enrol anything, so the browser that comes back is no different from a new one), or, where the profile has both stores,
    the two that disagree (the browser was not closed cleanly)."""
    found: List[str] = []
    if not any(slugs.values()):
        found.append("the model profile holds no active enrollment: Nimbus enrolled nothing from the lab's record")
    elif "json" in slugs and set(slugs["json"]) != set(slugs["sqlite"]):
        only_json, only_db = sorted(set(slugs["json"]) - set(slugs["sqlite"])), sorted(set(slugs["sqlite"]) - set(slugs["json"]))
        found.append("the two stores of Nimbus disagree (only in %s: %s; only in the table: %s)" % (STORE_FILE, ", ".join(only_json) or "none", ", ".join(only_db) or "none"))
    return found
