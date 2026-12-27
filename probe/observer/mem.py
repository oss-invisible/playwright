"""Who holds the memory of the Linux runner while the arms run: every ten seconds, resident plus swapped MiB of the processes of each
arm (env PROBE_ARM, which the browser of an arm inherits), and the largest processes."""

import os
import time


def read(pid):
    try:
        with open("/proc/%s/status" % pid) as status:
            fields = dict(line.split(":", 1) for line in status.read().splitlines() if ":" in line)
        with open("/proc/%s/cmdline" % pid, "rb") as cmdline:
            args = [part.decode("utf-8", "replace") for part in cmdline.read().split(b"\0") if part]
        arm = "-"
        try:
            with open("/proc/%s/environ" % pid, "rb") as environ:
                for part in environ.read().split(b"\0"):
                    if part.startswith(b"PROBE_ARM="):
                        arm = part.split(b"=", 1)[1].decode()
        except OSError:
            pass
    except OSError:
        return None

    def mib(name):
        return int(fields.get(name, "0 kB").split()[0]) // 1024

    kind = "content" if "-contentproc" in args else "parent"
    return {"pid": int(pid), "ppid": int(fields.get("PPid", "0")), "name": fields.get("Name", "").strip(), "kind": kind,
            "mib": mib("VmRSS") + mib("VmSwap"), "private": mib("RssAnon"), "shared": mib("RssShmem"), "arm": arm}


def meminfo():
    with open("/proc/meminfo") as info:
        return {line.split(":")[0]: int(line.split()[1]) // 1024 for line in info if ":" in line}


while True:
    found = [p for p in (read(pid) for pid in os.listdir("/proc") if pid.isdigit()) if p]
    by_pid = {p["pid"]: p for p in found}
    # A process that emptied its environment belongs to the arm of its parent.
    for p in found:
        up = p
        while p["arm"] == "-" and up["ppid"] in by_pid:
            up = by_pid[up["ppid"]]
            p["arm"] = up["arm"]
    arms = {}
    for p in found:
        entry = arms.setdefault(p["arm"], [0, 0, 0])
        entry[0] += p["mib"]
        entry[1] += p["private"]
        entry[2] += 1
    info = meminfo()
    print("MEM %s used=%d shmem=%d | %s | top %s" % (
        time.strftime("%H:%M:%S"), info["MemTotal"] - info["MemAvailable"], info.get("Shmem", 0),
        " ".join("%s:all=%d,private=%d,processes=%d" % (arm, v[0], v[1], v[2]) for arm, v in sorted(arms.items(), key=lambda kv: -kv[1][0])[:8]),
        " ".join("%s/%s/%s=%d(private %d, shared %d)" % (p["arm"], p["name"], p["kind"], p["mib"], p["private"], p["shared"])
                 for p in sorted(found, key=lambda p: -p["mib"])[:5])), flush=True)
    time.sleep(10)
