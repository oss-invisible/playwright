"""Each cell of the dual-stack matrix runs in the lab of its home (``Perimeter.lab_home``), and so does each retail reference it is read against: on Windows ``direct-cli4``, the cells behind a proxy that takes names only and the retail runs
they are read against (``cli4``, and the one through their proxy) run in a lab whose adapter holds IPv4 addresses only (``lab.WindowsLab(label="cli4")``), never in the dual-stack one.

Without a lab, a browser or a system call (stand-in labs, servers, runs and models): the division of a part by home (``matrix.homes_of_part``), what ``build_world`` is given and does with a home, the order in which ``run_matrix`` builds,
uses and closes the labs, which ports and which structure each run is read with, and what the report keeps for the second lab.
"""
from __future__ import annotations

import contextlib
import dataclasses
import functools
import json
import sys
import types
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import _dualstack_lab as lab  # noqa: E402
import _dualstack_matrix as matrix  # noqa: E402
import _dualstack_services as services  # noqa: E402
import _dualstack_structure as structure  # noqa: E402
import test_dualstack_matrix_e2e as e2e  # noqa: E402

pytestmark = pytest.mark.unit

CLI4_REFERENCE = matrix.Reference("cli4", "standard")
#: The class of the lab of Windows, before the fixture ``windows_build`` replaces ``lab.WindowsLab`` (the same module) with a stand-in.
REAL_WINDOWS_LAB = lab.WindowsLab
DUAL_PORT, CLI4_PORT = 1111, 2222


def parts_of(platform: str, total: int) -> List[Tuple[Tuple[int, int], matrix.PartPlan]]:
    return [((plan.index, total), plan) for plan in matrix.plan_parts(matrix.cells_catalogue(), total, platform)]


def part_with(cell_id: str, platform: str = "windows", total: int = 3) -> Tuple[int, int]:
    (found,) = [part for part, plan in parts_of(platform, total) if cell_id in [c.id for c in plan.cells]]
    return found


def cli4_cells_and_references(plan: matrix.PartPlan) -> Tuple[List[matrix.Cell], List[matrix.Reference]]:
    """The cells of ``plan`` that ask the lab of the home cli4 on Windows (``Perimeter.lab_home``) and the references they need (once each, in the order of the part): what the part runs in that lab. Read from the perimeter of each
    cell, not from ``homes_of_part``, which the tests of the division check against it."""
    of_cli4 = [c for c in plan.cells if matrix.perimeter(c, "windows").lab_home == "cli4"]
    return of_cli4, list(dict.fromkeys(r for c in of_cli4 for r in matrix.needed_references(c, matrix.perimeter(c, "windows"))))


@functools.lru_cache(maxsize=None)
def cli4_group_of_the_part_with_direct_cli4(total: int = 3) -> Tuple[List[matrix.Cell], List[matrix.Reference]]:
    """The same division for every call (it is made once): the lists are not to be changed."""
    return cli4_cells_and_references(matrix.part_plan(matrix.cells_catalogue(), part_with("direct-cli4", total=total), "windows"))


def cli4_runs(total: int = 3) -> List[str]:
    """The names of the runs of the lab of cli4 in the part of ``direct-cli4`` (``Session.run``), in the order they are made: the references of the home, then its cells."""
    cells, references = cli4_group_of_the_part_with_direct_cli4(total)
    return [e2e._run_name("retail-" + r.id) for r in references] + [e2e._run_name("ours-" + c.id) for c in cells]


def cli4_runs_that_come_back(total: int = 3) -> List[str]:
    """The runs of ``cli4_runs`` that start from a model profile (the ones the control observes: ``e2e.returns_reference``, ``e2e.returns_cell``)."""
    cells, references = cli4_group_of_the_part_with_direct_cli4(total)
    return [e2e._run_name("retail-" + r.id) for r in references if e2e.returns_reference(r)] + [e2e._run_name("ours-" + c.id) for c in cells if e2e.returns_cell(c)]


# ---------------------------------------------------------------------------------------------------------------------------------------------- the division of a part by home

@pytest.mark.parametrize("total", [1, 3, 8])
def test_on_linux_every_part_is_one_group_of_the_dual_stack_home_with_what_the_part_has(total: int) -> None:
    for _part, plan in parts_of("linux", total):
        (group,) = matrix.homes_of_part(plan, "linux")
        assert (group.home, group.cells, group.references, group.diagnostics) == (lab.DUAL_STACK, plan.cells, plan.references, plan.diagnostics), "Linux holds every home in one lab: %d/%d" % (plan.index, total)


@pytest.mark.parametrize("total", [1, 3])
def test_the_windows_part_with_direct_cli4_is_the_dual_stack_group_and_then_the_group_of_cli4(total: int) -> None:
    holders = [plan for _part, plan in parts_of("windows", total) if "direct-cli4" in [c.id for c in plan.cells]]
    assert len(holders) == 1
    plan = holders[0]
    dual, cli4 = matrix.homes_of_part(plan, "windows")
    assert (dual.home, cli4.home) == (lab.DUAL_STACK, "cli4"), "the dual-stack lab is built first: the models and the diagnoses are made in it"
    of_cli4, needed = cli4_cells_and_references(plan)
    assert "direct-cli4" in [c.id for c in of_cli4] and CLI4_REFERENCE in needed, "the part holds direct-cli4 and the retail run of its network"
    assert cli4.cells == tuple(of_cli4) and cli4.references == tuple(needed) and cli4.diagnostics is False, "the group of cli4 is the cells of the home cli4 that the part has and the references they need, and nothing else"
    assert "direct-cli4" not in [c.id for c in dual.cells] and CLI4_REFERENCE not in dual.references, "the cell and its retail reference run in one lab, the one of cli4"
    assert not [c.id for c in dual.cells if c in of_cli4] and not [r for r in dual.references if r in needed], "no cell of the home cli4 and no reference they need runs in the dual-stack lab"
    assert dual.diagnostics is plan.diagnostics
    assert sorted(c.id for c in dual.cells + cli4.cells) == sorted(c.id for c in plan.cells), "no cell of the part is lost or run twice"
    assert set(dual.references) | set(cli4.references) == set(plan.references) and not set(dual.references) & set(cli4.references), "no reference of the part is lost or run twice"


