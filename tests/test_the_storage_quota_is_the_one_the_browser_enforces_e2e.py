"""The quota a page reads in ``navigator.storage.estimate()`` is the one a write meets.

The declared value is the size of the volume (``zoom.stealth.storage.disk_capacity_kib``), and Firefox derives every limit from it: the temporary storage may use half
of the volume, one site a fifth of that. THE SOURCE OF THE EXPECTATION is those two formulas of Firefox (``GetTemporaryStorageLimit`` and
``GetGroupLimitForLimit``, dom/quota/ActorsParent.cpp): a volume of 256 MiB gives a site 256 / 2 / 5 = 25.6 MiB, so six blocks of 4 MiB fit and the seventh is refused.
"""
from __future__ import annotations

import pytest

pytestmark = pytest.mark.e2e

DISK_KIB = "zoom.stealth.storage.disk_capacity_kib"
PAGE = "/from-network"
CAPACITY_KIB = 256 * 1024
QUOTA = CAPACITY_KIB * 1024 // 2 // 5
BLOCK = 4 * 1024 * 1024

WRITE = """async (block) => {
  const quota = (await navigator.storage.estimate()).quota;
  const cache = await caches.open('quota');
  let written = 0, refused = null;
  for (; written < 12 && !refused; written++) {
    try { await cache.put('/block-' + written, new Response(new Uint8Array(block))); } catch (e) { refused = e.name; break; }
  }
  await caches.delete('quota');
  return {quota, written, refused};
}"""


def test_the_quota_a_page_reads_is_the_one_a_write_meets(firefox_binary, fixture_server):
    from invisible_playwright import InvisiblePlaywright

    with InvisiblePlaywright(seed=42, binary_path=firefox_binary, headless=True, locale="en-US", timezone="America/New_York",
                             extra_prefs={DISK_KIB: CAPACITY_KIB}) as browser:
        page = browser.new_page()
        page.goto(fixture_server + PAGE, timeout=60_000)
        read = page.evaluate(WRITE, BLOCK)
    assert read == {"quota": QUOTA, "written": QUOTA // BLOCK, "refused": "QuotaExceededError"}, read
