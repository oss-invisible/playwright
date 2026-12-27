"""Starts the proof of the text on a candidate of the closed engine.

    python scripts/text_proof/start.py <id of a run of release.yml in oss-invisible/engine>

The branch probe/80-text-proof of oss-invisible/engine becomes one orphan commit with .github/workflows/text-proof.yml and scripts/text_proof/run.txt, made
through the API (no clone), and the push of that branch starts the run. The workflow is text-proof.yml (or the file TEXT_WORKFLOW names) of origin/probe/80-text-matrix of oss-invisible/playwright, and
its jobs check out the harness at that commit: what is not pushed there does not run.
"""
from __future__ import annotations

import base64
import json
import os
import subprocess
import sys

ENGINE = "oss-invisible/engine"
HARNESS = "oss-invisible/playwright"
HARNESS_BRANCH = "probe/80-text-matrix"
BRANCH = "probe/80-text-proof"
WORKFLOW = os.environ.get("TEXT_WORKFLOW") or ".github/workflows/text-proof.yml"
AUTHOR = {"name": "feder-cr", "email": "85809106+feder-cr@users.noreply.github.com"}


def api(path: str, body: dict = None, method: str = "") -> dict:
    command = ["gh", "api", path] + (["-X", method] if method else []) + (["--input", "-"] if body is not None else [])
    done = subprocess.run(command, input=None if body is None else json.dumps(body).encode("utf-8"), capture_output=True)
    if done.returncode:
        raise RuntimeError("%s: %s" % (path, done.stderr.decode("utf-8", "replace").strip()))
    return json.loads(done.stdout.decode("utf-8") or "{}")


def once(text: str, old: str, new: str) -> str:
    if text.count(old) != 1:
        sys.exit("the workflow does not hold %r once" % old)
    return text.replace(old, new)


def main() -> None:
    if len(sys.argv) != 2 or not sys.argv[1].isdigit():
        sys.exit(__doc__)
    run = sys.argv[1]
    api("repos/%s/actions/runs/%s" % (ENGINE, run))  # it is a run of the engine's repository
    harness = api("repos/%s/git/ref/heads/%s" % (HARNESS, HARNESS_BRANCH))["object"]["sha"]
    held = api("repos/%s/contents/%s?ref=%s" % (HARNESS, WORKFLOW, harness))
    workflow = base64.b64decode(held["content"]).decode("utf-8").replace("\r\n", "\n")
    # The orphan commit has no parent to compare run.txt with: the branch alone says when it runs.
    workflow = once(workflow, "    paths: [scripts/text_proof/run.txt]\n", "")
    workflow = once(workflow, "  HARNESS_REF: ''\n", "  HARNESS_REF: '%s'\n" % harness)

    tree = []
    for path, content in ((WORKFLOW, workflow), ("scripts/text_proof/run.txt", run + "\n")):
        blob = api("repos/%s/git/blobs" % ENGINE, {"content": content, "encoding": "utf-8"})["sha"]
        tree.append({"path": path, "mode": "100644", "type": "blob", "sha": blob})
    made = api("repos/%s/git/trees" % ENGINE, {"tree": tree})["sha"]
    commit = api("repos/%s/git/commits" % ENGINE, {"message": "probe: the proof of the text on run %s" % run, "tree": made, "parents": [],
                                                   "author": AUTHOR, "committer": AUTHOR})["sha"]
    if api("repos/%s/git/matching-refs/heads/%s" % (ENGINE, BRANCH)):
        api("repos/%s/git/refs/heads/%s" % (ENGINE, BRANCH), {"sha": commit, "force": True}, "PATCH")
    else:
        api("repos/%s/git/refs" % ENGINE, {"ref": "refs/heads/%s" % BRANCH, "sha": commit})
    print("%s of %s is %s (harness %s, run %s)" % (BRANCH, ENGINE, commit, harness, run))
    print("gh run list -R %s -b %s -L 3" % (ENGINE, BRANCH))


if __name__ == "__main__":
    main()
