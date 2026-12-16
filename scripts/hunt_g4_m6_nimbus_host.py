"""Measure 6 of the Nimbus hunt: are the rollouts that target `os.*` still enrolled after Nimbus's first update, in the session of our browser?

A returning release user's Nimbus enrollments are written into a NEW profile before the first start (invisible_core._nimbus_profile). The rollouts
are the ones Nimbus's own formula picks for the environment of the retail run m1 on the pinned record: 39 at 100%. At the first update Nimbus
re-evaluates every active enrollment (ExperimentManager.updateEnrollment, ExperimentManager.sys.mjs:1089; a targeting that no longer matches ends it with
TARGETING_MISMATCH, :1171-1175). Five of the 39 target `os.*`, which the targeting context reads from the host (ClientEnvironment.sys.mjs:223 `os.isWindows`,
:249-257 `windowsBuildNumber`). This script says what is left of the 39 after that update, on the host it runs on. It is a MEASURE: how many stay
enrolled decides nothing. It exits 1 only when a control is broken: the record is not the pinned one, the signature was not verified, no update ran.

What it does, in order:
  1. downloads the two changesets from Mozilla and checks they are the pinned record (timestamp and sha256 of the canonical records);
  2. serves them, and the changes feed, from http://127.0.0.2:<port>/v1 (services/settings/Utils.sys.mjs:131-149: only `remote-settings.localhost`, `127.0.0.1`
     and `localhost` take the local signing root, so the signature of the real record is verified as in a retail Firefox; the x5u is not rewritten);
  3. computes the table of the 39 (34 written, see PREFFLIPS_REASON) with the CORE's own functions (scripts/retail of the core at --core-dir, the same selection and generator code the
     core's tables are made with), and writes the profile with `invisible_core._nimbus_profile.write_nimbus_profile` handed that table;
  4. launches our browser through the wrapper, persistent, on that profile, with the measure prefs and the environment below;
  5. waits for the END of `updateRecipes` (an event, never a time): the line "N recipes matched." (RemoteSettingsExperimentLoader.sys.mjs:585) on the browser's
     stdout, or the pref app.update.lastUpdateTime.rs-experiment-loader-timer (:60, set at :587-590) in prefs.js, but only as an integer above 0: UpdateTimerManager.registerTimer writes the same pref at 0 when the timer is registered
     (toolkit/components/timermanager/UpdateTimerManager.sys.mjs:404), before the update, and the end writes Math.round(Date.now()/1000) (RemoteSettingsExperimentLoader.sys.mjs:587-590);
     the maximum is a failure, not a verdict;
  6. closes the browser cleanly and reads the profile: ExperimentStoreData.json and the NimbusEnrollments table of <storeID>.sqlite.
It writes evidence/hunt_g4_m6_report.json (and the logs beside it).
"""
from __future__ import annotations

import argparse
import datetime
import gzip
import hashlib
import io
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from unittest import mock

REPORT_FORMAT = "g4-m6-nimbus-host/1"
REPORT_NAME = "hunt_g4_m6_report.json"

# --------------------------------------------------------------------------------------------------------------------------------- the pinned record
# Read from Mozilla's Remote Settings on 2026-12-16 (the files the core's selection test is pinned to: nimbus-desktop-experiments timestamp 1797373647691,
# nimbus-secure-experiments timestamp 1797004294717). The hash is the sha256 of the canonical JSON of the records of the changeset: the `changes` list sorted by
# `id`, written with sorted keys, separators "," and ":", no ASCII escapes, UTF-8. Computed from the pinned changeset files of that day
# (sha256 of the whole files: f28b15d48f5b02dce5d1fbeaa8a285c3a573fc516ea07274b0ae7209f158921a and 0e3f811a3246bd1d6f37046d95324ccbdbfc87125dc4b4c61902b4a30e66e9b3).
RS_HOST = "firefox.settings.services.mozilla.com"
PINNED = {
    "nimbus-desktop-experiments": {
        "timestamp": 1797373647691,
        "records": 321,
        "records_sha256": "20538c3455dbf78173181b4a3bea830013a97bcdc46bf2116b02412946b4d9ae",
        "pinned_file_sha256": "f28b15d48f5b02dce5d1fbeaa8a285c3a573fc516ea07274b0ae7209f158921a",
    },
    "nimbus-secure-experiments": {
        "timestamp": 1797004294717,
        "records": 19,
        "records_sha256": "81edb15c1ef53cfde4a5455ee6eb797c8cd781961637b61ed1261515dafbc04e",
        "pinned_file_sha256": "0e3f811a3246bd1d6f37046d95324ccbdbfc87125dc4b4c61902b4a30e66e9b3",
    },
}
PREFFLIPS_REASON = ("the core does not write the prefFlips annotation: scripts/retail/nimbus_firefox.py:99-100 refuses it and src/invisible_core/_nimbus_profile.py:197 stores prefFlips: None; "
                    "Firefox: ExperimentManager.sys.mjs:868, PrefFlipsFeature.sys.mjs:282-316")
COLLECTIONS = list(PINNED)  # the order the loader reads them (RemoteSettingsExperimentLoader.sys.mjs:640-643)

