# Source of the fixture of run 47107160488

- what: Linux, the A/B verdict (`diff.json`) of the host oracle in the candidate run
- repository: oss-invisible/firefox_antidetect_patch
- run: 47107160488

| fixture | origin file | sha256 of the origin file | sha256 of the fixture | bytes |
|---|---|---|---|---|
| diff-47107160488.json | diff.json | 571753a3327ea12be407bc19213a6b9dfdc482ecaf280bc493b7dad877bc08be (286470 bytes) | 286cd6c74c5d8c56776aa8ae3614b6617dc4bab913979af40a98daf5aa709ea5 | 286347 |

## Reduction

It is the same as for the fixtures of tests/data/ab_host_aa. Nothing else of the file changes.

- **Home folder.** The first folder under `/home/` becomes the same name under `/var/`, in every path, and the `user_root` of the file goes with it (`\home` becomes `\var`). The origin file holds no `/var/` path, so the folder is still found only through `user_root`, and the rows the script derives keep the same names.
- **Public addresses.** These become addresses of 203.0.113.0/24, one to one and in numeric order, from `.1`. There are 4 of them, all in the warm-up `net` of the two sides, and no rule reads them.

The rows of `ci/ab-host-expected.json` are the output of `scripts/ci_ab_retail.py host-only` on this fixture, so their `diff_sha256` is the fixture's.

# Source of the fixture of run 52178481848

- what: Linux, the A/B verdict (`diff.json`) of the host oracle in the run of the line (suite wrapper.e2e.ab_host, artifact invpw-evidence-host-52178481848-1), published engine firefox-79 (Firefox 159.0) against a candidate of Firefox 162.0.2
- repository: oss-invisible/playwright
- run: 52178481848

| fixture | origin file | sha256 of the origin file | sha256 of the fixture | bytes |
|---|---|---|---|---|
| diff-52178481848.json | ab-host/diff.json | a3e0c0d1e9653a69ef6f4814db683f12659ddb93d3e525c866a4bfa82a8dc294 (12047 bytes) | 45e3685c1671ff3b4ebb541ad965e4b68839d80de63abf2ab7d4e7f52ff57c13 | 12018 |

## Reduction

The same as for the other fixtures of this folder: the public addresses (13, all in the warm-up `net` of the two sides) become addresses of 203.0.113.0/24, one to one and in numeric order from `.1`, and `user_root` goes from `\home` to `\var`. Nothing else of the file changes.

The row of `ci/ab-host-expected.json` for the socket process is written by hand: `ci_ab_retail.py host-only` writes rows of files only. The row of `XLC_LOCALE` is the output of `derive_host_only` on this fixture (the command writes nothing on it, because it refuses the leaf of the process). The call stack of that access is from run 52186178233 of oss-invisible/playwright: GTK converting a window property to compound text, which makes libX11 look for its locale database. Which side of the comparison makes the difference, the Firefox version or what the core starts it with, is not measured: the probe of run 52185344219 saw the access with neither stock engine nor the candidate. The stock side of the row is measured, not read from the file: run 52185344219 of oss-invisible/playwright traced, on the same Xvfb with the same page, the engines of `archive.mozilla.org` and the candidate, and counted the children executed with `-contentproc ... socket`.

| engine | socket processes started |
|---|---|
| stock Firefox 159.0, linux x86_64 | 1 |
| stock Firefox 162.0.2, linux x86_64 | 0 |
| the candidate (Firefox 162.0.2) | 0 |
