"""`-p plugin_distance`: one line per test in DISTANCE_FILE, how far apart the client gets frameAttached and the child's first navigated,
and whether its loop took a turn between them. Probe branch only."""
import asyncio
import os
import time

import pytest


@pytest.fixture(autouse=True)
async def distance(page):
    connection = page._impl_obj._connection
    dispatch = connection.dispatch
    seen = {}

    def measure(message):
        method = message.get("method")
        if method == "frameAttached" and "child" not in seen:
            seen.update(child=message["params"]["frame"]["guid"], at=time.perf_counter(), turned=False)
            asyncio.get_running_loop().call_soon(seen.__setitem__, "turned", True)
        elif method == "navigated" and message.get("guid") == seen.get("child") and "gap" not in seen:
            seen["gap"] = (time.perf_counter() - seen["at"]) * 1000
            seen["same"] = not seen["turned"]
        return dispatch(message)

    connection.dispatch = measure
    yield
    connection.dispatch = dispatch
    with open(os.environ["DISTANCE_FILE"], "a") as out:
        out.write("%s\t%s\n" % (round(seen.get("gap", -1), 3), seen.get("same")))
