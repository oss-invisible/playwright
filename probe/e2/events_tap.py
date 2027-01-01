

# --- E1 probe: the names and times of what the client sends and gets (appended in the runner, never in the package) ---
def _e1_tap():
    import json as _json
    import os as _os
    import re as _re
    import time as _time

    folder = _os.environ.get("E1_EVENTS")
    if not folder:
        return
    path = _os.path.join(folder, "%d.jsonl" % _os.getpid())
    sent = {}

    def short(value):
        return _re.sub(r"[^A-Za-z0-9]", "", str(value or ""))[-6:]

    def plain(value):
        return _re.sub(r"[^A-Za-z0-9_.-]", "", str(value or ""))[:24]

    def address(url):
        if not url:
            return "none"
        if url in ("about:blank", "about:srcdoc", "about:newtab", "about:home"):
            return url
        scheme = url.split(":", 1)[0]
        if scheme in ("about", "data", "blob", "file", "javascript"):
            return scheme
        # the scheme and the last piece of the path of a test page: never the address
        return plain(scheme) + ":" + plain(url.split("?", 1)[0].split("#", 1)[0].rstrip("/").rsplit("/", 1)[-1])

    def fields(params):
        out = {}
        for key in ("frameId", "parentFrameId", "navigationId", "executionContextId", "requestId", "targetId"):
            if params.get(key):
                out[key[:-2]] = short(params[key])
        aux = params.get("auxData") or {}
        if aux.get("frameId"):
            out["frame"] = short(aux["frameId"])
        if "url" in params:
            out["url"] = address(params["url"])
        if params.get("name"):
            out["name"] = plain(params["name"])
        if params.get("phase"):
            out["phase"] = plain(params["phase"])
        if params.get("type") in ("keydown", "keyup", "mousedown", "mouseup", "mousemove", "wheel", "char"):
            out["type"] = params["type"]
        code = _re.match(r"NS_[A-Z0-9_]+$", str(params.get("errorText") or params.get("errorCode") or ""))
        if code:
            out["error"] = code.group(0)
        return out

    def say(record):
        record["t"] = round(_time.monotonic(), 3)
        record["test"] = (_os.environ.get("PYTEST_CURRENT_TEST") or "").split(" (")[0]
        with open(path, "a", encoding="utf-8") as out:
            out.write(_json.dumps(record) + "\n")

    def got(connection, raw):
        msg = _json.loads(raw.decode("utf-8"))
        if msg.get("id") is None:
            method = msg.get("method")
            params = msg.get("params") or {}
            if not method or (method.startswith("Network.") and not (params.get("navigationId") or method == "Network.requestFailed")):
                return
            if method in ("Runtime.console", "Runtime.bindingCalled"):
                method = method
                params = {key: params[key] for key in ("executionContextId",) if key in params}
            say(dict(fields(params), d="<", m=method, s=short(msg.get("sessionId"))))
            return
        asked = sent.pop((id(connection), msg["id"]), None)
        if asked is None:
            return
        record = dict(fields(msg.get("result") or {}), d="=", m=asked[0], s=asked[1])
        if msg.get("error"):
            record["failed"] = 1
            code = _re.search(r"NS_ERROR_[A-Z0-9_]+", str((msg["error"] or {}).get("message") or ""))
            if code:
                record["error"] = code.group(0)
        say(record)

    deliver, write = Connection._deliver, Connection._write

    def _deliver(self, raw):
        try:
            got(self, raw)
        except Exception:
            pass
        return deliver(self, raw)

    def _write(self, msg):
        try:
            method, session = msg.get("method"), short(msg.get("sessionId"))
            if msg.get("id") is not None:
                sent[(id(self), msg["id"])] = (method, session)
            say(dict(fields(msg.get("params") or {}), d=">", m=method, s=session))
        except Exception:
            pass
        return write(self, msg)

    Connection._deliver, Connection._write = _deliver, _write


_e1_tap()
