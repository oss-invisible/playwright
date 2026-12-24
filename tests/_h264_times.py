"""The rule by which the Windows decoder path of Firefox times the H.264 frames of a `VideoDecoder`.

Mozilla's code puts the time of every chunk it hands to the decoder in a sorted list, and each frame, as it comes out, takes the smallest one
(`dom/media/platforms/wmf/WMFVideoMFTManager.cpp`, `KeepOriginalPts`). How many chunks are in the list when a frame comes out is decided by when the Media Foundation
decoder answers, so one stream has several successions of times on one machine.
"""
from __future__ import annotations


def some_delivery_order_gives(times, entered):
    """True if there is a count of chunks entered before each output, never falling, under which each output is the smallest time entered and not yet taken.

    `entered` holds the times of the chunks, all different, in the order they are decoded. Every time must come out once.
    """
    if sorted(times) != sorted(entered):
        return False
    taken, count = set(), 0
    for output, time in enumerate(times):
        # The fewest chunks that hold this time: more only adds times to choose among, now and for every later output.
        count = max(count, entered.index(time) + 1, output + 1)
        if min(t for t in entered[:count] if t not in taken) != time:
            return False
        taken.add(time)
    return True


def as_windows_gives(times, entered, retail_times):
    """The verdict on Windows: a succession of the rule whose first frame came out no earlier than retail's.

    The rule alone also takes a decoder that holds no frame back, which is what a stream reordered by nobody gives. How many frames are held before the first one comes out is
    set by the stream, not by the load: a slow decoder answers with more chunks in, never with fewer, so the first time is at most retail's.
    """
    return some_delivery_order_gives(times, entered) and times[0] <= retail_times[0]