# The five rollouts of the 39 that the question is about, by their `os.*` target.
OS_FIVE = {
    "backgroundupdate-enable-unelevated-installations-rollout-3-release",
    "default-launch-on-login-all-install-types-rollout",
    "launch-at-login-infobar-new-user-rollout",
    "multiple-profile-switching-rollout-messages-with-kit",
    "taskbar-tabs-discovery-expanded-impressions-pin-cta-global-rollout-new-visuals",
}

# ------------------------------------------------------------------------------------------------------------------------------ the measure launch
SERVER_HOST = "127.0.0.2"
UPDATE_DONE_PREF = "app.update.lastUpdateTime.rs-experiment-loader-timer"
MATCHED_RE = re.compile(r"(\d+) recipes matched\.")
#: What the pages of Firefox write on stdout is the browser's console: the Nimbus loggers are `messaging-system.log` (toolkit/components/messaging-system/lib/Logger.sys.mjs:6),
#: Remote Settings' is `services.settings.loglevel` (services/settings/Utils.sys.mjs:38). Their text reaches stdout through the chrome `dump`, which a release build
#: has off (modules/libpref/init/all.js:585-592: browser.dom.window.dump.enabled, devtools.console.stdout.chrome).
MEASURE_PREFS: Dict[str, Any] = {
    "nimbus.debug": True,
    "messaging-system.log": "debug",
    "services.settings.loglevel": "debug",
    "browser.dom.window.dump.enabled": True,
    "devtools.console.stdout.chrome": True,
}
#: `append` is added to the requested `timestamp,sync,nsHttp:5`: without it a second process of the browser that opens the same MOZ_LOG_FILE (a run
#: showed one, in the last second) truncates it, and the requests of the session are gone (xpcom/base/Logging.cpp:415).
MOZ_LOG = "append,timestamp,sync,nsHttp:5"
DEVTOOLS_ENV = "MOZ_REMOTE_SETTINGS_DEVTOOLS"  # services/settings/Utils.sys.mjs:54-79: the override of the server in a release build

#: The messages of the browser's console that say what the update did: kept whole; the other messages of the Nimbus and Remote Settings loggers are counted and the first ones kept.
KEY_LINE_RE = re.compile(r"recipes matched|Updating recipes|Got \d+ recipes|unenrolled|Unenroll|TARGETING|verify signature|[Ss]ignature (verified )?failed|InvalidSignature|"
                         r"MissingSignature|Loaded \d+ enrollments|onStartup|Failed to update|Registered update timer|startup changesets bundle")
NIMBUS_LINE_RE = re.compile(r"RSLoader|ExperimentManager|ExperimentStore|NimbusEnrollments|services\.settings")


#: The page the client opens as soon as the browser is up, as a session of a user has a window: a local page of this script (its first request is timed).
PAGE_PATH = "/page"
PAGE_HTML = b"<!doctype html><title>page</title><p>page</p>"
#: A parent-process line of the mozlog for the pref a Nimbus rollout sets (`nsHttpHandler::PrefsChanged [pref=...]`): the time the browser got the value.
PREFS_CHANGED_RE = re.compile(r"^(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d\.\d+) UTC - \[Parent \d+: Main Thread\]: D/nsHttp nsHttpHandler::PrefsChanged \[pref=(network\.http\.(?:happy_eyeballs_enabled|dictionaries\.enable))\]")
SESSION_CHECKPOINTS = "sessionCheckpoints.json"


class HuntError(Exception):
    """A control of the measure is broken (the exit is 1)."""


