# Contributing to invisible_playwright

Thanks for your interest in improving this project. Contributions are welcome via issues and pull requests.

- **Bug or idea?** Open an [issue](https://github.com/oss-invisible/playwright/issues/new/choose).
- **Security issue?** Do **not** open a public issue - see [SECURITY.md](SECURITY.md).

## Scope

This repository ships the **Python wrapper** (`invisible_playwright`) around a pre-built patched Firefox: the
`InvisiblePlaywright` sync and async API with its Playwright compatibility layer, the CLI, tests, docs, examples and
packaging.

Elsewhere:

- the fingerprint, the engine download and the browser protocol client, shared by every wrapper:
  [invisible_core](https://github.com/oss-invisible/core)
- the Firefox C++ source, new preferences of the patched binary and the spoofing logic itself: the engine, released at
  [firefox_antidetect_patch](https://github.com/oss-invisible/firefox_antidetect_patch). Issues are off there, so an
  engine bug is reported here.

## Development setup

To *use* the package you do not need any of this: see [Install](README.md#install). To work on the code, on
Windows x86_64 or Linux x86_64, with [uv](https://docs.astral.sh/uv/):

```bash
git clone https://github.com/oss-invisible/playwright.git
cd playwright
uv venv
source .venv/bin/activate  # Windows: .venv\Scripts\activate
uv pip install -e ".[dev]"
invisible-playwright fetch   # download the patched Firefox binary
```

## Running tests

`python -m pytest tests/test_<name>.py` runs the file you changed. The default selection excludes `slow` (builds a
wheel or an sdist, selected with `-m slow`) and `e2e` (needs the patched binary and a display; run by `e2e.yml`). The
markers are defined in `pyproject.toml`.

On a pull request a short check of a few minutes runs first, and the suites start only when it is green; a push of a
branch with no pull request runs the short check only. The verdict is the `gate` job of `tests.yml`.

## Pull requests

1. Fork and create a topic branch (`fix/...`, `feat/...`, `docs/...`), one logical change per pull request.
2. Add or update tests for any behaviour change. A browser test you add or change runs fifteen times in the pull
   request, and two outcomes on the same code are red.
3. Update `README.md` or `docs/` when you change behaviour a user can see.
4. Use [Conventional Commits](https://www.conventionalcommits.org/) (e.g. `fix(launcher): handle missing profile dir`).
5. Open it against `main`, fill in the template and link the issue. `gate` must be green before the merge.

## Reporting bugs

Search the [existing issues](https://github.com/oss-invisible/playwright/issues) and reproduce on the latest release.
If a site or a detector flags the browser, use the
[stealth detection form](https://github.com/oss-invisible/playwright/issues/new?template=03-stealth-detection.yml).
Include your OS and Python version, the output of `invisible-playwright version`, a minimal reproduction, what you
expected, what happened, and the logs.

## License

By contributing, you agree that your contribution is licensed under the license of this project (see [LICENSE](LICENSE)), and you grant the licensor named in its Required Notice a perpetual, worldwide, irrevocable, royalty-free license to use, modify, distribute and relicense your contribution, including under commercial terms. You confirm that the contribution is your own work, or that you have the right to submit it under these terms.
