# invisible_playwright

The Playwright-compatible wrapper of the engine: the Playwright API (a copy of the Playwright client in
`src/invisible_playwright/_pw/`) served in process by our own server (`src/invisible_playwright/_juggler/`), which
drives the engine over Juggler through [invisible_core](https://github.com/oss-invisible/core). The engine itself is
Firefox with a patch series, released at
[firefox_antidetect_patch](https://github.com/oss-invisible/firefox_antidetect_patch).

`docs/` is the source of the published wiki. The rules of the code are in `docs/decisions/`, one file per rule, each
naming the test that fails when the code breaks it; the list is `docs/decisions/README.md`.

## Commands

```
python -m pytest <test file>               # the test file you changed
python scripts/run_e2e.py <firefox-binary> # the driver of the browser suites (`e2e.yml`; INVPW_BINARY_PATH names the binary)
invisible-playwright fetch                 # download and check the engine the core's seal names, print where it is
invisible-playwright version               # the wrapper, core and engine versions
git config core.hooksPath .githooks        # the pre-push hook: name scan, disclosure scan, identity check; no tests
```

The default suite, run by the job `unit` of `.github/workflows/tests.yml`, has no browser and excludes `slow` and
`e2e`.

## Every change

1. A branch, the change and its test. A defect is closed by a test that fails on the old code and passes on the fix,
   with a row in `ci/regressions.json`. GitHub runs the test of a new row on the parent of its fix, where it must fail
   by assertion (the format of a row is at the top of `scripts/ci_regressions.py` in invisible_core).
2. A behaviour of the fingerprint, the prefs, the launch or the protocol client changes in invisible_core, not here.
3. Push the branch and open a pull request: the `gate` job of `.github/workflows/tests.yml` decides, over the unit
   suite, the checks and the workflows it calls. The short check runs first and the suites start only if it is green;
   a push of a branch with no pull request runs the short check only. A browser test you add or touch runs fifteen
   times, and two outcomes on the same code are red. The suites a candidate engine must pass are in
   `ci/required-suites.json`.
4. A push of `main` and the merge queue do not run again what a green pull request already judged
   (`scripts/ci_round.py`): `gate` names the run that proved it. The install from the index (`user-install.yml`) is
   never reused.
