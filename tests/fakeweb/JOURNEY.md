# Profile P4: the user journey

`scripts/run_fakeweb.py --profile p4 --binary PATH` walks 17 steps a person would make (click, hover, scroll, back,
forward, a popstate filter, a `target=_blank` tab, a download, a keyboard search, a sign-in, sign out, "load more") over a
small multi-page site (`journey_site.py`), with stock Firefox first and our engine right after, both driven by the stock
Playwright client. The verdict (`profile_p4.verdict`) compares, step by step, ok, url, title, marker, cookie names,
history length, open pages, `networkidle` and the step's own values. Chromium is not part of it. Time is never compared.

The two origins are two different sites: `127.0.0.1:<port>` (the site; cookies and sign-in) and `localhost:<port>` (partner
page and ad frames). Two ports of one host would be one site, and an "other origin" frame of the same site would never leave
the page's process.

## The noise is deterministic

Every slow response is held by the server until an event releases it (a `/release` from the page, or the walk reaching a
step), never by a timer; nothing is aborted or removed while its request is in flight; the page's own fetch chain does not
use timers. Stock Firefox then gives the same `networkidle` vector on every run. Two pages stay "not idle" on purpose, and
pages.json (`journey_p4.not_idle_steps`) declares which steps: the category page holds a fetch until step 9 (steps 7, 8), the
search results hold a KEEPALIVE fetch until step 13 (step 12): a client that does not count a keepalive request as in flight
is red there. The page starts that fetch from a task after `load`, never while it is parsed (the commit of a document can be
told after a request started during parsing, on the reference Juggler too): the step tests the rule, not that race.

## Known difference from stock Firefox, in our favour

A fetch that the page aborts can end on stock Firefox without a `requestfinished` and without a `requestfailed` event: it
stays in flight for ever and holds `networkidle` back. Our client closes such a fetch with `requestfailed`. This is kept as
it is (the correction of a standard API); the noise avoids the case (its aborts cannot race: the server has sent the headers
before the page aborts), so the verdict does not depend on it.

## No outcome is decided by a time

The only time of the journey (profile P4) and of the hard pages (profile P2) is the hang guard (`profile_p4.HANG_GUARD_MS`, 120 s), and a wait that reaches it is red and
says what was seen. A step ends idle (the client reports `networkidle`), busy (a request held until a later step is open for the client and the client has heard the end of every
request the site closed in the step) or hung (neither within the guard, the noise never declared done, or a wait failed). A press of back or forward waits for the client's
own answer, one press, and is pressed again only when the client answered and the URL did not change (a count, `max_presses`). The requests a page sends as it is left are
waited for on the events of the site (`journey_site.State.cond`): the two of a closed tab, the two of each page of the context as it closes, and, in a traced walk, the two of
each document the walk left before the site's events are read; the guard reached is red with how many came out of how many. A P2 load ends idle, unsettled (the only open request
is one pages.json `stock_firefox_may_lose` names, the fake server saw the browser close its connection, and the client has heard the end of every other request the server closed) or hung. A
stock step or load that hung is a broken control, one of ours is a fail.

## A stock client that loses its networkidle event

On a step declared idle the stock client sometimes does not report `networkidle` although nothing is open and nothing happens (a fault
of the control, kept in `tests/fakeweb/p4_stock_lost_networkidle.json`). `profile_p4.judge` is the one function that decides, and
`run_fakeweb.py` and `fakeweb_p4_report.py` both call it. Our browser is always compared with the state pages.json declares. A round of
stock is a lost event, counted and printed as `stock lost its networkidle event` and not red, only when ALL hold, from the evidence of that
round: the step is declared idle; stock was busy; no request of the stock client was open at the limit; no client event in the last N
seconds before the limit, N being how long the stock client itself waits for networkidle (`read_stock_idle_quiet_s`, read from its driver);
stock has at least one other round on the step and every other round idled. Two such rounds on a step, a run of a single round, or evidence
that is missing or not whole, stay a broken control.

## The evidence of who starts a navigation

For both legs and every round the run keeps what tells who started each navigation: the Referer and the four `Sec-Fetch-*` headers of every
request as the site saw them (`State.records`), the log of the client's driver (`pw:api` and `pw:protocol`, every call of the client and every
protocol message), and the engine's log of the document loads the parent opens and of what session history does with them (`DocumentChannel`,
`SessionHistory`). The logs are one file per process, cut by round into `<out>-evidence/<leg>/round<N>/` (`round0` holds the launch), or into
`<DIR>/<leg>/round<N>/` with `--moz-log-dir DIR`, which also adds the engine's input log. It is never compared: it is there to be read.

## The workflow

`.github/workflows/fakeweb.yml` runs the journey (profile P4) and the hard pages (profile P2) as four legs, a profile on a system each
(Linux under Xvfb, Windows), on the published engine, with Playwright's own Firefox of the pinned version as the control: stock first, ours
second, one browser at a time, three walks for the journey (`--repetitions 3`). The step summary has one table per walk (step, stock ok / idle,
ours ok / idle, equal or different), the FAIL lines and whether the control is sound (`scripts/fakeweb_p4_report.py journey`). A leg is red
when ours differs on a step of a walk whose control is sound, and red with another message when a control is broken. A second step walks once with
`--trace` and prints, from `scripts/fakeweb_p4_report.py trace`, the resource types the client reported for `sendBeacon` and how many keepalive
requests the client reported against the server's count. The one verdict of the workflow is the job `fakeweb verdict`. The candidate of the engine
runs `scripts/run_fakeweb.py --binary` on its own binary.
