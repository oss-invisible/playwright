"""The telemetry of the browser goes out from ``--backgroundtask pingsender``, a process with a profile of its own: on a Windows runner the CA
of the DoH of the lab goes in the store of the machine, so that process trusts the FakeDoh as it trusts a real provider, and its CONNECT by
name is a problem again."""
from __future__ import annotations

from types import SimpleNamespace
from unittest import mock

import pytest

import _doh_servers
import _lab_pki
from invisible_playwright._juggler.server import BrowserTypeDispatcher

pytestmark = pytest.mark.unit

RUNNER = SimpleNamespace(name="nt", environ={"GITHUB_ACTIONS": "true"})


@pytest.fixture
def commands(monkeypatch):
    run, atexit_calls = [], []
    monkeypatch.setattr(_lab_pki, "_IN_THE_MACHINE_STORE", set())
    monkeypatch.setattr(_lab_pki, "subprocess", SimpleNamespace(run=lambda argv, **kw: run.append(argv)))
    monkeypatch.setattr(_lab_pki, "atexit", SimpleNamespace(register=lambda function, argv, **kw: atexit_calls.append(argv)))
    return SimpleNamespace(run=run, atexit=atexit_calls)


def test_a_windows_runner_adds_the_ca_to_the_root_store_of_the_machine_once_and_takes_it_out(tmp_path, monkeypatch, commands):
    ca = _lab_pki.LabCa(tmp_path)
    monkeypatch.setattr(_lab_pki, "os", RUNNER)
    assert not _lab_pki.in_the_machine_store()
    _lab_pki.trust_in_the_machine_store(ca)
    _lab_pki.trust_in_the_machine_store(ca)
    assert commands.run == [["certutil", "-addstore", "-f", "Root", str(ca.ca_pem)]]
    assert len(commands.atexit) == 1 and commands.atexit[0][:3] == ["certutil", "-delstore", "Root"], commands.atexit
    assert len(commands.atexit[0][3]) == 40 and _lab_pki.in_the_machine_store()


@pytest.mark.parametrize("name, environ", [("nt", {}), ("posix", {"GITHUB_ACTIONS": "true"})])
def test_a_pc_of_a_person_and_a_linux_runner_get_no_root(tmp_path, monkeypatch, commands, name, environ):
    ca = _lab_pki.LabCa(tmp_path)
    monkeypatch.setattr(_lab_pki, "os", SimpleNamespace(name=name, environ=environ))
    _lab_pki.trust_in_the_machine_store(ca)
    assert commands.run == [] and not _lab_pki.in_the_machine_store()


def test_every_launch_behind_a_proxy_gives_the_ca_to_the_machine_and_a_launch_with_no_proxy_does_not(tmp_path, monkeypatch):
    ca = _lab_pki.LabCa(tmp_path)
    given = []
    monkeypatch.setattr(_lab_pki, "trust_in_the_machine_store", given.append)
    proxy = {"server": "socks5://127.0.0.1:1"}
    with mock.patch.object(BrowserTypeDispatcher, "op_launch", lambda self, params: None):
        with _lab_pki.trust_on_proxied_launches(lambda: ca):
            BrowserTypeDispatcher.op_launch(None, {})
            assert given == []
            BrowserTypeDispatcher.op_launch(None, {"proxy": proxy, "userDataDir": "mine"})
    assert given == [ca]


def test_with_the_ca_in_the_store_of_the_machine_the_telemetry_name_is_not_excused(monkeypatch):
    double = SimpleNamespace(name="gw")
    doh = SimpleNamespace(unknown_ca=[(0, "gw")])
    asked = (double, doh, 1, _doh_servers.TELEMETRY_HOST, 443)
    monkeypatch.setattr(_lab_pki, "_IN_THE_MACHINE_STORE", set())
    assert _doh_servers.excused_telemetry_connect(*asked)
    monkeypatch.setattr(_lab_pki, "_IN_THE_MACHINE_STORE", {"the CA"})
    assert not _doh_servers.excused_telemetry_connect(*asked)


def test_two_workers_with_the_same_label_never_give_their_ca_the_same_name(tmp_path):
    """The Root store belongs to the machine and each worker has a CA of its own: a trusted root with the issuer's name and another key is a bad
    signature for the engine, an error that ``ignore_https_errors`` does not override, and every DoH lookup of the other workers failed."""
    from cryptography import x509

    names = []
    for worker in ("gw0", "gw1"):
        (tmp_path / worker).mkdir()
        ca = _lab_pki.LabCa(tmp_path / worker, "lab DoH CA")
        leaf, _ = ca.leaf("doh", ["doh.test"], [], None)
        root, issued = (x509.load_pem_x509_certificate(path.read_bytes()) for path in (ca.ca_pem, leaf))
        assert issued.issuer == root.subject
        names.append(root.subject)
    assert names[0] != names[1]