@pytest.mark.parametrize("total", [3, 8])
def test_a_windows_part_without_its_cells_of_another_home_is_one_group(total: int) -> None:
    """Since the cell ``preconnect-socks5`` (home cli4) every part of the division in 3 has a cell of the home cli4, so no part of it is left without one: each part, built without its cells of the home cli4 and without the references only they
    need (a part that has none is checked as it is), is one group of the dual-stack home with the cells, the references and the diagnoses of what is left."""
    checked, stripped_of_cli4 = 0, 0
    for _part, plan in parts_of("windows", total):
        of_cli4, references_of_cli4 = cli4_cells_and_references(plan)
        rest = dataclasses.replace(plan, cells=tuple(c for c in plan.cells if c not in of_cli4), references=tuple(r for r in plan.references if r not in references_of_cli4)) if of_cli4 else plan
        assert not cli4_cells_and_references(rest)[0] and bool(of_cli4) == (rest != plan)
        (group,) = matrix.homes_of_part(rest, "windows")
        assert group.home == lab.DUAL_STACK and group.cells == rest.cells and group.references == rest.references and group.diagnostics == plan.diagnostics, "part %d/%d" % (plan.index, total)
        checked, stripped_of_cli4 = checked + 1, stripped_of_cli4 + bool(of_cli4)
    assert checked == total
    assert total != 3 or stripped_of_cli4, "the division in 3 has cells of the home cli4 to take out"


def windows_parts_of_the_registry() -> int:
    """The number of parts the Windows job runs: the rows ``wrapper.e2e.dualstack.windows.*`` of ci/required-suites.json, one part each (the step of e2e.yml that sets DUALSTACK_PARTS counts them the same way)."""
    rows = json.loads((Path(__file__).resolve().parent.parent / "ci" / "required-suites.json").read_text(encoding="utf-8"))
    return len([row for row in rows if row["id"].startswith("wrapper.e2e.dualstack.windows.")])


def test_every_windows_part_of_the_division_the_job_runs_has_cells_and_is_divided_by_home() -> None:
    """The division the Windows job runs (as many parts as its rows in the registry): every part has a cell, so no job runs an empty part, and ``homes_of_part`` divides each one by home without the error of a reference asked by
    cells of two homes; the groups hold every cell and every reference of the part once."""
    total = windows_parts_of_the_registry()
    assert total >= 1
    for _part, plan in parts_of("windows", total):
        assert plan.cells, "part %d/%d of the Windows division has no cell" % (plan.index, total)
        groups = matrix.homes_of_part(plan, "windows")
        assert sorted(c.id for g in groups for c in g.cells) == sorted(c.id for c in plan.cells), "part %d/%d: no cell is lost or run twice" % (plan.index, total)
        assert sorted(r.id for g in groups for r in g.references) == sorted(r.id for r in plan.references), "part %d/%d: no reference is lost or run twice" % (plan.index, total)


def test_a_reference_that_cells_of_two_homes_ask_is_an_error_that_names_it_and_the_cells() -> None:
    dual = matrix.cell_by_id("direct-cli46")
    other = dataclasses.replace(matrix.cell_by_id("direct-cli4"), id="direct-cli4-twin", ref_family=dual.ref_family)      # a cell of the home cli4 that is read against the retail run of cli46
    plan = matrix.PartPlan(1, (dual, other), (dual.ref_family,))
    with pytest.raises(ValueError) as raised:
        matrix.homes_of_part(plan, "windows")
    text = str(raised.value)
    assert dual.ref_family.id in text and "direct-cli46" in text and "direct-cli4-twin" in text and "cli4" in text and "wrong lab" in text, text


# ---------------------------------------------------------------------------------------------------------------------------------------------- build_world is given the home

class FakeWindowsLab:
    made: List["FakeWindowsLab"] = []
    events: List[Any] = []

    def __init__(self, online: Any = None, label: str = lab.DUAL_STACK) -> None:
        self.label, self.nrpt_rule = label, "rule-" + label
        self.dns_client = None
        self.families = lab.client(label).families
        FakeWindowsLab.made.append(self)

    def build(self) -> None:
        FakeWindowsLab.events.append(("build", self.label))

    def state(self) -> Dict[str, Any]:
        return {"label": self.label, "nrpt_rule": self.nrpt_rule}

    @staticmethod
    def teardown(rule: Optional[str] = None, dns_client: Any = None) -> None:
        FakeWindowsLab.events.append(("teardown", rule))


class FakeAuthority:
    def __init__(self, folder: Path) -> None:
        folder.mkdir(parents=True, exist_ok=True)
        self.bundle = folder / "ca.pem"
        self.bundle.write_text("-----CA-----\n", encoding="utf-8")

    def issue(self, name: str, dns_names: Any, addresses: Any) -> Tuple[Path, Path]:
        return Path(name + ".crt"), Path(name + ".key")


@pytest.fixture
def windows_build(monkeypatch: pytest.MonkeyPatch) -> Dict[str, Any]:
    """``build_world`` on a Windows whose lab, servers and certificates are stand-ins: what each server was started with is recorded."""
    seen: Dict[str, Any] = {"servers": {}}
    FakeWindowsLab.made, FakeWindowsLab.events = [], []

    def start(stack: Any, name: str, prefix: Any, argv: Any, folder: Path, flushable: bool = False, resettable: bool = False) -> Any:
        argv = list(argv)
        seen["servers"][name] = argv

        def after(flag: str) -> Path:
            return Path(argv[argv.index(flag) + 1])

        if name == "services":
            out = after("--out")
            out.mkdir(parents=True, exist_ok=True)
            (out / services.CA_BUNDLE_NAME).write_text("-----CA-----\n", encoding="utf-8")
            after("--ports-file").write_text(json.dumps({"site": 1, "hint": 2, "stun": 3, "plain": 4, "plain-page": 5}), encoding="utf-8")
        elif name == "echo":
            after("--ports-file").write_text(json.dumps({"port": 7}), encoding="utf-8")
        elif name.startswith("proxies"):
            after("--ports-file").write_text(json.dumps({"ports": {"p-" + name: {"host": "127.0.0.1", "port": 9}}}), encoding="utf-8")
        return types.SimpleNamespace(flush=lambda: None)

    monkeypatch.setattr(e2e, "sys", types.SimpleNamespace(platform="win32", executable=sys.executable))
    monkeypatch.setattr(e2e.lab, "WindowsLab", FakeWindowsLab)
    monkeypatch.setattr(e2e.lab, "run", lambda argv, **kwargs: None)
    monkeypatch.setattr(e2e, "_start", start)
    monkeypatch.setattr(e2e, "prove_the_dns", lambda windows, dns_log, description, say, flush=None: {})
    monkeypatch.setattr(e2e.services, "LabAuthority", FakeAuthority)
    monkeypatch.setattr(e2e._lab_egress, "lab_database_bytes", lambda: b"")
    monkeypatch.setattr(e2e.machine_questions_read, "enable_channel", lambda: {"enabled": True, "max_size": 1})      # the event log of the DNS client of this machine is not touched
    monkeypatch.setattr(e2e.machine_questions_read, "restore_channel", lambda previous: None)
    monkeypatch.setattr(e2e.machine_questions_read, "enable_process_audit", lambda: {})      # nor its audit policy
    monkeypatch.setattr(e2e.machine_questions_read, "restore_process_audit", lambda previous: None)
    return seen


