"""The rows of the broken sites shared out among the legs of CI by the seconds each one took (e2e.yml, jobs e2e-broken-sites*). Standard library only: the workflow imports it.

The seconds are the longest leg of run 51317510736 on either system; requests-5000 was split in two there, its two numbers are halves. ``direct`` also walks stock Playwright.
"""
from typing import Dict, List

SECONDS: Dict[str, Dict[str, int]] = {
    "direct": {
        "control": 52, "secure-connection-share": 393, "refused-443": 54, "silent-443": 13, "reset-443": 13, "cert-expired": 13, "cert-expired-http": 58,
        "cert-wrong-name": 52, "cert-wrong-name-http": 13, "cert-self-signed": 55, "cert-self-signed-http": 54, "https-404": 13, "https-502": 57,
        "to-http": 14, "back-and-forth": 13, "hsts": 54, "slow-first": 37, "slow-chunks": 28, "body-never-ends": 11, "dropped-midway": 85,
        "image-never-ends": 12, "script-never-ends": 10, "http-1-0": 14, "no-content-type": 13, "length-short": 12, "length-long": 13, "broken-gzip": 69,
        "broken-gzip-gesture": 118, "empty-page": 14, "status-204": 194, "page-50mb": 17, "requests-5000": 292, "requests-5000-gesture": 292, "redirect-loop": 45, "redirect-chain-25": 15,
        "meta-refresh": 27, "script-redirect-now": 16, "script-redirect-after-load": 26, "auth-401": 14, "download": 190, "popup-at-load": 25,
        "beforeunload": 14, "dialog-at-load": 27, "frame-of-a-silent-site": 13, "service-worker": 230, "print-at-load": 77, "print-after-load": 152,
    },
    "proxy": {
        "control": 30, "secure-connection-share": 180, "refused-443": 15, "silent-443": 14, "reset-443": 26, "cert-expired": 28, "cert-expired-http": 14,
        "cert-wrong-name": 32, "cert-wrong-name-http": 14, "cert-self-signed": 15, "cert-self-signed-http": 14, "https-404": 14, "https-502": 15,
        "to-http": 15, "back-and-forth": 15, "hsts": 20, "slow-first": 37, "slow-chunks": 28, "body-never-ends": 12, "dropped-midway": 87,
        "image-never-ends": 14, "script-never-ends": 11, "http-1-0": 14, "no-content-type": 14, "length-short": 13, "length-long": 14, "broken-gzip": 210,
        "broken-gzip-gesture": 32, "empty-page": 14, "status-204": 197, "page-50mb": 19, "requests-5000": 100, "requests-5000-gesture": 100, "redirect-loop": 15, "redirect-chain-25": 14,
        "meta-refresh": 24, "script-redirect-now": 16, "script-redirect-after-load": 15, "auth-401": 25, "download": 191, "popup-at-load": 14,
        "beforeunload": 15, "dialog-at-load": 19, "frame-of-a-silent-site": 17, "service-worker": 219, "print-at-load": 67, "print-after-load": 59,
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
