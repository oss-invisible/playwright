"""The two knobs of the FakeDoh used by `test_doh_under_stress_e2e.py`: a latency on every answer and a first query that
is refused. Tested with plain Python clients, on HTTP/1.1 and on h2, like `test_the_fake_doh_answers.py`.

* `delay_s` / `delay_names`: each answer is held that long after its QUERY arrived (not only the connection set-up), and
  over h2 the answers of one connection are held independently, so the A and the AAAA of one lookup both come back after
  the delay, not one after the other (the second after twice the delay would turn a 2 s latency into a 4 s one);
* `fail_first`: the first query of each type for a name is refused as `close` (no answer: an h2 stream reset or a closed
  HTTP/1.1 connection), `http503` or `servfail`; every later one is served; the other names are untouched;
* `cancelled`: over h2 an answer that the client gives up while it is held (it resets the stream, or closes the connection) is recorded as `CANCELLED` and is no answer; an answer the client waits for is recorded as answered
  and is not cancelled;
* the order of what the h2 server does in a turn: what the client already sent is read and treated first (a reset of a held stream included), and only then is a due answer sent, so a reset that waited on the socket while the serving thread was
  kept off the CPU past the due time of the answer is recorded as a reset and the answer is not sent (`h2_turn_hook` stops the thread at that point);
* `server_closed`: a held answer that the SERVER's own closing of the connection (`drop`, `close`) ends is recorded as `SERVER_CLOSED`, apart from `cancelled`, which is only what the client did.
"""
from __future__ import annotations

import select
import ssl
import threading
import time
from types import SimpleNamespace

import pytest

import _doh_servers as ds
from _recorded_sleeps import recorded_sleeps
from _doh_servers import CANCELLED, SERVER_CLOSED, DOH_HOST, DOH_PATH, FakeDoh, QTYPE_A, QTYPE_AAAA, encode_query
from _waits import wait_until
from test_the_fake_doh_answers import NAMES, _h1_request, _tls, read_response

pytestmark = pytest.mark.unit

DELAY = 0.6


# ------------------------------------------------------------------------------------------------- clients
def _h1_post(tls, name, qtype=QTYPE_A):
    started = time.monotonic()
    status, _headers, body = _h1_request(tls, "POST", DOH_PATH, encode_query(name, qtype), "application/dns-message")
    return status, body, time.monotonic() - started


def _h2_exchange(doh, messages):
    """Send every message as its own POST stream at once on one h2 connection. Returns one entry per message, in order:
    ``("reset", seconds)`` or ``(status, body, seconds)``, seconds counted from the moment all streams were sent."""
    h2_config = pytest.importorskip("h2.config")
    h2_connection = pytest.importorskip("h2.connection")
    h2_events = pytest.importorskip("h2.events")
    tls = _tls(("127.0.0.1", doh.port), alpn=["h2", "http/1.1"])
    assert tls.selected_alpn_protocol() == "h2"
    conn = h2_connection.H2Connection(config=h2_config.H2Configuration(client_side=True, header_encoding="utf-8"))
    conn.initiate_connection()
    ids = []
    for message in messages:
        stream_id = conn.get_next_available_stream_id()
        conn.send_headers(stream_id, [(":method", "POST"), (":scheme", "https"), (":authority", DOH_HOST),
                                      (":path", DOH_PATH), ("accept", "application/dns-message"),
                                      ("content-type", "application/dns-message"),
                                      ("content-length", str(len(message)))])
        conn.send_data(stream_id, message, end_stream=True)
        ids.append(stream_id)
    tls.sendall(conn.data_to_send())
    started = time.monotonic()
    status, body, done = {}, {i: b"" for i in ids}, {}
    tls.settimeout(10)
    try:
        while len(done) < len(ids):
            data = tls.recv(65536)
            assert data, "the server closed the connection"
            for event in conn.receive_data(data):
                if isinstance(event, h2_events.ResponseReceived):
                    status[event.stream_id] = dict(event.headers)[":status"]
                elif isinstance(event, h2_events.DataReceived):
                    body[event.stream_id] += event.data
                    conn.acknowledge_received_data(event.flow_controlled_length, event.stream_id)
                elif isinstance(event, h2_events.StreamEnded):
                    done[event.stream_id] = ("answer", time.monotonic() - started)
                elif isinstance(event, h2_events.StreamReset):
                    done[event.stream_id] = ("reset", time.monotonic() - started)
            tls.sendall(conn.data_to_send())
    finally:
        tls.close()
    out = []
    for i in ids:
        kind, seconds = done[i]
        out.append(("reset", seconds) if kind == "reset" else (status[i], body[i], seconds))
    return out


