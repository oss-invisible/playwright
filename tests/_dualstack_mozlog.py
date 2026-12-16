"""The Firefox log (``MOZ_LOG``) of the few runs of the dual-stack matrix that a diagnosis reads. Diagnosis only: a run with no log file is never red, and nothing here judges.

Why these runs: two hypotheses of the report of run 48691380194 are open and the verdict cannot tell them apart, because it sees what the page reads and not what the browser did with the names (the first two runs below), and one fact of the retail browser is open for the same reason (the last).

* A/B, the HTTPS record behind SOCKS5 (``proxy-socks5-both-v4``): whether the browser asks for the HTTPS record at all when the proxy resolves the name (A) or asks and does not use the answer (B);
  ``nsHostResolver`` and ``TRR`` show the questions and ``nsHttp`` shows what the channel did with them.
* The race of the first visit to the HTTP/3 hint site (``direct-cli46``, ``remote-cli46`` and the retail reference they share, ``cli46/standard``): what the connection manager had when the first request was made
  (``nsHttp``), and when the answers of the resolver arrived (``nsHostResolver``).
* The retail browser of ``proxy-socks4-v6`` (``retail-clipx_socks4-v6_standard``): on Windows it does not start the ICE gathering in that cell (state ``new``, no candidate, the lab's STUN never asked), on Linux it does
  (``complete``). ``signaling:5`` (the PeerConnection and its ICE state) and ``mtransport:5`` (the transport and its gathering) of that run, on both systems, say where the gathering stops. The other four runs keep ``MOZ_LOG``.

The log reaches the browser through the environment: the core keeps ``MOZ_LOG`` and ``MOZ_LOG_FILE`` out of the variables it removes (``invisible_core.environment.MOZ_DIAGNOSTICS``, kept by
``_engine_env.without_the_hosts``, called by ``launch.build_launch_env``), and the retail session starts the browser with the environment of its process. Firefox writes one file for each of its processes
(``%PID`` in the name of ``MOZ_LOG_FILE``); each is compressed with gzip when the run ends. No ``rotate``: the lines from the start are the point.
"""
from __future__ import annotations

import gzip
import os
import shutil
from pathlib import Path
from typing import Dict, FrozenSet, List

#: The modules of the log and its two options (``sync``: written as they happen, ``timestamp``: a time on each line).
MOZ_LOG = "timestamp,sync,nsHttp:5,nsHostResolver:5,TRR:5"
#: The modules of the log of the retail browser of ``proxy-socks4-v6`` (see the docstring of the module).
SOCKS4_V6_MOZ_LOG = "timestamp,sync,signaling:5,mtransport:5"
#: The runs that are logged, by the name of the run (``ours-<cell>``, ``retail-<reference>`` with ``/`` as ``_``), and the modules of each (see the docstring of the module).
RUN_MODULES: Dict[str, str] = {
    "ours-proxy-socks5-both-v4": MOZ_LOG,
    "ours-direct-cli46": MOZ_LOG,
    "ours-remote-cli46": MOZ_LOG,
    "retail-cli46_standard": MOZ_LOG,
    "retail-clipx_socks4-v6_standard": SOCKS4_V6_MOZ_LOG,
}
#: The runs that are logged: the keys of ``RUN_MODULES``, its one source.
SELECTED_RUNS: FrozenSet[str] = frozenset(RUN_MODULES)
LOG_PREFIX = "mozlog-"
LOG_SUFFIX = ".moz.log"
NO_FILE = "no file"


#: MEASUREMENT BRANCH ONLY (hunt/e75-net-mozlog, never merged): more runs logged with `EXTRA_MOZ_LOG`, named in this variable (comma-separated); unset, nothing changes.
EXTRA_VARIABLE = "DUALSTACK_MOZLOG_EXTRA"
#: MEASUREMENT BRANCH ONLY: `MOZ_LOG` plus the proxy service (when the channel's proxy answer arrives).
EXTRA_MOZ_LOG = MOZ_LOG + ",proxy:5"


def _extra_runs() -> FrozenSet[str]:
    return frozenset(name.strip() for name in os.environ.get(EXTRA_VARIABLE, "").split(",") if name.strip())


def selected(run_id: str) -> bool:
    return run_id in SELECTED_RUNS or run_id in _extra_runs()


def file_stem(run_id: str) -> str:
    """The name of the files of a run: the side and the cell or reference are in ``run_id``; the process id (``%PID``) is put in by the browser."""
    return LOG_PREFIX + run_id + "."


def environment(run_id: str, folder: Path) -> Dict[str, str]:
    """The variables that give a run its log (its own modules, ``RUN_MODULES``): nothing for a run that is not selected."""
    if not selected(run_id):
        return {}
    return {"MOZ_LOG": RUN_MODULES.get(run_id, EXTRA_MOZ_LOG), "MOZ_LOG_FILE": str(Path(folder) / (file_stem(run_id) + "%PID" + LOG_SUFFIX))}


def compress(run_id: str, folder: Path) -> List[Path]:
    """Each file the browser wrote for ``run_id`` in ``folder`` compressed to ``<file>.gz`` (the original removed); the compressed files, sorted. An empty list is a run with no file."""
    out: List[Path] = []
    for path in sorted(Path(folder).glob(file_stem(run_id) + "*")):
        if path.suffix == ".gz" or not path.is_file():
            continue
        target = path.with_name(path.name + ".gz")
        with open(path, "rb") as source, gzip.open(target, "wb") as sink:
            shutil.copyfileobj(source, sink)
        path.unlink()
        out.append(target)
    return out
