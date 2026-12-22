"""Server side of the bank (copied into the served tree): writes each posted report into the folder INVPW_WPT_REPORTS."""
import hashlib
import json
import os
from urllib.parse import urlsplit


def key_of(url):
    parts = urlsplit(url)
    target = parts.path + ("?" + parts.query if parts.query else "")
    return hashlib.sha1(target.encode("utf-8", "surrogatepass")).hexdigest()


def main(request, response):
    body = request.body
    report = json.loads(body)
    folder = os.environ["INVPW_WPT_REPORTS"]
    name = os.path.join(folder, key_of(report["url"]))
    with open(name + ".tmp", "wb") as handle:
        handle.write(body)
    os.replace(name + ".tmp", name + ".json")
    return "ok"
