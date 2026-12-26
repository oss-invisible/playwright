"""PROBE, never merged: the per-thread times of threads_win, read from /proc (utime + stime, seconds)."""
import os

HZ = os.sysconf("SC_CLK_TCK")


class Threads:
    def __init__(self):
        self.known = {}  # tid -> [None, pid, name, created, base, last]

    def read(self, pids):
        for pid in pids:
            try:
                tids = os.listdir("/proc/%d/task" % pid)
            except OSError:
                continue
            for tid in map(int, tids):
                try:
                    with open("/proc/%d/task/%d/stat" % (pid, tid), "rb") as fh:
                        stat = fh.read()
                except OSError:
                    continue
                name = stat[stat.find(b"(") + 1:stat.rfind(b")")].decode("utf-8", "replace")
                rest = stat[stat.rfind(b")") + 2:].split()
                seconds = (int(rest[11]) + int(rest[12])) / HZ
                one = self.known.get(tid)
                if one is None:
                    self.known[tid] = [None, pid, name, int(rest[19]) / HZ, 0.0, seconds]
                else:
                    one[5] = seconds

    def start(self, pids):
        """A window begins: what has been spent until now does not count."""
        self.read(pids)
        for one in self.known.values():
            one[4] = one[5]

    def totals(self, kind_of_pid):
        """{"kind|name": [seconds, threads]} of the window."""
        first = {}
        for one in self.known.values():
            if one[1] not in first or one[3] < first[one[1]]:
                first[one[1]] = one[3]
        out = {}
        for one in self.known.values():
            name = "".join(c for c in one[2] if not c.isdigit()).strip(" #-_")
            if not name:
                name = "(main)" if one[3] == first[one[1]] else "(unnamed)"
            got = out.setdefault("%s|%s" % (kind_of_pid.get(one[1], "?"), name), [0.0, 0])
            got[0] += one[5] - one[4]
            got[1] += 1
        return {k: [round(v[0], 3), v[1]] for k, v in out.items() if v[0] >= 0.05}

    def close(self):
        self.known = {}