# ----------------------------------------------------------------------------------------------- the defaults
def test_the_defaults_change_nothing(monkeypatch):
    slept = recorded_sleeps(monkeypatch, ds)
    with FakeDoh(NAMES, h2=False) as doh:
        assert (doh.delay_s, doh.delay_names, doh.fail_first) == (0.0, {}, {})
        tls = _tls(("127.0.0.1", doh.port), alpn=["http/1.1"])
        try:
            status, body, took = _h1_post(tls, "page-a.test")
        finally:
            tls.close()
        assert status == 200 and read_response(body)[4] and slept == [], slept
        (answer,) = doh.answers
        assert (answer.name, answer.qtype, answer.via, answer.outcome) == ("page-a.test", QTYPE_A, "direct", "answered")
        assert answer.delay < DELAY


# ----------------------------------------------------------------------------------------------------- latency
def test_every_answer_over_http1_is_held_for_the_delay(monkeypatch):
    slept = recorded_sleeps(monkeypatch, ds)
    with FakeDoh(NAMES, h2=False, delay_s=DELAY) as doh:
        tls = _tls(("127.0.0.1", doh.port), alpn=["http/1.1"])
        try:
            first = _h1_post(tls, "page-a.test")
            second = _h1_post(tls, "other.test", QTYPE_AAAA)
        finally:
            tls.close()
        for status, body, took in (first, second):
            assert status == 200 and DELAY - 0.05 <= took, took
        assert slept == [DELAY, DELAY], "each answer is held once, for the delay: %r" % slept
        assert read_response(first[1])[4], "the answer is the normal one, only late"
        assert [round(a.delay, 1) for a in doh.answers] == [round(DELAY, 1)] * 2
        assert all(a.delay >= DELAY - 0.05 for a in doh.answers)


def test_every_answer_over_h2_is_held_for_the_delay_and_the_a_and_the_aaaa_wait_together(monkeypatch):
    # The server's clock stands still and moves once, by the delay, when it has read both queries: two answers held at the same time leave together,
    # and one held after the other (a sleep between the reads, or a due time counted from the previous one) never leaves and the client's own guard ends it.
    now = [0.0]
    monkeypatch.setattr(ds, "time", SimpleNamespace(perf_counter=lambda: now[0], monotonic=time.monotonic, sleep=time.sleep, time=time.time))
    with FakeDoh(NAMES, delay_s=DELAY) as doh:
        answer, asked = doh._answer, []

        def read(*args):
            reply = answer(*args)
            asked.append(reply)
            if len(asked) == 2:
                now[0] = DELAY
            return reply

        monkeypatch.setattr(doh, "_answer", read)
        a, aaaa = _h2_exchange(doh, [encode_query("page-a.test", QTYPE_A), encode_query("page-a.test", QTYPE_AAAA)])
    for status, _body, _took in (a, aaaa):
        assert status == "200"
    assert [x.delay for x in doh.answers] == [DELAY, DELAY]
    assert read_response(a[1])[4] and not read_response(aaaa[1])[4]
    assert {x.qtype for x in doh.answers_for("page-a.test")} == {QTYPE_A, QTYPE_AAAA}


def test_the_delay_of_a_name_only_holds_that_name_and_the_names_under_it():
    with FakeDoh(NAMES, delay_names={"page-a.test": DELAY}) as doh:
        slow, fast, below = _h2_exchange(doh, [encode_query("page-a.test"), encode_query("other.test"),
                                               encode_query("_80._https.page-a.test", QTYPE_A)])
    assert slow[2] >= DELAY - 0.05 and below[2] >= DELAY - 0.05
    assert fast[0] == "200" and fast[2] < DELAY, "an unrelated name is not held: %.2f s" % fast[2]


