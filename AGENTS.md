# invisible_playwright

This repository is the Playwright-compatible wrapper of the engine: the Playwright API (a vendored client in
`src/invisible_playwright/_pw/`) served in process by our own server (`src/invisible_playwright/_juggler/`), which
drives the engine over Juggler through [invisible_core](https://github.com/oss-invisible/core). The engine itself is
the patch series in [firefox_antidetect_patch](https://github.com/oss-invisible/firefox_antidetect_patch).

`docs/` is the source of the published wiki. The rules of the code are in `docs/decisions/`, one file per rule, each
naming the test that fails when the code breaks it; the list is `docs/decisions/README.md`.

## Commands

```
python -m pytest <test file>               # the test file you changed; the job `unit` of `.github/workflows/tests.yml` runs the default suite (no browser, excludes `slow` and `e2e`)
python scripts/run_e2e.py <firefox-binary> # the driver of the browser suites; `.github/workflows/e2e.yml` calls it (INVPW_BINARY_PATH names the binary)
invisible-playwright fetch                 # check the engine the core's seal names, download it if needed, print where it is
invisible-playwright version               # the wrapper, core and engine versions
git config core.hooksPath .githooks        # the pre-push hook: name scan, disclosure scan, identity check; it runs no test (policy in invisible_core)
```

## Every change

1. A branch, the change and its test. A defect is closed by a test that fails on the old code and passes on the fix.
2. Push the branch: the short check of `.github/workflows/tests.yml` runs, a few minutes (`branch.yml` calls it): the
   static checks and the workflow rules, the language, the claims, the suite list against `main`, the version, the
   changed test files and the unit suite of one Python on Linux.
3. Open a pull request: the short check runs first, the suites start only if it is green, and the `gate` job decides.
   It waits for the unit suite, the checks and the workflows `tests.yml` calls (`e2e.yml`, `fakeweb.yml`,
   `linux-images.yml`, `web-tests.yml`, `official-suite.yml`). A browser test the pull request adds or touches also
   runs ten times in a row and five times on machines of its own (`changed-browser.yml`): two outcomes on the same
   code are red. The suites a candidate engine must pass are listed in `ci/required-suites.json`. While writing,
   `python -m pytest <test file>` runs the file you changed.
4. A push of `main` and the merge queue do not run again what a green pull request already judged: the job `route`
   compares a key of everything that decides a verdict (`scripts/ci_round.py` says what it holds) and `gate` names the
   run that proved it. The install from the index (`user-install.yml`) is never reused.
5. A behaviour that belongs to the core (the fingerprint, the prefs, the launch, the protocol client) changes in
   invisible_core, not here.
