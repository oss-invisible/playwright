"""Probe (not part of the suite): where the parent spends the time between the favicon's AsyncOpen and its transaction, on broken-gzip through the HTTP proxy, with MOZ_LOG nsHttp.

Two arms driven by the same code (Marionette, a new process, a new profile, the same user.js, the same proxy, server and lab root): the retail and ours' binary with no Juggler client. Ten launches each, alternated; each
launch visits broken-gzip on one site and then, in the same process, on another site. The proxy of the lab takes no credentials."""
import glob, os, re, shutil, sys, tempfile, time
from datetime import datetime
from pathlib import Path

sys.path.insert(0, "tests")
work = Path(tempfile.mkdtemp(prefix="probe-", dir=os.environ.get("RUNNER_TEMP")))
logs = Path("probe-logs").resolve()
logs.mkdir(exist_ok=True)

import _broken_sites as sites  # noqa: E402

sites.LINGER_S = 5.0
ROW = sites.ROWS["broken-gzip"]
LAUNCHES = 10
EVENTS = ("parent_recv", "asyncopen", "proxy_answer", "beginconnect", "transaction", "cancel")

road = sites.Road(os.environ["PROBE_ROAD"], os.environ["FF"], Path(tempfile.mkdtemp(prefix="probe-road-", dir=work)))
road.repeating = ROW.name
binaries = {"retail": sites.retail.retail_executable(), "nojuggler": os.environ["FF"]}

SITE = ["sites.test"]
_addresses = sites.Road.addresses


def addresses(row, way, again=0):
    host, url, start = _addresses(road, row, way, again)
    other = host.replace(".sites.test", "." + SITE[0])
    return other, url.replace(host, other), start


road.addresses = addresses

LINE = re.compile(r"^(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d\.\d+) UTC - \[[^:\]]+ (\d+): ([^\]]*)\]: \w/(\w+) (.*)$")
PTR = r"(?:0x)?([0-9a-fA-F]+)"


def parse(base, host):
    """The first time of each event of the favicon channel of ``host`` in the parent log, in ms after its AsyncOpen."""
    lines = []
    for name in glob.glob(str(base) + "*"):
        if "child" in name:
            continue
        with open(name, encoding="utf-8", errors="replace") as handle:
            for text in handle:
                found = LINE.match(text.rstrip("\n"))
                if found:
                    stamp, pid, thread, module, message = found.groups()
                    lines.append((datetime.strptime(stamp, "%Y-%m-%d %H:%M:%S.%f").timestamp(), pid + thread, message))
    lines.sort(key=lambda one: one[0])
    wanted = "https://%s/favicon.ico" % host
    opened, channel, actor, last, at = {}, None, None, {}, {}
    for stamp, thread, message in lines:
        found = re.match(r"HttpBaseChannel::Init \[this=%s\]" % PTR, message)
        if found:
            last[thread] = found.group(1)
        if message.strip() == "uri=" + wanted and channel is None and thread in last:
            channel = last[thread]
        found = re.match(r"HttpChannelParent RecvAsyncOpen \[this=%s uri=%s," % (PTR, re.escape(wanted)), message)
        if found and actor is None:
            actor, at["parent_recv"] = found.group(1), stamp
        if channel is None:
            continue
        for key, pattern in (("asyncopen", r"nsHttpChannel::AsyncOpen \[this=(?:0x)?%s\]"), ("proxy_answer", r"nsHttpChannel::OnProxyAvailable \[this=(?:0x)?%s "),
                             ("beginconnect", r"nsHttpChannel::BeginConnect \[this=(?:0x)?%s\]"), ("transaction", r"nsHttpChannel (?:0x)?%s created nsHttpTransaction"),
                             ("cancel", r"nsHttpChannel::Cancel \[this=(?:0x)?%s ")):
            if key not in at and re.match(pattern % channel, message):
                at[key] = stamp
        if actor and "cancel" not in at and re.match(r"HttpChannelParent::RecvCancel \[this=(?:0x)?%s," % actor, message):
            at["cancel"] = stamp
    zero = at.get("asyncopen", at.get("parent_recv"))
    out = {key: ("%.1f" % ((at[key] - zero) * 1000) if key in at and zero else "-") for key in EVENTS}
    out["channel"] = bool(channel)
    out["h2"] = sum("Http2Session::Http2Session" in m for _, _, m in lines)
    out["lines"] = len(lines)
    return out


rows = []
try:
    for n in range(LAUNCHES):
        for arm in ("retail", "nojuggler"):
            base = logs / ("%s-%d" % (arm, n))
            environment = {"MOZ_LOG": "timestamp,sync,nsHttp:5", "MOZ_LOG_FILE": str(base) + ".%PID"}
            prefs = road._retail_prefs(False)
            session = sites.CellRetailSession(binaries[arm], prefs, {}, trust_model=road.model, environment=environment,
                                              session_parameters={"pageLoadStrategy": "none", "unhandledPromptBehavior": "ignore"})
            visits = []
            session.__enter__()
            try:
                if n == 0:
                    print("DRIVE arm=%s executable=%s prefs=%r" % (arm, binaries[arm], sorted(session.profile_prefs().items())), flush=True)
                road._pair = ((False, ""), (None, session))
                for visit, site in ((1, "sites.test"), (2, "other.test")):
                    SITE[0] = site
                    again = n + 1 + (LAUNCHES if visit == 2 else 0)
                    host = addresses(ROW, "goto-load", again)[0]
                    since = road.sites.mark()
                    failed = ""
                    try:
                        road.theirs(ROW, "goto-load", again)
                    except Exception as error:  # noqa: BLE001
                        failed = " raised %r" % error
                    time.sleep(1)
                    got = any(one[3] == "/favicon.ico" for one in road.sites.seen(host, since))
                    visits.append((visit, host, got, failed))
            finally:
                road._pair = None
                session.__exit__(None, None, None)
            for visit, host, got, failed in visits:
                times = parse(base, host)
                rows.append((arm, visit, got))
                print("READING arm=%s launch=%d visit=%d asked=%s %s%s" % (arm, n, visit, got, " ".join("%s=%s" % (k, times[k]) for k in EVENTS + ("channel", "h2", "lines")), failed), flush=True)
finally:
    road.close()
    for arm in binaries:
        for visit in (1, 2):
            mine = [got for a, v, got in rows if a == arm and v == visit]
            print("TOTAL arm=%s visit=%d favicon %d/%d" % (arm, visit, sum(mine), len(mine)), flush=True)