def test_the_delay_can_be_changed_while_the_server_runs():
    with FakeDoh(NAMES, h2=False) as doh:
        tls = _tls(("127.0.0.1", doh.port), alpn=["http/1.1"])
        try:
            assert _h1_post(tls, "page-a.test")[2] < DELAY
            doh.delay_s = DELAY
            assert _h1_post(tls, "page-a.test")[2] >= DELAY - 0.05
        finally:
            tls.close()


# ------------------------------------------------------------------------------------------------ first refused
def test_an_unknown_failure_kind_is_refused_at_construction():
    with pytest.raises(ValueError):
        FakeDoh(NAMES, fail_first={"page-a.test": "explode"})


def test_http503_once_over_http1_then_the_name_is_served_and_other_names_never_fail():
    with FakeDoh(NAMES, h2=False, fail_first={"page-a.test": "http503"}) as doh:
        tls = _tls(("127.0.0.1", doh.port), alpn=["http/1.1"])
        try:
            assert _h1_post(tls, "other.test")[0] == 200
            assert _h1_post(tls, "page-a.test")[0] == 503, "the first query of the name is refused"
            assert _h1_post(tls, "page-a.test")[0] == 200, "the second one is served"
            assert _h1_post(tls, "page-a.test")[0] == 200
        finally:
            tls.close()
        assert [a.outcome for a in doh.answers_for("page-a.test")] == ["http503", "answered", "answered"]
        assert len(doh.queries_for("page-a.test")) == 3, "a refused query is still a query"


def test_servfail_once_is_a_dns_answer_with_rcode_2():
    with FakeDoh(NAMES, h2=False, fail_first={"page-a.test": "servfail"}) as doh:
        tls = _tls(("127.0.0.1", doh.port), alpn=["http/1.1"])
        try:
            status, body, _took = _h1_post(tls, "page-a.test")
            _i, _f, rcode, name, answers = read_response(body)
            assert (status, rcode, name, answers) == (200, ds.RCODE_SERVFAIL, "page-a.test", [])
            assert read_response(_h1_post(tls, "page-a.test")[1])[4], "the second one has its address"
        finally:
            tls.close()


def test_close_once_over_http1_ends_the_connection_without_an_answer():
    with FakeDoh(NAMES, h2=False, fail_first={"page-a.test": "close"}) as doh:
        tls = _tls(("127.0.0.1", doh.port), alpn=["http/1.1"])
        try:
            with pytest.raises((AssertionError, OSError, ssl.SSLError)):
                _h1_post(tls, "page-a.test")
        finally:
            tls.close()
        tls = _tls(("127.0.0.1", doh.port), alpn=["http/1.1"])
        try:
            assert _h1_post(tls, "page-a.test")[0] == 200
        finally:
            tls.close()
        assert [a.outcome for a in doh.answers_for("page-a.test")] == ["close", "answered"]


def test_close_once_over_h2_resets_the_stream_and_keeps_the_connection():
    with FakeDoh(NAMES, fail_first={"page-a.test": "close"}) as doh:
        first, = _h2_exchange(doh, [encode_query("page-a.test")])
        second, = _h2_exchange(doh, [encode_query("page-a.test")])
    assert first[0] == "reset" and second[0] == "200"
    assert [a.outcome for a in doh.answers_for("page-a.test")] == ["close", "answered"]


def test_the_first_query_of_each_type_is_refused_so_a_whole_first_lookup_fails():
    """A and AAAA of the first lookup both fail, whichever arrives first; the second lookup is served in full."""
    with FakeDoh(NAMES, fail_first={"page-a.test": "http503"}) as doh:
        first = _h2_exchange(doh, [encode_query("page-a.test", QTYPE_A), encode_query("page-a.test", QTYPE_AAAA)])
        second = _h2_exchange(doh, [encode_query("page-a.test", QTYPE_A), encode_query("page-a.test", QTYPE_AAAA)])
    assert [r[0] for r in first] == ["503", "503"]
    assert [r[0] for r in second] == ["200", "200"]


