"""The coherence bench on the block 3 of the seeds that take every discrete value of the profile (tests/_coherence_seeds.py)."""
from __future__ import annotations

import pytest

from _coherence_seeds import walked_of
from test_every_road_reads_one_value_e2e import (retail_at, test_every_road_reads_one_value_as_the_retail_does,  # noqa: F401
                                                 test_every_road_reads_what_the_core_declares)

pytestmark = pytest.mark.e2e

walked = walked_of(3)
