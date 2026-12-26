"""The script of ``stop_service_and_wait`` run by the PowerShell of Windows against services that are objects of this file. No service of the machine is touched: the names asked here exist on no
machine, and the function ``Get-Service`` of the fakes stands above the cmdlet of the same name.

These are behaviours of the script for a service with dependents: a dependent on its way to a state is waited for, a refused stop is asked again, and every wait stands under one limit.
On job 160534992576 a dependent of ``WAS`` was on and did not stop for over 60 s; why is not known. The lab asks ``WAS`` to stop only while port 80 is still held once ``W3SVC`` is stopped
(``test_dualstack_lab_names.py``).

The script drives the service controller of Windows (``System.ServiceProcess``): these tests are a file of their own and only the row of Windows lists it.
"""
from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Callable, Dict, List, Sequence

import pytest

import _dualstack_lab as lab

pytestmark = [pytest.mark.unit, pytest.mark.skipif(os.name != "nt", reason="the service controller the script drives is Windows'")]

#: A fake of ``ServiceController``, a class of .NET so that PowerShell wraps what it throws as it does for the real one. ``Status`` is cached until ``Refresh``; ``Stop`` stops the dependents first and
#: throws what .NET throws for a service that takes no request; time passes only inside a wait, which ends a ``StartPending`` state.
FAKE_SERVICES = """
Add-Type -ReferencedAssemblies System.ServiceProcess -TypeDefinition @'
using System;
using System.Collections.Generic;
public class FakeService {
    public static readonly Dictionary<string, FakeService> All = new Dictionary<string, FakeService>();
    public string Name, Real;
    public bool Late, Refuses;
    public FakeService[] DependentServices = new FakeService[0];
    private string seen;
    public string Status { get { if (seen == null) { seen = Real; if (Late) { Late = false; Real = "StartPending"; } } return seen; } }
    public void Refresh() { seen = null; }
    public void Stop() {
        foreach (var one in DependentServices) { one.Refresh(); if (one.Status != "Stopped") { one.Stop(); one.WaitForStatus("Stopped", TimeSpan.FromSeconds(30)); } }
        if (Refuses || Real != "Running") { Console.Out.WriteLine("refused " + Name + " " + Real); throw new InvalidOperationException("Cannot stop " + Name + " service on computer '.'."); }
        Console.Out.WriteLine("stopped " + Name);
        Real = "Stopped";
    }
    public void WaitForStatus(string want, TimeSpan timeout) {
        foreach (var one in All.Values) { if (one.Real == "StartPending") { one.Real = "Running"; } }
        seen = null;
        if (Real == want) { return; }
        int milliseconds = (int)timeout.TotalMilliseconds;
        System.Threading.Thread.Sleep(milliseconds);
        Console.Out.WriteLine("expired " + milliseconds);
        throw new System.ServiceProcess.TimeoutException();
    }
}
'@
function Add-Fake($name, $state, $late, $refuses) { $fake = New-Object FakeService; $fake.Name = $name; $fake.Real = $state; $fake.Late = $late; $fake.Refuses = $refuses; [FakeService]::All[$name] = $fake }
function Get-Service { param([string]$Name) if ([FakeService]::All.ContainsKey($Name)) { [FakeService]::All[$Name] } }
"""

SERVICE = "ipw-fake-was"
LATE = "ipw-fake-netpipe"
IDLE = "ipw-fake-w3svc"


class Fake:
    def __init__(self, name: str, state: str = "Running", late: bool = False, refuses: bool = False, dependents: Sequence[str] = ()) -> None:
        self.name, self.state, self.late, self.refuses, self.dependents = name, state, late, refuses, tuple(dependents)


def _world(monkeypatch: pytest.MonkeyPatch, folder: Path, *fakes: Fake) -> List[str]:
    """``lab.powershell`` runs its script after the fakes; the returned list takes the lines the fakes and the script printed."""
    assert all(fake.name.startswith("ipw-fake-") for fake in fakes), "a fake never has the name of a service of a machine"
    text = FAKE_SERVICES + "".join("Add-Fake '%s' '%s' $%s $%s\n" % (f.name, f.state, str(f.late).lower(), str(f.refuses).lower()) for f in fakes)
    text += "".join("[FakeService]::All['%s'].DependentServices = @(%s)\n" % (f.name, ", ".join("[FakeService]::All['%s']" % name for name in f.dependents)) for f in fakes if f.dependents)
    world = folder / "fakes.ps1"
    world.write_text(text, encoding="utf-8")
    dot_source = ". '%s'; " % str(world).replace("'", "''")
    printed: List[str] = []
    real: Callable = lab.powershell

    def against_the_fakes(script: str, check: bool = True, timeout: float = 180.0):
        done = real(dot_source + script, check=check, timeout=timeout)
        printed.extend(line.strip() for line in done.stdout.splitlines() if line.strip())
        return done

    monkeypatch.setattr(lab, "powershell", against_the_fakes)
    return printed


def _events(printed: List[str], what: str) -> List[str]:
    return [line.split(" ")[1] for line in printed if line.startswith(what + " ")]


def test_a_dependent_that_starts_between_the_look_and_the_stop_does_not_leave_the_service_running(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    printed = _world(monkeypatch, tmp_path, Fake(SERVICE, dependents=(LATE, IDLE)), Fake(LATE, "Stopped", late=True), Fake(IDLE, "Stopped"))
    assert lab.stop_service_and_wait(SERVICE, seconds=5) == "stopped"
    assert _events(printed, "refused") == [LATE], printed
    assert _events(printed, "stopped") == [LATE, SERVICE], "the dependent that started is stopped, then the service: %s" % printed


def test_a_dependent_that_is_starting_is_waited_for_and_asked_to_stop_only_after(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    printed = _world(monkeypatch, tmp_path, Fake(SERVICE, dependents=(LATE,)), Fake(LATE, "StartPending"))
    assert lab.stop_service_and_wait(SERVICE, seconds=5) == "stopped"
    assert _events(printed, "refused") == [], printed
    assert _events(printed, "stopped") == [LATE, SERVICE], printed


def test_a_service_that_never_stops_is_an_error_with_every_state_and_the_last_failure_under_one_limit(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    printed = _world(monkeypatch, tmp_path, Fake(SERVICE, dependents=(LATE, IDLE)), Fake(LATE, refuses=True), Fake(IDLE, "Stopped"))
    with pytest.raises(lab.LabError) as caught:
        lab.stop_service_and_wait(SERVICE, seconds=3)
    text = str(caught.value)
    assert re.search(r"Running \(dependents: %s=Running, %s=Stopped; last failure: stop of %s: " % (LATE, IDLE, LATE), text), text
    assert "Cannot stop %s service" % LATE in text, text
    waited = sum(int(value) for value in _events(printed, "expired"))
    assert 0 < waited <= 3000 + len(_events(printed, "expired")), "every wait together stays under the one limit of 3 s (one millisecond of rounding a wait): %s" % printed


def test_the_dependents_are_stopped_before_the_service_and_a_service_the_machine_does_not_have_is_no_error(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    printed = _world(monkeypatch, tmp_path, Fake(SERVICE, dependents=(LATE, IDLE)), Fake(LATE), Fake(IDLE))
    assert lab.stop_service_and_wait(SERVICE, seconds=5) == "stopped"
    assert _events(printed, "stopped") == [LATE, IDLE, SERVICE] and _events(printed, "expired") == [], printed
    assert lab.stop_service_and_wait("ipw-fake-gone", seconds=5) == "not installed"
