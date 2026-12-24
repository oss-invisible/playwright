"""How the e2e of the H.264 times on Windows judges a succession of times: a stream has one, the recorded one."""
from __future__ import annotations

import json
from pathlib import Path

RECORDED = [stream["retail_times"] for stream in json.loads((Path(__file__).parent / "data" / "webcodecs_h264_times.json").read_text(encoding="utf-8"))]


def some_delivery_order_gives(times, entered):
    """True if the times are a succession recorded from retail."""
    return list(times) in RECORDED


def as_windows_gives(times, entered, retail_times):
    """True if the times are the succession recorded from retail for this stream."""
    return list(times) == list(retail_times)
