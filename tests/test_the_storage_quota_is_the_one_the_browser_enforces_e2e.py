"""The quota a page reads in ``navigator.storage.estimate()`` is the one a write meets.

The declared value is the size of the volume (``zoom.stealth.storage.disk_capacity_kib``), and Firefox derives every limit from it: the temporary storage may use half
of the volume, one site a fifth of that. THE SOURCE OF THE EXPECTATION is those two formulas of Firefox (``GetTemporaryStorageLimit`` and
``GetGroupLimitForLimit``, dom/quota/ActorsParent.cpp): a volume of 256 MiB gives a site 256 / 2 / 5 = 25.6 MiB, so six blocks of 4 MiB fit and the seventh is refused.
The blocks are random bytes: the Cache compresses a body before the quota counts it (``dom/cache/FileUtils.cpp``, Snappy), and retail 159 counts
209819 bytes of usage for 4 MiB of zeros and 4207579 for 4 MiB of random ones.
Under the same limit (``dom.quotaManager.temporaryStorage.fixedLimit`` 131072) retail 159 takes six blocks and refuses the seventh with NS_ERROR_FILE_NO_DEVICE_SPACE.
"""
from __future__ import annotations

import pytest

from _persona_live import DEADLINE_S, edit
from _session_end import EndingPlaywright
from _waits import wait_until

pytestmark = pytest.mark.e2e

DISK_KIB = "zoom.stealth.storage.disk_capacity_kib"
PAGE = "/from-network"
CAPACITY_KIB = 256 * 1024
QUOTA = CAPACITY_KIB * 1024 // 2 // 5
MIB = 1024 * 1024
BLOCK = 4 * MIB
#: The name of the refusal of a Cache write over the quota, as retail 159 throws it (an Exception, not a DOMException).
REFUSED = "NS_ERROR_FILE_NO_DEVICE_SPACE"

#: Puts blocks of one cache until one is refused, from block `start` on; `written` is the count of blocks the cache holds. The cache is never deleted: its
#: bytes are counted until the garbage collector releases it, at a time no test decides.
WRITE = """async ([block, start]) => {
  const quota = (await navigator.storage.estimate()).quota;
  const cache = await caches.open('quota');
  let written = start, refused = null;
  for (; written < 14 && !refused; written++) {
    const bytes = new Uint8Array(block);
    for (let at = 0; at < block; at += 65536) crypto.getRandomValues(bytes.subarray(at, at + 65536));
    try { await cache.put('/block-' + written, new Response(bytes)); } catch (e) { refused = e.name; break; }
  }
  return {quota, written, refused};
}"""


def test_the_quota_a_page_reads_is_the_one_a_write_meets(firefox_binary, fixture_server):
    from invisible_playwright import InvisiblePlaywright

    with InvisiblePlaywright(seed=42, binary_path=firefox_binary, headless=True, locale="en-US", timezone="America/New_York",
                             extra_prefs={DISK_KIB: CAPACITY_KIB}) as browser:
        page = browser.new_page()
        page.goto(fixture_server + PAGE, timeout=60_000)
        read = page.evaluate(WRITE, [BLOCK, 0])
    assert read == {"quota": QUOTA, "written": QUOTA // BLOCK, "refused": REFUSED}, read


#: A quota in MiB of the persona file, before and after the change: the volume the engine is given is ten times it, one site a tenth of the volume.
BORN_MB = 26
NEW_MB = 50
ESTIMATE = "async () => (await navigator.storage.estimate()).quota"


def test_a_change_of_the_quota_in_the_persona_file_moves_the_limit_a_write_meets(firefox_binary, fixture_server, tmp_path):
    """The file of the profile says the quota; the running browser takes the new one. A write the old limit refused goes through under the new one."""
    profile = tmp_path / "profile"
    with EndingPlaywright(seed=42, binary_path=firefox_binary, headless=True, humanize=False, locale="en-US",
                          timezone="America/New_York", profile_dir=profile,
                          pin={"hardware.storage_quota_mb": BORN_MB}) as context:
        page = context.new_page()
        page.goto(fixture_server + PAGE, timeout=60_000)
        born = page.evaluate(WRITE, [BLOCK, 0])
        edit(profile, storage_quota_mb=NEW_MB)

        def moved():
            return page.evaluate(ESTIMATE) == NEW_MB * MIB

        assert wait_until(moved, DEADLINE_S, lambda: page.wait_for_timeout(50)), (born, page.evaluate(ESTIMATE))
        after = page.evaluate(WRITE, [BLOCK, born["written"]])
    assert born == {"quota": BORN_MB * MIB, "written": BORN_MB * MIB // BLOCK, "refused": REFUSED}, born
    assert after == {"quota": NEW_MB * MIB, "written": NEW_MB * MIB // BLOCK, "refused": REFUSED}, after
