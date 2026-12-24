"""The test of a failed Marionette connection dials a port "nobody listens on". A port that was bound and released is not such a port: run
51208037333 found another process listening on it, and the diagnosis named its owner where the test expects nobody. Here the neighbour is
made to arrive every time, right before the dial."""
import socket
import sys
import threading

import _install_lab as lab
import pytest
import test_the_marionette_helpers as helpers
import webfont_probe
from _servers import LISTEN_QUEUE


def test_a_neighbour_that_arrives_right_before_the_dial_cannot_take_the_port(monkeypatch):
    taken, thieves = [], []
    real = webfont_probe._Marionette

    def accept_and_close(listener):
        while True:
            try:
                listener.accept()[0].close()
            except OSError:
                return

    def after_a_neighbour(port, timeout):
        thief = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        thieves.append(thief)
        if sys.platform == "win32":  # the neighbour that asks for the most: on Windows SO_REUSEADDR takes a port that is not held exclusively
            thief.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            thief.bind(("127.0.0.1", port))
            thief.listen(LISTEN_QUEUE)
        except OSError:
            taken.append(False)
        else:
            taken.append(True)
            threading.Thread(target=accept_and_close, args=(thief,), daemon=True).start()
        return real(port, timeout=timeout)

    monkeypatch.setattr(webfont_probe, "_Marionette", after_a_neighbour)
    try:
        helpers.test_a_failed_connection_says_what_the_engine_says_about_its_marionette()
    finally:
        for thief in thieves:
            thief.close()
    assert taken == [False], "the neighbour took the port the test believes free: %s" % taken


def test_an_address_a_neighbour_listens_on_is_not_taken_for_one_nobody_listens_on():
    """The download lab sent the names to 127.0.0.2 and called it unreachable: on a runner a process listened there, on 443."""
    with socket.socket() as neighbour:
        neighbour.bind(("127.0.0.2", 0))
        neighbour.listen(LISTEN_QUEUE)
        port = neighbour.getsockname()[1]
        with lab.nobody_listens(port, ("127.0.0.2", "127.0.0.3")) as address:
            assert address == "127.0.0.3"
            with pytest.raises(ConnectionRefusedError), socket.create_connection((address, port), timeout=30):
                pass
            with socket.socket() as later:      # the address stays the test's: a neighbour that asks for the most does not get it
                later.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                with pytest.raises(OSError):
                    later.bind((address, port))
                    later.listen(LISTEN_QUEUE)
        with pytest.raises(AssertionError, match="127.0.0.2"), lab.nobody_listens(port, ("127.0.0.2",)):
            pass


def test_a_neighbour_on_every_address_leaves_no_address_nobody_listens_on():
    with socket.socket() as neighbour:
        neighbour.bind(("0.0.0.0", 0))
        neighbour.listen(LISTEN_QUEUE)
        port = neighbour.getsockname()[1]
        with pytest.raises(AssertionError, match="127.0.0.2"), lab.nobody_listens(port, ("127.0.0.2", "127.0.0.3")):
            pass
