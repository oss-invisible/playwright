"""PROBE, never merged: what retail and ours read, five times each on new names, of the requests of the DNS wait test."""

from __future__ import annotations

import json
import os
from urllib.parse import urlsplit

import pytest

from _proxy_lab import ours_page, retail_page
from test_a_request_waits_for_the_lookup_of_its_name_only_when_it_opens_a_connection_e2e import (  # noqa: F401
    ARMS, _looked_up, _opened, _together, _waiting, lab, trust_model)

pytestmark = [pytest.mark.e2e, pytest.mark.wall_clock]

READINGS = 5


def _record(side, evaluate, pause, lab):
    """``READINGS`` readings of one browser, each of a new name, appended to a file of the runner and printed."""
    out = os.path.join(os.environ.get("RUNNER_TEMP", "."), "cells", "probe-dns-wait.jsonl")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    for n in range(READINGS):
        asked_before = len(lab.doh.queries)
        read = _together(lab, evaluate, pause)
        after = list(lab.doh.queries)
        line = json.dumps({"side": side, "n": n, "pid": os.getpid(), "looked_up": len(_looked_up(read)), "waiting": len(_waiting(read)),
                           "opened": len(_opened(read)), "doh_before": asked_before,
                           "doh_new": ["%s/%s/%s" % (q.name, q.qtype, q.via) for q in after[asked_before:]],
                           "read": [[r.get("opened"), round(r.get("dns", -1)), round(r.get("wait", -1)), round(r.get("connect", -1)), round(r.get("held", -1))] for r in read]})
        with open(out, "a", encoding="utf-8") as fh:
            fh.write(line + "\n")
        print("PROBE " + line, flush=True)


def test_probe_retail(lab):
    with retail_page(lab) as (evaluate, pause):
        _record("retail", evaluate, pause, lab)


@pytest.mark.parametrize("arm", sorted(ARMS))
def test_probe_ours(arm, lab, trust_model, tmp_path):
    kind, options = ARMS[arm]
    with ours_page(lab, kind, trust_model, tmp_path, **options) as (evaluate, pause, _proxy):
        _record("ours-" + arm, evaluate, pause, lab)