def test_a_refusal_can_be_slow_too():
    with FakeDoh(NAMES, delay_s=DELAY, fail_first={"page-a.test": "http503"}) as doh:
        (refused,) = _h2_exchange(doh, [encode_query("page-a.test")])
    assert refused[0] == "503" and refused[2] >= DELAY - 0.05
    assert doh.answers_for("page-a.test")[0].delay >= DELAY - 0.05


def test_a_gateway_hands_the_knobs_over_with_the_connection():
    """Through a DohGateway the FakeDoh is the same object: the delay holds on the tunnelled road too."""
    from _doh_servers import DohGateway
    from test_the_fake_doh_answers import _socks_connect
    with FakeDoh(NAMES, h2=False, delay_s=DELAY) as doh, DohGateway("gw1", doh) as gw:
        s, code = _socks_connect(gw.port, ds.DOH_BOOTSTRAP, 443)
        assert code == 0
        context = ssl.create_default_context()
        context.minimum_version = ssl.TLSVersion.TLSv1_2
        context.check_hostname = False
        context.verify_mode = ssl.CERT_NONE
        context.set_alpn_protocols(["http/1.1"])
        tls = context.wrap_socket(s, server_hostname=DOH_HOST)
        try:
            status, _body, took = _h1_post(tls, "page-a.test")
        finally:
            tls.close()
        assert status == 200 and took >= DELAY - 0.05
        assert doh.answers[0].via == "gw1"



# ------------------------------------------------------------------------------------------------ latency of a type, and when an answer was sent
def test_a_type_delay_and_the_log_of_the_sent_answers_are_empty_by_default_and_change_nothing(monkeypatch):
    slept = recorded_sleeps(monkeypatch, ds)
    with FakeDoh(NAMES, h2=False) as doh:
        assert doh.delay_types == {} and doh.sent == [] and doh.sent_at("page-a.test", QTYPE_A) is None
        before = time.perf_counter()
        tls = _tls(("127.0.0.1", doh.port), alpn=["http/1.1"])
        try:
            status, body, took = _h1_post(tls, "page-a.test")
        finally:
            tls.close()
        after = time.perf_counter()
        assert status == 200 and read_response(body)[4] and slept == [], slept
        (name, qtype, outcome, at), = doh.sent
        assert (name, qtype, outcome) == ("page-a.test", QTYPE_A, "answered") and before <= at <= after, "the time is the perf_counter of the moment the answer was sent"
        assert doh.sent_at("PAGE-A.test.", QTYPE_A) == at, "the name is read as the server reads it"
        assert doh.sent_at("page-a.test", QTYPE_AAAA) is None and doh.sent_at("other.test", QTYPE_A) is None
        assert [round(a.delay, 1) for a in doh.answers] == [0.0], "what answers keeps is unchanged: the seconds the answer waited"


def test_the_delay_of_a_type_holds_every_answer_of_that_type_and_no_other_and_says_when_each_was_sent():
    with FakeDoh(NAMES, delay_types={QTYPE_AAAA: DELAY}) as doh:
        a, aaaa = _h2_exchange(doh, [encode_query("page-a.test", QTYPE_A), encode_query("page-a.test", QTYPE_AAAA)])
        sent_a, sent_aaaa = doh.sent_at("page-a.test", QTYPE_A), doh.sent_at("page-a.test", QTYPE_AAAA)
    assert a[0] == "200" and a[2] < DELAY, "the type that is not delayed is answered at once: %.2f s" % a[2]
    assert aaaa[0] == "200" and aaaa[2] >= DELAY - 0.05, "the delayed type waits: %.2f s" % aaaa[2]
    assert sent_aaaa - sent_a >= DELAY - 0.1, "the log says the AAAA was sent a delay after the A of the same lookup: %.2f s" % (sent_aaaa - sent_a)