def say(message: str) -> None:
    print(message, flush=True)


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def canonical_records_sha256(changes: List[Dict[str, Any]]) -> str:
    ordered = sorted(changes, key=lambda r: r["id"])
    return sha256_hex(json.dumps(ordered, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8"))


# ----------------------------------------------------------------------------------------------------------------------------------- 1. the record
def download(url: str, tries: int = 4) -> bytes:
    last: Optional[BaseException] = None
    for attempt in range(tries):
        try:
            request = urllib.request.Request(url, headers={"Accept": "application/json", "User-Agent": "changeset-check/1"})
            with urllib.request.urlopen(request, timeout=60) as response:
                return response.read()
        except (urllib.error.URLError, OSError, TimeoutError) as exc:  # a network error: asked again, a few times, never a verdict
            last = exc
            time.sleep(2 * (attempt + 1))
    raise HuntError(f"cannot download {url}: {last}")


def fetch_the_pinned_record() -> Dict[str, Dict[str, Any]]:
    """The two changesets as Mozilla serves them now, each checked against the pinned record. The bytes are kept to be served."""
    out: Dict[str, Dict[str, Any]] = {}
    problems: List[str] = []
    for name in COLLECTIONS:
        pin = PINNED[name]
        url = f"https://{RS_HOST}/v1/buckets/main/collections/{name}/changeset?_expected={pin['timestamp']}"
        body = download(url)
        data = json.loads(body)
        found = {"timestamp": data.get("timestamp"), "records": len(data.get("changes", [])), "records_sha256": canonical_records_sha256(data.get("changes", []))}
        for key in ("timestamp", "records", "records_sha256"):
            if found[key] != pin[key]:
                problems.append(f"{name}: {key} is {found[key]!r}, the pinned record has {pin[key]!r}")
        out[name] = {"url": url, "body": body, "data": data, "body_sha256": sha256_hex(body), "found": found,
                     "body_is_the_pinned_file": sha256_hex(body) == pin["pinned_file_sha256"]}
    if problems:
        raise HuntError("Mozilla's record is not the pinned one any more (the measure is made on the record of 2026-12-16; pin the new one on purpose):\n  " + "\n  ".join(problems))
    return out


# ------------------------------------------------------------------------------------------------------------------ 2. the Remote Settings server
class RemoteSettingsServer:
    """The changes feed and the two changesets, with Mozilla's bytes; a 404 for everything else; every request recorded.

    The shapes are the ones Firefox reads: `Utils.fetchLatestChanges` (services/settings/Utils.sys.mjs:488-569) wants a JSON content type, `changes` (each with
    `bucket`, `collection`, `last_modified`) and `timestamp`, and a `Date` header (:543, the age of the data); `RemoteSettingsClient._fetchChangeset`
    (RemoteSettingsClient.sys.mjs:1335-1357) reads `metadata`, `timestamp` and `changes` of `/buckets/<bucket>/collections/<collection>/changeset`, with `_expected`
    and `_since` in the query, which are cache busters and are not interpreted here."""

    CHANGES_PATH = "/v1/buckets/monitor/collections/changes/changeset"  # Utils.CHANGES_PATH, Utils.sys.mjs:~128

    def __init__(self, record: Dict[str, Dict[str, Any]]) -> None:
        self.requests: List[Dict[str, Any]] = []
        self._lock = threading.Lock()
        self._routes: Dict[str, bytes] = {}
        changes = []
        for name in COLLECTIONS:
            stamp = record[name]["data"]["timestamp"]
            self._routes[f"/v1/buckets/main/collections/{name}/changeset"] = record[name]["body"]
            changes.append({"id": hashlib.md5(name.encode()).hexdigest(), "last_modified": stamp, "bucket": "main", "collection": name, "host": RS_HOST})
        changes.sort(key=lambda c: -c["last_modified"])
        feed = {"timestamp": max(c["last_modified"] for c in changes), "changes": changes}
        self._feed = feed
        self._routes[self.CHANGES_PATH] = json.dumps(feed).encode("utf-8")
        server = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def do_GET(self) -> None:  # noqa: N802
                path, _, query = self.path.partition("?")
                body = server._routes.get(path)
                if path == server.CHANGES_PATH:
                    # A client that asks for one collection (`?collection=<id>&bucket=<bucket>`, Utils.fetchLatestChanges with `filters`) gets the entries of that one
                    filters = {k: v[0] for k, v in urllib.parse.parse_qs(query).items() if k in ("collection", "bucket")}
                    body = json.dumps({"timestamp": server._feed["timestamp"],
                                       "changes": [c for c in server._feed["changes"] if all(c.get(k) == v for k, v in filters.items())]}).encode("utf-8")
                content_type = "application/json; charset=UTF-8"
                if path == PAGE_PATH:  # the page the client opens once the browser is up
                    body, content_type = PAGE_HTML, "text/html; charset=UTF-8"
                status = 200 if body is not None else 404
                if body is None:
                    body = b'{"message": "not found"}'
                with server._lock:
                    server.requests.append({"time": time.time(), "method": "GET", "path": path, "query": query, "status": status, "bytes": len(body),
                                            "user_agent_sent": bool(self.headers.get("User-Agent"))})
                self.send_response(status)
                self.send_header("Content-Type", content_type)
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args: Any) -> None:  # the requests are in `requests`
                return

        self.httpd = ThreadingHTTPServer((SERVER_HOST, 0), Handler)
        self.httpd.daemon_threads = True
        self.port = self.httpd.server_address[1]
        self.url = f"http://{SERVER_HOST}:{self.port}/v1"
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)

    def start(self) -> None:
        self.thread.start()

    def stop(self) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()


# ------------------------------------------------------------------------------------------------------------------------------ 3. the 39 and the profile
def load_core_scripts(core_dir: Path) -> Dict[str, Any]:
    scripts = core_dir / "scripts" / "retail"
    sys.path.insert(0, str(scripts))
    import nimbus_firefox as ff  # noqa: E402
    import nimbus_loader as loader  # noqa: E402
    import nimbus_rollouts as rules  # noqa: E402
    from pin_firefox_source import read_pinned  # noqa: E402
    return {"ff": ff, "loader": loader, "rules": rules, "read_pinned": read_pinned}


