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

# Source of the fixture of run 50675546842

- what: Windows, the A/B verdict (`diff.json`) of the host oracle in the candidate run (suite wrapper.e2e.ab_host, leg win-x86_64, job 156386888127, artifact `wrapper.e2e.ab_host-windows`, file `ab-host/diff.json`)
- repository: oss-invisible/firefox_antidetect_patch
- run: 50675546842

| fixture | origin file | sha256 of the origin file | sha256 of the fixture | bytes |
|---|---|---|---|---|
| diff-50675546842.json | ab-host/diff.json | 9cc1f951748cf0a28aac72bd056562d9f6b36b44893c804517adca201db1520d (14830 bytes) | 05ad6f697da40b3e83156cebc1a5ae6a80c5e12fd93cdfa0d304d0f817408de9 | 14887 |

## Reduction

The same as for the fixture of run 49951965644 above, and nothing else of the file changes.

- **Users folder.** `users` is renamed `profiles` in every path (19 of them, all under the runner's own profile folder) and in the `user_root` of the file. The folder is still found through `user_root`, and the row the script derives keeps its name (`c:\windows\system32\speech\common\sapi.dll`, not under the profile).
- The origin file holds no public address, so no address is replaced.

The row of `ci/ab-host-expected.json` for `sapi.dll` is the output of `scripts/ci_ab_retail.py host-only --os windows` on this fixture, so its `diff_sha256` is the fixture's. The A/B of the run is red on this one leaf only, in seeds 0, 2, 4 and 56 (the same sides in each: published absent, candidate loaded by the parent process).

# Source of the fixture of run 51167766658

- what: Windows, the A/B verdict (`diff.json`) of the host oracle in the candidate run (suite wrapper.e2e.ab_host, leg win-x86_64, job 158090838841, artifact `wrapper.e2e.ab_host-windows`, file `ab-host/diff.json`)
- repository: oss-invisible/firefox_antidetect_patch
- run: 51167766658

| fixture | origin file | sha256 of the origin file | sha256 of the fixture | bytes |
|---|---|---|---|---|
| diff-51167766658.json | ab-host/diff.json | 85c5108e81e899aa7bd6a665a3d5f14db967b01a9686a3bb75f133baf8ba6112 (29979 bytes) | cf0116e4f02f089198185b393467d75a728e2b30d7ce243e6804a63fea5c152e | 30045 |

## Reduction

The same as for the fixture of run 49951965644 above, and nothing else of the file changes.

- **Users folder.** `users` is renamed `profiles` in every path (22 of them, all under the runner's own profile folder) and in the `user_root` of the file. The folder is still found through `user_root`, and the rows the script derives keep their names (the colour files are under the Windows folder).
- The origin file holds no public address, so no address is replaced.

The four rows of `ci/ab-host-expected.json` are the output of `scripts/ci_ab_retail.py host-only --os windows` on this fixture, so their `diff_sha256` is the fixture's. The A/B of the run is red on these four leaves only, in seeds 0, 2, 10, 56, 323, 666 and 2494.

# Source of the fixture of run 51228374371

- what: Windows, the A/B verdict (`diff.json`) of the host oracle in the gate run (suite wrapper.e2e.ab_host, leg win-x86_64, job 158236125399, artifact `wrapper.e2e.ab_host-windows`, file `ab-host/diff.json`)
- repository: oss-invisible/firefox_antidetect_patch
- run: 51228374371

| fixture | origin file | sha256 of the origin file | sha256 of the fixture | bytes |
|---|---|---|---|---|
| diff-51228374371.json | ab-host/diff.json | 231cd145ee0169d5f0c1e292179a47d45a7c4d069cfbea10f05bf97dfb04d55b (38125 bytes) | bb5cd1d4a95f06695760eee245c55e9f36e7ec9e50ebb8439e63230cc0171b9a | 38233 |

## Reduction

The same as for the fixture of run 49951965644 above, and nothing else of the file changes.

- **Users folder.** `users` is renamed `profiles` in every path (35 of them, all under the runner's own profile folder) and in the `user_root` of the file. The folder is still found through `user_root`, so the row the script derives names the profile folder as `<profile>`.
- The origin file holds no public address, so no address is replaced.

The row for the local application data folder (in `ci/ab-host-expected.json` while the published set created the folder) is the output of `scripts/ci_ab_retail.py host-only --os windows` on this fixture, so its `diff_sha256` is the fixture's. The A/B of the run is red on this one leaf only, in seeds 0, 2, 10, 56, 323, 666 and 2494.

# Source of the fixture of run 51301031643

- what: Windows, the A/B verdict (`diff.json`) of the host oracle in the candidate run (suite wrapper.e2e.ab_host, leg win-x86_64, job 158530699854, artifact `wrapper.e2e.ab_host-windows`, file `ab-host/diff.json`)
- repository: oss-invisible/firefox_antidetect_patch
- run: 51301031643

| fixture | origin file | sha256 of the origin file | sha256 of the fixture | bytes |
|---|---|---|---|---|
| diff-51301031643.json | ab-host/diff.json | 719f82cbae0a772806487a4b48d4c912a712a2b6c62832e0b5ec9784fe3ff833 (30449 bytes) | a26f977a0384737e60a88bab42dcffef208711fe43c77306349e088873f77e3d | 30527 |

## Reduction

The same as for the fixture of run 49951965644 above, and nothing else of the file changes.

- **Users folder.** `users` is renamed `profiles` in every path (26 of them, all under the runner's own profile folder) and in the `user_root` of the file. The row the script derives keeps its name (`c:\windows\system32\drivers\etc\hosts`, not under the profile).
- The origin file holds no public address, so no address is replaced.

The row of `ci/ab-host-expected.json` for the hosts file is the output of `scripts/ci_ab_retail.py host-only --os windows` on this fixture, so its `diff_sha256` is the fixture's. The A/B of the run is red on this one leaf only, in seeds 0, 2, 10, 56, 323, 666 and 2494.

# Source of the fixture of run 52005971726

- what: Windows, the A/B verdict (`diff.json`) of the host oracle in the candidate run (suite wrapper.e2e.ab_host, leg win-x86_64), published engine firefox-79 (Firefox 159.0) against a candidate of Firefox 162.0.2
- repository: oss-invisible/firefox_antidetect_patch
- run: 52005971726

| fixture | origin file | sha256 of the origin file | sha256 of the fixture | bytes |
|---|---|---|---|---|
| diff-52005971726.json | ab-host/diff.json | e3f3a5f910f0f68bf9e4b6bc87c1c7fecb4143a91af0e8456da685af700360fc (21709 bytes) | f421f25a3fba9c0dcec7d9defe246731dc6196eca02d9e7e399daffa9a805337 | 21772 |

## Reduction

The same as for the other fixtures of this folder: the folder `users` is renamed `profiles` in every path and in the `user_root`. Nothing else of the file changes.

The row of `ci/ab-host-expected.json` for the socket process is written by hand: `ci_ab_retail.py host-only` writes rows of files only, and `derive` needs a capture of retail windowed made by `ci_ab_host.py retail`. The retail side of the row is read from the binary of Mozilla:

| retail build | what | value |
|---|---|---|
| Firefox 162.0.2, win64 en-US, BuildID 20261218144139 | sha256 of `Firefox Setup 162.0.2.exe` (the line of Mozilla's SHA256SUMS) | 5c5920bc40f1bc130adfefa1a97ccf39153f9fac7ebcacbb40788f605a7d7b93 |
| the same | sha256 of `core/xul.dll` | 94c816c39078945e0f93bb82dfb9c861f929cd6f1a2709fb6bf0533c3a1f73b2 |

| count of the bytes in `xul.dll` | retail 162.0.2 | a build of Firefox 159.0 |
|---|---|---|
| `PSocketProcess::Msg_` | 0 | 59 |
| `SocketProcessParent` | 0 | 3 |
| `network.process.enabled` | 0 | 1 |
| `PContent::Msg_` (control) | 298 | 298 |
| `PRDD::Msg_` (control) | 23 | 23 |
