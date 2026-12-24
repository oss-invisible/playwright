"""The outer size a restored Firefox window has around the content a page reads, from the rows of the retail capture.

A CSS size does not give the content in device pixels at a fractional scale, but ``visualViewport`` does: its width and height times the scale are
that content. The outer size is the content plus what the window has around it, in device pixels, divided by the scale. What is around the
content (the resize border in width; the bar and the bottom border in height, per bar) is every whole number of device pixels that gives all the
rows of the capture at that scale.
"""
from __future__ import annotations

import math


def round_half_up(value):
    return math.floor(value + 0.5)


def _around(rows, view, outer):
    """The device pixels around the content that give every one of ``rows``; ``view`` is the visual viewport field, ``outer`` the window's."""
    found = {extra for extra in range(400) if all(round_half_up((round_half_up(r[view] * r["dpr"]) + extra) / r["dpr"]) == r[outer] for r in rows)}
    assert found, "no frame of whole device pixels gives %r of every row of the capture: %r" % (outer, rows)
    return found


def _outer(css, dpr, around):
    return {round_half_up((round_half_up(css * dpr) + extra) / dpr) for extra in around}


def outer_sizes(rows, row, content=None):
    """``({possible outerWidth}, {possible outerHeight})`` of a window that has the bar of ``row``, one of ``rows`` (the steps of one scale), around
    the content of ``visualViewport`` size ``content`` (that of ``row`` when not given)."""
    width, height = content or (row["vw"], row["vh"])
    widths = _around(list(rows.values()), "vw", "ow")
    heights = _around([r for r in rows.values() if r["bar"] == row["bar"]], "vh", "oh")
    return _outer(width, row["dpr"], widths), _outer(height, row["dpr"], heights)
