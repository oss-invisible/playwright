"""The one verdict of a run: every job of every attempt, read from the API.

A verdict that reads only `needs.<job>.result` sees the last attempt, so a red test run again until it is green passes.
This one is red when:
- a job it needs is not `success`, unless it is `skipped` and declared;
- a job of the latest attempt is not `success`, unless it is `skipped` and declared, or it was never finished;
- a job of an earlier attempt ended badly (failure, cancelled, timed out, ...) and is not a preparation job declared as
  one that may be run again.
It writes the list of the proofs it saw. Standard library only.
"""
from __future__ import annotations

import fnmatch
import json
import os
import sys
import urllib.request

GOOD = "success"
SKIPPED = "skipped"


def names(text: str) -> list[str]:
    """One pattern per line or per comma. `#` starts a comment."""
    out = []
    for line in (text or "").splitlines():
        line = line.split("#", 1)[0]
        out += [part.strip() for part in line.split(",") if part.strip()]
    return out


def matches(name: str, patterns: list[str]) -> bool:
    """`name` is a job name as the API gives it (`caller / job (leg)`). A pattern is an fnmatch pattern for the whole name,
    where `[` is a plain character. A pattern without `*` also names every leg of that job."""
    for pattern in patterns:
        literal = pattern.replace("[", "[[]")
        if fnmatch.fnmatchcase(name, literal):
            return True
        if "*" not in pattern and (name.startswith(pattern + " (") or name.startswith(pattern + " / ")):
            return True
    return False


def is_self(name: str, own: str) -> bool:
    return name == own or name.endswith(" / " + own)


def finished(job: dict) -> bool:
    """A job ended when it has a `conclusion`, which is null until then. Its `status` does not say it: GitHub can leave it at
    `in_progress` for good on a job that ended (job 160673846527 of run 51967283305: `success` and a `completed_at` 28 minutes
    before the verdict read it, still `in_progress` an hour later)."""
    return job.get("conclusion") is not None


def judge(needs: dict, jobs: list[dict], attempt: int, skips: list[str], rerunnable: list[str], own: str) -> tuple[list[str], list[dict]]:
    """(what is wrong, the proofs of this run). Empty first list is green."""
    wrong: list[str] = []
    if not needs:
        wrong.append("the verdict needs no job: there is nothing to judge")
    for job_id, value in sorted(needs.items()):
        result = value.get("result")
        if result == GOOD or (result == SKIPPED and matches(job_id, skips)):
            continue
        wrong.append("needs %s: %s%s" % (job_id, result, " (the skip is not declared)" if result == SKIPPED else ""))

    # This job is the one of its name that is still running. Inside a called workflow its name is `caller / gate`, and the
    # jobs beside it are `caller / <job>`: a declaration names them without the caller.
    mine = {job["name"] for job in jobs
            if job["run_attempt"] == attempt and not finished(job) and is_self(job["name"], own)}
    if len(mine) != 1:
        wrong.append("the verdict cannot tell which job it is: %d running jobs are named %r" % (len(mine), own))
    prefix = min(mine)[:-len(own)] if mine else ""

    def said(name: str, patterns: list[str]) -> bool:
        return matches(name, patterns) or (bool(prefix) and name.startswith(prefix) and matches(name[len(prefix):], patterns))

    others = [job for job in jobs if job["name"] not in mine]
    latest = [job for job in others if job["run_attempt"] == attempt]
    if not latest:
        wrong.append("the API gave no job of attempt %d" % attempt)
    for job in sorted(latest, key=lambda j: j["name"]):
        name, result = job["name"], job.get("conclusion")
        if not finished(job):
            wrong.append("%s: %s, the verdict did not wait for it" % (name, job.get("status")))
        elif result == SKIPPED:
            if not said(name, skips):
                wrong.append("%s: skipped and the skip is not declared" % name)
        elif result != GOOD:
            wrong.append("%s: %s" % (name, result))
    for job in sorted(others, key=lambda j: (j["run_attempt"], j["name"])):
        name, result = job["name"], job.get("conclusion")
        if job["run_attempt"] >= attempt or result in (GOOD, SKIPPED) or said(name, rerunnable):
            continue
        wrong.append("%s: %s in attempt %d; running it again does not make it green" % (name, result, job["run_attempt"]))

    proofs = [{"name": job["name"], "conclusion": job.get("conclusion"), "attempt": job["run_attempt"],
               "preparation": said(job["name"], rerunnable)} for job in sorted(latest, key=lambda j: j["name"])]
    return wrong, proofs


def read_jobs(api: str, repository: str, run_id: str, token: str, opener=urllib.request.urlopen) -> list[dict]:
    """Every job of every attempt of the run (`filter=all`), all pages."""
    jobs: list[dict] = []
    page = 1
    while True:
        url = "%s/repos/%s/actions/runs/%s/jobs?filter=all&per_page=100&page=%d" % (api, repository, run_id, page)
        request = urllib.request.Request(url, headers={"Authorization": "Bearer " + token, "Accept": "application/vnd.github+json",
                                                       "X-GitHub-Api-Version": "2022-11-28"})
        with opener(request, timeout=60) as answer:
            data = json.load(answer)
        jobs += data["jobs"]
        if not data["jobs"] or len(jobs) >= data["total_count"]:
            return jobs
        page += 1


def main(env=os.environ) -> int:
    attempt = int(env["GITHUB_RUN_ATTEMPT"])
    jobs = read_jobs(env.get("GITHUB_API_URL", "https://api.github.com"), env["GITHUB_REPOSITORY"], env["GITHUB_RUN_ID"], env["GH_TOKEN"])
    wrong, proofs = judge(json.loads(env["VERDICT_NEEDS"]), jobs, attempt, names(env.get("VERDICT_SKIPS", "")),
                          names(env.get("VERDICT_RERUNNABLE", "")), env["VERDICT_OWN"])
    count = sum(1 for p in proofs if p["conclusion"] == GOOD and not p["preparation"])
    report = {"run_id": env["GITHUB_RUN_ID"], "attempt": attempt, "sha": env.get("GITHUB_SHA", ""), "green": not wrong,
              "proof_count": count, "wrong": wrong, "proofs": proofs}
    with open(env["VERDICT_REPORT"], "w", encoding="utf-8", newline="\n") as out:
        json.dump(report, out, indent=1, sort_keys=True)
        out.write("\n")
    lines = ["## Verdict: %s" % ("green" if not wrong else "RED"), "", "%d proofs green, attempt %d." % (count, attempt), ""]
    lines += ["- " + w for w in wrong] + [""] + ["- `%s`: %s%s" % (p["name"], p["conclusion"], " (preparation)" if p["preparation"] else "") for p in proofs]
    print("\n".join(lines))
    if env.get("GITHUB_STEP_SUMMARY"):
        with open(env["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as summary:
            summary.write("\n".join(lines) + "\n")
    if env.get("GITHUB_OUTPUT"):
        with open(env["GITHUB_OUTPUT"], "a", encoding="utf-8") as output:
            output.write("report=%s\nproof-count=%d\n" % (env["VERDICT_REPORT"], count))
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(main())
