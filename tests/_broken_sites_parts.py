"""The rows of the broken sites shared out among the legs of CI by the seconds each one took (e2e.yml, jobs e2e-broken-sites*). Standard library only: the workflow imports it.

The seconds are the longest leg of run 51331288741 on either system. ``direct`` also walks stock Playwright. The nine rows from ``css-late`` to ``goto-over-pending-load`` are estimates until a run times them.
"""
from typing import Dict, List

SECONDS: Dict[str, Dict[str, int]] = {
    "direct": {
        "control": 54, "secure-connection-share": 427, "refused-443": 52, "silent-443": 50, "reset-443": 54, "cert-expired": 13, "cert-expired-http": 13,
        "cert-wrong-name": 54, "cert-wrong-name-http": 13, "cert-self-signed": 15, "cert-self-signed-http": 14, "https-404": 14, "https-502": 13,
        "to-http": 14, "back-and-forth": 56, "hsts": 14, "slow-first": 37, "slow-chunks": 64, "body-never-ends": 11, "dropped-midway": 86,
        "image-never-ends": 12, "script-never-ends": 11, "http-1-0": 13, "no-content-type": 13, "length-short": 56, "length-long": 13, "broken-gzip": 237,
        "broken-gzip-gesture": 319, "empty-page": 13, "status-204": 194, "page-50mb": 18, "requests-5000": 270, "requests-5000-gesture": 346,
        "redirect-loop": 15, "redirect-chain-25": 14, "meta-refresh": 36, "script-redirect-now": 15, "script-redirect-after-load": 14, "auth-401": 14,
        "download": 190, "popup-at-load": 28, "beforeunload": 16, "dialog-at-load": 28, "frame-of-a-silent-site": 25, "service-worker": 231,
        "print-at-load": 64, "print-after-load": 161,
        "css-late": 30, "brotli-json": 20, "long-response-body": 70, "frame-under-navigating-frame": 30, "popup-bar-click": 20, "four-popups": 25, "stopped-navigation": 20, "networkidle-nested-frame": 30, "goto-over-pending-load": 35,
    },
    "proxy": {
        "control": 27, "secure-connection-share": 177, "refused-443": 14, "silent-443": 28, "reset-443": 14, "cert-expired": 27, "cert-expired-http": 14,
        "cert-wrong-name": 14, "cert-wrong-name-http": 15, "cert-self-signed": 26, "cert-self-signed-http": 15, "https-404": 14, "https-502": 14,
        "to-http": 14, "back-and-forth": 14, "hsts": 15, "slow-first": 37, "slow-chunks": 29, "body-never-ends": 11, "dropped-midway": 87,
        "image-never-ends": 13, "script-never-ends": 11, "http-1-0": 14, "no-content-type": 14, "length-short": 13, "length-long": 14, "broken-gzip": 84,
        "broken-gzip-gesture": 23, "empty-page": 14, "status-204": 196, "page-50mb": 19, "requests-5000": 85, "requests-5000-gesture": 97, "redirect-loop": 15,
        "redirect-chain-25": 15, "meta-refresh": 27, "script-redirect-now": 15, "script-redirect-after-load": 15, "auth-401": 15, "download": 191,
        "popup-at-load": 14, "beforeunload": 20, "dialog-at-load": 16, "frame-of-a-silent-site": 18, "service-worker": 219, "print-at-load": 67,
        "print-after-load": 58,
        "css-late": 20, "brotli-json": 12, "long-response-body": 50, "frame-under-navigating-frame": 25, "popup-bar-click": 14, "four-popups": 18, "stopped-navigation": 12, "networkidle-nested-frame": 20, "goto-over-pending-load": 25,
    },
}


def rows(group: str, part: int, of: int) -> List[str]:
    """The rows of leg ``part`` of ``of``: the longest first, each to the leg with the least seconds so far."""
    legs: List[List[str]] = [[] for _ in range(of)]
    load = [0] * of
    for name, seconds in sorted(SECONDS[group].items(), key=lambda item: (-item[1], item[0])):
        least = load.index(min(load))
        legs[least].append(name)
        load[least] += seconds
    return legs[part - 1]
