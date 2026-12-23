"""Hunt (never merged): the popup event-order file in 4 parallel loops until a newPage is lost, plus the parent chain of this process."""
import os
import subprocess
import sys
import threading
import time

sys.path.insert(0, "scripts")
import e2e_memory_guard as guard  # noqa: E402

procs = {p.pid: p for p in guard.list_processes()}
pid, seen = os.getpid(), []
while pid in procs and pid not in seen:
    seen.append(pid)
    p = procs[pid]
    print("CHAIN pid=%d ppid=%d name=%s parent_alive=%s" % (pid, p.ppid, p.name, p.ppid in procs), flush=True)
    pid = p.ppid
print("CHAIN end=%d cycle=%s listed=%s" % (pid, pid in seen, pid in procs), flush=True)

FILE = "tests/test_every_order_of_the_events_of_a_popup_gives_one_page_event.py"
end = time.monotonic() + float(os.environ["SPEND_S"])
lock = threading.Lock()
done, hits = [0], [0]


def loop():
    while time.monotonic() < end and hits[0] < 2:
        r = subprocess.run([sys.executable, "-m", "pytest", FILE, "-p", "no:cacheprovider", "-p", "no:rerunfailures", "-q", "-s", "-rfE"],
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace")
        with lock:
            done[0] += 1
            last = (r.stdout.strip().splitlines() or ["no output"])[-1]
            print("round %d exit %d: %s" % (done[0], r.returncode, last), flush=True)
            if r.returncode != 0:
                hits[0] += 1
                print(r.stdout[-60000:], flush=True)
                if done[0] == 1 and "passed" not in r.stdout:
                    os._exit(2)


workers = [threading.Thread(target=loop) for _ in range(4)]
for w in workers:
    w.start()
for w in workers:
    w.join()
print("HUNT-SUMMARY rounds=%d red_rounds=%d" % (done[0], hits[0]), flush=True)
