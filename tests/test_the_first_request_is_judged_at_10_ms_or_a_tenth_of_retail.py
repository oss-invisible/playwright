"""When the first request of a popup, of a new tab and of a link's window is late beside retail
(``tests/test_a_new_tab_and_a_popup_send_their_first_request_as_soon_as_on_retail_e2e.py``). No browser."""
from __future__ import annotations

import pytest
import test_a_new_tab_and_a_popup_send_their_first_request_as_soon_as_on_retail_e2e as first_request

pytestmark = pytest.mark.unit


@pytest.mark.parametrize("retail_ms, ours_ms, late", [(26.8, 32.4, False), (30.0, 40.0, False), (200.0, 219.0, False), (200.0, 220.0, False), (150.0, 173.0, True)],
                         ids=["a-fifth-and-5.6-ms", "exactly-10-ms", "a-tenth-less-and-19-ms", "exactly-a-tenth", "15-percent-and-23-ms"])
def test_a_first_request_is_late_past_10_ms_and_a_tenth_together(retail_ms, ours_ms, late):
    assert first_request.leaves_too_late(ours_ms / retail_ms, ours_ms - retail_ms) == late
