"""`launch_server` of the wrapper in its own process, for the `launch_server` fixture of the suite (upstream starts the Node one)."""
import json
import sys
import threading

import ours

KNOWN = {"headless", "port", "wsPath", "proxy", "args", "firefoxUserPrefs"}


def main(path: str) -> None:
    with open(path, encoding="utf-8") as handle:
        options = json.load(handle)
    unknown = sorted(set(options) - KNOWN)
    if unknown:
        raise SystemExit(f"launch_server of the wrapper has no option for {unknown}")
    ours.install()
    from invisible_playwright import launch_server

    server = launch_server(port=options.get("port") or 0, path=options.get("wsPath"), seed=ours.SEED,
                           headless=bool(options.get("headless", True)), proxy=options.get("proxy"), extra_args=options.get("args"),
                           extra_prefs=options.get("firefoxUserPrefs"), locale=ours.LOCALE, timezone=ours.TIMEZONE,
                           **ours.engine())
    print(server.ws_endpoint, flush=True)
    threading.Event().wait()


if __name__ == "__main__":
    main(sys.argv[1])
