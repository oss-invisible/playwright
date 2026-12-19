"""What the cases of the network-change measure share: the lab with its extra names, addresses and authority, the retail browser with the log of its link service, the page's records, the marks that say where each log was at the command, and
the files a job leaves (``meta.json``, ``record.json``, ``summary.md``, the servers' records).

    harness = measure.Harness(case="a1", run_number=1, out=Path(...), mozlog="timestamp,sync,nsNotifyAddr:5", log_stem="moz-a1.log")
    code = harness.run(body)            # body(harness) is the case; the exit code is 0 when every row was measured and 2 when it could not be (never 1)

    harness.build(names, addresses)     # the authority of the case, the lab (zone with ``names``, the adapter holding ``addresses``), the trust model
    harness.leaf(names)                 # a certificate of the case's authority for ``names``
    harness.launch(prefs)               # the retail browser (headful, the trust model in its profile), the log of its link service
    harness.page_eval(code)             # an expression in the page's own world
    harness.poll()                      # the page's new records, appended to ``harness.page``
    harness.mark()                      # where every record is now (the control command is the next thing)
    harness.row(name, outcome, ...)     # one row of the table

EVERY WAIT is ``wait_until`` on a condition with a guard that is declared where it is used and written in the row when it runs out; a row that cannot be measured says ``not measured: <reason>`` and the run goes on.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import sys
import tempfile
import time
import traceback
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence

sys.path.insert(0, str(Path(__file__).resolve().parent))

import netlab  # noqa: E402
import step0  # noqa: E402
from events import Events, now_ms  # noqa: E402

lab = netlab.lab
wait_until = netlab.wait_until

EXIT_MEASURED, EXIT_UNMEASURED = step0.EXIT_MEASURED, step0.EXIT_UNMEASURED
#: The observation window after the command, the guard of each stage of the set-up, and the pace of the harness's reading of the page (a resolution, never a wait for an outcome).
WINDOW_S = 90.0
STAGE_GUARD_S = 60.0
POLL_S = 0.5
PAGES = Path(__file__).resolve().parent
#: The lab's names of the measure and what each is for.
NAMES = {"h1": "site-h1.test", "h3": "site-h3.test", "h3b": "site-h3b.test", "late": "late.test", "sig": "sig.test", "stun": "stun-lab.test", "frame": "other.test"}
#: The reasons the prefs of the measured session differ from a fresh retail profile (the lab's own differences are in ``_dualstack_cells.LAB_RETAIL_DIFFERENCES``).
HTTP3_WHY = ("the lab's CA is a third-party root: Firefox 159 turns HTTP/3 off, and closes the QUIC connection, when the chain of a connection does not end on a built-in root (netwerk/protocol/http/Http3Session.cpp:2791-2808); "
             "a user's site has a certificate of a built-in root and keeps HTTP/3. The pref is the lab's own (tests/_dualstack_cells.py HTTP3_PREFS) and is on for the whole measured session of every case.")
DECLARED_WHY = "the state the core declares before the first window (first-run pages, default-browser check, updater, terms): a user's Firefox has it by the time the measure starts"


def ms_text(value: Optional[float]) -> str:
    return "-" if value is None else "%+.0f ms" % value


#: The pref Nimbus flips in a retail Firefox a few seconds after it starts (the rollout ``happy-eyeballs-release-rollout`` of the production changeset the lab serves): the log says it as a ``PrefsChanged`` line that names the pref, and nothing else.
HAPPY_EYEBALLS_PREF = "network.http.happy_eyeballs_enabled"
FLIP_LINE = re.compile(rb"nsHttpHandler::PrefsChanged \[pref=" + re.escape(HAPPY_EYEBALLS_PREF.encode("ascii")) + rb"\]")
#: A line only a connection made with Happy Eyeballs on writes (netwerk/protocol/http/HappyEyeballsConnectionAttempt.cpp).
ATTEMPT_LINE = "HappyEyeballsConnectionAttempt"


class LogWatch:
    """Looks for a line of the browser's log by reading only what is new since the last look (a log at nsHttp:5 is large): ``seen(pattern)`` is True once a whole line of any file matches."""

    def __init__(self, log: "netlab.MozLog") -> None:
        self.log, self.offsets, self.found = log, {}, set()

    def seen(self, pattern: "re.Pattern[bytes]") -> bool:
        if pattern.pattern in self.found:
            return True
        for path in self.log.files():
            key = (pattern.pattern, path.name)
            data, end = netlab.MozLog._whole_lines(path, self.offsets.get(key, 0))
            self.offsets[key] = end
            if pattern.search(data) is not None:
                self.found.add(pattern.pattern)
        return pattern.pattern in self.found