def selection_of_the_39(core_dir: Path, record: Dict[str, Dict[str, Any]]) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """The table `write_nimbus_profile` reads (the shape of data/retail/nimbus_rollouts.json), made as the core makes it, with the selection of Nimbus's formula for the
    environment of the retail run m1. Nothing typed here: the recipes are Mozilla's, the environment and the expected set are the core's own test data."""
    core = load_core_scripts(core_dir)
    ff, loader, rules = core["ff"], core["loader"], core["rules"]
    version = json.loads((core_dir / "src" / "invisible_core" / "seal.json").read_text(encoding="utf-8"))["upstream_version"]
    src = ff.Source(version)  # refuses a file of the pinned source whose content is not what its metadata names
    ff.check_the_source_says_what_this_module_reads(src)
    manifest = src.manifest
    facts = loader.read_loader(core["read_pinned"](version, loader.LOADER).decode("utf-8"))
    pairs = [(name, record[name]["data"]["changes"]) for name in COLLECTIONS]
    ordered, _dropped = loader.loader_order(pairs, facts)
    candidates = [recipe for _name, recipe in ordered if not loader.reason_for_nobody(recipe, manifest)]
    environment = json.loads((core_dir / "tests" / "data" / "nimbus_m1" / "environment.json").read_text(encoding="utf-8"))
    expected = json.loads((core_dir / "tests" / "data" / "nimbus_m1" / "expected.json").read_text(encoding="utf-8"))["rollouts_at_100"]
    selected, excluded = rules.select(candidates, version, manifest, environment=environment)
    got = [r["slug"] for r in selected]
    if set(got) != set(expected) or len(got) != len(set(got)):
        raise HuntError(f"the selection of the core on this record is not the 39 of the retail run m1: missing {sorted(set(expected) - set(got))}, extra {sorted(set(got) - set(expected))}")
    # THE 34 THE CORE CAN WRITE. A rollout of the prefFlips feature carries an annotation (`enrollment.prefFlips.originalValues`, ExperimentManager.sys.mjs:868,
    # PrefFlipsFeature.sys.mjs:282-316) that the core does not write: nimbus_firefox.set_prefs refuses it (scripts/retail/nimbus_firefox.py:99-100) and
    # `_nimbus_profile` stores `prefFlips: None` (src/invisible_core/_nimbus_profile.py:197). They are left out and named in the report; none of them reads `os.*`.
    left_out = [{"slug": r["slug"], "features": r["feature_ids"], "targeting_reads_os": bool(re.search(r"\bos\.", r["recipe"].get("targeting") or ""))} for r in selected if "prefFlips" in r["feature_ids"]]
    selected = [r for r in selected if "prefFlips" not in r["feature_ids"]]
    if any(x["targeting_reads_os"] for x in left_out):
        raise HuntError(f"a rollout left out for its prefFlips reads os.*: the question would not be answered: {left_out}")
    for rollout in selected:
        rollout["set_prefs"] = ff.set_prefs(src, rollout["branch"])
    by_pref: Dict[str, List[str]] = {}
    for rollout in selected:
        for entry in rollout["set_prefs"]:
            by_pref.setdefault(entry["name"], []).append(rollout["slug"])
    shared = {n: s for n, s in by_pref.items() if len(s) > 1}
    if shared:
        raise HuntError(f"two selected rollouts set one pref: {shared}")
    table = {"selected": selected, "migrations": ff.migration_prefs(src), "schema": ff.datastore_schema(src), "stores": ff.store_shapes(src)}
    info = {"firefox_version": version, "candidates": len(candidates), "selected": len(selected), "excluded": len(excluded), "selected_by_the_formula": len(got), "left_out_prefflips": left_out,
            "left_out_reason": PREFFLIPS_REASON,
            "environment_sha256": sha256_hex((core_dir / "tests" / "data" / "nimbus_m1" / "environment.json").read_bytes())}
    return table, info


def write_the_profile(profile: Path, table: Dict[str, Any], seed: int) -> None:
    from invisible_core import _nimbus_profile, _retail
    packaged = _retail.table("nimbus_rollouts")
    for key in ("migrations", "schema", "stores"):  # what Firefox's source decides, not the record: the packaged table has the same
        if json.dumps(table[key], sort_keys=True) != json.dumps(packaged[key], sort_keys=True):
            raise HuntError(f"the `{key}` the core's scripts compute is not the one of the installed core's table: the checkout and the installed core are not the same commit")
    real = _retail.table

    def handed(name: str) -> Any:
        return table if name == "nimbus_rollouts" else real(name)

    with mock.patch.object(_retail, "table", handed):
        if not _nimbus_profile.write_nimbus_profile(profile, seed):
            raise HuntError(f"{profile} is not a new profile: nothing was written")


def read_enrollments(profile: Path) -> Dict[str, Any]:
    """The state of the two stores: ExperimentStoreData.json and the NimbusEnrollments table of <storeID>.sqlite (copied to a scratch folder first)."""
    out: Dict[str, Any] = {"store_json": {}, "sqlite": {}, "sqlite_file": None}
    store = profile / "ExperimentStoreData.json"
    if store.exists():
        data = json.loads(store.read_text(encoding="utf-8"))
        for slug, enrollment in data.items():
            out["store_json"][slug] = {"active": enrollment.get("active"), "unenrollReason": enrollment.get("unenrollReason"),
                                       "branch": (enrollment.get("branch") or {}).get("slug"), "isRollout": enrollment.get("isRollout")}
    databases = sorted(p for p in profile.glob("*.sqlite") if re.fullmatch(r"[0-9a-f]{8}\.sqlite", p.name))
    if databases:
        db = databases[0]
        out["sqlite_file"] = db.name
        scratch = Path(tempfile.mkdtemp(prefix="nimbus-db-"))
        try:
            for suffix in ("", "-wal", "-shm"):
                if Path(str(db) + suffix).exists():
                    shutil.copy2(str(db) + suffix, scratch / (db.name + suffix))
            conn = sqlite3.connect(str(scratch / db.name))
            try:
                for slug, branch, active, reason in conn.execute("SELECT slug, branchSlug, active, unenrollReason FROM NimbusEnrollments"):
                    out["sqlite"][slug] = {"active": bool(active), "unenrollReason": reason, "branch": branch}
            finally:
                conn.close()
        finally:
            shutil.rmtree(scratch, ignore_errors=True)
    return out


