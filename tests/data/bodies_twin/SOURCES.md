# Sources of the records of the bodies twin

The records of `tests/test_the_response_bodies_the_client_holds_are_not_read_by_a_page_e2e.py` (retail Firefox 159 and ours, as `_measure` returns them), reduced to the fields its
verdict reads, for `tests/test_the_bodies_twin_verdicts_see_the_defects.py`.

## The gate runs

- repository: oss-invisible/firefox_antidetect_patch
- workflow: published-gate (the gate on the bytes of the published firefox-74), series main 20587ac6, every run on the same engine and the same retail Firefox 159
- job: the leg `wrapper.e2e.stock_twin.bodies` of each system (Linux: ubuntu-24.04; Windows: windows-latest)
- the origin file, the one file of each artifact `evidence-wrapper.e2e.stock_twin.bodies-<system>`: `test_the_bodies_the_client_holds_leave_what_a_page_reads_as_on_retail.json`
- downloaded 2026-12-15 with `gh run download <run> --repo oss-invisible/firefox_antidetect_patch -n evidence-wrapper.e2e.stock_twin.bodies-<system> -D <folder>`

| fixture | run | wrapper | artifact id | verdict of the run's test | sha256 of the origin file (bytes) | sha256 of the fixture | bytes |
|---|---|---|---|---|---|---|---|
| gate-49535381093-linux.json | 49535381093 | 9691219c | 16878966367 | green | 5259d2ce2289890967821be43dc2d854475862b0bca37ce71e5d29596c52c975 (346798) | 86fb00cd4a254ccde64b28189159ae1940c3ea8c3a74b4148292cd67e9e5898f | 133113 |
| gate-49535381093-windows.json | 49535381093 | 9691219c | 16879017827 | green | 4db1b771c8b12e22a7a45d0fbdddc12c757b1eb83f0d94f169865c9b95c1d474 (365763) | 0f4befd9a011adaffb67325e6e5db54ed5b04e74501c399d21ec277bd7d5095d | 131772 |
| gate-49589094287-linux.json | 49589094287 | 5c49e886 | 16907741927 | green | 44cfb84734d06261a0486e77b2748b8a2c0554e130c0b06ce324f908b13cd5d1 (346484) | 938049d841806e31045fe936b148b815f8262dc79baea032c7d2acfa2f4b806b | 132778 |
| gate-49589094287-windows.json | 49589094287 | 5c49e886 | 16905833886 | green | 4e5d0d619760078fdcbfec12f8560ef36e5c24fc68d8690c6cce0185b3177349 (365868) | 55a160d0d1755177150284ec48e5732d8ee5c306757a7b85ab2c68a5840b81b3 | 131884 |
| gate-49603772095-linux.json | 49603772095 | 5c49e886 | 16911589867 | green | b71d03a24a83c877501d0c114589b1c33a5364032635876c4a9deb40ddd832cb (346474) | 0938534c4ff45ac6f2516e4daa9be11c63073e2458e08234ea16b2c1c0edf858 | 132795 |
| gate-49603772095-windows.json | 49603772095 | 5c49e886 | 16911548559 | green | ddbaa43793a40c901bf188f1a21b77eeac6976f87ef30eae3fab28080499f657 (365781) | 2f1b232c21a1f7636cb8b0135c4106c5a5d80a35da3d353e6c6f08ee5d59b40e | 131835 |
| gate-49629372938-linux.json | 49629372938 | 5222ae40 | 16925435066 | green | e1d5d158404b9c7c22b6047e3f6cbe35c8115c53c23af0bf4ce15d7f989df0a6 (346566) | 0d8ccb41c5d22f5440ae47788dc22a92e3765cfe1993f37c8f7e626d8060f8cc | 132864 |
| gate-49629372938-windows.json | 49629372938 | 5222ae40 | 16925240345 | red, "the difference is closed" | d5d3fdae70a76bf79f679cb245a74cdd67115d98a64a995ba7362620b2952471 (365860) | 333f263f1d85fd23194280ea400f61555987249537b8c9ccd5cd8818452bbdd5 | 131887 |

## The Windows 11 desktop

Not a GitHub run: three runs on a Windows 11 desktop, 15/12, of the measurement of this test at wrapper 5222ae40 with three launches in one run, each closed with its whole tree before
the next: retail Firefox 159 first (`retail`), ours second (`ours`, the published firefox-74) and retail Firefox 159 again third (`retail2`, an A/A control: the same browser launched
twice). The readings of (a) and (b) are made by the code of the test; the server also wrote a log of each request, and each browser made further readings after the rounds, which the
fixtures leave out. Headless. The process of pytest ran on every CPU (run 1), on 24 (run 2) and on 4 (run 3). The origin file is the `record.json` that the run wrote.

