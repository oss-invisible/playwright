"""Hunt: the two tests of the FakeDoh that share one process, repeated until the handshake of the client fails."""
import sys, time, traceback

sys.path.insert(0, "tests")
import _doh_servers
import test_the_fake_doh_waits_for_its_connections_to_end as t

seen = []
_init = _doh_servers.FakeDoh.__init__


def init(self, *a, **k):
    _init(self, *a, **k)
    seen.append(self)
    del seen[:-3]


_doh_servers.FakeDoh.__init__ = init
end = time.monotonic() + float(sys.argv[1])
n = 0
while time.monotonic() < end:
    try:
        t.test_an_open_connection_keeps_the_wait_and_the_deadline_gives_false_with_no_count()
        t.test_the_end_of_the_connection_frees_the_wait()
    except BaseException:
        print("HUNT-FAIL round", n, "at", time.time())
        traceback.print_exc()
        time.sleep(1)
        for d in seen:
            print("HUNT-DOH port", d.port, "tls_failures", d.tls_failures, "connections", d.connections)
        sys.exit(1)
    n += 1
print("HUNT-OK rounds", n)