def test_the_delay_of_a_type_replaces_the_delay_of_the_name_for_that_type_only():
    with FakeDoh(NAMES, delay_names={"page-a.test": DELAY}, delay_types={QTYPE_AAAA: 0.0}) as doh:
        a, aaaa = _h2_exchange(doh, [encode_query("page-a.test", QTYPE_A), encode_query("page-a.test", QTYPE_AAAA)])
    assert a[2] >= DELAY - 0.05, "a type with no delay of its own keeps the delay of its name: %.2f s" % a[2]
    assert aaaa[2] < DELAY, "the delay of the type replaces the delay of the name: %.2f s" % aaaa[2]


def test_the_delay_of_a_type_can_be_changed_while_the_server_runs():
    with FakeDoh(NAMES, h2=False) as doh:
        tls = _tls(("127.0.0.1", doh.port), alpn=["http/1.1"])
        try:
            assert _h1_post(tls, "page-a.test", QTYPE_A)[2] < DELAY
            doh.delay_types[QTYPE_A] = DELAY
            assert _h1_post(tls, "page-a.test", QTYPE_A)[2] >= DELAY - 0.05
            doh.delay_types.clear()
            assert _h1_post(tls, "page-a.test", QTYPE_A)[2] < DELAY
        finally:
            tls.close()


def test_a_refusal_is_in_the_log_but_is_no_answer_for_sent_at():
    with FakeDoh(NAMES, h2=False, fail_first={"page-a.test": "servfail"}) as doh:
        tls = _tls(("127.0.0.1", doh.port), alpn=["http/1.1"])
        try:
            _h1_post(tls, "page-a.test")
            assert [(n, t, o) for n, t, o, _at in doh.sent] == [("page-a.test", QTYPE_A, "servfail")]
            assert doh.sent_at("page-a.test", QTYPE_A) is None, "a refused first query is not an answer"
            _h1_post(tls, "page-a.test")
        finally:
            tls.close()
        assert doh.sent_at("page-a.test", QTYPE_A) is not None and [o for _n, _t, o, _at in doh.sent] == ["servfail", "answered"]


# ------------------------------------------------------------------------------------------------ an answer the client gives up
#: The longest this file waits for the server to log what it saw: an anti-block guard, never an outcome.
GUARD_S = 30
#: An answer held for much longer than the test runs: whatever the server logs for it is what the client did, never the end of the hold.
LONG_DELAY = 60.0


def _h2_open_streams(doh, messages):
    """An h2 connection to ``doh`` with one POST stream sent per message, all on that one connection: ``(tls, conn, [stream_id, ...])``."""
    h2_config = pytest.importorskip("h2.config")
    h2_connection = pytest.importorskip("h2.connection")
    tls = _tls(("127.0.0.1", doh.port), alpn=["h2", "http/1.1"])
    assert tls.selected_alpn_protocol() == "h2"
    conn = h2_connection.H2Connection(config=h2_config.H2Configuration(client_side=True, header_encoding="utf-8"))
    conn.initiate_connection()
    ids = []
    for message in messages:
        stream_id = conn.get_next_available_stream_id()
        conn.send_headers(stream_id, [(":method", "POST"), (":scheme", "https"), (":authority", DOH_HOST), (":path", DOH_PATH), ("accept", "application/dns-message"),
                                      ("content-type", "application/dns-message"), ("content-length", str(len(message)))])
        conn.send_data(stream_id, message, end_stream=True)
        ids.append(stream_id)
    tls.sendall(conn.data_to_send())
    return tls, conn, ids


def _h2_open(doh, message):
    """An h2 connection to ``doh`` with one POST stream sent: ``(tls, conn, stream_id)``."""
    tls, conn, (stream_id,) = _h2_open_streams(doh, [message])
    return tls, conn, stream_id