def read_prefs_js(profile: Path) -> Dict[str, Any]:
    prefs: Dict[str, Any] = {}
    path = profile / "prefs.js"
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return prefs
    for match in re.finditer(r'user_pref\("([^"]+)",\s*(.+?)\);\s*$', text, re.M):
        try:
            prefs[match.group(1)] = json.loads(match.group(2))
        except ValueError:
            prefs[match.group(1)] = match.group(2)
    return prefs


# ------------------------------------------------------------------------------------------------------------------------------------- 4. the launch
def host_facts() -> Dict[str, Any]:
    """What the targeting reads of the host (ClientEnvironment.sys.mjs:223 isWindows from AppConstants.platform, :249-257 windowsBuildNumber from Services.sysinfo "build"),
    read here by the OS's own calls: our engine does not write targeting.snapshot.json (BrowserGlue.sys.mjs:1119-1132 starts it only with MOZ_UPDATE_AGENT && MOZ_UPDATER)."""
    facts: Dict[str, Any] = {"platform": sys.platform, "runner_os": os.environ.get("RUNNER_OS"), "runner_image": os.environ.get("ImageVersion")}
    if sys.platform == "win32":
        version = sys.getwindowsversion()
        facts.update({"os.isWindows": True, "windowsBuildNumber": version.build, "windows_major_minor": f"{version.major}.{version.minor}",
                      "source": "sys.getwindowsversion(): the same RtlGetVersion call nsSystemInfo reads for Services.sysinfo 'build'"})
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\Shell\Associations\UrlAssociations\http\UserChoice") as key:
                progid = winreg.QueryValueEx(key, "ProgId")[0]
        except OSError as exc:
            progid = f"(none: {exc.__class__.__name__})"
        facts["isDefaultBrowser"] = {"value_of_this_run": False if not str(progid).startswith("Firefox") else None, "http_progid": progid,
                                     "how": "derived from the UserChoice of http: ShellService.isDefaultBrowser (nsWindowsShellService) compares the registered handler with this install; a ProgId that is not Firefox's means false"}
    else:
        facts.update({"os.isWindows": False, "windowsBuildNumber": None, "source": "AppConstants.platform is 'linux' on this build, so os.isWindows is false and windowsBuildNumber is null (ClientEnvironment.sys.mjs:223, :249-251)"})
        try:
            handler = subprocess.run(["xdg-settings", "get", "default-web-browser"], capture_output=True, text=True, timeout=20).stdout.strip()
        except (OSError, subprocess.SubprocessError):
            handler = "(xdg-settings not available)"
        facts["isDefaultBrowser"] = {"value_of_this_run": None, "default_web_browser": handler,
                                     "how": "not read from the browser: nsGNOMEShellService::IsDefaultBrowser; the host's default handler is recorded instead"}
    facts["isDefaultBrowser"]["definition"] = ("browser/components/asrouter/modules/ASRouterTargeting.sys.mjs:957-958 `get isDefaultBrowser` -> QueryCache.getters.isDefaultBrowser "
                                               "(:442-447) -> ShellService.isDefaultBrowser(); the m1 retail environment had false")
    return facts


class _Tee:
    """A stream whose lines are also written to a file: what the browser prints, whole (the core keeps only the last 200 lines of it)."""

    def __init__(self, stream: Any, sink: Any, lock: threading.Lock) -> None:
        self._stream, self._sink, self._lock = stream, sink, lock

    def readline(self, *args: Any) -> bytes:
        raw = self._stream.readline(*args)
        if raw:
            with self._lock:
                self._sink.write(raw)
                self._sink.flush()
        return raw

    def __getattr__(self, name: str) -> Any:
        return getattr(self._stream, name)


def open_the_core_for_the_measure(output_path: Path, hunt_env: Dict[str, str]) -> Any:
    """Two things the core does on purpose, undone for this process only (the core's files are not touched):

      * it keeps only MOZ_LOG, MOZ_LOG_FILE and a few more of the `MOZ_*` variables in the engine's environment (invisible_core/environment.py:99 MOZ_DIAGNOSTICS,
        :113 FAMILIES_PASSED, read at every launch by _engine_env.without_the_hosts, _engine_env.py:112): MOZ_REMOTE_SETTINGS_DEVTOOLS is added to that list here, so the
        server override is not ignored (Utils.sys.mjs:54-79);
      * it reads the browser's stdout and stderr with one reader that keeps the last 200 lines (juggler/connection.py:128-190 ProcessOutput): that reader's stream is
        wrapped to write every line to `output_path` as well."""
    from invisible_core import environment
    from invisible_core.juggler import connection
    environment.FAMILIES_PASSED = tuple(environment.FAMILIES_PASSED) + tuple(k for k in hunt_env if k.startswith("MOZ_") and k not in environment.FAMILIES_PASSED)
    os.environ.update(hunt_env)
    sink = open(output_path, "wb")
    lock = threading.Lock()
    original = connection.ProcessOutput.__init__

    def init(self: Any, stream: Any) -> None:
        original(self, _Tee(stream, sink, lock))

    connection.ProcessOutput.__init__ = init  # type: ignore[method-assign]
    return sink


def the_browser_class():
    from invisible_playwright.sync_api import InvisiblePlaywright
    return InvisiblePlaywright


