"""The fixture of the files ``test_every_road_reads_one_value_seeds_<n>_e2e.py``: the two verdicts of the coherence bench on one block of
``SEEDS_OF_ALL_VALUES``. Each file takes the tests and the retail fixture of the bench and only walks other seeds."""
from __future__ import annotations

import pytest

from _coherence import block
from test_every_road_reads_one_value_e2e import walk_of_the_seed


def walked_of(number: int):
    """The fixture ``walked`` of the block ``number``."""
    seeds = block(number)

    @pytest.fixture(scope="module", params=seeds, ids=["seed%d_%s" % pair for pair in seeds])
    def walked(request, firefox_binary, engine_reaches):
        return walk_of_the_seed(*request.param, firefox_binary, engine_reaches)

    return walked
