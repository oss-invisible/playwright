"""Probe F370: the times of the sockets of the site in the Firefox log of one reading, ms from the first socket of the site."""
import collections
import datetime
import glob
import gzip
import io
import json
import os
import re
import sys

LINE = re.compile(r"^\d{4}-(\d\d-\d\d \d\d:\d\d:\d\d\.\d{6}) UTC - \[([^\]]*)\]: \S/(\S+) (.*)$")
INIT = re.compile(r"nsSocketTransport::Init \[this=([0-9a-f]+) host=(\S+?):(\d+) ")
INITIATE = re.compile(r"nsSocketTransport::InitiateSocket \[this=([0-9a-f]+)\]")
BUILD = re.compile(r"nsSocketTransport::BuildSocket \[this=([0-9a-f]+)\]")
STATUS = re.compile(r"nsSocketTransport::SendStatus \[this=([0-9a-f]+) status=([0-9a-f]+)\]")
TRY = re.compile(r"trying address: (\S+)")
READY = re.compile(r"nsSocketTransport::OnSocketReady \[this=([0-9a-f]+) outFlags=(\d+)\]")
RESOLVE = re.compile(r"Resolving host \[([^\]]+)\]")


def when(text):
    return datetime.datetime.strptime("2026-" + text, "%Y-%m-%d %H:%M:%S.%f").timestamp() * 1000


RESOLVES = []


def sockets_of(path):
    """Every socket of one process log, in the order of creation."""
    live, order, building = {}, [], {}
    RESOLVES.clear()
    with gzip.open(path, "rt", encoding="utf-8", errors="replace") as handle:
        for line in handle:
            if "nsSocketTransport" not in line and "trying address" not in line and "Resolving host" not in line:
                continue
            found = LINE.match(line.rstrip("\n"))
            if not found:
                continue
            stamp, thread, _, text = found.groups()
            hit = RESOLVE.search(text)
            if hit:
                RESOLVES.append((when(stamp), hit.group(1)))
                continue
            hit = READY.search(text)
            if hit:
                if hit.group(1) in live:
                    live[hit.group(1)]["ready"].append((when(stamp), int(hit.group(2))))
                continue
            hit = INIT.search(text)
            if hit:
                socket = {"host": hit.group(2), "port": int(hit.group(3)), "init": when(stamp), "start": None, "conn": None, "tls": None, "sent": None, "addr": None, "ready": []}
                live[hit.group(1)] = socket
                order.append(socket)
                continue
            hit = INITIATE.search(text)
            if hit and hit.group(1) in live:
                if live[hit.group(1)]["start"] is None:
                    live[hit.group(1)]["start"] = when(stamp)
                continue
            hit = BUILD.search(text)
            if hit:
                building[thread] = hit.group(1)
                continue
            hit = TRY.search(text)
            if hit:
                pointer = building.get(thread)
                if pointer in live:
                    live[pointer]["addr"] = hit.group(1)
                continue
            hit = STATUS.search(text)
            if hit and hit.group(1) in live:
                socket = live[hit.group(1)]
                if hit.group(2) == "4b0004" and socket["conn"] is None:
                    socket["conn"] = when(stamp)
                if hit.group(2) == "4b0005" and socket["sent"] is None:
                    socket["sent"] = when(stamp)
                if hit.group(2) == "4b000d" and socket["tls"] is None:
                    socket["tls"] = when(stamp)
    return order


def reading(folder, label, port):
    """The sockets of the process that opened the site."""
    for path in sorted(glob.glob(os.path.join(folder, "moz", label + ".*main*.gz")), key=os.path.getsize, reverse=True):
        sockets = sockets_of(path)
        if any(s["port"] == port for s in sockets):
            return sockets
    return []


def summary(sockets, port):
    site = [s for s in sockets if s["port"] == port]
    if not site:
        return None
    zero = site[0]["start"] or site[0]["init"]
    doh = [s for s in sockets if s["host"].startswith("doh.")]
    others = [s for s in sockets if s["port"] != port and s["start"] is not None and s["conn"] is not None]
    before = [s for s in others if s["conn"] <= site[0]["init"]]
    cost = max([s["conn"] - s["start"] for s in before], default=0.0)
    doh_before = [s["conn"] - s["start"] for s in before if s["host"].startswith("doh.")]
    rows = [("6" if s["addr"] and ":" in s["addr"] else "4" if s["addr"] else "?", round((s["start"] or s["init"]) - zero, 1),
             None if s["conn"] is None else round(s["conn"] - (s["start"] or s["init"]), 1)) for s in site]
    done = [None if s["sent"] is None else round(s["sent"] - zero, 1) for s in site]
    first = site[0]
    low, high = first["conn"], first["sent"]
    mid = []
    if low is not None and high is not None:
        mid += [(t, "ready%d" % f) for t, f in first["ready"] if low <= t <= high]
        mid += [(s["init"], "socket " + s["host"]) for s in sockets if s is not first and low <= s["init"] <= high]
        mid += [(t, "resolve " + h) for t, h in RESOLVES if low <= t <= high]
    mid = [(round(t - zero, 1), k) for t, k in sorted(mid)][:14]
    return {"zero": round(zero, 1), "mid": mid, "done": done, "cost": round(cost, 1), "doh_before": len(doh_before), "doh_max_before": round(max(doh_before, default=0.0), 1), "doh": len(doh), "before": len(before), "site": rows,
            "gap": round(rows[1][1] - rows[0][1], 1) if len(rows) > 1 else None}
