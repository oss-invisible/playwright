"""The rows of the broken sites shared out among the legs of CI by the seconds each one took (e2e.yml, jobs e2e-broken-sites*). Standard library only: the workflow imports it.

The seconds are the longest leg of run 51285608678 on either system; broken-gzip was split in two there, its two numbers are estimates. ``direct`` also walks stock Playwright.
"""
from typing import Dict, List

SECONDS: Dict[str, Dict[str, int]] = {
    "direct": {
        "control": 53, "secure-connection-share": 396, "refused-443": 52, "silent-443": 51, "reset-443": 14, "cert-expired": 58, "cert-expired-http": 58,
        "cert-wrong-name": 13, "cert-wrong-name-http": 14, "cert-self-signed": 13, "cert-self-signed-http": 13, "https-404": 14, "https-502": 13,
        "to-http": 13, "back-and-forth": 14, "hsts": 14, "slow-first": 37, "slow-chunks": 28, "body-never-ends": 10, "dropped-midway": 206,
        "image-never-ends": 13, "script-never-ends": 11, "http-1-0": 13, "no-content-type": 13, "length-short": 12, "length-long": 13, "broken-gzip": 367,
        "broken-gzip-gesture": 183, "empty-page": 13, "status-204": 195, "page-50mb": 17, "requests-5000": 529, "redirect-loop": 14, "redirect-chain-25": 15,
        "meta-refresh": 23, "script-redirect-now": 13, "script-redirect-after-load": 15, "auth-401": 15, "download": 190, "popup-at-load": 13,
        "beforeunload": 14, "dialog-at-load": 16, "frame-of-a-silent-site": 26, "service-worker": 233, "print-at-load": 347, "print-after-load": 166,
    },
    "proxy": {
        "control": 26, "secure-connection-share": 181, "refused-443": 14, "silent-443": 14, "reset-443": 14, "cert-expired": 15, "cert-expired-http": 15,
        "cert-wrong-name": 15, "cert-wrong-name-http": 14, "cert-self-signed": 14, "cert-self-signed-http": 14, "https-404": 14, "https-502": 14,
        "to-http": 14, "back-and-forth": 14, "hsts": 16, "slow-first": 38, "slow-chunks": 29, "body-never-ends": 11, "dropped-midway": 208,
        "image-never-ends": 13, "script-never-ends": 11, "http-1-0": 14, "no-content-type": 14, "length-short": 13, "length-long": 15, "broken-gzip": 191,
        "broken-gzip-gesture": 95, "empty-page": 14, "status-204": 197, "page-50mb": 19, "requests-5000": 182, "redirect-loop": 15, "redirect-chain-25": 15,
        "meta-refresh": 27, "script-redirect-now": 14, "script-redirect-after-load": 15, "auth-401": 15, "download": 192, "popup-at-load": 14,
        "beforeunload": 16, "dialog-at-load": 17, "frame-of-a-silent-site": 14, "service-worker": 219, "print-at-load": 338, "print-after-load": 65,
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
