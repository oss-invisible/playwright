"""The node tests of the engine on several trees of it, one process a file. Only numbers and a short hash of the name of a red
file leave the machine.

    python probe/d1/node.py <folder with line/, form/, formred/ and nofallback/>

formred is the form before the answer to the question of the reputation check with the new proof: only that proof is run there.
"""
from __future__ import annotations

import concurrent.futures
import hashlib
import re
import subprocess
import sys
from pathlib import Path

PROOF = "a_download_is_saved_by_firefox_where_the_client_says.test.mjs"


def one(file):
    try:
        done = subprocess.run(["node", "--test", "--test-reporter=tap", str(file)], capture_output=True, text=True,
                              errors="replace", timeout=120)
        out, code = done.stdout, done.returncode
    except subprocess.TimeoutExpired:
        out, code = "", "timeout"
    count = {k: int(v) for k, v in re.findall(r"(?m)^# (pass|fail|skipped|cancelled) (\d+)", out)}
    # the numbers of the cases that failed, never their names
    return file.name, code, count, re.findall(r"(?m)^ *not ok (\d+)", out)


def main(root):
    for arm in ("line", "form", "formred", "nofallback"):
        files = sorted(Path(root, arm, "juggler", "tests").glob(PROOF if arm == "formred" else "*.test.mjs"))
        with concurrent.futures.ThreadPoolExecutor(4) as pool:
            done = list(pool.map(one, files))
        for name, code, count, cases in done:
            proof = " proof" if name == PROOF else ""
            if code != 0 or count.get("fail") or proof:
                print("ROW node %s%s file=%s code=%s pass=%d fail=%d cases=%s" % (
                    arm, proof, hashlib.sha1(name.encode()).hexdigest()[:8], code, count.get("pass", 0), count.get("fail", 0),
                    ",".join(cases[:12])))
        total = lambda k: sum(c.get(k, 0) for _, _, c, _ in done)
        print("ROW node %s files=%d pass=%d fail=%d skipped=%d red_files=%d" % (
            arm, len(files), total("pass"), total("fail"), total("skipped"),
            sum(1 for _, code, c, _ in done if code != 0 or c.get("fail"))))


if __name__ == "__main__":
    main(sys.argv[1])
