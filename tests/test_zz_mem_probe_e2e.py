"""Probe (not for merge): the memory probe under the fixtures of the e2e, for the variant behind a proxy of the context."""
import os

import pytest

import _mem_probe
from _socks_servers import EXIT, coherent
from _udp_line import measure_servers

pytestmark = [pytest.mark.e2e, pytest.mark.usefixtures("the_udp_line")]


def test_probe(firefox_binary, _the_lab_declares_the_exit):
    if os.environ.get("MEM_VARIANT") == "proxy":
        with coherent(exit_ip=EXIT) as gateway:
            _mem_probe.main(gateway.proxy, measure_servers(gateway))
    else:
        _mem_probe.main()