def _h2_read_status(tls, conn, stream_id):
    """Read the open connection until the stream ``stream_id`` ends: ``":status"`` of its response, or ``"reset"`` when the server reset it."""
    h2_events = pytest.importorskip("h2.events")
    status = None
    tls.settimeout(GUARD_S)
    while True:
        data = tls.recv(65536)
        assert data, "the server closed the connection"
        for event in conn.receive_data(data):
            if isinstance(event, h2_events.ResponseReceived) and event.stream_id == stream_id:
                status = dict(event.headers)[":status"]
            elif isinstance(event, h2_events.DataReceived):
                conn.acknowledge_received_data(event.flow_controlled_length, event.stream_id)
            elif isinstance(event, h2_events.StreamEnded) and event.stream_id == stream_id:
                return status
            elif isinstance(event, h2_events.StreamReset) and event.stream_id == stream_id:
                return "reset"
        tls.sendall(conn.data_to_send())


def _logged(doh, name):
    return wait_until(lambda: doh.cancelled_for(name, QTYPE_A), GUARD_S, lambda: time.sleep(0.01))


def test_a_client_that_resets_a_held_stream_is_recorded_as_reset_and_nothing_was_answered():
    with FakeDoh(NAMES, delay_s=LONG_DELAY) as doh:
        tls, conn, stream_id = _h2_open(doh, encode_query("page-a.test", QTYPE_A))
        try:
            conn.reset_stream(stream_id)
            tls.sendall(conn.data_to_send())
            assert _logged(doh, "page-a.test"), "the server never recorded that the client reset the stream"
        finally:
            tls.close()
        cancelled = doh.cancelled_for("page-a.test", QTYPE_A)
        assert [(a.name, a.qtype, a.outcome) for a in cancelled] == [("page-a.test", QTYPE_A, CANCELLED)]
        assert doh.answers_for("page-a.test") == [] and doh.sent_at("page-a.test", QTYPE_A) is None
        assert len(doh.queries_for("page-a.test", QTYPE_A)) == 1


def test_a_client_that_closes_the_connection_with_an_answer_held_is_recorded_as_reset():
    with FakeDoh(NAMES, delay_s=LONG_DELAY) as doh:
        tls, _conn, _stream_id = _h2_open(doh, encode_query("page-a.test", QTYPE_A))
        assert wait_until(lambda: doh.queries_for("page-a.test", QTYPE_A), GUARD_S, lambda: time.sleep(0.01)), "the server never received the question"
        tls.close()
        assert _logged(doh, "page-a.test"), "the server never recorded that the client closed the connection"
        assert doh.answers_for("page-a.test") == []


def test_a_client_that_waits_for_the_answer_is_recorded_as_answered_and_not_reset():
    with FakeDoh(NAMES, delay_s=0.05) as doh:
        (status, _body, _took), = _h2_exchange(doh, [encode_query("page-a.test", QTYPE_A)])
        assert status == "200"
        assert [a.outcome for a in doh.answers_for("page-a.test", QTYPE_A)] == ["answered"]
        assert doh.cancelled_for("page-a.test") == []


def test_only_the_stream_the_client_reset_is_recorded_as_reset():
    """Two held streams on ONE connection, the A and the AAAA of a lookup: the reset of the A leaves the AAAA held on that connection, and it is answered at the end of its hold."""
    with FakeDoh(NAMES, delay_names={"page-a.test": 0.05}) as doh:
        doh.delay_types[QTYPE_A] = LONG_DELAY
        tls, conn, (a_stream, aaaa_stream) = _h2_open_streams(doh, [encode_query("page-a.test", QTYPE_A), encode_query("page-a.test", QTYPE_AAAA)])
        try:
            conn.reset_stream(a_stream)
            tls.sendall(conn.data_to_send())
            assert _logged(doh, "page-a.test"), "the server never recorded that the client reset the stream"
            assert _h2_read_status(tls, conn, aaaa_stream) == "200", "the AAAA is answered on the connection that carried the reset"
        finally:
            tls.close()
        assert [a.qtype for a in doh.cancelled_for("page-a.test")] == [QTYPE_A]
        assert [a.qtype for a in doh.answers_for("page-a.test")] == [QTYPE_AAAA]
        assert {conn_protocol for _via, conn_protocol in doh.connections} == {"h2"} and len(doh.connections) == 1, "one connection carried both streams"