def declared_exits(argv: List[str]) -> List[str]:
    return argv[argv.index("--declared-exits") + 1:]


def test_the_lab_of_cli4_is_built_for_cli4_and_its_services_declare_the_exits_of_cli4(windows_build: Dict[str, Any], tmp_path: Path) -> None:
    with contextlib.ExitStack() as stack:
        world = e2e.build_world(stack, tmp_path / "work", home="cli4")
        assert [made.label for made in FakeWindowsLab.made] == ["cli4"] and world.home == "cli4"
        assert world.description["windows"]["label"] == "cli4", "the description of the lab says its home"
        assert declared_exits(windows_build["servers"]["services"]) == list(lab.client("cli4").seen)
        assert not set(declared_exits(windows_build["servers"]["services"])) & set(lab.client(lab.DUAL_STACK).seen), "the exits of the dual-stack home are not the lab's"
    assert FakeWindowsLab.events == [("build", "cli4"), ("teardown", "rule-cli4")], "its own stack closes it"


class Stopped(Exception):
    """Raised by the stand-in of ``Services`` once it has recorded what it was given: nothing is served."""


def portal_addresses_checked_by_the_lab(monkeypatch: pytest.MonkeyPatch, home: Optional[str]) -> List[str]:
    """The addresses the lab of Windows for ``home`` (the dual-stack home when None) checks for the portal's port: ``WindowsLab._free_http_port`` of the real class, with the calls to the system as stand-ins."""
    checked: List[str] = []

    def refusals(addresses: Any, port: int) -> List[str]:
        checked.extend(addresses)
        return []

    monkeypatch.setattr(lab, "netsh_request_queues", lambda: "")
    monkeypatch.setattr(lab, "ancestor_pids", lambda: set())
    monkeypatch.setattr(lab, "port_refusals", refusals)
    monkeypatch.delenv(lab.REPORT_DIR_VARIABLE, raising=False)
    (REAL_WINDOWS_LAB(label=home) if home else REAL_WINDOWS_LAB())._free_http_port()
    return checked


def dns_addresses_bound_by_build_world(windows_build: Dict[str, Any], work: Path, home: Optional[str]) -> List[str]:
    """The addresses the DNS server of ``build_world`` is told to bind."""
    with contextlib.ExitStack() as stack:
        if home:
            e2e.build_world(stack, work, home=home)
        else:
            e2e.build_world(stack, work)
    argv = windows_build["servers"]["dns"]
    return [argv[index + 1] for index, word in enumerate(argv) if word == "--bind"]


def plan_and_exits_of_the_services(windows_build: Dict[str, Any], monkeypatch: pytest.MonkeyPatch) -> Tuple[services.Plan, Optional[Dict[int, str]]]:
    """The plan and the declared exits ``services.main`` makes of the argv ``build_world`` gave the services: ``Services`` is a stand-in that records them and stops, and no handler of a signal is installed in this process."""
    argv = windows_build["servers"]["services"]
    given: Dict[str, Any] = {}

    class RecordingServices:
        def __init__(self, plan: services.Plan, *args: Any, declared_exits: Optional[Dict[int, str]] = None, **kwargs: Any) -> None:
            given.update(plan=plan, exits=declared_exits)
            raise Stopped()

    monkeypatch.setattr(services, "signal", types.SimpleNamespace())
    monkeypatch.setattr(services, "Services", RecordingServices)
    with pytest.raises(Stopped):
        services.main(argv[argv.index("serve"):])
    return given["plan"], given["exits"]


def addresses_of_the_plan(plan: services.Plan) -> List[str]:
    return [address for group in (plan.site, plan.stun, plan.doh, plan.echo, plan.portal, plan.mozilla) for address in group] + [address for address, _port in plan.core_stun]


