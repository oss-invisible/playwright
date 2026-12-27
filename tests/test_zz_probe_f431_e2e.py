"""Study, never merged (F431): the https-h2 road of test_one_connection_per_site_behind_a_proxy_e2e on ours with the connection log, and as many visits on retail connected directly.

It asserts nothing about the number of connections: it records it, visit by visit, and keeps the log of a browser only when one of its visits used more than one connection.
"""
import json
import os
from pathlib import Path
from typing import Any, Dict

import pytest

from _proxy_lab import ours_tab, retail_tab
from test_one_connection_per_site_behind_a_proxy_e2e import (AT_ONCE, H2_PROXY_VISITS, ROADS, _conns, _fetch, _names, _the_proxy_answers_for_the_site_too, _top, _url, lab, site,  # noqa: F401
                                                             trust_model)

pytestmark = [pytest.mark.e2e, pytest.mark.wall_clock]

ROUNDS = int(os.environ.get("PROBE_ROUNDS", "4"))
OUT = Path(os.environ.get("PROBE_OUT", "probe-out"))


def _visit_recorded(lab, site, evaluate: Any, pause: Any, goto: Any) -> Dict[str, Any]:
    first, second, third = _names(lab, site, 3)
    site.misdirected.append(third)
    top = _top(lab, site)
    goto(top)
    burst = _fetch(evaluate, pause, [_url(site, first, i) for i in range(AT_ONCE)])
    then = _fetch(evaluate, pause, [_url(site, second)])[0]
    _fetch(evaluate, pause, [_url(site, third)])
    return {"top": top, "first": first, "connections": len(set(_conns(site, first))),
            "connect": [round(r.get("timing", {}).get("connect", -1), 1) for r in burst] + [round(then.get("timing", {}).get("connect", -1), 1)],
            "each": [(s["conn"], s["path"], s["order"]) for s in site.streams_of(first)], "second_on": _conns(site, second)}


@pytest.mark.parametrize("arm", ["ours", "retail"])
@pytest.mark.parametrize("rnd", range(ROUNDS))
def test_probe(rnd, arm, lab, site, trust_model, tmp_path, monkeypatch):
    OUT.mkdir(parents=True, exist_ok=True)
    name = "%s-%02d" % (arm, rnd)
    monkeypatch.setenv("MOZ_LOG", "timestamp,nsHttp:5,nsHostResolver:4")
    monkeypatch.setenv("MOZ_LOG_FILE", str(OUT / (name + "-%PID")))  # a shutdown ping runs in a second Firefox, which truncates a shared file
    if arm == "ours":
        kind, names_only, h2 = ROADS["https-h2"]
        _the_proxy_answers_for_the_site_too(lab, monkeypatch, kind)
        with ours_tab(lab, kind, trust_model, tmp_path, names_only=names_only, h2=h2) as (evaluate, pause, goto, proxy):
            visits = [_visit_recorded(lab, site, evaluate, pause, goto) for _ in range(H2_PROXY_VISITS)]
    else:
        with retail_tab(lab) as (evaluate, pause, goto):
            visits = [_visit_recorded(lab, site, evaluate, pause, goto) for _ in range(H2_PROXY_VISITS)]
    with open(OUT / "visits.jsonl", "a", encoding="utf-8") as out:
        for number, visit in enumerate(visits):
            out.write(json.dumps(dict(visit, arm=arm, round=rnd, visit=number)) + "\n")
    more = [n for n, visit in enumerate(visits) if visit["connections"] != 1]
    print("PROBE %s: %d visits, %d with more than one connection %s" % (name, len(visits), len(more), [(n, visits[n]["connections"], visits[n]["first"], visits[n]["each"]) for n in more]))
    if not more:
        for made in OUT.glob(name + "*moz_log*"):
            made.unlink()