def test_a_reset_that_was_already_on_the_socket_when_the_answer_fell_due_is_read_before_the_answer_is_sent():
    """The serving thread is stopped at the start of a turn, the answer falls due while it is stopped, and the client's reset is on the socket
    unread: the reset is read first, so the answer is not sent and is recorded as given up. The old order sent the due answer before reading, and
    recorded as ``answered`` a stream the client had already reset (a red that came from the load of the machine, not from the browser)."""
    delay = 0.01
    parked, reset_sent = threading.Event(), threading.Event()
    state = {}

    def hook(tls):
        if "deadline" in state or not doh.queries_for("page-a.test", QTYPE_A):
            return
        state["deadline"] = time.perf_counter() + delay       # the query was received before this turn: its answer is due by then
        parked.set()
        reset_sent.wait(GUARD_S)                                  # a failure of any of these three waits shows in the assertions of the test, never here (this is the serving thread)
        select.select([tls], [], [], GUARD_S)                     # until the reset is on the socket, unread
        wait_until(lambda: time.perf_counter() >= state["deadline"], GUARD_S, lambda: time.sleep(0.001))   # until the answer is due

    with FakeDoh(NAMES, delay_s=delay) as doh:
        doh.h2_turn_hook = hook
        tls, conn, stream_id = _h2_open(doh, encode_query("page-a.test", QTYPE_A))
        try:
            assert parked.wait(GUARD_S), "the serving thread never reached the turn after the query"
            conn.reset_stream(stream_id)
            tls.sendall(conn.data_to_send())
            reset_sent.set()
            assert wait_until(lambda: doh.cancelled_for("page-a.test", QTYPE_A) or doh.answers_for("page-a.test", QTYPE_A), GUARD_S, lambda: time.sleep(0.01))
        finally:
            reset_sent.set()
            tls.close()
        assert [(a.name, a.qtype, a.outcome) for a in doh.cancelled_for("page-a.test", QTYPE_A)] == [("page-a.test", QTYPE_A, CANCELLED)]
        assert doh.answers_for("page-a.test") == [] and doh.sent_at("page-a.test", QTYPE_A) is None, "an answer for a stream the client had reset was recorded as sent"


def test_a_connection_the_server_drops_with_an_answer_held_is_recorded_as_closed_by_the_server_and_not_as_reset_by_the_client():
    with FakeDoh(NAMES, delay_s=LONG_DELAY) as doh:
        tls, _conn, _stream_id = _h2_open(doh, encode_query("page-a.test", QTYPE_A))
        try:
            assert wait_until(lambda: doh.queries_for("page-a.test", QTYPE_A), GUARD_S, lambda: time.sleep(0.01)), "the server never received the question"
            assert doh.drop() == 1
            assert wait_until(lambda: doh.closed_by_server_for("page-a.test", QTYPE_A), GUARD_S, lambda: time.sleep(0.01)), "the server never recorded that it closed the connection"
        finally:
            tls.close()
        assert [(a.name, a.qtype, a.outcome) for a in doh.closed_by_server_for("page-a.test")] == [("page-a.test", QTYPE_A, SERVER_CLOSED)]
        assert doh.cancelled_for("page-a.test") == [] and doh.cancelled == [], "the client gave nothing up: the server ended the connection"
        assert doh.answers_for("page-a.test") == [] and doh.sent_at("page-a.test", QTYPE_A) is None


def test_closing_the_server_with_an_answer_held_is_recorded_as_closed_by_the_server_too():
    doh = FakeDoh(NAMES, delay_s=LONG_DELAY)
    tls, _conn, _stream_id = _h2_open(doh, encode_query("page-a.test", QTYPE_A))
    try:
        assert wait_until(lambda: doh.queries_for("page-a.test", QTYPE_A), GUARD_S, lambda: time.sleep(0.01)), "the server never received the question"
    finally:
        doh.close()
        tls.close()
    assert wait_until(lambda: doh.closed_by_server_for("page-a.test", QTYPE_A), GUARD_S, lambda: time.sleep(0.01)), "the server never recorded that it closed the connection"
    assert doh.cancelled_for("page-a.test") == [] and doh.cancelled == []