def wait_for_the_update(profile: Path, output_path: Path, limit_s: float) -> Dict[str, Any]:
    """Until `updateRecipes` has ended: the 'N recipes matched.' line or the timer pref on disk, as an integer above 0 (0 is the value of registerTimer, before the update). The limit is a failure."""
    started = time.monotonic()
    while True:
        try:
            text = output_path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            text = ""
        match = MATCHED_RE.search(text)
        if match:
            return {"kind": "stdout", "line": next(line for line in text.splitlines() if match.group(0) in line).strip(), "recipes_matched": int(match.group(1)), "at": time.time(),
                    "after_s": round(time.monotonic() - started, 1)}
        prefs = read_prefs_js(profile)
        done_at = prefs.get(UPDATE_DONE_PREF)
        if isinstance(done_at, int) and not isinstance(done_at, bool) and done_at > 0:
            return {"kind": "prefs.js", "line": f"{UPDATE_DONE_PREF} = {prefs[UPDATE_DONE_PREF]}", "recipes_matched": None, "at": time.time(), "after_s": round(time.monotonic() - started, 1)}
        if time.monotonic() - started > limit_s:
            raise HuntError(f"no end of updateRecipes in {limit_s:.0f} s: no 'N recipes matched.' line on the browser's stdout and no {UPDATE_DONE_PREF} above 0 in prefs.js")
        time.sleep(0.5)


# --------------------------------------------------------------------------------------------------------------------------------------- the report
def log_blocks(text: str) -> List[str]:
    """The console messages of the browser's output: a message starts at a line `console.<level>: ...` and goes on over the lines that follow it, up to the next one."""
    blocks: List[str] = []
    for line in text.splitlines():
        if line.startswith("console.") or not blocks:
            blocks.append(line.rstrip())
        elif line.strip():
            blocks[-1] += " | " + line.strip()
    return blocks


def lines_matching(text: str, pattern: "re.Pattern[str]", cap: int) -> List[str]:
    found = [block[:700] for block in log_blocks(text) if pattern.search(block)]
    return found[:cap] + ([f"... {len(found) - cap} more"] if len(found) > cap else [])


def collect_mozlog(mozlog_dir: Path, x5u_hosts: List[str]) -> Dict[str, Any]:
    pattern = re.compile("|".join(re.escape(h) for h in [SERVER_HOST] + x5u_hosts))
    wanted: List[str] = []
    prefs_changed: Dict[str, float] = {}
    total = 0
    for path in sorted(mozlog_dir.glob("moz.log*")):
        with open(path, "rb") as handle:
            raw = handle.read()
        total += len(raw)
        for line in raw.decode("utf-8", errors="replace").splitlines():
            if pattern.search(line):
                wanted.append(f"{path.name}: {line.rstrip()}")
            found = PREFS_CHANGED_RE.match(line)
            if found and found.group(2) not in prefs_changed:  # the first one, of the parent process
                prefs_changed[found.group(2)] = datetime.datetime.strptime(found.group(1), "%Y-%m-%d %H:%M:%S.%f").replace(tzinfo=datetime.timezone.utc).timestamp()
        with gzip.open(str(path) + ".gz", "wb") as out:
            out.write(raw)
        path.unlink()
    return {"files_bytes": total, "lines_on_127_0_0_2_or_x5u": wanted[:400], "lines_count": len(wanted), "prefs_changed_first_in_parent_epoch_s": prefs_changed}


def x5u_hosts_of(record: Dict[str, Dict[str, Any]]) -> List[str]:
    hosts = []
    for name in COLLECTIONS:
        for sig in record[name]["data"]["metadata"].get("signatures", []):
            host = re.sub(r"^https?://([^/]+)/.*$", r"\1", sig.get("x5u", ""))
            if host and host not in hosts:
                hosts.append(host)
    return hosts


def timeline_of(report: Dict[str, Any], requests: List[Dict[str, Any]]) -> Dict[str, Any]:
    """The times, in seconds from the start of the launch, of what the browser did: the first request of the page, the first request of the update (the changes feed), the two `PrefsChanged` of the pref
    the rollouts set (happy eyeballs, dictionaries) and the end of `updateRecipes` (the line is seen at most half a second after it is written)."""
    start = report.get("launch", {}).get("started_epoch_s")
    if start is None:
        return {}

    def rel(moment: Optional[float]) -> Optional[float]:
        return None if moment is None else round(moment - start, 2)

    def first_request(predicate: Any) -> Optional[float]:
        return rel(next((r["time"] for r in requests if predicate(r)), None))

    changed = report.get("mozlog", {}).get("prefs_changed_first_in_parent_epoch_s", {})
    return {"page_first_request": first_request(lambda r: r["path"] == PAGE_PATH),
            "update_first_request": first_request(lambda r: r["path"] == RemoteSettingsServer.CHANGES_PATH),
            "prefs_changed_network.http.happy_eyeballs_enabled": rel(changed.get("network.http.happy_eyeballs_enabled")),
            "prefs_changed_network.http.dictionaries.enable": rel(changed.get("network.http.dictionaries.enable")),
            "recipes_matched_line_seen": rel(report.get("event", {}).get("at"))}