class Harness:
    def __init__(self, case: str, run_number: int, out: Path, mozlog: str, log_stem: str) -> None:
        self.case, self.run_number, self.out, self.mozlog, self.log_stem = case, run_number, Path(out), mozlog, log_stem
        self.out.mkdir(parents=True, exist_ok=True)
        self.events = Events(self.out / "events.jsonl")
        self.executable = os.environ.get(step0.ENV_VARIABLE, "")
        self.document: Dict[str, Any] = {"meta": {}, "error": None, "blocked": None, "rows": [], "notes": {}}
        self.page: List[Dict[str, Any]] = []
        self.log = netlab.MozLog(self.out, log_stem)
        self.watch = LogWatch(self.log)
        self.made: Optional[netlab.Lab] = None
        self.authority: Any = None
        self.session: Any = None
        self.tab: Any = None
        self.driver: Any = None
        self.work: Optional[Path] = None
        self.closers: List[Callable[[], None]] = []
        self.t_cmd: Optional[float] = None
        self.marks: Dict[str, Any] = {}

    # ----------------------------------------------------------------------------------------------------------------------------------- the lab
    def build(self, names: Dict[str, str], addresses: Sequence[str], second_adapter: bool = False) -> None:
        """The authority of the case, then the lab: the zone gets ``names`` (name -> the one address it leads to), the adapter holds ``addresses`` (and, with ``second_adapter``, the second adapter is made and left disabled)."""
        if not self.executable or not Path(self.executable).is_file():
            raise RuntimeError("the retail Firefox 159 is missing: %s names %r" % (step0.ENV_VARIABLE, self.executable))
        import _dualstack_services as services

        self.work = Path(tempfile.mkdtemp(prefix="netlab-"))
        self.authority = services.LabAuthority(self.work / "case-authority")
        zone = {name: {"A": [address]} for name, address in names.items()}
        self.made = netlab.build(self.work, self.executable, extra_names=zone, extra_addresses=list(addresses), extra_ca=[self.authority.bundle])
        self.document["lab"] = {"windows": self.made.windows.state(), "exit_address": self.made.exit_address, "machine_address": netlab.MACHINE, "ports": self.made.ports,
                                "extra_names": names, "extra_addresses": list(addresses), "snapshot_after_build": step0.safe_snapshot()}
        if second_adapter:
            self.document["second_adapter"] = {"error": step0.make_second_adapter(), "snapshot": step0.safe_snapshot()}

    def leaf(self, names: Sequence[str], name: str = "page") -> Any:
        """The certificate and key (paths) of a leaf of the case's authority for ``names``; ``name`` is its file name (two leaves of one case never share it)."""
        return self.authority.issue(name, list(names), [])

    # ----------------------------------------------------------------------------------------------------------------------------------- the browser
    def launch(self, link_guard_s: float = step0.LINK_SERVICE_GUARD_S) -> bool:
        """Opens the retail browser on the lab (the log of the link service on, the HTTP/3 pref set) and waits for the link service's first line. False, with ``document['blocked']`` set, when the service never says it read the network."""
        import _dualstack_cells as cells
        from _retail_reference import RetailDriver

        assert self.made is not None
        os.environ["MOZ_LOG"] = self.mozlog
        os.environ["MOZ_LOG_FILE"] = str(self.out / self.log_stem)
        self.session = cells.CellRetailSession(self.executable, dict(cells.HTTP3_PREFS), {"acceptInsecureCerts": True}, trust_model=self.made.trust_model)
        self.session.__enter__()
        self.closers.append(lambda: self.session.__exit__(None, None, None))
        self.tab = cells.RetailTab(self.session)
        self.driver = RetailDriver(self.session)
        self.session.call("content", "WebDriver:SetTimeouts", {"pageLoad": int(step0.FETCH_GUARD_S * 1000)})
        self.document["meta"]["prefs_changed"] = self.prefs_changed(cells)
        seen = wait_until(lambda: any(step0.LINK_LINE in line.body for line in self.log.lines()), link_guard_s, lambda: time.sleep(0.2))
        self.document["link_service_line_seen"] = seen
        first = self.log.first_of_module("nsNotifyAddr")
        self.document["first_line_ms"] = first.epoch_ms if first is not None else None
        if not seen:
            self.document["blocked"] = "the link service of the browser never said it had read the network (no '%s' line) within the guard of %.0f s" % (step0.LINK_LINE, link_guard_s)
        return seen

    def prefs_changed(self, cells: Any) -> List[Dict[str, Any]]:
        """Every pref of the profile of the measured session (they all differ from a fresh retail profile, which has none of them set), each with its value and why it is there."""
        prefs = self.session.profile_prefs()
        declared = set(cells.LAB_DECLARED_STATE)
        out = []
        for name in sorted(prefs):
            if name in cells.HTTP3_PREFS:
                why = HTTP3_WHY
            elif name in cells.LAB_RETAIL_DIFFERENCES:
                why = cells.LAB_RETAIL_DIFFERENCES[name]
            elif name in declared:
                why = DECLARED_WHY
            else:
                why = "set by the lab's retail session"
            out.append({"name": name, "value": prefs[name], "why": why})
        return out

    def page_eval(self, code: str) -> Any:
        return self.tab.page_eval(code)

    def goto(self, url: str) -> Optional[str]:
        return self.tab.goto(url)

    def poll(self) -> int:
        """The page's records since the last poll, appended to ``self.page``; how many came. A page that cannot be read says so in ``document['notes']['poll_errors']`` and the poll gives 0."""
        try:
            fresh = self.page_eval("window.__since(%d)" % len(self.page))
        except Exception as failure:      # noqa: BLE001 - a reading that fails is a missing reading, said once per kind
            errors = self.document["notes"].setdefault("poll_errors", [])
            text = "%s: %s" % (type(failure).__name__, " ".join(str(failure).split())[:200])
            if text not in errors:
                errors.append(text)
            return 0
        self.page.extend(fresh or [])
        return len(fresh or [])

    def pump(self) -> None:
        """One step of a wait: read the page, then let ``POLL_S`` pass (the resolution of the reading, never the end of a wait)."""
        self.poll()
        time.sleep(POLL_S)

    def stage(self, what: str, condition: Callable[[], Any], guard_s: float = STAGE_GUARD_S) -> bool:
        """A condition of the set-up, read as the page is read, with ``guard_s`` as its guard; False says ``what`` did not happen (the rows that need it say ``blocked``) and is kept in ``notes['stage_guards']``."""
        done = wait_until(condition, guard_s, self.pump)
        if not done:
            self.document["notes"].setdefault("stage_guards", []).append("%s: not within %.0f s" % (what, guard_s))
        return done

    def have(self, ev: str, **match: Any) -> Optional[Dict[str, Any]]:
        """The first page record of kind ``ev`` whose fields are ``match``, or None."""
        return next((r for r in self.page if r["ev"] == ev and all(r.get(k) == v for k, v in match.items())), None)

    def happy_eyeballs(self, t_cmd: Optional[float]) -> Dict[str, Any]:
        """What the browser's log says about Happy Eyeballs: the lines that name the flip of ``network.http.happy_eyeballs_enabled`` (a retail Firefox gets it from Nimbus a few seconds after it starts), and the lines of the connection
        attempts only Happy Eyeballs writes, before and after the command. The log does not say the value of the pref: the attempt lines are what shows it is on. Nothing is set in the profile."""
        first = self.log.first_of_module("nsNotifyAddr")
        start = first.epoch_ms if first is not None else None
        flips, attempts = [], []
        for line in self.log.lines():
            if "PrefsChanged" in line.body and "[pref=%s]" % HAPPY_EYEBALLS_PREF in line.body:
                flips.append(line)
            elif ATTEMPT_LINE in line.body:
                attempts.append(line)
        flips.sort(key=lambda line: line.epoch_ms or 0.0)
        before = [line for line in attempts if t_cmd is not None and line.epoch_ms is not None and line.epoch_ms < t_cmd]
        state = {"flip_lines": len(flips), "flip_first_after_first_log_line_s": round((flips[0].epoch_ms - start) / 1000.0, 2) if flips and start is not None and flips[0].epoch_ms is not None else None,
                 "flip_threads": sorted({line.thread for line in flips}), "attempt_lines": len(attempts), "attempt_lines_before_command": len(before),
                 "attempt_lines_after_command": len(attempts) - len(before) if t_cmd is not None else None,
                 "first_attempt_after_first_log_line_s": round((attempts[0].epoch_ms - start) / 1000.0, 2) if attempts and start is not None and attempts[0].epoch_ms is not None else None}
        state["on_at_command"] = bool(before)
        self.document["notes"]["happy_eyeballs"] = state
        return state

    def row_happy_eyeballs(self, t_cmd: Optional[float]) -> Dict[str, Any]:
        state = self.happy_eyeballs(t_cmd)
        flip = ("the log names the pref %s %d time(s), the first %s s after its first line" % (HAPPY_EYEBALLS_PREF, state["flip_lines"], state["flip_first_after_first_log_line_s"])
                if state["flip_lines"] else "the log never names the pref %s" % HAPPY_EYEBALLS_PREF)
        shown = ("Happy Eyeballs connection attempts were logged: %d before the command, %d after (the first %s s after the first line of the log)" % (
            state["attempt_lines_before_command"], state["attempt_lines_after_command"], state["first_attempt_after_first_log_line_s"]) if state["attempt_lines"] else "no Happy Eyeballs connection attempt was logged")
        return self.row("happy_eyeballs_state", "%s; %s; Happy Eyeballs was %s at the command (the profile sets nothing about it)" % (
            flip, shown, "ON" if state["on_at_command"] else "not shown on by the log"), **state)

    # ----------------------------------------------------------------------------------------------------------------------------------- marks
    def dns_server(self) -> Any:
        assert self.made is not None
        return next((server for server in self.made.servers if getattr(server, "name", "") == "dns"), None)

    def dns_records(self) -> List[Dict[str, Any]]:
        """Every question the lab's DNS has answered so far (the server writes its log when asked to flush)."""
        assert self.made is not None
        server = self.dns_server()
        if server is not None:
            try:
                server.flush()
            except lab.LabError as failure:
                self.document["notes"].setdefault("dns_flush_errors", []).append(str(failure)[:200])
        try:
            return lab.read_jsonl(self.made.dns_log)
        except ValueError:
            return []

    def mark(self) -> Dict[str, Any]:
        """Where every record is now: the events, the page's records, the DNS log, the services' log and the browser's log. The control command comes right after."""
        assert self.made is not None
        self.marks = {"events": self.events.count(), "page": len(self.page), "dns": len(self.dns_records()), "services": len(self.made.read_services_log()), "log": self.log.mark(), "t": now_ms()}
        return self.marks

    # ----------------------------------------------------------------------------------------------------------------------------------- rows
    def row(self, name: str, outcome: str, measured: bool = True, by_design: bool = False, **detail: Any) -> Dict[str, Any]:
        row = {"row": name, "outcome": outcome, "measured": measured, "by_design": by_design, "detail": detail}
        self.document["rows"].append(row)
        return row

    # ----------------------------------------------------------------------------------------------------------------------------------- the end
    def meta(self, extra: Dict[str, Any]) -> Dict[str, Any]:
        build = step0.find_build_json(self.executable) if self.executable else {"error": "no executable"}
        meta = {"run_id": os.environ.get("GITHUB_RUN_ID"), "run_attempt": os.environ.get("GITHUB_RUN_ATTEMPT"), "job": os.environ.get("GITHUB_JOB"), "case": self.case, "run_number": self.run_number,
                "sha": os.environ.get("GITHUB_SHA"), "windows_build": step0.windows_build(), "retail_version": build.get("firefox_version"), "installer_sha256": build.get("installer_sha256"), "retail_build": build,
                "command_line": list(sys.argv), "mozlog_modules": self.mozlog, "started": step0.utc_now(), "dns_ttl_s": 1, "window_s": WINDOW_S}
        meta.update(self.document["meta"])
        meta.update(extra)
        return meta

    def close_all(self) -> None:
        """Everything the run opened, closed in the opposite order (the browser first), each in its own try: one that fails is said and the rest are closed."""
        errors = self.document["notes"].setdefault("close_errors", [])
        for closer in reversed(self.closers):
            try:
                closer()
            except Exception as failure:      # noqa: BLE001 - the closing goes on whatever one thing does
                errors.append("%s: %s" % (type(failure).__name__, " ".join(str(failure).split())[:200]))
        self.closers = []
        os.environ.pop("MOZ_LOG", None)
        os.environ.pop("MOZ_LOG_FILE", None)

    def run(self, body: Callable[["Harness"], None], extra_meta: Optional[Dict[str, Any]] = None) -> int:
        """Runs ``body``; whatever it raises is the record's ``error`` (the lab or the browser could not be built, or died). The teardown, the files and the exit code come after, always."""
        self.document["meta"] = self.meta(extra_meta or {})
        try:
            body(self)
        except Exception as failure:      # noqa: BLE001 - the reason is the record's, and the run is a measure that did not complete
            self.document["error"] = "%s: %s\n%s" % (type(failure).__name__, " ".join(str(failure).split())[-1500:], traceback.format_exc()[-1500:])
        finally:
            self.close_all()
            teardown_error = None
            try:
                netlab.teardown(self.made)
            except Exception as failure:      # noqa: BLE001
                teardown_error = "%s: %s" % (type(failure).__name__, str(failure)[-400:])
            if teardown_error:
                self.document["teardown_error"] = teardown_error
            self.document["files"] = step0.collect(self.out, self.made, self.log)
            self.events.close()
            if self.work is not None:
                shutil.rmtree(self.work, ignore_errors=True)
        rows = self.document["rows"]
        unmeasured = [row["row"] for row in rows if not row["measured"] and not row["by_design"]]
        self.document["not_measured"] = unmeasured
        self.document["not_measured_by_design"] = [row["row"] for row in rows if not row["measured"] and row["by_design"]]
        code = EXIT_MEASURED if not (self.document["error"] or self.document["blocked"] or unmeasured) else EXIT_UNMEASURED
        self.document["exit"] = code
        self.write(code)
        return code

    def write(self, code: int) -> None:
        lab.write_json(self.out / "meta.json", self.document["meta"])
        lab.write_json(self.out / "record.json", self.document)
        (self.out / "page.jsonl").write_text("".join(json.dumps(item, sort_keys=True) + "\n" for item in self.page), encoding="utf-8")
        text = render(self.document, self.case, self.run_number, code)
        (self.out / "summary.md").write_text(text, encoding="utf-8")
        print(text)
        target = os.environ.get("GITHUB_STEP_SUMMARY")
        if target:
            with open(target, "a", encoding="utf-8") as handle:
                handle.write(text + "\n")


def cell(value: Any) -> str:
    return str(value).replace("|", "\\|").replace("\n", " ") if value is not None else "-"


def render(document: Dict[str, Any], case: str, run_number: int, code: int) -> str:
    text = ["## Network change: case %s, run %d, retail Firefox 159" % (case, run_number), "",
            "Verdict: **%s** (exit %d; a measure, never a verdict)" % ("every row measured" if code == EXIT_MEASURED else "not everything was measured", code), ""]
    for key in ("error", "blocked", "teardown_error"):
        if document.get(key):
            text.append("- %s: %s" % (key.upper(), document[key]))
    text += ["", "| row | outcome |", "|---|---|"]
    for row in document["rows"]:
        text.append("| %s | %s |" % (row["row"], cell(row["outcome"])))
    notes = document.get("notes") or {}
    if notes.get("summary"):
        text += ["", notes["summary"]]
    text.append("")
    return "\n".join(text)


def cleanup() -> int:
    """The lab torn down whatever state a failed run left (a step with ``if: always()``): the servers and the retail browser by their command lines, the policy rules, every KM-TEST adapter."""
    netlab.teardown(None)
    print("the lab of the network-change measure is torn down")
    return EXIT_MEASURED