def test_the_lab_of_cli4_binds_and_checks_no_ipv6_address(windows_build: Dict[str, Any], monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    portal = portal_addresses_checked_by_the_lab(monkeypatch, "cli4")
    dns = dns_addresses_bound_by_build_world(windows_build, tmp_path / "work", "cli4")
    seen6 = [address for address in portal + dns if ":" in address]
    assert not seen6, ("the lab of cli4 binds or checks IPv6 addresses its adapter does not hold: %s (the portal port checked on %s; the DNS bound on %s)" % (seen6, portal, dns))
    plan, exits = plan_and_exits_of_the_services(windows_build, monkeypatch)
    in_plan6 = [address for address in addresses_of_the_plan(plan) if ":" in address]
    assert not in_plan6, "the services of the lab of cli4 serve IPv6 addresses its adapter does not hold: %s" % in_plan6
    assert exits == {4: lab.client("cli4").exit_address(4)}, exits


def test_the_dual_stack_lab_keeps_both_families_in_its_portal_its_dns_and_its_services(windows_build: Dict[str, Any], monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    portal = portal_addresses_checked_by_the_lab(monkeypatch, None)
    dns = dns_addresses_bound_by_build_world(windows_build, tmp_path / "work", None)
    assert portal == [services.PORTAL4, services.PORTAL6], portal
    assert dns == [lab.DNS4, lab.DNS6], dns
    plan, exits = plan_and_exits_of_the_services(windows_build, monkeypatch)
    home = lab.client(lab.DUAL_STACK)
    assert plan == services.default_plan(), "the services of the dual-stack lab serve the plan of both families"
    assert exits == {4: home.exit_address(4), 6: home.exit_address(6)}, exits


def test_with_no_home_the_lab_is_the_dual_stack_one_as_it_was(windows_build: Dict[str, Any], tmp_path: Path) -> None:
    with contextlib.ExitStack() as stack:
        world = e2e.build_world(stack, tmp_path / "work")
        assert [made.label for made in FakeWindowsLab.made] == [lab.DUAL_STACK] and world.home == lab.DUAL_STACK and world.close is None
        assert declared_exits(windows_build["servers"]["services"]) == [lab.client(lab.DUAL_STACK).seen[0], lab.client(lab.DUAL_STACK).seen[-1]]


def test_the_lab_of_linux_holds_every_home_and_is_not_built_for_another_one(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(e2e, "sys", types.SimpleNamespace(platform="linux", executable=sys.executable))
    with contextlib.ExitStack() as stack, pytest.raises(ValueError, match="holds every home"):
        e2e.build_world(stack, tmp_path / "work", home="cli4")


# ---------------------------------------------------------------------------------------------------------------------------------------------- run_matrix: a lab for each home, one after the other

def a_world(tmp_path: Path, home: str, port: int) -> e2e.World:
    log = tmp_path / ("services-%s.jsonl" % home)
    log.write_text("", encoding="utf-8")
    ports = matrix.Ports(site=port, hint=2, stun=3, echo=4, proxies={r.name: ("127.0.0.1", 9) for r in matrix.all_roads()})
    return e2e.World(platform="windows", work=tmp_path / ("work-" + home), ports=ports, ca_bundle=tmp_path / ("ca-%s.pem" % home), geoip=tmp_path / ("geoip-%s.mmdb" % home), prefix=lambda net: [], services_log=log, proxy_logs=[],
                     trap_log=None, description={"home": home}, home=home)


class Session:
    """The labs, the models and the runs of ``run_matrix`` as stand-ins; ``events`` is what happened, in order."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
        self.events: List[Tuple[Any, ...]] = []
        self.runs: Dict[str, Dict[str, Any]] = {}
        self.tmp_path = tmp_path
        self.unbuilt: Optional[Exception] = None
        self.worlds = {lab.DUAL_STACK: a_world(tmp_path, lab.DUAL_STACK, DUAL_PORT), "cli4": a_world(tmp_path, "cli4", CLI4_PORT)}
        for home, world in self.worlds.items():
            world.close = (lambda home=home: self.events.append(("close", home)))
        monkeypatch.setattr(e2e, "make_model", self.make_model)
        monkeypatch.setattr(e2e, "execute", self.execute)
        monkeypatch.setattr(structure, "read_back", lambda platform: self.events.append(("structure",)) or {"platform": platform})
        monkeypatch.setattr(matrix, "read_known", lambda: {"differences": []})      # no declared difference: nothing is read a second time

    def open_lab(self, home: str) -> e2e.World:
        self.events.append(("open", home))
        if self.unbuilt is not None:
            raise self.unbuilt
        return self.worlds[home]

    def make_model(self, world: e2e.World, side: str) -> e2e.Model:
        self.events.append(("model", world.home, side))
        return e2e.Model(side, self.tmp_path / ("model-%s-%s" % (side, world.home)), {"name": "pref", "branch": "default", "value": True})

    def execute(self, world: e2e.World, run_id: str, executor: str, side: str, case: Dict[str, Any], net: str, roads: Any, watch: bool, observed: bool = False, held: Optional[str] = None, aaaa_first: bool = False, probe_udp: bool = False, probe_relay_of: Any = None, doh_aaaa_first: bool = False, tls_after_ipv6: bool = False, https_after_addresses: bool = False, https_after_answers: Tuple[str, ...] = (), https_first: bool = False) -> matrix.RunData:
        self.events.append(("run", world.home, run_id))
        self.runs[run_id] = {"home": world.home, "case": case, "side": side, "held": held, "aaaa_first": aaaa_first, "doh_aaaa_first": doh_aaaa_first, "tls_after_ipv6": tls_after_ipv6,
                             "https_after_addresses": https_after_addresses, "https_after_answers": https_after_answers, "https_first": https_first}
        return matrix.RunData(record={"launch": {"ok": True}, "errors": []})

    def run(self, total: int = 3) -> e2e.Measured:
        return e2e.run_matrix(self.worlds[lab.DUAL_STACK], part_with("direct-cli4", total=total), self.open_lab)


CLI4_REFERENCE_RUN = e2e._run_name("retail-" + CLI4_REFERENCE.id)


@pytest.fixture
def session(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Session:
    return Session(monkeypatch, tmp_path)


def test_the_dual_stack_lab_is_used_and_closed_before_the_lab_of_cli4_is_built_and_the_last_lab_is_left_up(session: Session) -> None:
    measured = session.run()
    kinds = [event[0] for event in session.events]
    opened = session.events.index(("open", "cli4"))
    assert session.events[opened - 2:opened] == [("structure",), ("close", lab.DUAL_STACK)], "what closes the lab is read from the system while it is up, then it is closed, then the next one is built"
    assert kinds.count("open") == 1 and kinds.count("structure") == 1 and ("close", "cli4") not in session.events, "the last lab is the caller's: still up, its structure not yet read"
    before, after = session.events[:opened], session.events[opened + 1:]
    assert all(event[1] == lab.DUAL_STACK for event in before if event[0] in ("run", "model")), "everything of the dual-stack home ran before"
    ran_in_cli4 = [event[2] for event in after if event[0] == "run"]
    assert ran_in_cli4 == cli4_runs(), "the references of the home, then its cells: the retail runs the cells of cli4 are read against and the cells of cli4, and nothing else"
    assert CLI4_REFERENCE_RUN in ran_in_cli4 and "ours-direct-cli4" in ran_in_cli4
    assert all(event[1] == "cli4" for event in after if event[0] in ("run", "model"))
    assert measured.world is session.worlds[lab.DUAL_STACK] and list(measured.labs) == [lab.DUAL_STACK, "cli4"]
    assert session.worlds[lab.DUAL_STACK].structure == {"platform": "windows"} and session.worlds["cli4"].structure is None


def test_each_run_is_launched_with_the_ports_of_its_lab_and_the_homes_of_the_runs_are_kept(session: Session) -> None:
    measured = session.run()
    for run_id, run in session.runs.items():
        want = ("cli4", CLI4_PORT) if run_id in cli4_runs() else (lab.DUAL_STACK, DUAL_PORT)
        assert (run["home"], run["case"]["site_port"]) == want, "%s ran in %s with the site at %s" % (run_id, run["home"], run["case"]["site_port"])
    assert measured.home_of_cell("direct-cli4") == "cli4" and measured.home_of_reference(CLI4_REFERENCE.id) == "cli4"
    of_cli4, needed = cli4_group_of_the_part_with_direct_cli4()
    assert {c.id: measured.home_of_cell(c.id) for c in measured.selected} == {c.id: "cli4" if c in of_cli4 else lab.DUAL_STACK for c in measured.selected}, "each cell is in the lab of its home: the cells of cli4 in that one, every other in the dual-stack one"
    assert {r.id: measured.home_of_reference(r.id) for r in measured.reference_list} == {r.id: "cli4" if r in needed else lab.DUAL_STACK for r in measured.reference_list}, "each reference runs in the lab of the cells that need it"
    assert [c.id for c in measured.selected] == [c.id for c in matrix.part_plan(matrix.cells_catalogue(), part_with("direct-cli4"), "windows").cells], "the cells are the ones of the part, in the order of the catalogue"
    assert set(measured.ours) == {c.id for c in measured.selected} and set(measured.references) == {r.id for r in measured.reference_list}
    assert measured.reference_list.count(CLI4_REFERENCE) == 1 and len(measured.reference_list) == len(set(measured.reference_list))


def test_each_run_is_given_the_network_its_reference_or_cell_declares_what_it_holds_back_and_the_order_of_its_answers(session: Session) -> None:
    measured = session.run(1)      # one part with every cell, so the runs below are all in it
    declared = {e2e._run_name("ours-" + c.id): c for c in measured.selected}
    declared.update({e2e._run_name("retail-" + r.id): r for r in measured.reference_list})
    order_of_https = ("https_after_addresses", "https_after_answers", "https_first")
    assert {name: tuple(run[key] for key in order_of_https) for name, run in session.runs.items() if name in declared} == {name: tuple(getattr(d, key) for key in order_of_https) for name, d in declared.items() if name in session.runs}, \
        "the place of the HTTPS record among the answers of a run is what its cell or its reference declares"
    https_first_reference = matrix.cell_by_id("e4-https-first").ref_family
    assert sorted(name for name, r in session.runs.items() if r["https_first"]) == sorted([e2e._run_name("ours-e4-https-first"), e2e._run_name("retail-" + https_first_reference.id)])
    direct_dual_stack = session.runs[e2e._run_name("retail-" + matrix.Reference("cli46", "standard").id)]
    assert (direct_dual_stack["held"], direct_dual_stack["aaaa_first"]) == (None, True), "retail direct on a network that holds nothing and has IPv6: the AAAA answer arrives first"
    assert session.runs[e2e._run_name("ours-direct-cli46")]["aaaa_first"] is True
    held = session.runs[e2e._run_name("ours-held-aaaa-cli46")]
    assert (held["held"], held["aaaa_first"]) == ("AAAA", False), "a network that holds the AAAA back declares no order of its own"
    assert session.runs[e2e._run_name("retail-" + matrix.Reference("cli46", "dual-only", held="AAAA").id)]["aaaa_first"] is False
    late = [e2e._run_name("ours-late-aaaa-cli46"), e2e._run_name("retail-" + matrix.Reference("cli46", "dual-only", held="AAAA", tls_after_ipv6=True).id)]
    listed = set(matrix.TLS_OF_IPV4_HELD_BEHIND_A_ROAD) | {"udp-associate-refused", "udp-associate-silent"}
    through_a_road = [c for c in matrix.cells_catalogue() if c.id in listed]
    assert len(through_a_road) == len(listed)
    not_in_this_part = sorted(c.id for c in through_a_road if e2e._run_name("ours-" + c.id) not in session.runs)
    assert not_in_this_part == ["e1e-permission-no-udp", "udp-443-socks5-webrtc"], "the two cells of the STUN at the exit are not run by the lab of this test"
    through_a_road = [c for c in through_a_road if c.id not in not_in_this_part]
    roads = {e2e._run_name("ours-" + c.id) for c in through_a_road}
    assert sorted(name for name, r in session.runs.items() if r["tls_after_ipv6"]) == sorted(set(late) | roads), "only the late cell and ours in the listed cells behind a road hold the TLS of the IPv4 connection"
    assert session.runs[e2e._run_name("ours-direct-cli4")]["aaaa_first"] is False and session.runs[e2e._run_name("retail-" + matrix.Reference("cli4", "standard").id)]["aaaa_first"] is False, "no IPv6 at the client"
    assert session.runs[e2e._run_name("ours-proxy-socks5-both-v6first")]["aaaa_first"] is False, "a run through a road: the family is the proxy's"
    assert session.runs[e2e._run_name("ours-proxy-socks5-both-v6first")]["doh_aaaa_first"] is True, "ours resolves with the DoH behind the road: it sends the AAAA first"
    assert session.runs[e2e._run_name("ours-direct-cli46")]["doh_aaaa_first"] is False and all(not r["doh_aaaa_first"] for r in session.runs.values() if r["side"] != "ours"), "retail behind a road sends the names to the proxy"


def test_the_network_of_a_run_is_written_with_what_it_holds_back_and_the_order_of_its_answers(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    written: List[Tuple[Any, ...]] = []
    monkeypatch.setattr(e2e.latency, "write_network", lambda path, held, names, **options: written.append((path, held, list(names), options)))
    world = a_world(tmp_path, lab.DUAL_STACK, DUAL_PORT)
    world.set_network(None, True)      # no profile file: nothing is written
    assert written == []
    world.latency = tmp_path / "latency.json"
    world.set_network(None, True)
    world.set_network("AAAA", False)
    world.set_network(None, False, True)
    world.set_network("AAAA", False, tls_after_ipv6=True)
    world.set_network(None, False, https_after_addresses=True)
    world.set_network(None, False, https_after_answers=("A", "AAAA"))
    world.set_network(None, False, https_first=True)
    names = [matrix.destination_host(d) for d in matrix.HE_DESTINATIONS]
    assert written == [(world.latency, None, names, {"aaaa_first": True, "doh_aaaa_first": False}), (world.latency, "AAAA", names, {"aaaa_first": False, "doh_aaaa_first": False}),
                       (world.latency, None, names, {"aaaa_first": False, "doh_aaaa_first": True}),
                       (world.latency, "AAAA", names, {"aaaa_first": False, "doh_aaaa_first": False, "tls_after_ipv6": True}),
                       (world.latency, None, names, {"aaaa_first": False, "doh_aaaa_first": False, "https_after_addresses": True}),
                       (world.latency, None, names, {"aaaa_first": False, "doh_aaaa_first": False, "https_after_answers": ("A", "AAAA")}),
                       (world.latency, None, names, {"aaaa_first": False, "doh_aaaa_first": False, "https_first": True})]


def test_the_lab_of_cli4_makes_its_own_models_because_a_model_profile_trusts_the_ca_of_the_lab_it_was_made_in(session: Session) -> None:
    # One part holding every cell (total 1): a lab makes a model of a side only when it runs a browser of that side that comes back (``e2e._run_group``), so the part must have such a run in each lab. In a part of the division in
    # three, which cells are with ``direct-cli4`` is the division's result (``plan_parts``), and with the cells behind a proxy that takes names only, which run in the lab of cli4 too, that part has no cell of ours that comes back in
    # the dual-stack lab.
    measured = session.run(total=1)
    made = [event[1:] for event in session.events if event[0] == "model"]
    assert made == [(lab.DUAL_STACK, "retail"), (lab.DUAL_STACK, "ours"), ("cli4", "retail"), ("cli4", "ours")], "the models of each lab come back to that lab: the dual-stack ones first, as before, then the ones of cli4"
    assert CLI4_REFERENCE_RUN in cli4_runs_that_come_back(1) and "ours-direct-cli4" in cli4_runs_that_come_back(1)
    for run_id in cli4_runs_that_come_back(1):
        side = session.runs[run_id]["side"]
        assert session.runs[run_id]["case"]["profile_model"] == str(session.tmp_path / ("model-%s-cli4" % ("retail" if side == "retail" else "ours"))), run_id
    assert set(measured.models) == {"retail", "ours"} and set(measured.models_of_homes) == {"cli4"} and set(measured.models_of_homes["cli4"]) == {"retail", "ours"}
    assert measured.model_problems == []


def test_a_model_that_was_not_made_in_the_lab_of_cli4_is_a_line_of_the_controls_that_names_the_lab(session: Session, monkeypatch: pytest.MonkeyPatch) -> None:
    original = session.make_model

    def make(world: e2e.World, side: str) -> e2e.Model:
        model = original(world, side)
        return e2e.Model(side, problem="Nimbus did not end") if (world.home, side) == ("cli4", "ours") else model

    monkeypatch.setattr(e2e, "make_model", make)
    measured = session.run()
    (line,) = measured.model_problems
    assert "model profile of ours in the lab of the home cli4" in line and "Nimbus did not end" in line and "ours-direct-cli4" in line, line
    assert "ours-direct-cli4" not in session.runs and measured.ours["direct-cli4"].record["launch"]["ok"] is False, "its run was not launched"
    assert CLI4_REFERENCE_RUN in session.runs, "the retail run of cli4 has its model and is launched"


def test_a_lab_that_is_not_built_is_a_red_line_with_its_words_and_its_runs_are_records_of_runs_that_did_not_start(session: Session) -> None:
    session.unbuilt = lab.LabError("the lab is not IPv4-only: adapter 'Ethernet' holds fe80::")
    measured = session.run()
    (line,) = measured.lab_problems
    assert line.startswith("the lab was not built, no finding about ours: LabError: the lab is not IPv4-only") and "the home cli4" in line and "ours-direct-cli4" in line, line
    assert not [event for event in session.events if event[0] in ("run", "model") and event[1] == "cli4"], "nothing was launched for the home whose lab is not there"
    assert list(measured.labs) == [lab.DUAL_STACK], "the dual-stack lab's runs are all there"
    of_cli4, needed = cli4_group_of_the_part_with_direct_cli4()
    assert CLI4_REFERENCE in needed and "direct-cli4" in [c.id for c in of_cli4]
    for name, run in [(r.id, measured.references[r.id]) for r in needed] + [(c.id, measured.ours[c.id]) for c in of_cli4]:
        assert run.record["launch"]["ok"] is False and "not launched" in run.record["launch"]["error"]["message"] and "the lab was not built" in run.record["launch"]["error"]["message"], name
    assert measured.lab_of("cli4") is measured.world, "a lab that is not there is read as the one run_matrix was given: its records say it did not start"


def test_a_part_with_cells_of_another_home_needs_the_call_that_builds_its_lab(session: Session) -> None:
    with pytest.raises(ValueError, match="open_lab"):
        e2e.run_matrix(session.worlds[lab.DUAL_STACK], part_with("direct-cli4"))
    assert session.events == [], "nothing ran: a cell of cli4 is never run in the dual-stack lab"


def test_a_lab_that_is_not_the_one_of_the_home_asked_is_refused(session: Session) -> None:
    session.worlds["cli4"].home = lab.DUAL_STACK
    with pytest.raises(ValueError, match="the lab that was built is the one of the home 'cli46'"):
        session.run()


def test_the_runs_of_a_linux_part_are_launched_in_the_one_lab_in_the_order_they_always_were(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    session = Session(monkeypatch, tmp_path)
    world = session.worlds[lab.DUAL_STACK]
    world.platform = "linux"
    measured = e2e.run_matrix(world, (1, 3), session.open_lab)
    kinds = [event[0] for event in session.events]
    assert "open" not in kinds and "structure" not in kinds and "close" not in kinds and list(measured.labs) == [lab.DUAL_STACK] and measured.lab_problems == []
    assert {event[1] for event in session.events if event[0] in ("run", "model")} == {lab.DUAL_STACK}
    plan = matrix.part_plan(matrix.cells_catalogue(), (1, 3), "linux")
    ran = [event[2] for event in session.events if event[0] == "run"]
    wanted = list(plan.references) + (list(matrix.DIAGNOSTICS) if plan.diagnostics else [])
    assert ran[:len(wanted)] == [e2e._run_name("retail-" + r.id) for r in wanted] and ran[len(wanted):len(wanted) + len(plan.cells)] == [e2e._run_name("ours-" + c.id) for c in plan.cells]
    assert measured.reference_list == wanted and list(measured.ours) == [c.id for c in plan.cells]


# ---------------------------------------------------------------------------------------------------------------------------------------------- the judgement and the report read each run in its lab

def judged(session: Session, monkeypatch: pytest.MonkeyPatch, total: int = 3, **names: Any) -> Tuple[e2e.Measured, e2e.Outcome, Dict[str, Any]]:
    measured = session.run(total)
    seen: Dict[str, Any] = {"ports": {}, "zones": {}, "names": {}}

    def judge_cell(cell: matrix.Cell, ours: Any, references: Any, ports: matrix.Ports, zone_of: Any, skip: Any = ()) -> Any:
        seen["ports"][cell.id], seen["zones"][cell.id] = ports.site, zone_of
        return types.SimpleNamespace(cell=cell.id, readings_ours={}, readings_retail={}, reference_problems=[])

    monkeypatch.setattr(matrix, "zone_reader", lambda mmdb: "zones-of-" + Path(mmdb).name)
    monkeypatch.setattr(matrix, "judge_cell", judge_cell)
    monkeypatch.setattr(matrix, "judge_diagnosis", lambda d, mine, ports: types.SimpleNamespace(cell=d.id, readings_ours={}, readings_retail={}, reference_problems=[]))
    for attribute, value in (("control_problems", lambda *a, **k: []), ("he_control_problems", lambda results: []), ("leg_problems", lambda *a, **k: []), ("NAMES_CONTROL_ON", True), ("read_known", lambda: {}),
                             ("main_known", lambda: (None, None)), ("main_unjudged_slots", lambda: ("absent", {})), ("known_problems", lambda *a, **k: []), ("judged_ids", lambda: []),
                             ("judge", lambda *a, **k: types.SimpleNamespace(red=[], rows=[], known=[])),
                             ("names_control_problems", lambda runs, known, diagnostic=None: seen["names"].setdefault(len(seen["names"]), sorted(runs)) and [])):
        monkeypatch.setattr(matrix, attribute, value)
    monkeypatch.setattr(e2e, "known_names", lambda world: [])
    monkeypatch.setattr(e2e, "asked_names", lambda world: [])
    monkeypatch.setattr(e2e.structure, "judge", lambda reading, rule=None: ["names.structure: %s" % ("read" if reading else "not read")] if not reading or reading.get("bad") else [])
    return measured, e2e.judge_all(measured), seen


def test_each_cell_is_judged_with_the_ports_and_the_zones_of_the_lab_it_ran_in(session: Session, monkeypatch: pytest.MonkeyPatch) -> None:
    measured, outcome, seen = judged(session, monkeypatch)
    for cell in measured.selected:
        want = (CLI4_PORT, "zones-of-geoip-cli4.mmdb") if cell in cli4_group_of_the_part_with_direct_cli4()[0] else (DUAL_PORT, "zones-of-geoip-cli46.mmdb")
        assert (seen["ports"][cell.id], seen["zones"][cell.id]) == want, cell.id


def test_the_names_of_each_lab_are_judged_with_the_runs_made_in_it_and_the_structure_of_each_lab_is_read(session: Session, monkeypatch: pytest.MonkeyPatch) -> None:
    measured, outcome, seen = judged(session, monkeypatch)
    assert e2e.names_runs(measured, "cli4").keys() == set(cli4_runs()) and not set(cli4_runs()) & set(e2e.names_runs(measured, lab.DUAL_STACK))
    assert set(e2e.names_runs(measured)) == set(e2e.names_runs(measured, lab.DUAL_STACK)) | set(cli4_runs())
    assert list(seen["names"].values()) == [sorted(e2e.names_runs(measured, lab.DUAL_STACK)), sorted(cli4_runs())], "one judgement of the names for each lab, with the runs of that lab"
    assert [c for c in outcome.controls if c.startswith("names.structure")] == [], "the dual-stack lab's structure was read"
    assert [c for c in outcome.controls if c.startswith("[the lab of the home cli4] names.structure")] == ["[the lab of the home cli4] names.structure: not read"], "the last lab's structure is read by whoever holds it (the fixture), and it says so while it is not"
    assert outcome.names_report["names_structure"]["read"] == {"platform": "windows"} and set(outcome.names_report["names_of_other_labs"]) == {"cli4"}


def test_the_lab_that_was_not_built_is_in_the_controls_of_the_outcome(session: Session, monkeypatch: pytest.MonkeyPatch) -> None:
    session.unbuilt = lab.LabError("no adapter")
    _measured, outcome, _seen = judged(session, monkeypatch)
    assert [c for c in outcome.controls if c.startswith("the lab was not built, no finding about ours: LabError: no adapter")] and outcome.red == outcome.controls + outcome.file_problems


def test_the_report_keeps_the_dual_stack_lab_as_it_was_and_adds_the_other_lab(session: Session, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    # One part holding every cell (total 1), so that the dual-stack lab runs a browser of ours that comes back, as in ``test_the_lab_of_cli4_makes_its_own_models_...``: ``report["models"]`` are its models.
    measured, outcome, _seen = judged(session, monkeypatch, total=1)
    session.worlds["cli4"].structure = {"platform": "windows"}
    monkeypatch.setenv(matrix.REPORT_VARIABLE, str(tmp_path / "report"))
    monkeypatch.setattr(matrix, "stun_report", lambda *a, **k: None)
    monkeypatch.setattr(matrix, "readings", lambda record, sync=False: {})
    monkeypatch.setattr(matrix, "dns_report", lambda log: {})
    monkeypatch.setattr(matrix, "render_markdown", lambda report: "# report\n")
    monkeypatch.setattr(e2e, "write_diagnostic_logs", lambda world, folder, stem: {"stem": stem, "home": world.home})
    path = e2e.write_report(outcome, part_with("direct-cli4", total=1))
    report = json.loads(path.with_suffix(".json").read_text(encoding="utf-8"))
    assert report["diagnosis"]["lab"] == {"home": lab.DUAL_STACK} and report["diagnosis"]["mozlog"]["home"] == lab.DUAL_STACK and report["diagnosis"]["mozlog"]["stem"] == path.stem
    assert report["diagnosis"]["other_labs"] == {"cli4": {"home": "cli4"}} and report["diagnosis"]["mozlog_of_other_labs"] == {"cli4": {"stem": path.stem + "-cli4", "home": "cli4"}}
    of_cli4, _needed = cli4_group_of_the_part_with_direct_cli4(1)
    assert report["labs"]["cells"]["direct-cli4"] == "cli4" and report["labs"]["references"][CLI4_REFERENCE.id] == "cli4"
    assert report["labs"]["cells"] == {c.id: "cli4" if c in of_cli4 else lab.DUAL_STACK for c in measured.selected}, "the lab of each cell: the cells of cli4 in that one, every other in the dual-stack one"
    assert report["labs"]["built"] == [lab.DUAL_STACK, "cli4"] and report["labs"]["problems"] == [] and set(report["labs"]["models"]["cli4"]) == {"retail", "ours"}
    assert set(report["cells"]) == {c.id for c in measured.selected} and set(report["models"]) == {"retail", "ours"}


def test_a_report_of_a_part_with_one_lab_has_no_trace_of_labs_of_other_homes(session: Session, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    session.worlds[lab.DUAL_STACK].platform = "linux"
    measured = e2e.run_matrix(session.worlds[lab.DUAL_STACK], (1, 3), session.open_lab)
    assert list(measured.labs) == [lab.DUAL_STACK] and measured.worlds == {lab.DUAL_STACK: session.worlds[lab.DUAL_STACK]}
    assert measured.lab_problems == [] and measured.models_of_homes == {} and measured.reference_homes and set(measured.reference_homes.values()) == {lab.DUAL_STACK}


# ---------------------------------------------------------------------------------------------------------------------------------------------- a cell whose first reading lacks a declared difference is read three more times
# stock-test: tests/test_dualstack_matrix_e2e.py::test_every_cell_reads_what_retail_reads_or_its_difference_is_declared

SECOND_SIG = "tcp.dual ours=ok/4/h2 retail=ok/6/h2"


def test_a_cell_whose_first_reading_lacks_a_declared_difference_is_read_three_more_times_with_its_retail_runs_and_says_it_is_gone_only_when_no_reading_has_it(
        monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """``run_matrix`` reads again, then ``judge_all`` judges the four readings together and the report and the records keep every one (run 51953217757: one reading of ``connect-5s-contexts`` did not have its difference)."""
    session = Session(monkeypatch, tmp_path)
    world = session.worlds[lab.DUAL_STACK]
    world.platform = "linux"
    plan = matrix.part_plan(matrix.cells_catalogue(), (1, 1), "linux")
    once, always, never = [c for c in plan.cells if matrix.needed_references(c, matrix.perimeter(c, "linux"))][:3]
    diagnosis = matrix.PROXY_DIAGNOSES[0]
    shows = {once.id: {3}, always.id: {1}, never.id: set(), diagnosis.id: {4}}      # the readings (by number) of each that have the difference
    known = [{"cell": item_id, "signature": SECOND_SIG, "why": "a reason", "closes": "74: a line"} for item_id in shows]
    plain = session.execute

    def execute(world: e2e.World, run_id: str, *args: Any, **kwargs: Any) -> matrix.RunData:
        ran = plain(world, run_id, *args, **kwargs)
        ran.record["run"] = run_id
        return ran

    def read(item_id: str, ours: matrix.RunData) -> matrix.CellResult:
        name = ours.record["run"]
        number = int(name.rsplit(".look", 1)[1]) if ".look" in name else 1
        return matrix.CellResult(item_id, [matrix.Difference("tcp.dual", SECOND_SIG, False)] if number in shows.get(item_id, set()) else [], [])

    monkeypatch.setattr(e2e, "execute", execute)
    monkeypatch.setattr(matrix, "zone_reader", lambda mmdb: None)
    monkeypatch.setattr(matrix, "judge_cell", lambda cell, ours, references, ports, zone_of, skip=(): read(cell.id, ours))
    monkeypatch.setattr(matrix, "judge_diagnosis", lambda d, mine, ports: read(d.id, mine))
    for attribute, value in (("control_problems", lambda *a, **k: []), ("he_control_problems", lambda results: []), ("leg_problems", lambda *a, **k: []), ("NAMES_CONTROL_ON", True), ("read_known", lambda: {"differences": known}),
                             ("main_known", lambda: (None, None)), ("main_unjudged_slots", lambda: ("absent", {})), ("known_problems", lambda *a, **k: []), ("judged_ids", lambda: []),
                             ("names_control_problems", lambda runs, known, diagnostic=None: []), ("stun_report", lambda *a, **k: None), ("readings", lambda record, sync=False: {}), ("dns_report", lambda log: {})):
        monkeypatch.setattr(matrix, attribute, value)
    monkeypatch.setattr(e2e, "known_names", lambda world: [])
    monkeypatch.setattr(e2e, "asked_names", lambda world: [])
    monkeypatch.setattr(e2e.structure, "judge", lambda reading, rule=None: [])
    monkeypatch.setattr(e2e, "write_diagnostic_logs", lambda world, folder, stem: {})
    monkeypatch.setenv(matrix.REPORT_VARIABLE, str(tmp_path / "report"))

    measured = e2e.run_matrix(world, (1, 1), session.open_lab)
    outcome = e2e.judge_all(measured)

    assert len(outcome.verdict.red) == 1, "only the difference that no reading has is gone: %s" % outcome.verdict.red
    (red,) = outcome.verdict.red
    assert never.id in red and "is no longer seen in any of the 4 looks of the cell" in red, outcome.verdict.red
    assert set(measured.looks) == {once.id, never.id, diagnosis.id}, "a cell that had its difference in the first reading is not read again, and neither is a cell with nothing declared"
    assert [len(looks) for looks in measured.looks.values()] == [matrix.MORE_LOOKS] * 3
    ran = [event[2] for event in session.events if event[0] == "run"]
    needed = matrix.needed_references(once, matrix.perimeter(once, "linux"))
    first = ran.index(e2e._run_name("ours-" + once.id))
    again = [name for number in (2, 3, 4) for name in [e2e._run_name("retail-%s.look%d.%s" % (r.id, number, once.id)) for r in needed] + [e2e._run_name("ours-%s.look%d" % (once.id, number))]]
    assert ran[first + 1:first + 1 + len(again)] == again, "right after the cell, in the same lab: the retail runs it is read against and then ours, three times"
    assert not [name for name in ran if ".look" in name and always.id in name]
    assert set(again) | {e2e._run_name("ours-" + once.id)} <= set(e2e.names_runs(measured)), "the names every browser asked are judged for the further runs too"

    states = {k["cell"]: (k["status"], k.get("seen_in"), k.get("looks")) for k in outcome.verdict.known}
    assert states == {once.id: ("seen", 1, 4), always.id: ("seen", None, None), never.id: ("not seen", 0, 4), diagnosis.id: ("seen", 1, 4)}
    said = e2e.second_look_lines(outcome)
    # stock-test: tests/test_dualstack_matrix_e2e.py::test_every_cell_reads_what_retail_reads_or_its_difference_is_declared
    assert said[0] == "[second look] 3 cells read again: a declared difference was not in the first reading"
    assert "[second look] %s: %r seen in 1 of 4 looks" % (once.id, SECOND_SIG) in said and "[second look] %s: %r seen in 0 of 4 looks" % (never.id, SECOND_SIG) in said
    assert len([line for line in said if line.startswith("[second look] %s look " % once.id)]) == 4, "every reading is said"

    path = e2e.write_report(outcome, (1, 1))

    report = json.loads(path.with_suffix(".json").read_text(encoding="utf-8"))
    assert set(report["second_looks"]) == {once.id, never.id, diagnosis.id}
    assert [reading["differences"] for reading in report["second_looks"][once.id]] == [[], [], [SECOND_SIG], []]
    assert "Second looks: 3 cells read again" in path.with_suffix(".md").read_text(encoding="utf-8")
    assert report["cells"][once.id]["status"] == "declared" and report["cells"][never.id]["status"] == "RED"
    records = path.parent / (path.stem + ".records")
    for name in ["ours-%s.look4" % once.id] + ["ref-%s.look4.%s" % (r.id, once.id) for r in needed]:
        assert (records / (e2e._file_name(name) + ".json")).is_file(), name