def run(args: argparse.Namespace) -> int:
    evidence = Path(args.evidence).resolve()
    evidence.mkdir(parents=True, exist_ok=True)
    work = Path(args.work).resolve() if args.work else Path(tempfile.mkdtemp(prefix="hunt-g4-m6-"))
    work.mkdir(parents=True, exist_ok=True)
    profile = work / "profile"
    mozlog_dir = evidence / "mozlog"
    mozlog_dir.mkdir(parents=True, exist_ok=True)
    output_path = evidence / "browser-output.log"
    core_dir = Path(args.core_dir).resolve()
    report: Dict[str, Any] = {"format": REPORT_FORMAT, "verdict": None, "problems": [], "core": {"ref": args.core_ref, "checkout": "core-src"},
                              "wrapper": {"sha": os.environ.get("GITHUB_SHA")}, "host": host_facts(), "pins": PINNED}
    server: Optional[RemoteSettingsServer] = None
    try:
        say("1. the record: two changesets from Mozilla, checked against the pinned record")
        record = fetch_the_pinned_record()
        report["record"] = {name: {"url": record[name]["url"], **record[name]["found"], "downloaded_body_sha256": record[name]["body_sha256"],
                                   "downloaded_body_is_the_pinned_file": record[name]["body_is_the_pinned_file"]} for name in COLLECTIONS}

        say("2. the Remote Settings server on %s" % SERVER_HOST)
        server = RemoteSettingsServer(record)
        server.start()
        report["server"] = {"url": server.url, "changes_path": RemoteSettingsServer.CHANGES_PATH}

        say("3. the table of the 39 from the core's selection, and the profile")
        table, info = selection_of_the_39(core_dir, record)
        report["selection"] = info
        write_the_profile(profile, table, args.seed)
        birth = read_enrollments(profile)
        by_slug = {r["slug"]: r for r in table["selected"]}
        report["profile_at_birth"] = {"sqlite_file": birth["sqlite_file"], "enrollments": len(birth["sqlite"]), "active": sum(1 for v in birth["sqlite"].values() if v["active"])}
        if set(birth["sqlite"]) != set(by_slug) or set(birth["store_json"]) != set(by_slug):
            raise HuntError("the profile written at birth does not hold the selected rollouts in both stores")

        say("4. the browser, persistent, on that profile")
        prefs = dict(MEASURE_PREFS)
        prefs["services.settings.server"] = server.url
        mozlog_file = mozlog_dir / "moz.log"
        hunt_env = {DEVTOOLS_ENV: "1", "MOZ_LOG": MOZ_LOG, "MOZ_LOG_FILE": str(mozlog_file)}
        report["launch"] = {"extra_prefs": prefs, "environment": hunt_env | {"MOZ_LOG_FILE": "<evidence>/mozlog/moz.log"}, "profile": "new, written by write_nimbus_profile",
                            "seed": args.seed}
        sink = open_the_core_for_the_measure(output_path, hunt_env)
        event: Dict[str, Any] = {}
        launch_started = time.time()
        report["launch"]["started_epoch_s"] = launch_started
        with the_browser_class()(seed=args.seed, profile_dir=profile, humanize=False, locale="en-US", timezone="America/New_York", extra_prefs=prefs) as context:
            report["launch"]["browser_version"] = getattr(getattr(context, "browser", None), "version", None)
            report["launch"]["returned_after_s"] = round(time.time() - launch_started, 2)
            # a session of a user has a window: the client opens a page as soon as the launch has returned, then waits for the update
            say("5. opening a page of the server, as the matrix of the lab does after the launch")
            context.new_page().goto(f"http://{SERVER_HOST}:{server.port}{PAGE_PATH}")
            say("6. waiting for the end of updateRecipes")
            try:
                event = wait_for_the_update(profile, output_path, args.limit)
                say("   done: %s" % event["line"])
            finally:
                sink.flush()
        report["event"] = event
        say("7. the browser is closed; reading the profile")
    except HuntError as exc:
        report["problems"].append(str(exc))
    except BaseException as exc:  # a launch that failed is a broken control, with its text
        report["problems"].append(f"{exc.__class__.__name__}: {exc}")
    finally:
        if server is not None:
            server.stop()

    # ---- what is left of the 39, and the lines that prove the update ran and the signature held
    output_text = output_path.read_text(encoding="utf-8", errors="replace") if output_path.exists() else ""
    blocks = log_blocks(output_text)
    report["stdout_key_lines"] = [b[:700] for b in blocks if KEY_LINE_RE.search(b)]
    others = [b[:300] for b in blocks if NIMBUS_LINE_RE.search(b) and not KEY_LINE_RE.search(b)]
    report["stdout_other_nimbus_and_settings_messages"] = {"count": len(others), "first_100": others[:100]}
    report["requests_to_the_server"] = server.requests if server else []
    if "record" in report:
        report["mozlog"] = collect_mozlog(mozlog_dir, x5u_hosts_of(record))
        report["timeline_s_from_the_start_of_the_launch"] = timeline_of(report, server.requests if server else [])
    checkpoints = profile / SESSION_CHECKPOINTS
    report["session_checkpoints"] = list(json.loads(checkpoints.read_text(encoding="utf-8"))) if checkpoints.exists() else None
    after = read_enrollments(profile) if profile.exists() else {"store_json": {}, "sqlite": {}, "sqlite_file": None}
    prefs_after = read_prefs_js(profile) if profile.exists() else {}
    report["prefs_js_after"] = {k: v for k, v in prefs_after.items() if k.startswith(("nimbus.", "app.update.lastUpdateTime.rs", "toolkit.profiles", "services.settings.last", "services.settings.server"))}
    snapshot = profile / "targeting.snapshot.json"
    report["targeting_snapshot_json_written_by_the_browser"] = snapshot.exists()
    if "selection" in report and "profile_at_birth" in report and "event" in report:  # the state after an update that did not run is the state at birth: not read
        rows = []
        for slug, rollout in sorted(by_slug.items()):
            targeting = rollout["recipe"].get("targeting") or ""
            row = {"slug": slug, "branch": rollout["branch"]["slug"],
                   "sets_prefs": [{"name": p["name"], "branch": p["branch"], "feature": p["featureId"], "variable": p["variable"]} for p in rollout["set_prefs"]],
                   "at_birth": birth["sqlite"].get(slug),
                   "after": {"store_json": after["store_json"].get(slug), "sqlite": after["sqlite"].get(slug)},
                   "targets_os": bool(re.search(r"\bos\.", targeting))}
            if not (row["after"]["sqlite"] or {}).get("active"):
                row["targeting_of_the_one_that_ended"] = targeting
            if row["targets_os"]:
                row["targeting"] = targeting
                row["targeting_has_the_activeRollouts_clause"] = "experiment.slug in activeRollouts" in targeting
                row["targeting_reads_isDefaultBrowser"] = "isDefaultBrowser" in targeting
            rows.append(row)
        report["enrollments"] = rows
        report["os_targeting_rollouts"] = [{k: r[k] for k in ("slug", "targeting", "targeting_has_the_activeRollouts_clause", "after")} for r in rows if r["targets_os"]]
        report["the_os_five_are_the_expected_five"] = {r["slug"] for r in rows if r["targets_os"]} == OS_FIVE
        report["still_enrolled"] = {"of_the_selected": sum(1 for r in rows if (r["after"]["sqlite"] or {}).get("active")),
                                    "os_targeting": sum(1 for r in rows if r["targets_os"] and (r["after"]["sqlite"] or {}).get("active")),
                                    "unenroll_reasons": sorted({(r["after"]["sqlite"] or {}).get("unenrollReason") or "" for r in rows if not (r["after"]["sqlite"] or {}).get("active")}),
                                    "store_json_and_sqlite_agree": all((r["after"]["store_json"] or {}).get("active") == (r["after"]["sqlite"] or {}).get("active") for r in rows)}
        report["enrolled_after_and_not_at_birth"] = sorted(s for s, v in after["sqlite"].items() if s not in by_slug and v["active"])
        report["isDefaultBrowser_in_the_39"] = [r["slug"] for r in rows if r["targets_os"] and r.get("targeting_reads_isDefaultBrowser")]
    if (profile / "ExperimentStoreData.json").exists():
        with gzip.open(evidence / "ExperimentStoreData.after.json.gz", "wb") as out:
            out.write((profile / "ExperimentStoreData.json").read_bytes())

    # ---- the controls
    problems: List[str] = report["problems"]
    requested = {r["path"] for r in report["requests_to_the_server"] if r["status"] == 200}
    for name in COLLECTIONS:
        if f"/v1/buckets/main/collections/{name}/changeset" not in requested and "record" in report and not problems:
            problems.append(f"no update: the browser never read the changeset of {name} from the server")
    if "event" in report and not problems:
        verified = {name: bool(re.search(rf"{re.escape(name)}.*verify signature using", output_text)) for name in COLLECTIONS}
        failed = lines_matching(output_text, re.compile(r"Signature verified failed|Signature failed|InvalidSignature|MissingSignature|Signature of bundled changeset is invalid", re.I), 20)
        report["signature"] = {"verify_lines_seen": verified, "failure_lines": failed}
        if not all(verified.values()):
            problems.append(f"the signature was not seen verified for {[n for n, ok in verified.items() if not ok]} (no 'verify signature using' line of the client)")
        if failed:
            problems.append("a signature failure was logged")
    report["problems"] = problems
    report["verdict"] = ("measure read" if not problems else "a control is broken") + (" on %d of the %d rollouts" % (report["selection"]["selected"], report["selection"]["selected_by_the_formula"]) if "selection" in report else "")
    (evidence / REPORT_NAME).write_text(json.dumps(report, indent=1, ensure_ascii=False, default=str), encoding="utf-8")
    say("report: %s" % (evidence / REPORT_NAME))
    if "still_enrolled" in report:
        say("still enrolled after the first update: %s" % json.dumps(report["still_enrolled"]))
        for row in report.get("os_targeting_rollouts", []):
            say("  os.* %-80s active=%s reason=%s" % (row["slug"], (row["after"]["sqlite"] or {}).get("active"), (row["after"]["sqlite"] or {}).get("unenrollReason")))
    for problem in problems:
        say("CONTROL BROKEN: " + problem)
    return 0 if not problems else 1


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    parser.add_argument("--core-dir", required=True, help="a checkout of the core at the commit under test (its scripts/retail and tests/data are used)")
    parser.add_argument("--core-ref", default="", help="the commit of the core, for the report")
    parser.add_argument("--evidence", default="evidence", help="where the report and the logs go")
    parser.add_argument("--work", default="", help="where the profile is made (default: a scratch folder)")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--limit", type=float, default=900.0, help="seconds after which no end of updateRecipes is a failure")
    return run(parser.parse_args())


if __name__ == "__main__":
    sys.exit(main())