| fixture | browsers kept | sha256 of the origin file (bytes) | sha256 of the fixture | bytes |
|---|---|---|---|---|
| desktop-windows11-1.json | retail, ours, retail2 | 0b064b7afdcd09e52eb18f34c5898d021a9feebced782b535eaf775977b4ace9 (1960807) | f0498638df16dbc8e99bbccfbd9e11210392f62cd0443e97008de857ce7d5ef6 | 198406 |
| desktop-windows11-2.json | retail, retail2 | dd88a28ff4abda256d9c472caeb1d142cf3d02ce376a9a80c57ddb1f42146db9 (2679572) | 15ba76ef0d1eabf28e1bfda977ba776bc8281cfafd300d078cfa6d4f7e3aa9d2 | 132010 |
| desktop-windows11-3.json | retail, retail2 | 0ce6efb95a02d21ef2ed474e66aa181b279cd0bdf64c13050a3624d373efb540 (2674169) | 5b2d4f553d47a5941aba0824a538b6cf00e56f3e7a3eb97aad7577d69d61be79 | 131801 |

## Reduction

Each fixture is `{<browser>: <record>}` for the browsers named above, and each record keeps, as the origin file has them:

- `estimate`, `bodies`, `cached_requests`;
- `cache_hit`: for each stage (`before`, `after`) and each hit, `transferSize`, `encodedBodySize`, `decodedBodySize`, `zero_phases` and `duration` (the hit's `phases` are left out);
- `rounds`: for each round and each load (`small`, `big`), `load`, `count`, `sizes` and `durations`.

Everything else is left out: `scales`, `startup_work`, `statistics` (the test computes it again from the rounds and the hits with `_statistics`), and, of the origin files,
`case`, `known_difference` and what the desktop runs kept besides the browsers. JSON, `sort_keys`, compact, one line.

    reduce = lambda b: {"estimate": b["estimate"], "bodies": b["bodies"], "cached_requests": b["cached_requests"],
                        "cache_hit": {s: [{k: h[k] for k in ("transferSize", "encodedBodySize", "decodedBodySize", "zero_phases", "duration")} for h in b["cache_hit"][s]] for s in ("before", "after")},
                        "rounds": [{kind: {f: r[kind][f] for f in ("load", "count", "sizes", "durations")} for kind in ("small", "big")} for r in b["rounds"]]}

The test reads the time from the request to the response of each hit (`requestToResponse`) as a number, which these records do not have: every hit of every fixture has
`requestToResponse` among its `zero_phases` (Firefox 159 read 0 on each), and the unit test checks that and writes 0 when it loads a record. The files are unchanged.

Checked: `x` and `y` computed from the rounds of each gate fixture are the `statistics` of its origin file, for both browsers.

## The two jobs that read a longer load of ours

The fixtures `f419-windows.json` and `f419-linux.json`: the load of the SMALL page longer on ours than on retail, Windows 231.0 against 201.5 ms and Linux 88.0 against 82.0 ms. The verdict
must stay red on them when it takes the longer of two launches of retail. No run of CI launched retail twice: each fixture puts together `ours` and `retail` of one job and, as `retail2`,
the retail of the job of the same system in another run.

- repository: oss-invisible/firefox_antidetect_patch, workflow `gate-only`, runs 52185645581 (2026-12-27) and 52230791131 (2026-12-28)
- the origin file, the one file of each artifact: `test_the_bodies_the_client_holds_leave_what_a_page_reads_as_on_retail.json`

| fixture | `ours` and `retail`: run, artifact id | `retail2`: run, artifact id | sha256 of the fixture | bytes |
|---|---|---|---|---|
| f419-windows.json | 52230791131, 18024342204 | 52185645581, 18006113127 | f8920e4104f828af21e4fb5771f5376a0de7f1db57234df6eb77076279cfda3c | 219123 |
| f419-linux.json | 52185645581, 18007176933 | 52230791131, 18024158666 | 0fedb0601dbcfee257a8fcda7a8998e21f880de129c221bc9f57ca822d8c03e8 | 233133 |

| artifact id | sha256 of the origin file (bytes) |
|---|---|
| 18006113127 | 0a2529b1ea728ad0b2eae6a58fcfefcf86ac889bafb2357d1eb118735ad564f6 (416544) |
| 18007176933 | 76669bd9f1429a7622b5ced2ef80773c46703bd1cfd2be1ec6a936460664841d (402520) |
| 18024158666 | aa9d1bdb55761c5ce81db01e98794893727c96759c0d54e4dedba606f5a09a83 (402128) |
| 18024342204 | 4816046427d21da82a67e70ccade2bde73bbfbb8055f3b3e46e7447ea95f4b12 (414559) |

Reduction as below, with `requestToResponse` kept: these hits read it as a number.
