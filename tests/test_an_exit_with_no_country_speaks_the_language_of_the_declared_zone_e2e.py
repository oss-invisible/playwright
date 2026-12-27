"""E2E: behind an exit whose address names no country, a page reads the language of the country of the declared zone.

A language of ``auto`` comes from the country of the exit. When the database has no country for the address, the session used to speak en-US with a zone of anywhere: a page read
``Europe/Rome`` next to ``["en-US", "en"]``. The country of the declared zone is the country the session states, so the language is that country's build.

The double is the SOCKS5 gateway of ``_socks_servers`` with the exit ``OTHER_EXIT``, a documentation address (RFC 5737) that the geoip database of the lab does not hold. The
build of a country is picked by the network of the exit, never by the seed, so two seeds behind the same exit speak the same list.

``Intl`` reads the locale retail reads for that language under its Windows format (``retail_intl_locale``, from the records of retail), for the dates and the numbers: it is
``navigator.language`` for a language with its region (``it-IT``) and the regional one for a language without it (``ja`` reads ``ja-JP``).
"""
from __future__ import annotations

import pytest

from _realness_support import retail_intl_locale
from _socks_servers import OTHER_EXIT, coherent
from _udp_line import measure_servers
from invisible_playwright import InvisiblePlaywright

pytestmark = [pytest.mark.e2e, pytest.mark.usefixtures("the_udp_line")]

READ = """() => ({languages: [...navigator.languages], language: navigator.language,
                  intl: Intl.DateTimeFormat().resolvedOptions().locale,
                  number: new Intl.NumberFormat().resolvedOptions().locale,
                  zone: Intl.DateTimeFormat().resolvedOptions().timeZone})"""

ITALIAN = ["it-IT", "it", "en-US", "en"]
JAPANESE = ["ja", "en-US", "en"]


@pytest.mark.parametrize("seed, zone, languages", [(42, "Europe/Rome", ITALIAN), (7, "Europe/Rome", ITALIAN), (42, "Asia/Tokyo", JAPANESE)],
                         ids=["rome-seed-42", "rome-seed-7", "tokyo-seed-42"])
def test_the_page_reads_the_language_of_the_country_of_the_declared_zone(firefox_binary, _the_lab_declares_the_exit, seed, zone, languages):
    with coherent(exit_ip=OTHER_EXIT) as gateway:
        with InvisiblePlaywright(seed=seed, binary_path=firefox_binary, headless=True, humanize=False, proxy=gateway.proxy, udp_stun_servers=measure_servers(gateway), timezone=zone) as browser:
            read = browser.new_page().evaluate(READ)
    regional = retail_intl_locale(languages[0])
    assert read == {"languages": languages, "language": languages[0], "intl": regional, "number": regional, "zone": zone}
