"""F216 study only: finds the omni.ja of an installation that holds NetworkObserver.js, and writes the file out.

Usage: python -I find_in_omni.py <installation> <out NetworkObserver.js>     prints the path of the jar.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from swap_in_omni import entries  # noqa: E402

root, out = sys.argv[1:3]
for jar in ("omni.ja", "browser/omni.ja"):
    with open(os.path.join(root, jar), "rb") as f:
        data = f.read()
    for name, _method, body in entries(data):
        if name.endswith("juggler/content/NetworkObserver.js") or name.endswith("juggler/NetworkObserver.js"):
            with open(out, "wb") as f:
                f.write(body)
            print(os.path.join(root, jar))
            sys.exit(0)
sys.exit("no NetworkObserver.js in the jars of %s" % root)
