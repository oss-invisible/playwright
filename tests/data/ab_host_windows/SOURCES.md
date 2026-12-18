# Source of the fixture of run 49951965644

- what: Windows, the A/B verdict (`diff.json`) of the host oracle in the candidate run (suite wrapper.e2e.ab_host, leg win-x86_64)
- repository: oss-invisible/firefox_antidetect_patch
- run: 49951965644

| fixture | origin file | sha256 of the origin file | sha256 of the fixture | bytes |
|---|---|---|---|---|
| diff-49951965644.json | ab-host/diff.json | ee6ac087abc0a14a6039d2ffda4278b171f2cba2c462100e6b6315bfe95c0e02 (16109 bytes) | ce067e37c0f2fad2468cf95d6335f44db8683dd87f27cf28dcfd752f5e2f51c4 | 16166 |

## Reduction

It is the same as for the fixtures of tests/data/ab_host_linux. Nothing else of the file changes.

- **Users folder.** The first folder of the runner's profiles, `users`, is renamed `profiles` in every path (19 of them, all under the runner's own profile folder) and in the `user_root` of the file. The origin file holds no `profiles` text, so the folder is still found through `user_root`, and the row the script derives keeps the same name (the update state files are under ProgramData).

The row of `ci/ab-host-expected.json` is the output of `scripts/ci_ab_retail.py host-only --os windows` on this fixture, so its `diff_sha256` is the fixture's.
