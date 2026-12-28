"""The executor of one cell of the network matrix "our browser against retail Firefox 162" in the dual-stack lab: it opens a browser, visits the destinations of the lab, reads what a page reads and writes a JSON. It judges nothing.

    python tests/_dualstack_cells.py run --side retail|ours|ours-remote --case FILE --out FILE
    python tests/_dualstack_cells.py model --side retail|ours --case FILE --out DIR

It runs INSIDE the network of a case: on Linux as ``ip netns exec <namespace> python tests/_dualstack_cells.py run ...`` (the namespaces of ``_dualstack_lab``), on Windows directly. The file that
judges reads the output; nothing here compares a side with the other, and a value that could not be read is the word ``unmeasured``, never a value.

THE SIDES. ``retail``: Firefox 162 through Marionette on a display of its own (``_retail_reference``: ``RetailSession`` with the capability ``acceptInsecureCerts`` and the prefs of the case in its
profile; with a ``ca_bundle`` its profile trusts the CA of the lab through files put in it before it starts, ``open_retail``, as ours does). ``ours``: the wrapper in process (``InvisiblePlaywright``, ``ignore_https_errors=True``; with a ``ca_bundle`` it starts on a profile whose database of roots the retail browser prepared with the same ``trust_roots``, ``open_ours``). ``ours-remote``: ``launch_server`` of the wrapper and a stock Playwright client that connects to it over
the WebSocket, the road of the clients in production (with a ``ca_bundle`` it starts on a NEW profile that trusts the CA of the lab as ours does, ``open_ours_remote``). The same JavaScript runs in the loaded document of each side; the retail side reaches the page's own world through a script element (a Marionette
script runs in a sandbox, where what a page keeps in ``window`` is not kept).

THE CASE (a JSON object; ``parse_case`` is the one place that reads it and refuses what it does not know):

* ``name``; ``road``: ``{"kind": "direct"}`` or ``{"kind": "http"|"https"|"socks5"|"socks4", "host", "port", "user"?, "password"?}``;
* ``destinations``: some of ``dual``, ``v6only``, ``v4only``, ``lit6``, ``lit4`` (``https://<host>:<site_port>/family``) and ``h3hint`` (``https://h3hint.test/family`` at ``hint_port``, no port in the address
  when it is 443); ``h3_visits``: how many visits MORE than the first one a destination may get while the answer is not HTTP/3 (a count, never a time); the visit n asks ``?v=n``, and the log of the sites records that query of each request: it binds a request over QUIC to its visit;
  ``quic_road``: whether the network of the case carries UDP to the site (the matrix computes it, ``_dualstack_matrix.quic_road``); only then (and with ``h3_visits`` > 0) are the visits of a destination repeated until the log of the sites records a request of the page over QUIC, with one more visit to confirm, whatever the number of visits (``visit_until_quic``);
* ``udp_stun`` (ours only): the ``udp_stun_servers`` of the launch of ours, ``"ip:port"`` for IPv4 and ``"[ip]:port"`` for IPv6 (``exit_stun_servers``; the lab's STUN: in every cell of ours on Linux, in the e1 cells on Windows), the STUN servers the core measures the exit from; the retail browser is given nothing;
* ``webrtc``: null or ``{"permission": bool, "stun": ["name", "lit4", "lit6"], "stun_port": N}``; ``session``: read the zone and the language; ``prefs``: prefs set in BOTH browsers (the retail's profile,
  the ``extra_prefs`` of ours) and recorded in the output; ``declaration``: a value of ``STEALTHFOX_WEBRTC_NETWORK`` for the launch of ours; ``contexts``: more contexts of ours, each with a road of
  its own, its destinations and, when it asks one, a ``webrtc`` gathering on the page of its own road; ``ca_bundle`` and ``geoip_mmdb``: put in the environment of the process of the core (``REQUESTS_CA_BUNDLE``, ``STEALTHFOX_GEOIP_MMDB``); ``seed``: the seed of ours; ``profile_model``: the directory of a model profile (``model`` made it, see below): the run is a browser that comes back, on a copy of it (retail and ours in process); ``first_startup`` (retail only, never with a ``profile_model``): the run is retail on a NEW profile started with the command-line flag ``-first-startup`` (see below).; ``model_reads``: the reads of what the rollouts of Nimbus change for a page, made once on the document of the first visit of the first destination (``measure_model``; the output has the key ``model`` only for a case that asked).

THE OUTPUT (fixed keys, ``new_record``): ``side``, ``case``, ``prefs_that_differ``, ``tls``, ``launch`` (``ok``; ``returned_seconds``, the seconds from the start of the browser of the run, ``launch_starts``, to the return of its launch, failed or not; and, when it failed, the class and message of the error: no visit is made), ``contexts_opened`` (``{context name: seconds}``, only when the case has ``contexts``: the seconds ``Opened.new_tab`` took to give the page of that context, read the same way), ``visits_ended`` (a list of ``{context, dest, wall}`` in the order the visits of each destination ended, ``note_visits_ended``: the moments the questions of the machine's resolver are cut at), ``visits`` (context, destination,
n, outcome ``ok`` | ``error:<code of the error page>`` (``error:<name of the failure>`` where the tab showed no page) | ``unmeasured``, family, protocol, next hop; and, for a navigation that failed, ``error_page`` (the code) and ``error_name`` (the name), None where the side did not read it), ``webrtc``, ``session``, ``errors``; and ``road``, ``declaration`` (what the case asked for), ``exit_udp`` (what the core reports of the UDP of the exit of ours in process, ``exit_udp_record``; None for retail and ours-remote: retail has no core, and the served browser measures in the process of the server, which the run cannot read); ``context_webrtc`` (``{context name: the webrtc of that context}``) only when a context asked for a gathering (its ``webrtc``). A candidate of
WebRTC is written as type, protocol, family, port, related port and the CLASS of its address: ``mdns`` (a ``.local`` name), ``<client>.lan4`` / ``<client>.lan6`` and ``<router>.wan4`` / ``<router>.wan6`` (the
addresses of the plan of ``_dualstack_lab``), ``private`` (any other private address), ``other``. The address itself is never written, in the record or in an error (``redact``).

THE PREFS OF THE BUILD (``read_prefs``): the names of prefs whose value the browser UNDER TEST holds are written in the record, ``build_prefs`` = ``{name: {"branch": "effective", "value": V}}`` (``V`` is ``unmeasured`` where the
pref could not be read; ``errors`` says why). The retail side reads them once, from chrome through its Marionette, after its launch. Ours has no Marionette in the run (``-marionette`` would change what a page reads), so the
command ``prefs`` launches ours ONCE MORE, before the run and outside it, as the run launches it (the same kind of profile) plus the four things of ``PREFS_LAUNCH_DIFFERENCES``, with Marionette (``read_ours_prefs``), reads the same pref the same way and closes it; the record of the run is given ``build_prefs`` by whoever ran the command.

THE MODEL (``model``): a browser that has run before is enrolled by Nimbus in the rollouts of the record of the day (Happy Eyeballs among them) when it starts, while one on a new profile receives them seconds after it starts, racing its
first page. The runs that ``he.control`` judges come back: ``model`` runs launch 1 on a new profile that trusts the CA of the lab, lets Nimbus enrol from the record the lab pins, ends the browser cleanly and leaves its profile in ``--out``
(``prepare_nimbus_model`` for retail, ``prepare_ours_model`` for ours); the file ``<out>.result.json`` says what was made. A model with no active enrollment that sets ``network.http.happy_eyeballs_enabled`` is refused. A run with a
``profile_model`` is launch 2, on a copy of it, and its record has a ``timeline`` (``start_timeline``).

THE MARK. A run of ours in process on a road that is a proxy (``mark_channel`` true in its case, which ``execute`` writes and only for that run) writes ``lab.MARK_REQUEST`` alone on its standard output once its launch has returned
and before its first page (``open_ours``, ``ask_for_mark``), and waits for the answer line of its parent on its standard input: the parent asks every process of the fake proxies for a mark (``lab.MARK_COMMAND``) and answers
``lab.MARK_ANSWER``. A run without the channel (``mark_channel`` absent or false, the executor run by hand) asks nothing and waits for nothing; a case that has it where the run could not ask is refused.

THE FIRST STARTUP. ours-remote (``launch_server``) serves no persistent profile, so it cannot come back and stays on a new profile; its retail reference is retail on a new profile as well, started with ``-first-startup``: on a profile
that Firefox sees as new the flag makes it hold the first window until Normandy.init ends, which includes the first Nimbus update (``FirstStartup.sys.mjs``; ``BrowserContentHandler.sys.mjs`` 706-712), bounded by the pref
``first-startup.timeout``. The run waits for nothing: the first window is the event (Marionette answers once it exists), and the record's ``timeline`` (``first_startup_timeline``) says what the rollout pref held at that moment.

No address is written as text here: the classes are built from the plan of the lab, the STUN servers from ``_dualstack_services``.
"""
from __future__ import annotations

import argparse
import contextlib
import ipaddress
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse
from pathlib import Path
from typing import Any, Callable, Dict, Iterator, List, Optional, Sequence, Tuple
from unittest import mock

import _crash_cores
import _dualstack_heorder as heorder
import _dualstack_lab as lab
import _dualstack_nimbus as nimbus
import _dualstack_phases as phases
import _dualstack_services as services
import _retail_reference as retail
from _lab_pki import TRUST_DATABASE_FILES  # noqa: F401  (also read as ``cells.TRUST_DATABASE_FILES``; defined where the lab CA is)
import _marionette
from _stock_twin import OwnDisplay
from _waits import wait_until
from invisible_core import environment as core_environment
from invisible_core.prefs.network import ROLLOUTS

SIDES = ("retail", "ours", "ours-remote")
ROAD_DIRECT = "direct"
PROXY_KINDS = ("http", "https", "socks5", "socks4")
#: The destinations of a case: the five of the lab and the site that carries an HTTPS record.
DESTINATIONS = tuple(lab.DESTINATIONS) + ("h3hint",)
#: The destination whose name the zone of the lab does not have (NXDOMAIN): a case may ask for it, and no workload of the matrix visits it unless it names it. Its page is at the port of the site as every site's, so it needs ``site_port``.
NXDOMAIN_DESTINATION = lab.NXDOMAIN_KEY
SITE_DESTINATIONS = tuple(lab.DESTINATIONS) + (NXDOMAIN_DESTINATION,)
HINT_DESTINATION = "h3hint"
STUN_KINDS = ("name", "lit4", "lit6")
DEFAULT_CONTEXT = "default"
DEFAULT_SEED = 42

#: What the output says where a value could not be read.
UNMEASURED = "unmeasured"
OUTCOME_OK = "ok"
H3 = "h3"
TLS_RETAIL = "acceptInsecureCerts"
#: What the output says of the retail browser when the CA of the lab was also imported into its profile as a trusted root (a user who installed a root).
TLS_RETAIL_CA = "acceptInsecureCerts+trusted_ca"
TLS_OURS = "ignore_https_errors"
#: What the output says of ours when the CA of the lab is also a trusted root of its profile, as it is of the retail one (``TLS_RETAIL_CA``): the browser's own requests (the DoH ones, of the default context) trust it too, not only the pages.
TLS_OURS_CA = "ignore_https_errors+trusted_ca"
#: What the record of each side says of its TLS when the case has a ``ca_bundle``: every side starts on a profile that trusts the CA of the lab (retail ``trusting_retail_model``, ours and ours-remote ``trusting_profile``). One table, read by
#: ``run_side`` and by ``_dualstack_matrix._launch``.
TLS_WITH_CA = {"retail": TLS_RETAIL_CA, "ours": TLS_OURS_CA, "ours-remote": TLS_OURS_CA}
#: The capability of the retail session that accepts the certificates of the lab's authority.
RETAIL_CAPABILITIES = {TLS_RETAIL: True}

#: What a page of the lab is asked to say, and the deadlines of the waits: a navigation, and the end of the ICE gathering (the event ``icegatheringstatechange`` to ``complete``, or ``iceconnectionstatechange`` or ``connectionstatechange`` to ``failed``; the deadline only ends a hang).
GOTO_MS = 60000
WEBRTC_DEADLINE_S = 90.0
SETTLE_DEADLINE_S = 30.0
#: The end of the reads of the Nimbus rollouts (``measure_model``): the state of the page says ``done`` when the last promise settled (no timer of the page); the deadline only ends a hang.
MODEL_DEADLINE_S = 60.0
#: The deadline of the repeated visits that look for the use of QUIC after an Alt-Svc: the event is a request over QUIC in the log of the lab, the deadline only ends a hang.
QUIC_DEADLINE_S = 30.0
PAUSE_MS = 200
#: How a reading says that a guard of time ended a wait before the event that decides it came: ``blocked: <what was seen, and which event did not come within the guard>``. It is never a classification of the page: the
#: matrix reads it as a reading that was not measured (ours: a difference no entry can declare; retail: a broken control), and a run that has it never agrees with a reading of retail.
BLOCKED = "blocked:"
#: The names Mozilla gives a navigation of the top level that ends with the page of the error in the tab (``about:neterror``): the only names after which ``read_visit`` waits for that page. Taken from the build 159
#: (the branch port/159-phase4 of the source of the engine), ``nsDocShell::FilterStatusForErrorPage`` (docshell/base/nsDocShell.cpp:6173-6253): the list of the errors shown only on the top level (:6178-6191, 14 names, with the
#: condition ``aIsTopFrame || aUseErrorPages`` at :6192; a lab navigation is one) and the list of the errors shown for any frame (:6196-6219, 28 names, the last one ``NS_ERROR_INVALID_CONTENT_ENCODING`` at :6218); any other status is
#: ``return NS_OK`` (:6252), and ``DisplayLoadError`` is only called when the filtered status is an error (:6359-6366), so the tab is left where it was and no page comes.
#: ``NS_ERROR_PORT_ACCESS_NOT_ALLOWED`` brings its page by the other road, the refusal of ``DoURILoad`` shown by ``DisplayLoadError`` (:9028; juggler/tests/navigation_refused_before_a_channel.test.mjs:5-11). Left out on purpose:
#: the codes of the module security (``NS_ERROR_GET_MODULE(aStatus) == NS_ERROR_MODULE_SECURITY``, :6219) are no ``NS_ERROR_*`` name for ``error_name`` (it reads them as no name), ``NS_ERROR_UNKNOWN_PROTOCOL`` (a page only for a load
#: that the browser itself or an add-on triggers, :6224-6240) and ``NS_ERROR_DOCUMENT_NOT_CACHED`` (a history load, :6242-6250). Extracted, none by memory, with
#: ``git -C D:/ff/source show 0a66b542bfc:docshell/base/nsDocShell.cpp | sed -n 6178,6219p | grep -o "NS_ERROR_[A-Z0-9_]*" | grep -v "^NS_ERROR_GET_MODULE$\|^NS_ERROR_MODULE_SECURITY$" | sort -u`` (42 names: 14 + 28), and the one of :9028 (43).
ERROR_PAGE_NAMES = frozenset({
    "NS_ERROR_BASIC_HTTP_AUTH_DISABLED",
    "NS_ERROR_BLOCKED_BY_POLICY",
    "NS_ERROR_CONNECTION_REFUSED",
    "NS_ERROR_CORRUPTED_CONTENT",
    "NS_ERROR_DOM_BAD_URI",
    "NS_ERROR_DOM_COEP_FAILED",
    "NS_ERROR_DOM_COOP_FAILED",
    "NS_ERROR_DOM_INVALID_HEADER_VALUE",
    "NS_ERROR_FILE_ACCESS_DENIED",
    "NS_ERROR_FILE_NOT_FOUND",
    "NS_ERROR_HARMFULADDON_URI",
    "NS_ERROR_HARMFUL_URI",
    "NS_ERROR_INTERCEPTION_FAILED",
    "NS_ERROR_INVALID_CONTENT_ENCODING",
    "NS_ERROR_MALFORMED_URI",
    "NS_ERROR_MALWARE_URI",
    "NS_ERROR_NET_EMPTY_RESPONSE",
    "NS_ERROR_NET_ERROR_RESPONSE",
    "NS_ERROR_NET_HTTP2_SENT_GOAWAY",
    "NS_ERROR_NET_HTTP3_PROTOCOL_ERROR",
    "NS_ERROR_NET_INADEQUATE_SECURITY",
    "NS_ERROR_NET_INTERRUPT",
    "NS_ERROR_NET_RESET",
    "NS_ERROR_NET_TIMEOUT",
    "NS_ERROR_NET_TIMEOUT_EXTERNAL",
    "NS_ERROR_NET_UNCLEAN_SHUTDOWN",
    "NS_ERROR_OFFLINE",
    "NS_ERROR_OS_LOCAL_NETWORK_ACCESS_DENIED",
    "NS_ERROR_PHISHING_URI",
    "NS_ERROR_PORT_ACCESS_NOT_ALLOWED",
    "NS_ERROR_PROXY_AUTHENTICATION_FAILED",
    "NS_ERROR_PROXY_BAD_GATEWAY",
    "NS_ERROR_PROXY_CONNECTION_REFUSED",
    "NS_ERROR_PROXY_FORBIDDEN",
    "NS_ERROR_PROXY_GATEWAY_TIMEOUT",
    "NS_ERROR_PROXY_NOT_IMPLEMENTED",
    "NS_ERROR_PROXY_TOO_MANY_REQUESTS",
    "NS_ERROR_REDIRECT_LOOP",
    "NS_ERROR_UNKNOWN_HOST",
    "NS_ERROR_UNKNOWN_PROXY_HOST",
    "NS_ERROR_UNKNOWN_SOCKET_TYPE",
    "NS_ERROR_UNSAFE_CONTENT_TYPE",
    "NS_ERROR_UNWANTED_URI",
})
#: The query of the document the WebRTC read runs on: the visit number 0, never a visit of the output.
WEBRTC_VISIT = 0

#: The prefs that give a page the microphone without a prompt and make the devices fake ones: the same in both browsers when the case asks for the permission. Firefox 159 hides the host addresses
#: behind mDNS names unless the window is actively capturing or has a persistent permission (``PeerConnectionImpl::GetPrefObfuscateHostAddresses``, PeerConnectionImpl.cpp:4607-4620, through
#: ``MediaManager::IsActivelyCapturingOrHasAPermission``, MediaManager.cpp:4339-4363); a fake device counts as capturing only with ``media.navigator.permission.fake``
#: (``DeviceListener::CapturingAudio``, MediaManager.cpp:4952-4957), so without it the stream is granted and every host stays an mDNS name. The page keeps the stream alive (``window.__cellStream``)
#: from before the connection is made until the gathering ends.
MEDIA_PREFS = {"media.navigator.permission.disabled": True, "media.navigator.permission.fake": True, "media.navigator.streams.fake": True}
#: The prefs both browsers always get. Firefox 159 turns HTTP/3 off, and closes the QUIC connection, when the certificate chain of a connection does not end on a built-in root
#: (``Http3Session::Authenticated``, netwerk/protocol/http/Http3Session.cpp:2791-2808, with ``network.http.http3.disable_when_third_party_roots_found`` true, its default): the root of the lab cannot be a
#: built-in one, so with the default no browser would ever reach HTTP/3 here and the server would never see a QUIC handshake. A user whose site has a certificate of a built-in root has HTTP/3.
HTTP3_PREFS = {"network.http.http3.disable_when_third_party_roots_found": False}

#: For a session that keeps Marionette's recommended prefs (``marionette_recommended`` True: the oracle lab's twins, not the dual-stack lab): the prefs put back to the value a user's Firefox has. Marionette sets
#: its recommended prefs on the default branch, among them ``network.captive-portal-service.enabled`` false (RecommendedPreferences.sys.mjs:372) and ``network.connectivity-service.enabled`` false (:375): a Firefox that
#: is not driven by Marionette has both ON (modules/libpref/init/all.js:3261; browser/app/profile/firefox.js:1492), and the connectivity check decides whether a channel asks the HTTPS record of its origin
#: (netwerk/protocol/http/nsHttpChannel.cpp:1062-1069). A pref of the user branch shadows the one Marionette sets.
RETAIL_RESTORED_PREFS = {"network.captive-portal-service.enabled": True, "network.connectivity-service.enabled": True}
#: The retail browser of the lab is launched with ``remote.prefs.recommended`` false (``LAB_RETAIL_PREFS``): Marionette then applies none of its recommended prefs
#: (``RecommendedPreferences.applyPreferences``, remote/shared/RecommendedPreferences.sys.mjs:528), which would otherwise change many defaults of a user's Firefox on the default branch (the connectivity and
#: captive portal services off, Safe Browsing, telemetry, Normandy, the update of search and of add-ons, ``dom.disable_open_during_load``...). What is left in the profile is the state the core declares for ours
#: (``LAB_DECLARED_STATE``, read from the core, never typed here) and ``LAB_RETAIL_DIFFERENCES``: every pref the retail profile holds that a Firefox of a user does not, with the reason; a test reads the profile of the
#: running browser against the two (``retail_profile_problems``, in the control of the matrix).
#: The declared state is the one the core writes into the profile of ours before the window exists: the first-run pages and the default-browser check off, the launch-on-login decision taken, the terms of use
#: accepted (``browser.preonboarding.enabled`` false, ``termsofuse.accepted*``), the updater off, and the prefs of the rollouts of Mozilla that reach the whole release channel (``ROLLOUTS``: a user's Firefox has them on). The newtab is not declared by the core (``browser.newtab.preload`` stays the default unless the caller asks), so the
#: retail profile holds nothing of it.
LAB_DECLARED_STATE = ("app.update.auto", "browser.aboutwelcome.enabled", "browser.preonboarding.enabled", "browser.shell.checkDefaultBrowser", "browser.startup.upgradeDialog.enabled",
                      "browser.startup.windowsLaunchOnLogin.alreadyApplied", "startup.homepage_welcome_url", "termsofuse.acceptedDate", "termsofuse.acceptedVersion") + tuple(rollout.pref for rollout in ROLLOUTS)
#: The prefs of the retail profile of the lab that no user's Firefox has, each with why it is there and what a page can read of it (nothing: none of them is read by a page).
LAB_RETAIL_DIFFERENCES = {
    "remote.prefs.recommended": "false: it is what keeps Marionette from changing the defaults of the browser; the pref is read by the remote agent alone, no page API reads it",
    "marionette.port": "0: Marionette listens on a free port that it writes to MarionetteActivePort, so that several labs run on one machine; the pref is read by Marionette alone",
    "layout.css.devPixelsPerPx": "the scale of the display of the case (1.0): ours declares its screen, and the retail browser must not take the scale of the machine that runs the lab (a page reads it as devicePixelRatio, and ours reads the same)",
}


#: What a user's Firefox 159 has on the default branch of the two prefs that Marionette's recommended prefs turn off (RecommendedPreferences.sys.mjs:372 and :375): connectivity service true (modules/libpref/init/all.js:3261),
#: captive portal service true for the desktop browser (browser/app/profile/firefox.js:1492). The connectivity check decides whether a channel asks the HTTPS record of its origin (netwerk/protocol/http/nsHttpChannel.cpp:1062-1069).
#: The profile of the lab reads them from the running browser: a browser on which the recommended prefs were applied has both false.
LAB_RETAIL_DEFAULTS = {"network.captive-portal-service.enabled": True, "network.connectivity-service.enabled": True}
#: Chrome script of the control of the profile (asynchronous: ``arguments[0]`` is the list of names to read, the last argument is the callback of ``WebDriver:ExecuteAsyncScript``): for each name its value on the branch the
#: browser reads (None where the pref does not exist) and whether the user branch holds it, whether Marionette applied its recommended prefs (the pref it sets for that, RecommendedPreferences.sys.mjs:395), and the
#: ``installation`` of the browser: where Firefox keeps a setting per installation (Windows) the value is NOT a pref, so the probe reads each of ``UpdateUtils.PER_INSTALLATION_PREFS`` the way Firefox reads it
#: (``readUpdateConfigSetting``) and whether the file of the installation (``getConfigFilePath``) holds the key; ``supported`` is ``UpdateUtils.PER_INSTALLATION_PREFS_SUPPORTED``.
PROFILE_PROBE_JS = """
const done = arguments[arguments.length - 1];
(async () => {
  const prefs = Services.prefs, out = {values: {}, user: {}, applied: prefs.getBoolPref("remote.prefs.recommended.applied", false)};
  for (const name of arguments[0]) {
    const type = prefs.getPrefType(name);
    out.values[name] = type == prefs.PREF_STRING ? prefs.getStringPref(name) : type == prefs.PREF_INT ? prefs.getIntPref(name) : type == prefs.PREF_BOOL ? prefs.getBoolPref(name) : null;
    out.user[name] = prefs.prefHasUserValue(name);
  }
  const {UpdateUtils} = ChromeUtils.importESModule("resource://gre/modules/UpdateUtils.sys.mjs");
  out.installation = {supported: !!UpdateUtils.PER_INSTALLATION_PREFS_SUPPORTED, values: {}, in_file: {}};
  for (const name of Object.keys(UpdateUtils.PER_INSTALLATION_PREFS)) {
    out.installation.values[name] = await UpdateUtils.readUpdateConfigSetting(name);
  }
  let config = {};
  try {
    config = await IOUtils.readJSON(UpdateUtils.getConfigFilePath());
  } catch (failure) {
    config = {};
  }
  for (const name of Object.keys(out.installation.values)) {
    out.installation.in_file[name] = config != null && typeof config == "object" && name in config;
  }
  return JSON.stringify(out);
})().then(done, (failure) => done(JSON.stringify({error: String(failure)})));
"""


#: The prefs of the profile whose value Marionette rewrites once it listens (``marionette.port`` 0 asks for a free port; the pref then holds the one it got).
MARIONETTE_WRITES = ("marionette.port",)


def retail_profile_problems(report: Dict[str, Any], prefs: Dict[str, Any]) -> List[str]:
    """What is wrong with the profile of the running retail browser (``report`` is what ``PROFILE_PROBE_JS`` read) against what its ``user.js`` was given (``prefs``) and ``LAB_RETAIL_DEFAULTS``: Marionette applied its
    recommended prefs, a pref of ``user.js`` is not in effect on the user branch with its value, or a default of a user's Firefox is not the one it has.

    ``app.update.auto`` (and the other settings of ``UpdateUtils.PER_INSTALLATION_PREFS``) is read as Firefox reads it. On Windows Firefox keeps it per installation, in the ``update-config.json`` of the update folder
    (toolkit/modules/UpdateUtils.sys.mjs:14 ``PER_INSTALLATION_PREFS_PLATFORMS = ["win"]``; :176 ``getAppUpdateAutoEnabled`` is ``readUpdateConfigSetting``; :305 ``readUpdateConfigSetting`` reads the policy, then the
    file on the platforms that keep it per installation and the pref on the others; :572-576 ``app.update.auto`` is migrated, default true; :686-694 ``onMigrationSuccessful`` clears the user pref; :856-880 ``readUpdateConfig``
    migrates the user pref into the file at the first read; browser/app/profile/firefox.js:152-154 the pref has no default on Windows): the pref is then None and not on the user branch, and what the profile gave it is the value
    of the installation, kept by the file. Where the report says the platform keeps the setting per installation (``installation.supported``), the value compared is the installation's and "kept" is "in the file of the
    installation"; on any other platform, and for any other name, it is the pref and the user branch as before."""
    found: List[str] = []
    installation = report.get("installation") or {}
    per_installation = (installation.get("values") or {}) if installation.get("supported") else {}
    if report.get("applied"):
        found.append("Marionette applied its recommended prefs (remote.prefs.recommended.applied is true): the browser is not the one a user runs")
    for name, value in sorted(prefs.items()):
        if name in MARIONETTE_WRITES:      # Marionette writes the port it listens on into the pref (0 in ``user.js`` asks for a free one): only that the user branch holds it is read
            if not report["user"].get(name):
                found.append("%s is not on the user branch" % name)
        elif name in per_installation:      # the value of the installation, kept by its file: the user.js value migrated there and the user pref was cleared
            if per_installation[name] != value or not (installation.get("in_file") or {}).get(name):
                found.append("%s is %r on the installation (kept by the file of the installation: %s), not the %r of the profile" % (name, per_installation[name], bool((installation.get("in_file") or {}).get(name)), value))
        elif report["values"].get(name) != value or not report["user"].get(name):
            found.append("%s is %r (user branch: %s), not the %r of the profile" % (name, report["values"].get(name), report["user"].get(name), value))
    for name, value in sorted(LAB_RETAIL_DEFAULTS.items()):
        if name not in prefs and report["values"].get(name) != value:
            found.append("%s is %r, not the %r a user's Firefox has" % (name, report["values"].get(name), value))
    return found


def lab_declared_state() -> Dict[str, Any]:
    """The values of ``LAB_DECLARED_STATE`` as the core declares them for ours (``invisible_core.prefs._BASELINE``): a name the core no longer declares is a ``KeyError``, never a default made up here."""
    from invisible_core.prefs import _BASELINE

    return {name: _BASELINE[name] for name in LAB_DECLARED_STATE}


def lab_retail_prefs(dpr: float) -> Dict[str, Any]:
    """The whole ``user.js`` of the retail profile of the lab before the prefs of the case: the declared state and ``LAB_RETAIL_DIFFERENCES``."""
    prefs = lab_declared_state()
    prefs.update({"remote.prefs.recommended": False, "marionette.port": 0, "layout.css.devPixelsPerPx": str(dpr)})
    return prefs

#: The environment variables of the core's process that a case puts in (names from the core, ``REQUESTS_CA_BUNDLE`` is the one of ``requests``).
CA_BUNDLE_VARIABLE = "REQUESTS_CA_BUNDLE"

CASE_KEYS = ("name", "road", "destinations", "site_port", "hint_port", "plain_port", "plain_page_port", "h3_visits", "quic_road", "webrtc", "session", "prefs", "declaration", "contexts", "udp_stun", "ca_bundle", "geoip_mmdb", "seed", "site_log", "profile_model", "first_startup", "model_reads", "mark_channel", "read_prefs", "wait_for_record", "wait_for_refusal", "clock_prefs")
WAIT_FOR_RECORD_KEYS = ("logs", "match")
WAIT_FOR_REFUSAL_KEYS = ("refused", "mark", "questions")
MARK_KEYS = ("load", "logs", "match")
WEBRTC_KEYS = ("permission", "stun", "stun_port", "host_repeats")
CONTEXT_KEYS = ("name", "road", "destinations", "webrtc")
ROAD_KEYS = ("kind", "host", "port", "user", "password")


class CaseError(ValueError):
    """The case file says something the executor cannot run: where, what, and how to correct it are in the message."""


class CellScriptError(RuntimeError):
    """A script of the cell did not run in the page (refused, or it threw)."""


class RoadUnsupported(RuntimeError):
    """The retail browser cannot be given this road by its prefs."""


# ---------------------------------------------------------------------------------------------------------------------------------------------- the case

def _refuse(where: str, what: str, how: str) -> CaseError:
    return CaseError("case %s: %s. %s" % (where, what, how))


def _keys(where: str, value: Any, allowed: Sequence[str]) -> Dict[str, Any]:
    if not isinstance(value, dict):
        raise _refuse(where, "is not an object", "write a JSON object")
    unknown = sorted(set(value) - set(allowed))
    if unknown:
        raise _refuse(where, "has the keys %s that the executor does not read" % unknown, "use only %s (a misspelt key would be ignored)" % list(allowed))
    return value


def _number(where: str, value: Any, minimum: int = 1) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < minimum:
        raise _refuse(where, "is %r, not a whole number of at least %d" % (value, minimum), "write a whole number")
    return value


def parse_road(where: str, raw: Any) -> Dict[str, Any]:
    road = _keys(where, raw, ROAD_KEYS)
    kind = road.get("kind")
    if kind != ROAD_DIRECT and kind not in PROXY_KINDS:
        raise _refuse(where + ".kind", "is %r" % (kind,), "use one of %s" % ([ROAD_DIRECT] + list(PROXY_KINDS)))
    if kind == ROAD_DIRECT:
        extra = sorted(set(road) - {"kind"})
        if extra:
            raise _refuse(where, "is direct and names %s" % extra, "a direct road has only its kind")
        return {"kind": kind}
    host = road.get("host")
    if not isinstance(host, str) or not host:
        raise _refuse(where + ".host", "is %r" % (host,), "name the host of the proxy")
    out: Dict[str, Any] = {"kind": kind, "host": host, "port": _number(where + ".port", road.get("port"))}
    if ("user" in road) != ("password" in road):
        raise _refuse(where, "has only one of user and password", "give both or neither")
    if "user" in road:
        for field in ("user", "password"):
            if not isinstance(road[field], str):
                raise _refuse("%s.%s" % (where, field), "is not a string", "write a string")
            out[field] = road[field]
    return out


def parse_destinations(where: str, raw: Any, allowed: Sequence[str] = DESTINATIONS + (NXDOMAIN_DESTINATION,)) -> List[str]:
    if not isinstance(raw, list) or not all(isinstance(item, str) for item in raw):
        raise _refuse(where, "is not a list of names", "write a list of %s" % list(allowed))
    bad = [item for item in raw if item not in allowed]
    if bad or len(set(raw)) != len(raw):
        raise _refuse(where, "holds %s" % (bad or "a name twice"), "use each of %s at most once" % list(allowed))
    return list(raw)


def parse_webrtc(where: str, raw: Any) -> Dict[str, Any]:
    """The WebRTC measurement a case (or a context) asks: the kinds of STUN server to gather from, their port and whether the page has the permission of the media devices."""
    wanted = _keys(where, raw, WEBRTC_KEYS)
    stun = wanted.get("stun", [])
    if not isinstance(stun, list) or any(kind not in STUN_KINDS for kind in stun) or len(set(stun)) != len(stun):
        raise _refuse(where + ".stun", "is %r" % (stun,), "use each of %s at most once" % list(STUN_KINDS))
    permission = wanted.get("permission", False)
    if not isinstance(permission, bool):
        raise _refuse(where + ".permission", "is %r" % (permission,), "write true or false")
    out = {"permission": permission, "stun": list(stun), "stun_port": _number(where + ".stun_port", wanted.get("stun_port")) if stun else None}
    if "host_repeats" in wanted:      # only where the ports of the host candidates are judged (``host_ports_reading``): every other case is as it was
        out["host_repeats"] = _number(where + ".host_repeats", wanted["host_repeats"])
    return out


def parse_contexts(raw: Any, side: str) -> List[Dict[str, Any]]:
    if not isinstance(raw, list):
        raise _refuse("contexts", "is not a list", "write a list of objects")
    if raw and side == "retail":
        raise _refuse("contexts", "are for ours only (a retail browser has no context with a road of its own)", "leave them out of the retail case")
    out: List[Dict[str, Any]] = []
    names = {DEFAULT_CONTEXT}
    for index, item in enumerate(raw):
        where = "contexts[%d]" % index
        context = _keys(where, item, CONTEXT_KEYS)
        label = context.get("name")
        if not isinstance(label, str) or not label or label in names:
            raise _refuse(where + ".name", "is %r (empty, or already used, or 'default')" % (label,), "give each context a name of its own")
        names.add(label)
        destinations = parse_destinations(where + ".destinations", context.get("destinations", []))
        wanted = None
        if context.get("webrtc") is not None:
            wanted = parse_webrtc(where + ".webrtc", context["webrtc"])
            if wanted["permission"]:
                raise _refuse(where + ".webrtc.permission", "is true (the media prefs are those of the whole browser, set by the case's own webrtc)", "ask the permission in the webrtc of the case, or leave it out")
            if not destinations:
                raise _refuse(where + ".webrtc", "asks a gathering and the context visits no destination (the page runs on the document of its first destination that loaded)", "name a destination of the context")
        out.append({"name": label, "road": parse_road(where + ".road", context.get("road")), "destinations": destinations, **({"webrtc": wanted} if wanted is not None else {})})
    return out


def parse_wait_for_record(raw: Any, side: str) -> Dict[str, Any]:
    """``wait_for_record``: the record of a double's log the retail run waits for before it closes the browser (``wait_for_record``): ``logs`` (the paths of the logs the double writes) and ``match`` (field and value a
    record must have; a text is compared as a name, ``record_matches``). For the retail side only: ours has the mark channel, and the wait is the one of a reference that is read against a double."""
    if side != "retail":
        raise _refuse("wait_for_record", "is for the retail side only (the reference that is read against a double)", "leave it out of the case of %s" % side)
    wait = _keys("wait_for_record", raw, WAIT_FOR_RECORD_KEYS)
    logs, match = wait.get("logs"), wait.get("match")
    if not isinstance(logs, list) or not logs or not all(isinstance(path, str) and path for path in logs):
        raise _refuse("wait_for_record.logs", "is %r" % (logs,), "write the list of the paths of the logs to read")
    if not isinstance(match, dict) or not match or not all(isinstance(k, str) and isinstance(v, (str, int)) for k, v in match.items()):
        raise _refuse("wait_for_record.match", "is %r" % (match,), "write an object of fields and the text or number each must have")
    return {"logs": list(logs), "match": dict(match)}


def _parse_logs_and_match(where: str, raw: Any) -> Dict[str, Any]:
    wait = _keys(where, raw, WAIT_FOR_RECORD_KEYS)
    logs, match = wait.get("logs"), wait.get("match")
    if not isinstance(logs, list) or not logs or not all(isinstance(path, str) and path for path in logs):
        raise _refuse(where + ".logs", "is %r" % (logs,), "write the list of the paths of the logs to read")
    if not isinstance(match, dict) or not match or not all(isinstance(k, str) and isinstance(v, (str, int)) for k, v in match.items()):
        raise _refuse(where + ".match", "is %r" % (match,), "write an object of fields and the text or number each must have")
    return {"logs": list(logs), "match": dict(match)}


def parse_wait_for_refusal(raw: Any) -> Dict[str, Any]:
    """``wait_for_refusal``: how the run of a cell that reads what the browser does after a proxy refused it closes (``wait_for_refusal``), the same for every side. ``refused`` is the record of the double's log that says the refusal was ANSWERED;
    ``mark`` is the request the lab builds to end the window: ``load`` (the address of a page the browser loads once the refusal was answered) with ``logs`` and ``match`` of the record the lab's server writes when that request arrives;
    ``questions`` (``logs`` and ``match``) is what the run reads inside the window: the questions to the resolver of the machine that come from the browser."""
    wait = _keys("wait_for_refusal", raw, WAIT_FOR_REFUSAL_KEYS)
    mark = _keys("wait_for_refusal.mark", wait.get("mark"), MARK_KEYS)
    load = mark.get("load")
    if not isinstance(load, str) or not load:
        raise _refuse("wait_for_refusal.mark.load", "is %r" % (load,), "write the address of the page that carries the mark")
    arrival = _parse_logs_and_match("wait_for_refusal.mark", {key: mark.get(key) for key in WAIT_FOR_RECORD_KEYS})
    return {"refused": _parse_logs_and_match("wait_for_refusal.refused", wait.get("refused")), "mark": dict(arrival, load=load),
            "questions": _parse_logs_and_match("wait_for_refusal.questions", wait.get("questions"))}


def parse_case(raw: Any, side: str) -> Dict[str, Any]:
    """The case with its defaults, or a ``CaseError``. ``side`` is one of ``SIDES``: ``declaration`` and ``contexts`` are of ours only."""
    if side not in SIDES:
        raise _refuse("side", "is %r" % (side,), "use one of %s" % list(SIDES))
    case = _keys("file", raw, CASE_KEYS)
    name = case.get("name")
    if not isinstance(name, str) or not name:
        raise _refuse("name", "is %r" % (name,), "name the case: the name is in the output")
    destinations = parse_destinations("destinations", case.get("destinations", []))
    out: Dict[str, Any] = {"name": name, "road": parse_road("road", case.get("road", {"kind": ROAD_DIRECT})), "destinations": destinations,
                           "h3_visits": 0, "quic_road": False, "webrtc": None, "session": bool(case.get("session", False)), "prefs": {}, "declaration": None, "contexts": [],
                           "ca_bundle": None, "geoip_mmdb": None, "seed": DEFAULT_SEED, "site_log": None, "udp_stun": [], "profile_model": None, "first_startup": False, "model_reads": False,
                           "mark_channel": False, "read_prefs": [], "wait_for_record": None, "wait_for_refusal": None}
    out["contexts"] = parse_contexts(case.get("contexts", []), side)
    used = set(destinations).union(*[set(c["destinations"]) for c in out["contexts"]])
    if used & set(SITE_DESTINATIONS):
        out["site_port"] = _number("site_port", case.get("site_port"))
    if HINT_DESTINATION in used:
        out["hint_port"] = _number("hint_port", case.get("hint_port"))
    for key in ("plain_port", "plain_page_port"):      # the preconnect cell over plain http: the ports of the lab's plain sites, where ``pre.test`` and the page that names it are served
        if key in case:
            out[key] = _number(key, case[key])
    if "h3_visits" in case:
        out["h3_visits"] = _number("h3_visits", case["h3_visits"], 0)
    if "quic_road" in case:
        if not isinstance(case["quic_road"], bool):
            raise _refuse("quic_road", "is %r" % (case["quic_road"],), "write true or false")
        out["quic_road"] = case["quic_road"]
    if case.get("webrtc") is not None:
        out["webrtc"] = parse_webrtc("webrtc", case["webrtc"])
    udp_stun = case.get("udp_stun", [])
    if not isinstance(udp_stun, list) or not all(isinstance(server, str) and server for server in udp_stun):
        raise _refuse("udp_stun", "is %r" % (udp_stun,), "write a list of \"ip:port\" or \"[ip]:port\" strings")
    out["udp_stun"] = list(udp_stun)
    prefs = case.get("prefs", {})
    if not isinstance(prefs, dict) or not all(isinstance(k, str) and isinstance(v, (bool, int, str)) for k, v in prefs.items()):
        raise _refuse("prefs", "is not an object of names and values", "use booleans, whole numbers and strings")
    out["prefs"] = {**case.get("clock_prefs", {}), **prefs}      # the clocks of Happy Eyeballs (``_dualstack_matrix.clock_choice``): a pref the case sets itself wins
    for key in ("ca_bundle", "geoip_mmdb", "declaration"):
        value = case.get(key)
        if value is not None and not isinstance(value, str):
            raise _refuse(key, "is %r" % (value,), "write a string or null")
        out[key] = value
    if "seed" in case:
        out["seed"] = _number("seed", case["seed"], 0)
    if case.get("site_log") is not None and not isinstance(case["site_log"], str):
        raise _refuse("site_log", "is %r" % (case["site_log"],), "write the path of the log of the lab's sites, or leave it out")
    out["site_log"] = case.get("site_log")
    if case.get("profile_model") is not None:
        if not isinstance(case["profile_model"], str) or not case["profile_model"]:
            raise _refuse("profile_model", "is %r" % (case["profile_model"],), "write the directory of a model profile (``model`` made it), or leave it out")
        if side == "ours-remote":
            raise _refuse("profile_model", "is for the retail side and for ours in process (``launch_server`` serves no persistent profile: a model could not come back)", "leave it out of the case of ours-remote")
        out["profile_model"] = case["profile_model"]
    if "first_startup" in case:
        if not isinstance(case["first_startup"], bool):
            raise _refuse("first_startup", "is %r" % (case["first_startup"],), "write true or false")
        if case["first_startup"] and side != "retail":
            raise _refuse("first_startup", "is for the retail side only (the flag is Firefox's own: ours and ours-remote start the engine through the core)", "leave it out of the case of %s" % side)
        if case["first_startup"] and out["profile_model"] is not None:
            raise _refuse("first_startup", "is a new profile and the case also has a profile_model, a profile that has run before", "write one of the two")
        out["first_startup"] = case["first_startup"]
    if "model_reads" in case:
        if not isinstance(case["model_reads"], bool):
            raise _refuse("model_reads", "is %r" % (case["model_reads"],), "write true or false")
        if case["model_reads"] and not destinations:
            raise _refuse("model_reads", "is true and the case visits no destination (the reads are made on the document of the first visit of the first destination of the default context)", "name a destination, or leave it out")
        out["model_reads"] = case["model_reads"]
    if "mark_channel" in case:
        if not isinstance(case["mark_channel"], bool):
            raise _refuse("mark_channel", "is %r" % (case["mark_channel"],), "write true or false")
        if case["mark_channel"] and not marks_its_road(side, out["road"]):
            raise _refuse("mark_channel", "is true and the run is not one of ours in process on a road that is a proxy (it asks nothing of its parent, which would wait for a request that never comes)", "leave it out of the case of %s on this road" % side)
        out["mark_channel"] = case["mark_channel"]
    if "read_prefs" in case:
        names = case["read_prefs"]
        if not isinstance(names, list) or not names or not all(isinstance(name, str) and name for name in names) or len(set(names)) != len(names):
            raise _refuse("read_prefs", "is %r" % (names,), "write a list of the names of prefs, each once, or leave it out")
        if side == "ours-remote":
            raise _refuse("read_prefs", "is for retail and for ours in process: ours-remote is served by ``launch_server`` and the command ``prefs`` launches the wrapper in process, so the pref it read would not be that of the served browser", "leave it out of the case of ours-remote")
        out["read_prefs"] = list(names)
    if case.get("wait_for_record") is not None:
        out["wait_for_record"] = parse_wait_for_record(case["wait_for_record"], side)
    if case.get("wait_for_refusal") is not None:
        out["wait_for_refusal"] = parse_wait_for_refusal(case["wait_for_refusal"])
    if side == "retail" and out["declaration"] is not None:
        raise _refuse("declaration", "is for ours only (retail has no declaration)", "leave it out of the retail case")
    if side == "retail" and out["udp_stun"]:
        raise _refuse("udp_stun", "is for ours only (the retail browser is given nothing)", "leave it out of the retail case")
    return out


def marks_its_road(side: str, road: Dict[str, Any]) -> bool:
    """Whether a run asks its parent for a mark of the proxies (``ask_for_mark``): ours in process, on a road that is a proxy. ``execute`` gives the executor the channel (``mark_channel`` of the case) for exactly these runs."""
    return side == "ours" and road.get("kind", ROAD_DIRECT) != ROAD_DIRECT


#: The bound of the wait of the executor for the answer of its parent to a request for a mark: a guard that turns a parent that is stuck into a ``LabError``, never the pace of one that answers.
MARK_DEADLINE = 120.0


def ask_for_mark(out: Any = None, source: Any = None, seconds: float = MARK_DEADLINE) -> None:
    """Ask the parent of this executor for a mark of the fake proxies and return once it has answered: ``lab.MARK_REQUEST`` alone on a line on ``out`` (the standard output), then the wait is for a line on ``source`` (the
    standard input), read by a thread of its own so that the wait is on the line (``seconds`` only bounds a parent that is stuck). ``lab.LabError`` when the request cannot be written, when the standard input ends or the
    parent does not answer in ``seconds``, or when its answer is not ``lab.MARK_ANSWER``: the run that asked would not have its requests told from the ones before it, which is a lab error and not a finding about ours."""
    out = sys.stdout if out is None else out
    source = sys.stdin if source is None else source
    try:
        out.write(lab.MARK_REQUEST + "\n")
        out.flush()
    except (OSError, ValueError) as failure:
        raise lab.LabError("the request for a mark cannot be written to the parent: %s: %s" % (type(failure).__name__, failure)) from failure
    reply: List[str] = []
    arrived = threading.Event()

    def read() -> None:
        try:
            reply.append(source.readline().strip())
        except (OSError, ValueError):
            reply.append("")
        arrived.set()

    threading.Thread(target=read, name="mark-answer", daemon=True).start()
    if not arrived.wait(seconds):
        raise lab.LabError("the parent did not answer the request for a mark in %.0f s" % seconds)
    if reply[0] != lab.MARK_ANSWER:
        raise lab.LabError("the parent answered the request for a mark with %r (its standard input ended, or a process of proxies did not mark): the proxies were not marked" % reply[0])


def effective_prefs(case: Dict[str, Any]) -> Dict[str, Any]:
    """The prefs both browsers get: the case's own, the HTTP/3 pref (the lab's root is a third-party root, ``HTTP3_PREFS``) and the media prefs when the case asks WebRTC with the permission (a pref of the case wins)."""
    prefs = dict(case["prefs"])
    for name, value in HTTP3_PREFS.items():
        prefs.setdefault(name, value)
    if case["webrtc"] is not None and case["webrtc"]["permission"]:
        for name, value in MEDIA_PREFS.items():
            prefs.setdefault(name, value)
    return dict(sorted(prefs.items()))


def side_prefs(side: str, case: Dict[str, Any]) -> Dict[str, Any]:
    """The prefs set on ``side`` beyond the defaults of the retail build: ``effective_prefs``, the same for both. What the retail profile holds besides them is ``lab_retail_prefs`` (the declared state and the named differences)."""
    return dict(effective_prefs(case))


def cell_environment(case: Dict[str, Any], side: str, base: Optional[Dict[str, str]] = None) -> Dict[str, str]:
    """The environment of the process of the core (ours): the variables of the case put in, and a declaration inherited from the caller taken out unless the case makes one."""
    env = {k: v for k, v in dict(os.environ if base is None else base).items() if k != core_environment.WEBRTC_NETWORK}
    if side == "retail":
        return env
    if case["ca_bundle"]:
        env[CA_BUNDLE_VARIABLE] = case["ca_bundle"]
    if case["geoip_mmdb"]:
        env[core_environment.GEOIP_MMDB] = case["geoip_mmdb"]
    if case["declaration"] is not None:
        env[core_environment.WEBRTC_NETWORK] = case["declaration"]
    return env


# ---------------------------------------------------------------------------------------------------------------------------------------------- the roads

def proxy_server(road: Dict[str, Any]) -> str:
    return "%s://%s:%d" % (road["kind"], road["host"], road["port"])


def ours_proxy(road: Dict[str, Any]) -> Optional[Dict[str, str]]:
    """The ``proxy`` argument of the wrapper (and of ``new_context``) for a road: None for a direct one."""
    if road["kind"] == ROAD_DIRECT:
        return None
    out = {"server": proxy_server(road)}
    if "user" in road:
        out.update({"username": road["user"], "password": road["password"]})
    return out


#: Behind an https proxy the retail browser starts with this pref false: Mozilla bug 2096698, fixed in Firefox 163 (commit e5b9ba5e761a571d5bfccf62d5c3d6b603119edf). The end of the TLS handshake of the DoH connection waits in the
#: normal queue of the socket thread while the forced reads of that connection queue again at a higher priority, so the thread spins and the browser stops answering (hunt run 50930045446: 58 starts of 2409 behind an https
#: proxy hung, none of 2380 behind the other roads). With the pref false the same starts did not hang (hunt run 50935148718: none of 2867, and 87 of 2881 with it on; the same DoH connections and questions). Our engine carries Mozilla's fix, so ours is never given this pref. Remove it when the retail Firefox of the workflows is 163 or later.
RETAIL_HTTPS_PROXY_PREF = "network.trr.high_priority_events"
RETAIL_HTTPS_PROXY_PREF_FIXED_IN = 163


def retail_road_prefs(road: Dict[str, Any]) -> Dict[str, Any]:
    """The prefs that give the retail browser a road (diagnosis only): what a user's proxy settings write. A road with credentials has no such prefs: ``RoadUnsupported``.

    A SOCKS road gets only the proxy, its port and its version: the prefs that say where the names are resolved stay at their defaults, as in a Firefox of the shelf behind the same proxy (Firefox 159, sources of Mozilla unchanged:
    modules/libpref/init/StaticPrefList.yaml:16027-16030 ``network.proxy.socks_remote_dns`` false, :16020-16022 ``network.proxy.socks5_remote_dns`` true; netwerk/base/nsProtocolProxyService.cpp:2135-2139 ``SOCKSRemoteDNS()`` reads
    the first only for version 4 and the second only for version 5). So retail resolves the names by the proxy behind SOCKS5 and by itself behind SOCKS4, which then carries an IPv4 address and cannot name an IPv6 one."""
    kind = road["kind"]
    if kind == ROAD_DIRECT:
        return {"network.proxy.type": 0}
    if "user" in road:
        raise RoadUnsupported("the retail browser cannot be given the credentials of a proxy by its prefs (a proxy password is asked in a dialog)")
    if kind == "http":
        return {"network.proxy.type": 1, "network.proxy.http": road["host"], "network.proxy.http_port": road["port"], "network.proxy.ssl": road["host"], "network.proxy.ssl_port": road["port"]}
    if kind == "https":
        script = 'function FindProxyForURL(url, host) { return "HTTPS %s:%d"; }' % (road["host"], road["port"])
        return {"network.proxy.type": 2, "network.proxy.autoconfig_url": "data:text/javascript," + urllib.parse.quote(script), RETAIL_HTTPS_PROXY_PREF: False}
    return {"network.proxy.type": 1, "network.proxy.socks": road["host"], "network.proxy.socks_port": road["port"],
            "network.proxy.socks_version": 5 if kind == "socks5" else 4}


def road_record(road: Dict[str, Any]) -> Dict[str, Any]:
    """What the output says of a road: its kind, host and port; never the credentials."""
    return {k: v for k, v in road.items() if k in ("kind", "host", "port")}


# ---------------------------------------------------------------------------------------------------------------------------------------------- the addresses of a visit

def destination_netloc(case: Dict[str, Any], dest: str) -> str:
    if dest == HINT_DESTINATION:
        host, port = services.HINT_HOST, case["hint_port"]
    else:
        host, port = lab.destination_host(dest), case["site_port"]
    return host if port == services.HTTPS_PORT else "%s:%d" % (host, port)


def visit_url(case: Dict[str, Any], dest: str, n: int) -> str:
    """The address of the visit ``n`` of ``dest``: ``?v=n`` keeps it out of the cache of the browser."""
    return urllib.parse.urlunsplit(("https", destination_netloc(case, dest), services.FAMILY_PATH, "v=%d" % n, ""))


def stun_servers(webrtc: Dict[str, Any]) -> List[str]:
    """The ``urls`` of the ICE servers a case asks: the name of the lab's STUN, and its IPv4 and IPv6 literals, at the port of the case."""
    hosts = {"name": services.STUN_HOST, "lit4": services.STUN4, "lit6": "[%s]" % services.STUN6}
    return ["stun:%s:%d" % (hosts[kind], webrtc["stun_port"]) for kind in webrtc["stun"]]


def exit_stun_servers(port: int, ipv6: bool = True) -> List[str]:
    """The ``udp_stun_servers`` of the launch of ours in a cell that gets them: the lab's STUN over IPv4 (``ip:port``) and, with ``ipv6``, over IPv6 (``[ip]:port``), at ``port``. The core measures the
    exit from them; a core that refuses an IPv6 literal is given the IPv4 entry alone."""
    return ["%s:%d" % (services.STUN4, port)] + (["[%s]:%d" % (services.STUN6, port)] if ipv6 else [])


def error_code(text: Optional[str]) -> Optional[str]:
    """The code of Firefox's error page in an ``about:neterror`` or ``about:certerror`` address (or in a message that holds one), None when there is none."""
    match = re.search(r"about:(?:net|cert)error\S*", text or "")
    if match is None:
        return None
    found = urllib.parse.parse_qs(urllib.parse.urlsplit(match.group(0).rstrip('"\'.,;)')).query).get("e")
    return found[0] if found else "unknown"


def error_name(text: Optional[str]) -> Optional[str]:
    """The name Mozilla gives a failed navigation in a message with no error page (``NS_ERROR_UNKNOWN_HOST``, ``NS_ERROR_CONNECTION_REFUSED``), None when there is none."""
    match = re.search(r"\bNS_ERROR_[A-Z0-9_]+", text or "")
    return match.group(0) if match else None


_NUMBERS_AND_COLONS = re.compile(r"[0-9A-Fa-f:.]{3,}")


def _is_address(token: str) -> bool:
    for candidate in (token, token.rsplit(":", 1)[0] if token.count(":") == 1 and "." in token else token, token.strip(":.")):
        try:
            ipaddress.ip_address(candidate)
            return True
        except ValueError:
            continue
    return False


def redact(text: str, limit: int = 400) -> str:
    """``text`` without any IP address (each becomes ``<address>``) and cut to ``limit``: an error never carries an address into the output."""
    return _NUMBERS_AND_COLONS.sub(lambda m: "<address>" if _is_address(m.group(0)) else m.group(0), text)[:limit]


# ---------------------------------------------------------------------------------------------------------------------------------------------- the script of the page

#: The attribute of the document where the script of the page leaves its answer for the retail side.
ANSWER_ATTRIBUTE = "data-cell-out"

def call_text(code: str) -> str:
    """The expression that runs ``code`` (a JavaScript expression) in the page and gives its value as the text of a JSON object ``{ok, value | error}``: the same text on every side."""
    return ("(function () { try { var value = (" + code + "); return JSON.stringify({ok: true, value: value === undefined ? null : value}); } "
            "catch (failure) { return JSON.stringify({ok: false, error: String(failure)}); } })()")


def injection_source(code: str) -> str:
    """The text of the script element that runs ``code`` in the page's own world and leaves its answer in an attribute of the document (the retail side reads it back from the sandbox)."""
    return "document.documentElement.setAttribute('%s', %s);" % (ANSWER_ATTRIBUTE, call_text(code))


#: The Marionette script of the retail side: a script element in the document runs the source in the page's world, and the sandbox reads the attribute it wrote (and removes it).
PAGE_WORLD_JS = """
const [source, attribute] = arguments;
const element = document.createElement('script');
element.textContent = source;
document.documentElement.appendChild(element);
element.remove();
const out = document.documentElement.getAttribute(attribute);
document.documentElement.removeAttribute(attribute);
return out;
"""

#: What a visit reads: the body of the document (the echo answers JSON as text/plain), the address of the document, the protocol the browser says it used for the navigation, and the time of its lookup as the page
#: reads it (Navigation Timing of the document and Resource Timing of the subresources it loaded: ``fetchStart``, ``domainLookupStart``, ``domainLookupEnd``, ``connectStart``, ``requestStart``). The timing is
#: reported and never judged (``_dualstack_proxydns.timing_reading``): the same two reads, in the same page, for ours and for retail.
READ_JS = ("({uri: document.documentURI, text: document.body ? document.body.innerText : '', "
           "hop: (function () { var entry = performance.getEntriesByType('navigation')[0]; return entry ? entry.nextHopProtocol : null; })(), "
           "timing: (function () { var pick = function (e) { return {fetchStart: e.fetchStart, domainLookupStart: e.domainLookupStart, domainLookupEnd: e.domainLookupEnd, connectStart: e.connectStart, requestStart: e.requestStart}; }; "
           "var navigation = performance.getEntriesByType('navigation')[0]; "
           "return {navigation: navigation ? pick(navigation) : null, resources: performance.getEntriesByType('resource').map(function (e) { var read = pick(e); read.name = e.name; return read; })}; })()})")
SESSION_JS = "({timezone: Intl.DateTimeFormat().resolvedOptions().timeZone, language: navigator.language, languages: Array.from(navigator.languages)})"
WEBRTC_READ_JS = "window.__cellRtc || null"

_WEBRTC_START = """(function (cfg) {
  var state = {done: false, gathering: 'new', ice_connection: null, connection: null, candidates: [], events: [], gum: null, error: null};
  window.__cellRtc = state;
  var gather = function () {
    var pc = new RTCPeerConnection({iceServers: cfg.servers.map(function (url) { return {urls: url}; })});
    window.__cellPc = pc;
    state.ice_connection = pc.iceConnectionState;
    state.connection = pc.connectionState;
    pc.createDataChannel('cell');
    pc.addEventListener('icecandidate', function (event) {
      if (event.candidate === null) { state.events.push('candidate:null'); }
      if (event.candidate && event.candidate.candidate) { state.candidates.push(event.candidate.candidate); }
    });
    pc.addEventListener('icegatheringstatechange', function () {
      state.gathering = pc.iceGatheringState;
      state.events.push('gathering:' + pc.iceGatheringState);
      if (pc.iceGatheringState === 'complete') {
        var end = function () { state.done = true; };
        if (state.candidates.length) { end(); } else { pc.getStats().then(function () { return pc.getStats(); }).then(end, end); }
      }
    });
    pc.addEventListener('iceconnectionstatechange', function () {
      state.ice_connection = pc.iceConnectionState;
      state.events.push('ice:' + pc.iceConnectionState);
      if (pc.iceConnectionState === 'failed') { state.done = true; }
    });
    pc.addEventListener('connectionstatechange', function () {
      state.connection = pc.connectionState;
      if (pc.connectionState === 'failed') { state.done = true; }
    });
    return pc.createOffer().then(function (offer) { return pc.setLocalDescription(offer); });
  };
  var begin = cfg.permission
    ? Promise.resolve().then(function () { return navigator.mediaDevices.getUserMedia({audio: true}); }).then(
        function (stream) { window.__cellStream = stream; state.gum = 'granted'; },
        function (failure) { state.gum = 'error:' + (failure && failure.name ? failure.name : 'unknown'); })
    : Promise.resolve();
  begin.then(gather).catch(function (failure) {
    state.error = String(failure && failure.name ? failure.name + ': ' + failure.message : failure);
    state.done = true;
  });
  return null;
})(%s)"""


def webrtc_start_js(servers: Sequence[str], permission: bool) -> str:
    """The script that starts the measurement: with ``permission``, ``getUserMedia({audio: true})`` first; then an ``RTCPeerConnection`` with the ICE servers, a data channel, an offer, and the gathering
    that ends at the event ``icegatheringstatechange`` to ``complete``, or at the event ``iceconnectionstatechange`` or ``connectionstatechange`` to ``failed``; no timer of the page.
    Behind a SOCKS proxy that resolves the names retail on Windows cannot start the gathering: up to Firefox 160 it stays ``new`` for ever and the ICE connection fails at once, so ``failed`` ends the measurement; from Firefox 161 (bug 2087632) it
    completes with no candidate and only then fails. So a gathering that completes with no candidate ends after two round trips of ``getStats`` through the thread of the transport, which the failure that follows it cannot be behind. The state is kept in
    ``window.__cellRtc``, with the two connection states the page read and the order in which it heard the gathering states, the null candidate and the ICE states (``events``, no time), and read by ``WEBRTC_READ_JS``."""
    return _WEBRTC_START % json.dumps({"servers": list(servers), "permission": bool(permission)})


WEBRTC_REPEATS_READ_JS = "window.__cellRtcRepeats || null"

#: More connections after the gathering of ``_WEBRTC_START``, one after the other, with no ICE server (host candidates only, so no question to DNS or STUN), each closed when its gathering is complete. A gathering
#: that fails, or a failure of the page, ends the whole with the connections it has; no timer of the page.
_WEBRTC_REPEATS_START = """(function (cfg) {
  var state = {done: false, connections: [], error: null};
  window.__cellRtcRepeats = state;
  var fail = function (failure) {
    state.error = String(failure && failure.name ? failure.name + ': ' + failure.message : failure);
    state.done = true;
  };
  var next = function () {
    if (state.connections.length === cfg.count) { state.done = true; return; }
    var pc = new RTCPeerConnection();
    var connection = {gathering: 'new', candidates: []};
    state.connections.push(connection);
    pc.createDataChannel('cell');
    pc.addEventListener('icecandidate', function (event) {
      if (event.candidate && event.candidate.candidate) { connection.candidates.push(event.candidate.candidate); }
    });
    pc.addEventListener('icegatheringstatechange', function () {
      connection.gathering = pc.iceGatheringState;
      if (pc.iceGatheringState === 'complete') { pc.close(); next(); }
    });
    pc.addEventListener('iceconnectionstatechange', function () {
      if (pc.iceConnectionState === 'failed') { state.done = true; }
    });
    pc.createOffer().then(function (offer) { return pc.setLocalDescription(offer); }).catch(fail);
  };
  try { next(); } catch (failure) { fail(failure); }
  return null;
})(%s)"""


def webrtc_repeats_js(count: int) -> str:
    """The script that makes ``count`` more connections after the gathering of ``webrtc_start_js`` (``_WEBRTC_REPEATS_START``); its state is read by ``WEBRTC_REPEATS_READ_JS``."""
    return _WEBRTC_REPEATS_START % json.dumps({"count": count})


MODEL_READ_JS = "window.__cellModel || null"

#: The reads of what the rollouts of Nimbus change for a page, on the document of the first visit (``measure_model``), the same text on every side, only promises (no timer):
#: ``upload``: what ``dom.fetch.streaming_upload`` changes. With the pref off a ``ReadableStream`` body becomes the text ``[object ReadableStream]`` with a ``Content-Type`` of ``text/plain`` (Request.cpp:451-458, 481-495) and ``duplex`` is not
#: read (a ``[Pref]`` member of the dictionary, Request.webidl:51, and of the interface, :117): ``duplex_read`` is whether the constructor read it, ``content_type`` what the request says, ``duplex_in_prototype`` whether the interface has it;
#: an error is kept with its name. ``dictionary`` then ``use``: the page fetches the path that answers ``Use-As-Dictionary`` and then the path the dictionary is for; what the browser offered the second is in the lab's record of the request
#: (``accept_encoding``, ``available_dictionary``), read by the matrix, not here.
_MODEL_START = """(function (cfg) {
  var state = {done: false, upload: null, error: null};
  window.__cellModel = state;
  var origin = window.location.origin;
  var read = false;
  var upload = {duplex_read: false, content_type: null, duplex_in_prototype: 'duplex' in Request.prototype, error: null};
  try {
    var request = new Request(origin + cfg.use, {method: 'POST', body: new ReadableStream(), get duplex() { read = true; return 'half'; }});
    upload.content_type = request.headers.get('content-type');
  } catch (failure) {
    upload.error = String(failure && failure.name ? failure.name : failure);
  }
  upload.duplex_read = read;
  state.upload = upload;
  fetch(origin + cfg.dictionary).then(function (answer) { return answer.text(); })
    .then(function () { return fetch(origin + cfg.use); })
    .then(function (answer) { return answer.text(); })
    .then(function () { state.done = true; }, function (failure) {
      state.error = String(failure && failure.name ? failure.name : failure);
      state.done = true;
    });
  return null;
})(%s)"""


def model_start_js() -> str:
    """The script that starts the reads of ``_MODEL_START``: the state is kept in ``window.__cellModel`` and read by ``MODEL_READ_JS``."""
    return _MODEL_START % json.dumps({"dictionary": services.MODEL_DICTIONARY_PATH, "use": services.MODEL_USE_PATH})


def unwrap(raw: Optional[str]) -> Any:
    """The value of an answer of ``call_text``; a ``CellScriptError`` when there is none or the script threw."""
    if raw is None:
        raise CellScriptError("the page gave no answer: the document refused the script")
    answer = json.loads(raw)
    if not answer.get("ok"):
        raise CellScriptError("the script threw in the page: %s" % answer.get("error"))
    return answer.get("value")


# ---------------------------------------------------------------------------------------------------------------------------------------------- the tabs

class Tab:
    """What the measurement needs of a page, on any side. ``goto`` returns None, or the text of the error the navigation ended with."""

    def goto(self, url: str) -> Optional[str]:
        raise NotImplementedError

    def current_url(self) -> Optional[str]:
        """The address of the DOCUMENT the tab shows (``document.documentURI``), on every side: on a page of Firefox's error it is ``about:neterror?e=<code>``, and it is the only place that holds the code. None when it could not be read."""
        raise NotImplementedError

    def page_eval(self, code: str) -> Any:
        """The value of a JavaScript expression in the page's own world (a JSON-able value)."""
        raise NotImplementedError

    def pause(self) -> None:
        """The step between two looks of a wait with a deadline."""
        raise NotImplementedError


class OursTab(Tab):
    """A page of the wrapper's client (in process or remote)."""

    def __init__(self, page: Any) -> None:
        self.page = page

    def goto(self, url: str) -> Optional[str]:
        try:
            self.page.goto(url, wait_until="load", timeout=GOTO_MS)
        except Exception as failure:      # noqa: BLE001  a navigation that ended on an error page is an outcome of the visit, with its words
            return str(failure)
        return None

    def current_url(self) -> Optional[str]:
        # Not ``page.url``: that is ``docShell.currentURI``, which Juggler commits (juggler/content/FrameTree.js:459) and which on a page of Firefox's error stays the REFUSED address, so it never holds the code. The code
        # is only in ``document.documentURI``, which is what the retail side reads through Marionette (``RetailTab.current_url``) and what the Juggler test navigation_refused_before_a_channel.test.mjs records.
        try:
            return self.page.evaluate("document.documentURI")
        except Exception:      # noqa: BLE001  a document that could not be read (no context yet, a page that went away) is a missing reading, which the wait for the page of the error ends on by its guard
            return None

    def page_eval(self, code: str) -> Any:
        return unwrap(self.page.evaluate("() => " + call_text(code)))

    def pause(self) -> None:
        self.page.wait_for_timeout(PAUSE_MS)


#: The chrome script that imports a certificate as a root trusted for TLS sites (``nsIX509CertDB.addCertFromBase64``).
TRUST_ROOT_JS = """
const [base64] = arguments;
const database = Cc["@mozilla.org/security/x509certdb;1"].getService(Ci.nsIX509CertDB);
database.addCertFromBase64(base64, "C,,");
return JSON.stringify({ok: true});
"""


def pem_bodies(text: str) -> List[str]:
    """The base64 body of each certificate of a PEM text, on one line."""
    return ["".join(block.split()) for block in re.findall(r"-----BEGIN CERTIFICATE-----(.*?)-----END CERTIFICATE-----", text, re.S)]


#: The command-line flag of Firefox that holds the first window of a new profile until the first Nimbus update ends (``FirstStartup.sys.mjs``).
FIRST_STARTUP_FLAG = "-first-startup"


class CellRetailSession(retail.RetailSession):
    """The retail session of the twins with two things more: the prefs of the case in its profile, and the capabilities of the Marionette session (``acceptInsecureCerts``). The launch is that of
    ``RetailSession.__enter__`` (the same command line, display and profile); the session is closed by its ``__exit__``, with the whole tree (after a ``quit`` as a user's ends the browser, in every run of retail: ``close_retail``).

    The roots of the lab come one of two ways. ``trusted_ca`` imports them through Marionette after the start (``trust_roots``): right for a browser that makes no TLS connection to the lab before the import.
    A browser whose prefs make it connect to a server of the lab CA at start (DoH, ``network.trr.mode`` 3) must not import that way: ``NSSCertDBTrustDomain::GetCertTrust`` reads the trust on the socket thread and
    inserts it into the trust cache afterwards, on the verifying thread (``trust_cache_insert``, ``security/certverifier/NSSCertDBTrustDomain.cpp``), while ``ChangeCertTrustWithPossibleAuthentication`` changes the
    database and then calls ``ClearTrustCache`` (``security/manager/ssl/nsNSSCertificateDB.cpp``); a verification that read ``InheritsTrust`` before the change and inserts after the clear leaves the old value in the
    cache for the whole session. ``trust_model`` is the directory ``prepare_trust_model`` made: its files are in the profile before the process starts, as for a user who installed the root earlier. Not both.
    Every retail run of the dual-stack lab is given ``trust_model`` (``trusting_retail_model``): the lab answers the production names of Mozilla, so each retail browser connects to it at start. ``trusted_ca`` stays
    only for the browser that makes the model itself (``prepare_trust_model``), whose files are what is copied."""

    def __init__(self, executable: str, prefs: Dict[str, Any], capabilities: Dict[str, Any], trusted_ca: Optional[str] = None, trust_model: Optional[Path] = None,
                 profile_model: Optional[Path] = None, environment: Optional[Dict[str, str]] = None, marionette_recommended: bool = False, first_startup: bool = False) -> None:
        if trusted_ca and trust_model is not None:
            raise ValueError("a retail session trusts the lab CA by trusted_ca (imported after the start) or by trust_model (in the profile before it), not both")
        super().__init__(executable, 1.0)
        self.prefs, self.capabilities, self.trusted_ca, self.trust_model = dict(prefs), dict(capabilities), trusted_ca, trust_model
        #: ``profile_model``: a profile that has run before (``prepare_nimbus_model``), copied into the new profile before anything else (``_dualstack_nimbus.copy_profile_model``). ``environment``: variables added to the
        #: environment of the browser (the override of the server of Remote Settings).
        self.profile_model, self.environment = profile_model, dict(environment or {})
        #: ``marionette_recommended`` False (the default: the retail browser of the dual-stack lab) launches with ``remote.prefs.recommended`` false and the profile of ``lab_retail_prefs``. True is the launch of
        #: the chrome-scope twins (``retail.PROFILE_PREFS``, with the recommended prefs of Marionette applied), for the one lab that still is that (``_proxy_lab``).
        self.marionette_recommended = marionette_recommended
        #: ``first_startup`` True puts the command-line flag ``-first-startup`` before the URL (``FIRST_STARTUP_FLAG``): on a new profile the first window waits for the first Nimbus update.
        self.first_startup = first_startup
        #: The prefs of the declared state this session leaves out of its ``user.js`` so that an enrollment of Nimbus is what gives them their value (``prepare_nimbus_model``); a pref of the case stays.
        self.left_to_the_enrolment: Tuple[str, ...] = ()

    def profile_prefs(self) -> Dict[str, Any]:
        """The preferences the ``user.js`` of this session holds, and the prefs of the case on top."""
        if self.marionette_recommended:
            prefs = dict(retail.PROFILE_PREFS)
            prefs["layout.css.devPixelsPerPx"] = str(self.dpr)
        else:
            prefs = lab_retail_prefs(self.dpr)
        for name in self.left_to_the_enrolment:
            prefs.pop(name, None)
        prefs.update(self.prefs)
        return prefs

    def __enter__(self) -> "CellRetailSession":
        import webfont_probe

        try:
            self._profile = tempfile.mkdtemp(prefix="invpw-retail-")
            if self.profile_model is not None:
                nimbus.copy_profile_model(self.profile_model, Path(self._profile))
            prefs = self.profile_prefs()
            if self.trust_model is not None:
                copy_trust_model(self.trust_model, Path(self._profile))
            self._display = OwnDisplay().__enter__()
            env = self._display.environ(dict(os.environ, MOZ_REMOTE_ALLOW_SYSTEM_ACCESS="1", MOZ_CRASHREPORTER_DISABLE="1", **self.environment))
            log = webfont_probe.open_launch_log(self._profile, self.executable, env)
            try:
                self._process = subprocess.Popen(_marionette.command(self.executable, self._profile, prefs, *([FIRST_STARTUP_FLAG] if self.first_startup else []), recommended=self.marionette_recommended),
                                                 env=env, stdout=log, stderr=log)
            finally:
                log.close()
            port = webfont_probe.marionette_active_port(Path(self._profile), timeout=120)
            self._marionette = webfont_probe._Marionette(port)
            self._marionette.call("WebDriver:NewSession", {"capabilities": {"alwaysMatch": self.capabilities}})
            if not self.marionette_recommended:
                problems = self.profile_problems()
                if problems:
                    raise RuntimeError("the retail profile of the lab is not the one it was given, no finding about ours: " + "; ".join(problems))
            if self.trusted_ca:
                self.trust_roots(self.trusted_ca)
        except BaseException:
            self.__exit__(None, None, None)
            raise
        return self


    def profile_problems(self) -> List[str]:
        """``retail_profile_problems`` of the running browser: its profile read from chrome, against what this session gave it."""
        prefs = self.profile_prefs()
        names = sorted(set(prefs) | set(LAB_RETAIL_DEFAULTS))
        report = json.loads(self.call("chrome", "WebDriver:ExecuteAsyncScript", {"script": PROFILE_PROBE_JS, "args": [names]})["value"])
        if report.get("error"):
            raise RuntimeError("the control of the profile could not read the browser: %s" % report["error"])
        return retail_profile_problems(report, prefs)

    def trust_roots(self, bundle: str) -> None:
        """Imports each certificate of the PEM file ``bundle`` as a trusted root of the profile (trust ``C,,``), from chrome scope, before the first visit: the browser of a user who installed a root."""
        for body in pem_bodies(Path(bundle).read_text(encoding="ascii")):
            self.call("chrome", "WebDriver:ExecuteScript", {"script": TRUST_ROOT_JS, "args": [body]})

    @property
    def profile_directory(self) -> Path:
        """The profile directory of the session (it exists from ``__enter__`` to ``__exit__``)."""
        if self._profile is None:
            raise RuntimeError("the retail session has no profile: it is not open")
        return Path(self._profile)


def trust_databases_after_the_end(profile: Path) -> str:
    """Whether the databases of roots are complete once the browser that imported them has ended: for each of ``TRUST_DATABASE_FILES`` the size and the answer of SQLite's ``integrity_check`` on the file opened read-only and
    immutable (the browser is gone, nothing is written); a file that is missing, empty, or not a database says so. One line for the error, so that it tells the whole story."""
    import sqlite3

    parts: List[str] = []
    for name in TRUST_DATABASE_FILES:
        source = Path(profile) / name
        if not source.is_file():
            parts.append("%s missing" % name)
            continue
        size = source.stat().st_size
        if size == 0:
            parts.append("%s empty" % name)
            continue
        try:
            connection = sqlite3.connect("file:%s?mode=ro&immutable=1" % source.as_posix(), uri=True)
            try:
                answer = connection.execute("PRAGMA integrity_check").fetchone()[0]
            finally:
                connection.close()
        except sqlite3.Error as exc:
            answer = "not read as a database (%s)" % (exc,)
        parts.append("%s %d bytes integrity %s" % (name, size, answer))
    return ", ".join(parts)


def core_limit_words() -> str:
    """The core limit of this process and where cores go, for the error of a browser that crashed: Linux only (``RLIMIT_CORE`` soft/hard); elsewhere it says there is none."""
    if not sys.platform.startswith("linux"):
        return "core files: Linux only"
    try:
        import resource

        soft, hard = resource.getrlimit(resource.RLIMIT_CORE)
    except (ImportError, OSError, ValueError) as exc:
        return "core limit unreadable (%r)" % (exc,)
    return "RLIMIT_CORE soft %s hard %s, kernel.core_pattern %r" % (soft, hard, _crash_cores.core_pattern())


#: True where the model of roots is made by NSS (``certutil``) and no browser starts: Linux. A retail Firefox that imported the roots and ended crashed at its end (-11) in about 1 run in 100 on the Linux runners
#: (runs 50869653072 and 50877991670), and a crash of a browser that only makes a database is no finding about ours. Elsewhere (Windows) the model is made by the retail browser, ended by ``quit``.
TRUST_MODEL_BY_CERTUTIL = sys.platform.startswith("linux")
#: The trust of a root of the lab in the database: the same flags as ``TRUST_ROOT_JS`` gives (``addCertFromBase64(..., "C,,")``): a certificate authority trusted for TLS sites.
CERTUTIL_TRUST = "C,,"
#: How long one ``certutil`` command may take: a bound for a command that hangs, never a pace.
CERTUTIL_SECONDS = 60.0


def run_certutil(arguments: List[str]) -> str:
    """One ``certutil`` command (NSS's tool, package ``libnss3-tools``), with no input, its standard output returned; a command that fails, or hangs, is a ``RuntimeError`` that says the command, its code and its error output."""
    found = shutil.which("certutil")
    if not found:
        raise RuntimeError("certutil is not installed: the model of roots of the lab is made by NSS on Linux (package libnss3-tools, in the linux-deps-e2e list of .github/workflows/e2e.yml)")
    try:
        done = subprocess.run([found] + arguments, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=CERTUTIL_SECONDS, check=False)
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError("certutil %s did not end in %.0f s" % (" ".join(arguments), CERTUTIL_SECONDS)) from exc
    if done.returncode != 0:
        raise RuntimeError("certutil %s ended with code %s: %s" % (" ".join(arguments), done.returncode, (done.stderr or done.stdout).strip()))
    return done.stdout


def pem_of_body(body: str) -> str:
    """The PEM text of one certificate from its base64 body on one line (``pem_bodies``): 64 characters a line, as the text of a PEM file is."""
    lines = [body[i:i + 64] for i in range(0, len(body), 64)]
    return "-----BEGIN CERTIFICATE-----\n" + "\n".join(lines) + "\n-----END CERTIFICATE-----\n"


def prepare_trust_model_by_certutil(bundle: str, model: Path) -> Path:
    """The model of a profile that trusts the CA of the lab, made by NSS with no browser: in a new directory ``certutil -N --empty-password -d sql:<dir>`` makes ``cert9.db`` and ``key4.db`` (the empty password
    a profile of Firefox has), and each certificate of ``bundle`` (one PEM per certificate: ``certutil -A`` reads the first certificate of a file) is added with trust ``CERTUTIL_TRUST``, the trust ``trust_roots``
    gives from chrome. The listing of the database must show each root with that trust and SQLite must say ``ok`` for both files; then the files of ``TRUST_DATABASE_FILES`` (never ``pkcs11.txt``, which names
    the directory it was made in) are copied into ``model``. A bundle with no certificate, a command that fails, or a database that is not complete is a ``RuntimeError``."""
    bodies = pem_bodies(Path(bundle).read_text(encoding="ascii"))
    if not bodies:
        raise RuntimeError("%s holds no certificate: there is no root to put in the model" % Path(bundle).name)
    model = Path(model)
    model.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="invpw-nss-") as work:
        database = Path(work) / "db"
        database.mkdir()
        directory = "sql:" + database.as_posix()
        run_certutil(["-N", "--empty-password", "-d", directory])
        names = []
        for index, body in enumerate(bodies):
            name = "lab-root-%d" % index
            names.append(name)
            pem = Path(work) / (name + ".pem")
            pem.write_text(pem_of_body(body), encoding="ascii", newline="\n")
            run_certutil(["-A", "-n", name, "-t", CERTUTIL_TRUST, "-a", "-i", str(pem), "-d", directory])
        listing = run_certutil(["-L", "-d", directory])
        for name in names:
            row = [line for line in listing.splitlines() if line.split()[:1] == [name]]
            if not row or row[0].split()[-1] != CERTUTIL_TRUST:
                raise RuntimeError("certutil listed %s with no trust %s in the model of roots of %s: %s" % (name, CERTUTIL_TRUST, Path(bundle).name, listing.strip()))
        after = trust_databases_after_the_end(database)
        if after.count("integrity ok") != len(TRUST_DATABASE_FILES):
            raise RuntimeError("the databases NSS made for the roots of %s are not complete: %s" % (Path(bundle).name, after))
        for name in TRUST_DATABASE_FILES:
            shutil.copyfile(database / name, model / name)
    return model


def prepare_trust_model(executable: str, bundle: str, model: Path) -> Path:
    """The model of a profile that trusts the CA of the lab, in ``model``: the files of ``TRUST_DATABASE_FILES``. On Linux (``TRUST_MODEL_BY_CERTUTIL``) NSS makes them with no browser
    (``prepare_trust_model_by_certutil``; ``executable`` is not used); elsewhere a retail Firefox makes them and is ended by ``quit`` (``prepare_trust_model_by_retail``)."""
    if TRUST_MODEL_BY_CERTUTIL:
        return prepare_trust_model_by_certutil(bundle, model)
    return prepare_trust_model_by_retail(executable, bundle, model)


def prepare_trust_model_by_retail(executable: str, bundle: str, model: Path) -> Path:
    """The model of a profile that trusts the CA of the lab: a retail Firefox is started on a new profile, ``trust_roots`` imports the certificates of ``bundle`` (the function the retail cells use), the files of
    ``TRUST_DATABASE_FILES`` are copied into ``model``. The browser is ended the way a user's ends (``RetailSession.quit``, as ``prepare_nimbus_model`` does) BEFORE the copy: the databases are then written and closed, and nothing is left for the
    ``kill`` of ``RetailSession.__exit__``, whose ``end_session_processes`` waits up to ``SESSION_END_DEADLINE_S`` (30 s) for the processes of a tree it killed: every run that prepared a model without a ``quit`` (the retail and ours cells on a new profile) spent
    those 30 s inside the launch that ``run_side`` times, about 34 s against 7 s on Windows (run 50780337162, ``launch.deadline``). Ours has no Marionette: it receives these files. A browser that did not end with code 0, or that wrote no file, is a ``RuntimeError``, never an empty model."""
    model.mkdir(parents=True, exist_ok=True)
    # The same collection of cores as every browser the tests start (tests/_crash_cores.py): the soft core limit of this process raised to its hard limit BEFORE the browser starts, so a -11 at its end
    # leaves a core where kernel.core_pattern says and the evidence of the failed test (cores/<test>/) reads it with gdb. The runner's soft limit is 0: without this a crash here left no core (run 50803662350).
    _crash_cores.lift_the_core_limit_of_the_session()
    with CellRetailSession(executable, {}, {}, bundle) as session:
        code = session.quit()
        if code != 0:
            raise RuntimeError("the retail browser that imported the roots of %s ended with code %s; the databases after its end: %s; %s" % (
                Path(bundle).name, code, trust_databases_after_the_end(session.profile_directory), core_limit_words()))
        for name in TRUST_DATABASE_FILES:
            source = session.profile_directory / name
            if not source.is_file():
                raise RuntimeError("the retail browser that imported the roots of %s wrote no %s in its profile: there is no database of roots to give ours" % (Path(bundle).name, name))
            shutil.copyfile(source, model / name)
    return model


#: How long ``prepare_nimbus_model`` waits for the end of the first update of Nimbus: a bound for a browser that never gets there, never the pace of one that does.
NIMBUS_UPDATE_SECONDS = 300.0
UPDATE_DONE_JS = "return Services.prefs.getBoolPref(arguments[0], false);"


def prepare_nimbus_model(executable: str, model: Path, trust_model: Path, prefs: Optional[Dict[str, Any]] = None, seconds: float = NIMBUS_UPDATE_SECONDS,
                         diagnostics: Optional[Dict[str, Any]] = None) -> Dict[str, List[str]]:
    """The model of a retail profile that comes back: the browser is started on a new profile that trusts the CA of the lab (``trust_model``: the directory ``prepare_trust_model`` made, in the profile before the
    start), with NO pref and NO variable that points it at another server of Remote Settings: it asks the production names, which the lab's DNS answers with the lab's address and the Mozilla of the lab
    (``_dualstack_mozilla``) answers with the record that is pinned. An override of ``services.settings.server`` would make ``Utils.LOAD_DUMPS`` false (services/settings/Utils.sys.mjs:151-155) and the browser
    would no longer be the retail one. It waits for the end of the first update of Nimbus (the pref ``UPDATE_DONE_PREF`` that the loader sets when its update is over, read from chrome: an event, never a
    time), ends cleanly (``RetailSession.quit``) and its profile is copied into ``model`` without the files of its process; the preferences its ``user.js`` held are then taken out of the model's ``prefs.js``
    (``_dualstack_nimbus.strip_prefs``). Returns the active enrollments of the two stores. The lab must be up (its DNS and its Mozilla) while this runs.
    A browser that does not get to the end of the update in ``seconds``, or a model with no enrollment or with two stores that disagree, is a ``RuntimeError``. ``diagnostics`` is filled as it goes, whatever the end
    (data for a report, it decides nothing): ``wait_ended_after_s``, the seconds the wait for the end of the update lasted."""
    if not Path(trust_model).is_dir():
        raise ValueError("prepare_nimbus_model needs the profile files that trust the CA of the lab: %s is not a directory" % trust_model)
    session = CellRetailSession(executable, dict(prefs or {}), {}, trust_model=Path(trust_model))
    model = Path(model)
    # The model stands for a browser whose rollouts came from its enrollments: its session declares none of them, and none of their names is taken out of its prefs.js.
    from_the_enrolment = tuple(rollout.pref for rollout in ROLLOUTS if rollout.pref not in session.prefs)
    session.left_to_the_enrolment = from_the_enrolment
    with session:
        seen: List[Any] = []

        def updated() -> bool:
            value = session.call("chrome", "WebDriver:ExecuteScript", {"script": UPDATE_DONE_JS, "args": [nimbus.UPDATE_DONE_PREF]}).get("value")
            seen.append(value)
            return value is True

        waited = time.monotonic()
        ended = wait_until(updated, seconds, lambda: time.sleep(0.5))
        if diagnostics is not None:
            diagnostics["wait_ended_after_s"] = round(time.monotonic() - waited, 3)
        if not ended:
            raise RuntimeError("Nimbus did not end its first update (%s is %r, not true) in %.0f s: the Mozilla of the lab was not reached, or its record was refused" % (nimbus.UPDATE_DONE_PREF, seen[-1] if seen else None, seconds))
        code = session.quit()
        if code != 0:
            raise RuntimeError("the retail browser of the model ended with code %s" % code)
        nimbus.copy_profile_model(session.profile_directory, model)
        nimbus.strip_prefs(model / "prefs.js", [name for name in session.profile_prefs() if name not in from_the_enrolment])
    slugs = nimbus.read_enrolled_slugs(model)
    problems = nimbus.enrolment_problems(slugs)
    if problems:
        raise RuntimeError("; ".join(problems))
    return slugs


#: How long the launch of a browser that comes back waits for its rollout pref (the script timeout of Marionette, ``WebDriver:SetTimeouts``): a bound for a browser that never restores it, never the pace of one that does.
ROLLOUT_RESTORE_SECONDS = 120.0
#: The script timeout Marionette has by default, put back once the wait ended.
MARIONETTE_SCRIPT_TIMEOUT_MS = 30000
#: The chrome script of the launch of a browser that comes back (``arguments``: the name, the branch the enrollment writes it on and the value it gives it): it answers at once when the pref already has that value on that branch, and
#: otherwise when the observer of the pref sees it. The answer is the time (``Date.now()``) at which the browser saw the value and whether it was there already when the script ran. Nimbus restores the enrollment's prefs at
#: ``ExperimentManager._restoreEnrollmentPrefs``, with ``PrefUtils.setPref`` on the default branch for a rollout whose branch is ``default``; a user value set by the case does not stop it.
ROLLOUT_RESTORED_JS = """
const [name, branchName, expected] = arguments;
const done = arguments[arguments.length - 1];
const branch = branchName == "default" ? Services.prefs.getDefaultBranch("") : Services.prefs;
const read = () => {
  try {
    const type = branch.getPrefType(name);
    return type == branch.PREF_BOOL ? branch.getBoolPref(name) : type == branch.PREF_INT ? branch.getIntPref(name) : type == branch.PREF_STRING ? branch.getStringPref(name) : null;
  } catch (failure) {
    return null;
  }
};
if (read() === expected) {
  done(JSON.stringify({at_ms: Date.now(), already: true}));
} else {
  const observer = {
    observe() {
      if (read() === expected) {
        Services.prefs.removeObserver(name, observer);
        done(JSON.stringify({at_ms: Date.now(), already: false}));
      }
    },
  };
  Services.prefs.addObserver(name, observer);
}
"""


def wait_for_rollout(session: Any, rollout: Tuple[str, str, Any], seconds: float = ROLLOUT_RESTORE_SECONDS) -> Dict[str, Any]:
    """Until the browser of ``session`` has the pref of ``rollout`` (``(name, branch, value)``: ``_dualstack_nimbus.enrolled_pref``) with its value on its branch: the event is the pref changing (``ROLLOUT_RESTORED_JS``), never a
    fixed pause. ``seconds`` is the script timeout of Marionette; a pref that is not restored by then is a ``RuntimeError`` that names it. Returns ``{"name", "branch", "value", "at", "already"}``: ``at`` is the wall clock
    (epoch seconds) at which the browser saw the value; with ``already`` the value was there when the script ran, so ``at`` is when it was looked for, not when it came."""
    name, branch, value = rollout
    session.call("chrome", "WebDriver:SetTimeouts", {"script": int(seconds * 1000)})
    try:
        answer = session.call("chrome", "WebDriver:ExecuteAsyncScript", {"script": ROLLOUT_RESTORED_JS, "args": [name, branch, value]})
    except (RuntimeError, OSError) as failure:
        raise RuntimeError("the rollout pref %s was not restored to %r on the %s branch within %.0f s of the start of the browser that came back (the enrollment of its model did not set it again): %s"
                           % (name, value, branch, seconds, redact(str(failure)))) from failure
    session.call("chrome", "WebDriver:SetTimeouts", {"script": MARIONETTE_SCRIPT_TIMEOUT_MS})
    seen = json.loads(answer["value"])
    return {"name": name, "branch": branch, "value": value, "at": float(seen["at_ms"]) / 1000.0, "already": bool(seen["already"])}


def copy_trust_model(model: Path, profile: Path) -> Path:
    """A new profile directory of ours: the files of the model, and nothing else (the core writes the rest, and the seed of the case stays the one given: the directory has no record of another)."""
    profile.mkdir(parents=True, exist_ok=True)
    for name in TRUST_DATABASE_FILES:
        shutil.copyfile(model / name, profile / name)
    return profile


def prepare_ours_model(case: Dict[str, Any], model: Path, trust_model: Path, seconds: float = NIMBUS_UPDATE_SECONDS, diagnostics: Optional[Dict[str, Any]] = None) -> Dict[str, List[str]]:
    """The model of a profile of ours that comes back: ours is launched as ``open_ours`` launches it (``ours_session``: the seed and the options of the case) on a new profile made from ``trust_model`` (the files
    ``prepare_trust_model`` made, as ``trusting_profile`` makes it), with no pref and no variable that points it at another server of Remote Settings. Ours runs with ``-silent``: its first window, and so Nimbus, is born
    from the first page of the client (``new_page``). Ours has no Marionette, so the end of the first update is read where the browser leaves it: the profile's ``prefs.js`` on disk holds ``UPDATE_DONE_PREF`` as true, the state retail waits for in
    ``prepare_nimbus_model`` (``getBoolPref(name, false)``). The browser writes ``prefs.js`` itself shortly after a user pref changes, ``Preferences::HandleDirty``; a file that cannot be read yet is not yet. The session is then closed (a clean quit), the profile is copied into ``model`` and
    the prefs the core wrote in the profile's ``user.js`` are taken out of the model's ``prefs.js`` (``strip_prefs``) together with that file: the core writes its own at every launch. Returns the active enrollments of the two
    stores. A browser that does not get to the end of the update in ``seconds``, or a model with no enrollment or with two stores that disagree, is a ``RuntimeError``. ``diagnostics`` is filled as it goes, whatever the
    end (data for a report, it decides nothing and the condition of the wait is the one above): ``wait_ended_after_s``, ``update_done_value_at_end_of_wait`` (the value of ``UPDATE_DONE_PREF`` in the ``prefs.js`` of the
    profile when the wait ended) and ``update_done_value_in_model`` (the same in the ``prefs.js`` of the model once copied)."""
    if not Path(trust_model).is_dir():
        raise ValueError("prepare_ours_model needs the profile files that trust the CA of the lab: %s is not a directory" % trust_model)
    model = Path(model)
    profile = Path(tempfile.mkdtemp(prefix="invpw-ours-model-"))
    try:
        copy_trust_model(Path(trust_model), profile)
        prefs_js = profile / "prefs.js"
        with until_ended(ours_session(case, profile)) as context:
            context.new_page()
            waited = time.monotonic()
            ended = wait_until(lambda: nimbus.update_done_in_prefs_js(prefs_js), seconds, lambda: time.sleep(0.5))
            if diagnostics is not None:
                diagnostics["wait_ended_after_s"] = round(time.monotonic() - waited, 3)
                diagnostics["update_done_value_at_end_of_wait"] = nimbus.pref_value_in_prefs_js(prefs_js, nimbus.UPDATE_DONE_PREF)
            if not ended:
                seen = nimbus.pref_value_in_prefs_js(prefs_js, nimbus.UPDATE_DONE_PREF)
                raise RuntimeError("Nimbus did not end its first update (%s is not true in the prefs.js of the profile: it is %r) in %.0f s: the Mozilla of the lab was not reached, or its record was refused" % (nimbus.UPDATE_DONE_PREF, seen, seconds))
        written = nimbus.user_pref_names(profile / "user.js")
        nimbus.copy_profile_model(profile, model)
    finally:
        shutil.rmtree(profile, ignore_errors=True)
    (model / "user.js").unlink()
    nimbus.strip_prefs(model / "prefs.js", written)
    if diagnostics is not None:
        diagnostics["update_done_value_in_model"] = nimbus.pref_value_in_prefs_js(model / "prefs.js", nimbus.UPDATE_DONE_PREF)
    slugs = nimbus.read_enrolled_slugs(model)
    problems = nimbus.enrolment_problems(slugs)
    if problems:
        raise RuntimeError("; ".join(problems))
    return slugs


def model_result_path(out: Path) -> Path:
    """Where ``model`` writes what it made of the model in the directory ``out``: ``<out>.result.json``, beside it."""
    return Path(out).parent / (Path(out).name + ".result.json")


def make_model(side: str, case: Dict[str, Any], out: Path, diagnostics: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """The model profile of ``side`` (``retail`` or ``ours``) made in the directory ``out``, in the environment of a cell of that side: the files that trust the CA of the case first (``prepare_trust_model``), then launch 1
    (``prepare_nimbus_model`` or ``prepare_ours_model``), then the check that the model holds an active enrollment that sets ``heorder.ENABLED_PREF`` (``nimbus.enrolled_pref``). Returns ``{"side", "ok": True, "enrolled", "rollout_pref"}``;
    anything that is missing is an exception whose message says what. The case has no prefs of its own: a model is the same for every run that comes back from it. ``diagnostics`` is filled whatever the end (data for a
    report, it decides nothing): what ``prepare_nimbus_model`` and ``prepare_ours_model`` put in it, and ``enrollments`` (``_dualstack_nimbus.enrollment_report``) of the model directory when it exists."""
    if side not in ("retail", "ours"):
        raise CaseError("case side: %r has no model (a model is made for retail and for ours in process)" % (side,))
    if case["prefs"]:
        raise CaseError("case prefs: the model is made with none (%s): a pref of a case is set by the launch that comes back, never by the model" % sorted(case["prefs"]))
    if not case["ca_bundle"]:
        raise CaseError("case ca_bundle: a model trusts the CA of the lab, and the case names none")
    with contextlib.ExitStack() as stack:
        stack.enter_context(mock.patch.dict(os.environ, cell_environment(case, side), clear=True))
        executable = retail.retail_executable()
        trust = Path(tempfile.mkdtemp(prefix="invpw-model-trust-"))
        stack.callback(shutil.rmtree, trust, ignore_errors=True)
        prepare_trust_model(executable, case["ca_bundle"], trust)
        try:
            slugs = prepare_nimbus_model(executable, out, trust, diagnostics=diagnostics) if side == "retail" else prepare_ours_model(case, out, trust, diagnostics=diagnostics)
        finally:
            if diagnostics is not None and Path(out).is_dir():
                diagnostics["enrollments"] = nimbus.enrollment_report(out)
        name, branch, value = nimbus.enrolled_pref(out, heorder.ENABLED_PREF)
    return {"side": side, "ok": True, "enrolled": slugs, "rollout_pref": {"name": name, "branch": branch, "value": value}}


class RetailTab(Tab):
    """The retail page, through Marionette (``RetailDriver``)."""

    def __init__(self, session: retail.RetailSession) -> None:
        self.session = session
        self.driver = retail.RetailDriver(session)

    def goto(self, url: str) -> Optional[str]:
        try:
            self.driver.goto(url)
        except (RuntimeError, OSError) as failure:      # Marionette answers a navigation that ended on an error page with an error that names it
            return str(failure)
        return None

    def current_url(self) -> Optional[str]:
        try:
            return self.driver.eval("document.documentURI")
        except (RuntimeError, OSError):
            return None

    def page_eval(self, code: str) -> Any:
        raw = self.session.call("content", "WebDriver:ExecuteScript", {"script": PAGE_WORLD_JS, "args": [injection_source(code), ANSWER_ATTRIBUTE]})["value"]
        return unwrap(raw)

    def pause(self) -> None:
        self.driver.wait_for_timeout(PAUSE_MS)


# ---------------------------------------------------------------------------------------------------------------------------------------------- what a visit reads

def read_page(state: Any) -> Dict[str, Any]:
    """From what ``READ_JS`` answered: ``family`` (4 or 6), ``protocol`` (the echo's own word), ``next_hop`` and, when the page gave it, ``timing`` (as the page read it); a field the page did not give is ``unmeasured``. Raises ``ValueError`` when the
    body of the document is not the echo's answer."""
    state = state if isinstance(state, dict) else {}
    body = json.loads(str(state.get("text") or ""))
    family = body.get("family") if isinstance(body, dict) else None
    if family not in (4, 6):
        raise ValueError("the body of the document has no family")
    protocol = body.get("protocol")
    hop = state.get("hop")
    read: Dict[str, Any] = {"family": family, "protocol": protocol if isinstance(protocol, str) and protocol else UNMEASURED, "next_hop": hop if isinstance(hop, str) and hop else UNMEASURED}
    timing = state.get("timing")
    if isinstance(timing, dict):      # only when the page gave it: a reading that is not there is not a field of ``None``
        read["timing"] = timing
    return read


def visit_row(context: str, dest: str, n: int, outcome: str, read: Optional[Dict[str, Any]] = None, error: Optional[Tuple[Optional[str], Optional[str]]] = None) -> Dict[str, Any]:
    """A visit of the output. ``quic`` is None unless the visit was made by ``visit_until_quic``: then what the log of the sites says of it (``quic_reading``). ``error``, for a navigation that failed, is
    ``(the code of the error page the tab shows, the name Mozilla gave the failure)``, either None where the side did not read it: both are written in the row as ``error_page`` and ``error_name``, whatever the side."""
    read = read or {}
    row = {"context": context, "dest": dest, "n": n, "outcome": outcome, "family": read.get("family"), "protocol": read.get("protocol"), "next_hop": read.get("next_hop"), "quic": None}
    if "timing" in read:
        row["timing"] = read["timing"]
    if error is not None:
        row["error_page"], row["error_name"] = error
    return row


def is_blocked(reading: Any) -> bool:
    """Whether a reading says that a guard ended a wait (``BLOCKED``)."""
    return isinstance(reading, str) and reading.startswith(BLOCKED)


def blocked_quic_reading() -> str:
    """What a column of a destination (``h3.<dest>``, ``h3.sync.<dest>``) reads when the guard of its repeated visits (``visit_until_quic``) ended them with no request over QUIC in the log of the sites."""
    return "%s no request over QUIC within the guard of %d s" % (BLOCKED, QUIC_DEADLINE_S)


def blocked_quic_error(dest: str, visits: int, handshake: bool) -> str:
    """The error of the record for that destination: the reading, with what was seen (the visits made, and whether a QUIC handshake reached the port)."""
    return "%s (%s: %d visits, %s)" % (blocked_quic_reading(), dest, visits, "a QUIC handshake reached the port" if handshake else "no QUIC connection reached the port")


def settle(tab: Tab) -> bool:
    """After a navigation that failed, until the browser has put the page of the error in the tab (the event the next navigation must not interrupt: it is "interrupted by another navigation" and ends
    in NS_BINDING_ABORTED), or the deadline. True when the page of the error is there. A navigation that named the page, or ended with a name of ``ERROR_PAGE_NAMES`` (``read_visit``), is followed by that page (nsDocShell.cpp:6173-6252), so for both the
    absence at the deadline is a guard that ended, written as a blocked error; the result is read only there. A navigation that ended with another name has none (:6252) and is never waited for; one that hit its limit, or failed with no
    name, is still followed by a call of ``settle`` (``read_visit``), but its result is dropped: the absence is no error there."""
    return wait_until(lambda: error_code(tab.current_url()) is not None, SETTLE_DEADLINE_S, tab.pause)


def read_visit(tab: Tab, context: str, dest: str, n: int, url: str, errors: List[str]) -> Dict[str, Any]:
    """One visit: the navigation, and then either the code of the error page or what the document says."""
    phases.phase("visit %s/%s/%d" % (context, dest, n))
    problem = tab.goto(url)
    name = error_name(problem)
    code = error_code(tab.current_url()) or error_code(problem)
    if code is not None:
        if not settle(tab):      # the navigation named the page of the error, so it is the event that was expected: the tab never showed it
            errors.append("%s visit %s/%s/%d: the navigation ended on the error page %s and the tab did not show it within the guard of %d s" % (BLOCKED, context, dest, n, code, SETTLE_DEADLINE_S))
        return visit_row(context, dest, n, "error:" + code, error=(code, name))
    if name is not None:
        # The engine reports the failure by its name first and puts the page of the error in the tab after it, so for a name that brings the page (``ERROR_PAGE_NAMES``, from ``FilterStatusForErrorPage``) the address of the tab is read
        # once the page is there (the event ``settle`` waits for), not before: a side that answers with the name alone reads the same code of the page as the one whose answer holds the address of the page. A name that brings no
        # page (the filter returns NS_OK, nsDocShell.cpp:6252, and the tab is left where it was) is the reading itself: no wait, and the row has the name.
        if name not in ERROR_PAGE_NAMES:
            return visit_row(context, dest, n, "error:" + name, error=(None, name))
        if settle(tab):
            code = error_code(tab.current_url())
        else:      # the name says the navigation failed, and the page of the error is what follows a failure: the document never showed it within the guard (or could not be read), which is a guard that ended and not a reading
            code = None
            errors.append("%s visit %s/%s/%d: the navigation failed with %s and the tab did not show the error page within the guard of %d s" % (BLOCKED, context, dest, n, name, SETTLE_DEADLINE_S))
        return visit_row(context, dest, n, "error:" + (code or name), error=(code, name))
    limit = navigation_timeout(problem)
    if limit is not None:
        errors.append("visit %s/%s/%d: the navigation did not end within its limit of %d ms" % (context, dest, n, limit))
        settle(tab)
        return visit_row(context, dest, n, "error:timeout")
    if problem is not None:
        settle(tab)
        errors.append("visit %s/%s/%d: the navigation failed with no error page and no NS_ERROR name to read: %s" % (context, dest, n, redact(problem)))
        return visit_row(context, dest, n, UNMEASURED)
    try:
        return visit_row(context, dest, n, OUTCOME_OK, read_page(tab.page_eval(READ_JS)))
    except (ValueError, CellScriptError, RuntimeError, OSError) as failure:
        errors.append("visit %s/%s/%d: the document could not be read: %s: %s" % (context, dest, n, type(failure).__name__, redact(str(failure))))
        return visit_row(context, dest, n, UNMEASURED)


def navigation_timeout(text: Optional[str]) -> Optional[int]:
    """The limit in milliseconds of a navigation that ended with ``Timeout <N>ms exceeded`` (Playwright's own words), None when it did not."""
    match = re.search(r"Timeout ([0-9]+)ms exceeded", text or "")
    return int(match.group(1)) if match else None


def another_visit(seen: Sequence[Tuple[str, Optional[str]]], budget: int) -> bool:
    """Whether a destination gets one more visit. ``seen`` is the (outcome, protocol) of its visits so far, ``budget`` the most visits it may have. It stops at an outcome that is not ``ok`` (a refusal
    does not change by itself), at the budget, and one visit after the first that read HTTP/3 (the confirmation)."""
    if len(seen) >= budget or seen[-1][0] != OUTCOME_OK:
        return False
    protocols = [protocol for _, protocol in seen]
    if H3 in protocols:
        return len(protocols) < protocols.index(H3) + 2
    return True


def log_mark(path: Path) -> int:
    """The number of the last event in the log of the lab's sites (``seq``; 0 for none): what happened after it happened after now."""
    return max([int(r.get("seq", 0)) for r in lab.read_jsonl(path)] or [0])


def _as_name(value: Any) -> str:
    return str(value).strip().rstrip(".").lower()


def record_matches(record: Dict[str, Any], match: Dict[str, Any]) -> bool:
    """Whether ``record`` has every field of ``match``, each compared as a name (case and the final dot do not count)."""
    return all(_as_name(record.get(field)) == _as_name(value) for field, value in match.items())


def records_waited_for(wait: Dict[str, Any]) -> int:
    """How many records of the logs of ``wait`` match it now. The logs are shared by every run of the lab: a run counts this before it starts and waits for more."""
    return sum(1 for path in wait["logs"] for record in lab.read_jsonl(Path(path)) if record_matches(record, wait["match"]))


def wait_for_record(tab: Tab, wait: Dict[str, Any], before: int, clock: Callable[[], float] = time.monotonic) -> bool:
    """Until a record that matches ``wait`` is in the logs beyond the ``before`` the run counted at its start: an EVENT of the double's log, never a time. ``SETTLE_DEADLINE_S`` is the guard that only ends a hang; False when it ended
    the wait, and the run then closes as it was: the record the matrix reads (``rule_fired`` of the class) says the request never came."""
    return wait_until(lambda: records_waited_for(wait) > before, SETTLE_DEADLINE_S, tab.pause, clock)


#: How a wait after a refusal ended (``wait_for_refusal``): by the arrival of the mark at a server of the lab (``ENDED_BY_MARK``), or by its guard (``ENDED_BLOCKED``: nothing ended it).
ENDED_BY_MARK, ENDED_BLOCKED = "mark", "blocked"
#: The seconds between two looks of the watch for the mark: the look is at a record of the lab, this only paces how often the file is read.
MARK_LOOK_S = 0.05


def watch_for_the_mark(wait: Dict[str, Any], before: Tuple[int, int, int], clock: Callable[[], float] = time.monotonic, look: Optional[Callable[[], None]] = None) -> Dict[str, Any]:
    """Until the record of the arrival of the mark (``wait["mark"]``) is in the logs beyond the ``before[1]`` the run counted at its start, and then, at that look, how many questions of the browser the resolver of the machine had
    been asked since the run began (``wait["questions"]``, beyond ``before[2]``): ``{"arrived": True, "questions": <count>}``, or ``{"arrived": False}`` when ``SETTLE_DEADLINE_S`` ended the wait (a guard that only ends a hang). It is the
    lab that sees the arrival, in the record of the server that received the request, so the window it closes is the same for every browser whatever the browser does with the page afterwards."""
    pause = look if look is not None else (lambda: time.sleep(MARK_LOOK_S))
    if not wait_until(lambda: records_waited_for(wait["mark"]) > before[1], SETTLE_DEADLINE_S, pause, clock):
        return {"arrived": False}
    return {"arrived": True, "questions": records_waited_for(wait["questions"]) - before[2]}


def wait_for_refusal(tab: Tab, wait: Dict[str, Any], before: Tuple[int, int, int], clock: Callable[[], float] = time.monotonic, look: Optional[Callable[[], None]] = None) -> Dict[str, Any]:
    """The wait of a run, the same for every side, after the double answered a refusal. It ends by an EVENT of the lab and never by a time, and never by what the browser does:
    * the answered refusal is in the log of the double (``wait["refused"]``);
    * then the browser loads the page of the mark (``wait["mark"]["load"]``, an address of the lab with a visit number no visit uses) and the window ends when the lab's server records the request of that page (``wait["mark"]``
      ``logs`` and ``match``). A thread of its own watches for that record while the page loads (``watch_for_the_mark``), so the end of the window is the arrival of the request and not the end of the load of the browser;
    * what the run reads inside the window is the questions of the browser to the resolver of the machine (``wait["questions"]``): their number at the arrival of the mark is in the answer (``questions``), and the check
      reads no question beyond it. A question of the browser to the resolver ends nothing: a browser that asks it after the mark arrived is read as one that did not ask it.
    ``before`` is how many records each log held before the browser started (the logs are shared by every run): the refusal, the mark and the questions. ``SETTLE_DEADLINE_S`` is the guard that only ends a hang: a refusal never
    answered, or a mark that arrived at no server, says ``blocked`` and what it waited for, and the check turns it into a red ``blocked:`` of its own, never into a reading of the questions."""
    if not wait_until(lambda: records_waited_for(wait["refused"]) > before[0], SETTLE_DEADLINE_S, tab.pause, clock):
        return {"ended_by": ENDED_BLOCKED, "why": "the double answered no refusal that matches %s within the guard of %d s" % (wait["refused"]["match"], SETTLE_DEADLINE_S)}
    seen: Dict[str, Any] = {}

    def watch() -> None:
        try:
            seen.update(watch_for_the_mark(wait, before, clock, look))
        except Exception as failure:      # noqa: BLE001  a log that could not be read is a wait that did not end, with its words
            seen["error"] = "%s: %s" % (type(failure).__name__, redact(str(failure)))

    watcher = threading.Thread(target=watch, name="mark-watch", daemon=True)
    watcher.start()
    try:
        problem = tab.goto(wait["mark"]["load"])      # the stimulus: its end (the load, or its error page) is not the event
    finally:
        watcher.join()
    if "error" in seen:
        return {"ended_by": ENDED_BLOCKED, "why": "the watch for the request of the mark failed: %s" % seen["error"]}
    if not seen.get("arrived"):
        return {"ended_by": ENDED_BLOCKED, "why": "the request of the mark %s reached no server of the lab (nothing matches %s) within the guard of %d s after the refusal was answered; the load of the page ended with %s"
                % (wait["mark"]["load"], wait["mark"]["match"], SETTLE_DEADLINE_S, redact(problem) if problem else "no error")}
    return {"ended_by": ENDED_BY_MARK, "why": None, "questions": seen["questions"]}


def quic_target(case: Dict[str, Any], dest: str) -> Tuple[Optional[str], int]:
    """``(the name the QUIC handshake of ``dest`` carries, the port of the site)``: the name is None for a literal (no server name is sent for an address)."""
    if dest == HINT_DESTINATION:
        return services.HINT_HOST, case["hint_port"]
    return (lab.NAMES.get(dest), case["site_port"])


def _quic_host(wanted: Optional[str], seen: Any) -> bool:
    """Whether the name a record carries is the one wanted: the server name of a handshake, or the ``:authority`` of a request (it has the port after the name when the port is not 443); any name for a literal."""
    return wanted is None or seen in (wanted, "") or str(seen).startswith(wanted + ":")


def quic_handshake(records: Sequence[Dict[str, Any]], mark: int, host: Optional[str], port: int) -> Optional[Dict[str, Any]]:
    """The first record of a site after ``mark`` that says a QUIC connection of the client reached the port (a handshake or a request over the transport ``quic``), for that name when there is one."""
    for r in records:
        if (int(r.get("seq", 0)) > mark and r.get("service") in ("site", "hint") and r.get("transport") == "quic" and r.get("event") in ("handshake", "request") and r.get("port") == port
                and _quic_host(host, r.get("host"))):
            return r
    return None


def quic_request(records: Sequence[Dict[str, Any]], mark: int, host: Optional[str], port: int, n: int) -> Optional[Dict[str, Any]]:
    """The record of the site that says the page of the visit ``n`` was served over QUIC: a ``request`` over the transport ``quic`` after ``mark``, at the port, for the path of the echo and the query
    ``?v=n`` the visit asked (the log of the sites records the query of each request, ``_dualstack_services`` ``_answer``), for that name when there is one (a literal has none: the port says which site)."""
    for r in records:
        if (int(r.get("seq", 0)) > mark and r.get("service") in ("site", "hint") and r.get("transport") == "quic" and r.get("event") == "request" and r.get("port") == port
                and r.get("path") == services.FAMILY_PATH and r.get("query") == "?v=%d" % n and _quic_host(host, r.get("host"))):
            return r
    return None


def quic_reading(records: Sequence[Dict[str, Any]], first_mark: int, mark: int, host: Optional[str], port: int, n: int) -> Dict[str, Any]:
    """What the log says of the visit ``n`` (made after ``mark``; ``first_mark`` is the mark before the first visit of the destination): ``request`` (the page was served over QUIC), ``family`` of that request,
    ``handshake`` (a QUIC connection of the client reached the port since the first visit), ``deadline`` (False here: ``visit_until_quic`` sets it on the visit the deadline ended)."""
    served = quic_request(records, mark, host, port, n)
    return {"request": served is not None, "family": served.get("family") if served else None, "handshake": quic_handshake(records, first_mark, host, port) is not None, "deadline": False}


def visit_until_quic(tab: Tab, case: Dict[str, Any], record: Dict[str, Any], context: str, dest: str, clock: Callable[[], float] = time.monotonic,
                     after_first: Optional[Callable[[], None]] = None) -> None:
    """The visits of a destination on a network that carries UDP: after the first, one more visit, again and again, until the log of the sites records a REQUEST of the page of the visit over QUIC (the
    browser uses QUIC for a destination only once it has the Alt-Svc in its map and the background QUIC connection is up: the event is the use of QUIC, not the handshake of the connection), then one visit more to confirm.
    A visit is the stimulus, no pause between two visits, and the visits are not counted (``h3_visits`` only says that the workload looks for HTTP/3). ``QUIC_DEADLINE_S`` from the end of the first visit ends only a hang:
    the last visit then says ``deadline``, the record holds a ``blocked`` error and the destination reads ``blocked: ...`` (``blocked_quic_reading``), never ``no-h3``. A visit that is not ``ok`` ends it at once (a refusal does not change by itself).
    ``after_first`` is called once, after the first visit and before the second (``measure_model``)."""
    host, port = quic_target(case, dest)
    path = Path(case["site_log"])
    first_mark = log_mark(path)
    rows: List[Dict[str, Any]] = []

    def visit() -> Dict[str, Any]:
        n = len(rows) + 1
        mark = log_mark(path)
        row = read_visit(tab, context, dest, n, visit_url(case, dest, n), record["errors"])
        row["quic"] = quic_reading(lab.read_jsonl(path), first_mark, mark, host, port, n) if row["outcome"] == OUTCOME_OK else None
        rows.append(row)
        record["visits"].append(row)
        if n == 1 and after_first is not None:
            after_first()
        return row

    def over() -> bool:
        row = visit()
        return row["quic"] is None or row["quic"]["request"]

    if not over():
        wait_until(over, QUIC_DEADLINE_S, lambda: None, clock)
    last = rows[-1]
    if last["quic"] is None:
        return
    if last["quic"]["request"]:
        visit()
    else:
        last["quic"]["deadline"] = True
        record["errors"].append(blocked_quic_error(dest, len(rows), last["quic"]["handshake"]))


def visit_destination(tab: Tab, case: Dict[str, Any], record: Dict[str, Any], context: str, dest: str, clock: Callable[[], float] = time.monotonic,
                      after_first: Optional[Callable[[], None]] = None) -> None:
    """The visits of one destination. Where UDP reaches the site (``quic_road``), the log of the sites is there and the workload looks for HTTP/3 (``h3_visits`` > 0): ``visit_until_quic``, the event decides.
    Otherwise (a network that carries no UDP: the event cannot come) the visits of the budget ``1 + h3_visits``, the confirmation after the first h3 being ``another_visit``.
    ``after_first`` is called once, after the first visit and before the second, in both ways."""
    note_navigation(record, WALL())
    if case["site_log"] and case["quic_road"] and case["h3_visits"] > 0:
        visit_until_quic(tab, case, record, context, dest, clock, after_first)
        return
    seen: List[Tuple[str, Optional[str]]] = []
    budget = 1 + case["h3_visits"]
    while True:
        n = len(seen) + 1
        row = read_visit(tab, context, dest, n, visit_url(case, dest, n), record["errors"])
        seen.append((row["outcome"], row["protocol"]))
        record["visits"].append(row)
        if n == 1 and after_first is not None:
            after_first()
        if not another_visit(seen, budget):
            return


# ---------------------------------------------------------------------------------------------------------------------------------------------- what WebRTC reads

def _numbered(address: str, prefix: int) -> Any:
    return ipaddress.ip_network((address, prefix))


#: The addresses of the lab that are private: RFC 1918, the shared space of carriers, link-local and unique-local. Built from numbers, as the plan is.
PRIVATE_NETWORKS = (_numbered(lab.v4(10, 0, 0, 0), 8), _numbered(lab.v4(172, 16, 0, 0), 12), _numbered(lab.v4(192, 168, 0, 0), 16), _numbered(lab.v4(100, 64, 0, 0), 10),
                    _numbered(lab.v4(169, 254, 0, 0), 16), _numbered(lab.v6(0xFC00, 0, 0, 0, 0, 0, 0, 0), 7), _numbered(lab.v6(0xFE80, 0, 0, 0, 0, 0, 0, 0), 10))


def plan_names() -> Dict[Any, str]:
    """``{address: name}`` for the addresses of the lab's plan: the LAN addresses of each client (``<client>.lan4``, ``<client>.lan6``) and the WAN addresses of each router (``<router>.wan4``, ``<router>.wan6``)."""
    names: Dict[Any, str] = {}
    for c in lab.CLIENTS:
        for suffix, leg in (("lan4", c.v4), ("lan6", c.v6)):
            if leg is not None:
                names.setdefault(ipaddress.ip_address(leg.client), "%s.%s" % (c.label, suffix))
    for r in lab.ROUTERS:
        for suffix, leg in (("wan4", r.wan4), ("wan6", r.wan6)):
            if leg is not None:
                names.setdefault(ipaddress.ip_address(leg.client), "%s.%s" % (r.label, suffix))
    return names


def address_class(address: str, names: Optional[Dict[Any, str]] = None) -> str:
    """``mdns`` for a ``.local`` name, the name the plan gives the address, ``private`` for any other private address, ``other`` for the rest (public addresses outside the plan, loopback, unspecified)."""
    if address.lower().endswith(".local"):
        return "mdns"
    try:
        parsed = ipaddress.ip_address(address.split("%", 1)[0])
    except ValueError:
        return "other"
    named = (plan_names() if names is None else names).get(parsed)
    if named is not None:
        return named
    return "private" if any(parsed.version == net.version and parsed in net for net in PRIVATE_NETWORKS) else "other"


def parse_candidate(line: str) -> Optional[Dict[str, Any]]:
    """The fields of an ICE candidate line (``candidate:<foundation> <component> <protocol> <priority> <address> <port> typ <type> [raddr <address> rport <port>] ...``), or None when it is not one.
    The address is kept for the relations and the class; it is never written to the output."""
    parts = line.strip().removeprefix("a=").removeprefix("candidate:").split()
    if len(parts) < 8 or parts[6] != "typ" or not parts[5].isdigit():
        return None
    out: Dict[str, Any] = {"type": parts[7], "protocol": parts[2].lower(), "address": parts[4], "port": int(parts[5]), "related_address": None, "related_port": None}
    for key, value in zip(parts[8:], parts[9:]):
        if key == "raddr":
            out["related_address"] = value
        elif key == "rport" and value.isdigit():
            out["related_port"] = int(value)
    return out


def _family(address: str) -> Optional[int]:
    try:
        return ipaddress.ip_address(address.split("%", 1)[0]).version
    except ValueError:
        return None      # a name (mDNS) has no family a page can read


def describe_candidate(parsed: Dict[str, Any], names: Optional[Dict[Any, str]] = None) -> Dict[str, Any]:
    return {"type": parsed["type"], "protocol": parsed["protocol"], "family": _family(parsed["address"]), "port": parsed["port"], "related_port": parsed["related_port"],
            "address_class": address_class(parsed["address"], names)}


def _same_address(a: str, b: str) -> bool:
    try:
        return ipaddress.ip_address(a) == ipaddress.ip_address(b)
    except ValueError:
        return False      # two names are not known to be one address


def public_addresses(clients: Optional[Sequence[Any]] = None) -> Dict[int, Any]:
    """``{family: {address}}``: the addresses a server of the lab sees of a client over each family (``Client.exit_address``: the router's WAN address for IPv4 behind NAT44, the client's own address for
    IPv6, which the lab routes without translation). It is the public address of the family that the lab knows, and the one a page can compare a host candidate with."""
    out: Dict[int, Any] = {4: set(), 6: set()}
    for c in lab.CLIENTS if clients is None else clients:
        for family in (4, 6):
            address = c.exit_address(family)
            if address is not None:
                out[family].add(ipaddress.ip_address(address))
    return out


def _is_public(address: str, public: Dict[int, Any]) -> bool:
    try:
        parsed = ipaddress.ip_address(address.split("%", 1)[0])
    except ValueError:
        return False
    return parsed in public[parsed.version]


#: The dynamic UDP ports of Windows, the range a port 0 comes from and ours too: after the last comes the first.
HOST_PORTS_DYNAMIC = (49152, 65535)


def host_port_climbs(ports: Sequence[int], kept: Sequence[Sequence[int]] = ()) -> List[int]:
    """The climbs between the ports of one connection, counted in the ports the system could give: the ports of the ``kept`` blocks between two of them do not count, so 1 is the next port it could give. With every port in
    ``HOST_PORTS_DYNAMIC`` the ports are on a circle and the longest climb is left out: it is the stretch the connection did not go through."""
    ordered = sorted(ports)
    first, last = HOST_PORTS_DYNAMIC

    def held(low: int, high: int) -> int:
        return sum(max(0, min(end, high) - max(start, low) + 1) for start, end in kept)

    climbs = [b - a - held(a + 1, b - 1) for a, b in zip(ordered, ordered[1:])]
    if all(first <= port <= last for port in ordered):
        low, high = ordered[0], ordered[-1]
        climbs.append((last - high) + (low - first) + 1 - held(high + 1, last) - held(first, low - 1))
        climbs.remove(max(climbs))
    return climbs


def ports_of_the_two_families_are_next(ports4: Sequence[int], ports6: Sequence[int], read_kept: Optional[Callable[[], Sequence[Sequence[int]]]] = None,
                                       errors: Optional[List[str]] = None) -> Optional[bool]:
    """Whether a port of one family is the next the system could give after a port of the other (``host_port_climbs``: the blocks it keeps, read with ``read_kept``, are not counted). The blocks are read only where no two
    ports are a distance of 1 apart, which no block can change; None when they could not be read then. ``read_kept`` None: the system keeps none."""
    pairs = [(a, b) for a in ports4 for b in ports6]
    if any(abs(a - b) == 1 for a, b in pairs):
        return True
    try:
        kept = read_kept() if read_kept is not None else ()
    except lab.LabError as failure:
        if errors is not None:
            errors.append("webrtc: the ports the system keeps could not be read: %s" % redact(str(failure)))
        return None
    return any(host_port_climbs(pair, kept) == [1] for pair in pairs)


def relations_of(parsed: Sequence[Dict[str, Any]], public: Optional[Dict[int, Any]] = None, read_kept: Optional[Callable[[], Sequence[Sequence[int]]]] = None,
                 errors: Optional[List[str]] = None) -> Dict[str, Any]:
    """What the candidates say of each other, without an address: for each server-reflexive candidate, whether a host candidate has the same address and port; whether the UDP host candidates
    of the two families have consecutive ports (``ports_of_the_two_families_are_next``; None when a family has none to compare); for each family (``v4``, ``v6``) whether the host candidates are at the public address of that family
    (``public_addresses``: True when all are, False when one is not, None when there is no host candidate with an address, a name having none) and whether there is a server-reflexive candidate."""
    public = public_addresses() if public is None else public
    hosts = [c for c in parsed if c["type"] == "host"]
    reflexive = [{"family": _family(c["address"]), "protocol": c["protocol"],
                  "matches_host": any(_same_address(c["address"], h["address"]) and c["port"] == h["port"] for h in hosts)} for c in parsed if c["type"] == "srflx"]
    ports = {family: [h["port"] for h in hosts if h["protocol"] == "udp" and _family(h["address"]) == family] for family in (4, 6)}
    consecutive: Optional[bool] = None
    if ports[4] and ports[6]:
        consecutive = ports_of_the_two_families_are_next(ports[4], ports[6], read_kept, errors)
    host_is_public: Dict[str, Optional[bool]] = {}
    for family in (4, 6):
        addresses = [h["address"] for h in hosts if _family(h["address"]) == family]
        host_is_public["v%d" % family] = all(_is_public(a, public) for a in addresses) if addresses else None
    return {"srflx_matches_host": reflexive, "host_udp_ports_consecutive": consecutive, "host_is_public": host_is_public,
            "has_srflx": {"v%d" % family: any(r["family"] == family for r in reflexive) for family in (4, 6)}}


def webrtc_unmeasured(permission: bool) -> Dict[str, Any]:
    return {"permission": permission, "gathering": UNMEASURED, "ice_connection": UNMEASURED, "connection": UNMEASURED, "candidates": [], "events": [], "relations": relations_of([]), "get_user_media": None}


def webrtc_result(state: Dict[str, Any], permission: bool, errors: List[str]) -> Dict[str, Any]:
    """The ``webrtc`` of the output from the state the page kept (``window.__cellRtc``)."""
    parsed: List[Dict[str, Any]] = []
    unreadable = 0
    for line in state.get("candidates") or []:
        found = parse_candidate(str(line))
        if found is None:
            unreadable += 1
        else:
            parsed.append(found)
    if unreadable:
        errors.append("webrtc: %d candidate lines are not ICE candidates" % unreadable)
    if state.get("error"):
        errors.append("webrtc: the page said %s" % redact(str(state["error"])))
    names = plan_names()
    return {"permission": permission, "gathering": state.get("gathering") or UNMEASURED, "ice_connection": state.get("ice_connection") or UNMEASURED, "connection": state.get("connection") or UNMEASURED,
            "candidates": [describe_candidate(c, names) for c in parsed], "events": [str(e) for e in state.get("events") or []], "relations": relations_of(parsed, read_kept=lab.kept_udp_ports, errors=errors), "get_user_media": state.get("gum") if permission else None}


# ---------------------------------------------------------------------------------------------------------------------------------------------- the measurement

def host_repeats_of(state: Any, count: int) -> List[Dict[str, Any]]:
    """``webrtc["host_repeats"]`` from the state of ``_WEBRTC_REPEATS_START``: of each of the ``count`` connections the state of its gathering and the UDP ports of its host candidates, nothing else. A connection
    that was not made is ``unmeasured``, never left out."""
    made = state.get("connections") if isinstance(state, dict) else None
    out = []
    for connection in list(made or [])[:count]:
        parsed = [parse_candidate(str(line)) for line in connection.get("candidates") or []]
        out.append({"gathering": connection.get("gathering") or UNMEASURED, "ports": [c["port"] for c in parsed if c is not None and c["type"] == "host" and c["protocol"] == "udp"]})
    return out + [{"gathering": UNMEASURED, "ports": []} for _ in range(count - len(out))]


def new_record(side: str, name: str) -> Dict[str, Any]:
    return {"side": side, "case": name, "prefs_that_differ": {}, "tls": TLS_RETAIL if side == "retail" else TLS_OURS, "launch": {"ok": False, "error": None},
            "visits": [], "webrtc": None, "session": None, "errors": [], "road": None, "declaration": None, "exit_udp": None}


def error_of(failure: BaseException) -> Dict[str, str]:
    return {"class": type(failure).__name__, "message": redact(str(failure))}


def safe_eval(tab: Tab, code: str) -> Tuple[Any, Optional[str]]:
    """``(value, None)``, or ``(None, the words of the failure)``: a script that did not run is a missing reading, never a value."""
    try:
        return tab.page_eval(code), None
    except Exception as failure:      # noqa: BLE001  the reading is recorded as missing, with the words
        return None, "%s: %s" % (type(failure).__name__, redact(str(failure)))


def measure_session(tab: Tab, record: Dict[str, Any]) -> None:
    phases.phase("session")
    value, problem = safe_eval(tab, SESSION_JS)
    if problem is not None or not isinstance(value, dict):
        record["session"] = {"timezone": UNMEASURED, "language": UNMEASURED, "languages": UNMEASURED}
        record["errors"].append("session: not read: %s" % (problem or "the page answered %s" % type(value).__name__))
        return
    record["session"] = {"timezone": value.get("timezone") or UNMEASURED, "language": value.get("language") or UNMEASURED, "languages": value.get("languages") or UNMEASURED}


def not_complete_error(gathering: str) -> str:
    """The error of a gathering that was read and had not completed at the deadline, with its last state."""
    return "webrtc: the gathering did not reach 'complete' before the deadline (last state: %s)" % gathering


def measure_webrtc(tab: Tab, case: Dict[str, Any], record: Dict[str, Any], context: str = DEFAULT_CONTEXT, wanted: Optional[Dict[str, Any]] = None) -> None:
    """WebRTC on the document of the first destination ``context`` reached (the visit 0 of it), the default context unless a context of ours asks it (``wanted``: the ``webrtc`` of that context, and the result is
    ``record["context_webrtc"][name]``, a key the record has only when a context asked; the result of the default context is ``record["webrtc"]``)."""
    phases.phase("webrtc")
    wanted = case["webrtc"] if wanted is None else wanted
    result = webrtc_unmeasured(wanted["permission"])
    if context == DEFAULT_CONTEXT:
        record["webrtc"] = result
    else:
        record.setdefault("context_webrtc", {})[context] = result
    reached = [row["dest"] for row in record["visits"] if row["context"] == context and row["outcome"] == OUTCOME_OK]
    if not reached:
        record["errors"].append("webrtc: no destination of the %s context was reached, so no secure document to run on" % context)
        return
    problem = tab.goto(visit_url(case, reached[0], WEBRTC_VISIT))
    if problem is not None:
        record["errors"].append("webrtc: the document did not load: %s" % redact(problem))
        return
    _, problem = safe_eval(tab, webrtc_start_js(stun_servers(wanted), wanted["permission"]))
    if problem is not None:
        record["errors"].append("webrtc: the measurement did not start: %s" % problem)
        return
    seen: Dict[str, Any] = {}

    def gathered() -> bool:
        state, failure = safe_eval(tab, WEBRTC_READ_JS)
        seen["state"], seen["failure"] = state, failure
        return isinstance(state, dict) and bool(state.get("done"))

    finished = wait_until(gathered, WEBRTC_DEADLINE_S, tab.pause)
    state = seen.get("state")
    if not isinstance(state, dict):
        record["errors"].append("webrtc: the state of the gathering could not be read: %s" % (seen.get("failure") or "the page kept none"))
        return
    result.update(webrtc_result(state, wanted["permission"], record["errors"]))
    if not finished:
        record["errors"].append(not_complete_error(result["gathering"]))
    if wanted.get("host_repeats") and result["gathering"] == "complete":
        measure_host_repeats(tab, wanted["host_repeats"], result, record["errors"])


def measure_host_repeats(tab: Tab, count: int, result: Dict[str, Any], errors: List[str]) -> None:
    """The ports of ``count`` more connections of the same page, after its gathering (``webrtc_repeats_js``), in ``result["host_repeats"]``; and the blocks of ports the system keeps at that moment in
    ``result["host_ports_kept"]`` (``lab.kept_udp_ports``), None when they could not be read."""
    state: Any = None
    _, problem = safe_eval(tab, webrtc_repeats_js(count))
    if problem is None:
        def repeated() -> bool:
            nonlocal state, problem
            state, problem = safe_eval(tab, WEBRTC_REPEATS_READ_JS)
            return isinstance(state, dict) and bool(state.get("done"))

        wait_until(repeated, WEBRTC_DEADLINE_S, tab.pause)
    result["host_repeats"] = host_repeats_of(state, count)
    try:
        result["host_ports_kept"] = lab.kept_udp_ports()
    except lab.LabError as failure:
        result["host_ports_kept"] = None
        errors.append("webrtc: the ports the system keeps could not be read: %s" % redact(str(failure)))
    said = state.get("error") if isinstance(state, dict) else None
    if any(c["gathering"] != "complete" for c in result["host_repeats"]):
        errors.append("webrtc: the further connections did not all complete their gathering: %s" % redact(str(said or problem or "no word from the page")))


def model_unmeasured(why: str, record: Dict[str, Any]) -> None:
    """The reads of the rollouts are ``unmeasured``, with the reason, in the output and in ``errors``."""
    record["model"] = {"upload": UNMEASURED, "error": UNMEASURED, "reason": why}
    record["errors"].append("model: not read: %s" % why)


def measure_model(tab: Tab, case: Dict[str, Any], record: Dict[str, Any]) -> None:
    """The reads of what the rollouts of Nimbus change for a page (``_MODEL_START``), on the document of the first visit of the first destination, made right after that visit and before the next one: the browser that is enrolled
    later (retail on a new profile receives the rollouts seconds after it starts) reads the same page as the one that is not. ``record["model"]`` is ``{"upload": {...}, "error": ...}``: ``error`` is the name of the failure of the two
    fetches, None when they ended. A first visit that was not ``ok`` has no document to read on, and the reads are ``unmeasured`` with the reason."""
    phases.phase("model")
    first = record["visits"][-1] if record["visits"] else None
    if first is None or first["outcome"] != OUTCOME_OK:
        model_unmeasured("the first visit was %s, so there is no document to read on" % (first["outcome"] if first else "not made"), record)
        return
    _, problem = safe_eval(tab, model_start_js())
    if problem is not None:
        model_unmeasured("the reads did not start: %s" % problem, record)
        return
    seen: Dict[str, Any] = {}

    def ended() -> bool:
        state, failure = safe_eval(tab, MODEL_READ_JS)
        seen["state"], seen["failure"] = state, failure
        return isinstance(state, dict) and bool(state.get("done"))

    finished = wait_until(ended, MODEL_DEADLINE_S, tab.pause)
    state = seen.get("state")
    if not isinstance(state, dict):
        model_unmeasured("the state of the reads could not be read: %s" % (seen.get("failure") or "the page kept none"), record)
        return
    if not finished:
        model_unmeasured("the two fetches did not end before the deadline", record)
        return
    upload = state.get("upload")
    record["model"] = {"upload": upload if isinstance(upload, dict) else UNMEASURED, "error": state.get("error")}


#: The wall clock (epoch seconds) the ``timeline`` is made from: the browser's own ``Date.now()`` of the observer is on the same clock, and a test puts its own here.
WALL: Callable[[], float] = time.time
#: What the ``timeline`` says of the rollout pref of ours: ours has no Marionette, so the arrival of a pref in it is not read, and no estimate stands in its place.
ROLLOUT_NOT_READABLE = "not readable without Marionette"
#: What the ``timeline`` says where the first request of the run starts: the lab's records of the sites carry no time (``seq`` only), so the start of the first navigation, noted by the executor, is the time.
FIRST_REQUEST_SOURCE = "executor navigation start (the lab's records of the sites carry no time)"


def start_timeline(started: float, returned: float, opened: "Opened") -> Dict[str, Any]:
    """The ``timeline`` of a run that is a browser that came back (a case with a ``profile_model``), at the moment its launch returned: ``started`` is the wall clock (epoch seconds) just before the launch, every time of it is
    in seconds from there. ``rollout_pref_seconds`` is when the browser saw the rollout pref (retail: the observer of ``wait_for_rollout``) or ``ROLLOUT_NOT_READABLE``; ``first_request_seconds`` is filled by ``note_navigation``."""
    rollout = opened.rollout
    return {"launch_started": started, "launch_returned_seconds": round(returned - started, 3), "rollout_pref": heorder.ENABLED_PREF,
            "rollout_pref_seconds": ROLLOUT_NOT_READABLE if rollout is None else round(rollout["at"] - started, 3),
            "rollout_pref_already_set_when_read": None if rollout is None else rollout["already"],
            "first_request_seconds": UNMEASURED, "first_request_source": FIRST_REQUEST_SOURCE}


#: The chrome script that reads a pref ONCE on the default branch (``arguments[0]``: its name): ``{"value": ...}``, with ``null`` where the default branch has no value of that name. No observer and no wait.
DEFAULT_PREF_JS = """
const [name] = arguments;
const branch = Services.prefs.getDefaultBranch("");
let value = null;
try {
  const type = branch.getPrefType(name);
  value = type == branch.PREF_BOOL ? branch.getBoolPref(name) : type == branch.PREF_INT ? branch.getIntPref(name) : type == branch.PREF_STRING ? branch.getStringPref(name) : null;
} catch (failure) {
  value = null;
}
return JSON.stringify({value});
"""


def read_default_pref(session: Any, name: str) -> Dict[str, Any]:
    """The value of the pref ``name`` on the default branch of the browser of ``session``, read once through Marionette (chrome scope): ``{"name", "branch": "default", "value"}``, ``value`` None where the branch holds none."""
    answer = session.call("chrome", "WebDriver:ExecuteScript", {"script": DEFAULT_PREF_JS, "args": [name]})
    return {"name": name, "branch": "default", "value": json.loads(answer["value"])["value"]}


#: The chrome script that reads a pref as THE BROWSER USES IT (the user branch when it holds a value, the default one otherwise: ``getXPref`` reads both) ONCE (``arguments[0]``: its name): ``{"value": ...}``, ``null`` where
#: no pref of that name exists. No observer and no wait.
EFFECTIVE_PREF_JS = """
const [name] = arguments;
const prefs = Services.prefs;
let value = null;
try {
  const type = prefs.getPrefType(name);
  value = type == prefs.PREF_BOOL ? prefs.getBoolPref(name) : type == prefs.PREF_INT ? prefs.getIntPref(name) : type == prefs.PREF_STRING ? prefs.getStringPref(name) : null;
} catch (failure) {
  value = null;
}
return JSON.stringify({value});
"""
PREF_BRANCH = "effective"


def pref_reading(value: Any) -> Dict[str, Any]:
    """The entry of ``build_prefs`` for what a chrome read gave: the value, or ``unmeasured`` where the browser holds no pref of that name (never a number the test chose)."""
    return {"branch": PREF_BRANCH, "value": UNMEASURED if value is None else value}


def read_pref(session: Any, name: str) -> Dict[str, Any]:
    """The value of the pref ``name`` as the browser of the retail ``session`` uses it, read once through Marionette (chrome scope): an entry of ``build_prefs``."""
    answer = session.call("chrome", "WebDriver:ExecuteScript", {"script": EFFECTIVE_PREF_JS, "args": [name]})
    return pref_reading(json.loads(answer["value"])["value"])


def read_retail_prefs(session: Any, names: Sequence[str], errors: List[str]) -> Dict[str, Dict[str, Any]]:
    """``build_prefs`` of a retail run: each of ``names`` read once. A read that failed is ``unmeasured`` and an error of the record that says why, never a value."""
    out: Dict[str, Dict[str, Any]] = {}
    for name in names:
        try:
            out[name] = read_pref(session, name)
        except (ValueError, KeyError, RuntimeError, OSError) as failure:
            out[name] = pref_reading(None)
            errors.append("build_prefs: %s was not read: %s: %s" % (name, type(failure).__name__, redact(str(failure))))
        else:
            if out[name]["value"] == UNMEASURED:
                errors.append("build_prefs: the browser holds no pref named %s" % name)
    return out


#: What the launch that reads the prefs of ours (``read_ours_prefs``) has that the measured launch has not, and nothing else: the record of the cell lists them (``build_prefs_launch``), and a test holds the launch to this list.
PREFS_LAUNCH_DIFFERENCES = ("argument: -marionette -remote-allow-system-access (_marionette.launch)", "environment: MOZ_REMOTE_ALLOW_SYSTEM_ACCESS=1", "pref: marionette.port=0 (a free port)",
                           "pref: remote.prefs.recommended=false (Marionette applies none of its recommended prefs: the values read are those of the measured launch)")


def read_ours_prefs(case: Dict[str, Any]) -> Dict[str, Any]:
    """``{"build_prefs": {...}, "errors": [...], "launch": {...}}`` of the build of ours: the launch of the run (``open_ours``: the same wrapper, road, prefs, core, binary and the same KIND of profile, a copy of the model of a case that comes
    back or the profile that trusts the CA of the lab, ``returning_profile`` / ``trusting_profile``) made once more with the four things of ``PREFS_LAUNCH_DIFFERENCES`` and no other, each of ``case["read_prefs"]`` read once in chrome
    scope as ``read_pref`` reads it for retail, and the browser closed. ``launch`` says which profile it was and lists the four differences (the record of the cell carries it). It runs OUTSIDE the run it is for (the command ``prefs``, started
    by the caller before the run) so that nothing this launch asks of the lab is in the records of the run (``World.since``), and the browser of the run itself has no Marionette. The launch opens its page (``ours_browser(...).new_page``, as the
    run does) BEFORE the session is asked for: the wrapper starts with ``-silent``, no window exists until a page does, and ``WebDriver:NewSession`` is answered only once a window exists (the command timed out at 180 s without it)."""
    import webfont_probe

    errors: List[str] = []
    found: Dict[str, Dict[str, Any]] = {}
    with contextlib.ExitStack() as stack:
        with mock.patch.dict(os.environ, dict(cell_environment(case, "ours"), MOZ_REMOTE_ALLOW_SYSTEM_ACCESS="1"), clear=True):
            profile = launch_profile(stack, case)
            session = ours_session(case, profile, probe=True)
            with until_ended(session) as entered:
                ours_browser(session, entered, profile).new_page(ignore_https_errors=True)
                marionette = webfont_probe._Marionette(webfont_probe.marionette_active_port(profile))
                try:
                    marionette.call("WebDriver:NewSession", {"capabilities": {"alwaysMatch": {}}})
                    marionette.call("Marionette:SetContext", {"value": "chrome"})
                    for name in case["read_prefs"]:
                        answer = marionette.call("WebDriver:ExecuteScript", {"script": EFFECTIVE_PREF_JS, "args": [name]})
                        found[name] = pref_reading(json.loads(answer["value"])["value"])
                        if found[name]["value"] == UNMEASURED:
                            errors.append("build_prefs: the browser holds no pref named %s" % name)
                finally:
                    marionette.close()
    kind = "model" if case["profile_model"] is not None else "trusting" if case["ca_bundle"] else "none"
    return {"build_prefs": found, "errors": errors, "launch": {"profile": kind, "differs_from_the_measured_launch": list(PREFS_LAUNCH_DIFFERENCES)}}


#: The chrome script that reads, once and at the first window, how the wait of ``-first-startup`` ended (``FirstStartup.sys.mjs``: ``state`` is TIMED_OUT when ``first-startup.timeout`` ended the wait, SUCCESS when the update did, and ``elapsed`` the
#: milliseconds the wait took, both set by ``FirstStartup.init`` before the first window): the state, the values of TIMED_OUT and SUCCESS of this build (the two states a wait ends in, the only ones ``elapsed`` is set for: FirstStartup.sys.mjs, the loop of ``init``) and the elapsed. No observer and no wait.
FIRST_STARTUP_STATE_JS = """
const {FirstStartup} = ChromeUtils.importESModule("resource://gre/modules/FirstStartup.sys.mjs");
return JSON.stringify({state: FirstStartup.state, timed_out_state: FirstStartup.TIMED_OUT, success_state: FirstStartup.SUCCESS, elapsed_ms: typeof FirstStartup.elapsed == "number" ? FirstStartup.elapsed : null});
"""


def read_first_startup(session: Any) -> Dict[str, Any]:
    """``{"state", "timed_out_state", "success_state", "elapsed_ms"}`` of ``FirstStartup`` in the browser of ``session``, read once through Marionette (chrome scope); a value the browser did not give, or a read that failed, is ``unmeasured``, never a number the test chose."""
    try:
        found = json.loads(session.call("chrome", "WebDriver:ExecuteScript", {"script": FIRST_STARTUP_STATE_JS, "args": []})["value"])
    except Exception:      # a failed read is a record that says it was not measured
        found = None
    found = found if isinstance(found, dict) else {}
    return {key: UNMEASURED if found.get(key) is None else found[key] for key in ("state", "timed_out_state", "success_state", "elapsed_ms")}


def first_startup_timeline(started: float, returned: float, opened: "Opened") -> Dict[str, Any]:
    """The ``timeline`` of a run started with ``-first-startup``, at the moment its launch returned (``started``: the wall clock, epoch seconds, just before the launch): ``rollout_pref_at_first_window`` is the value
    the rollout pref had on the default branch when the first window existed (``read_default_pref``, one read), ``first_request_seconds`` is filled by ``note_navigation``."""
    first = opened.rollout_at_first_window
    return {"launch_started": started, "launch_returned_seconds": round(returned - started, 3), "rollout_pref": heorder.ENABLED_PREF,
            "rollout_pref_at_first_window": UNMEASURED if first is None else first["value"],
            "first_request_seconds": UNMEASURED, "first_request_source": FIRST_REQUEST_SOURCE}


def note_navigation(record: Dict[str, Any], now: float) -> None:
    """The first navigation of a run with a ``timeline`` starts at ``now`` (epoch seconds): the time of its first request (``FIRST_REQUEST_SOURCE``). Later ones change nothing."""
    line = record.get("timeline")
    if line is not None and line["first_request_seconds"] == UNMEASURED:
        line["first_request_seconds"] = round(now - line["launch_started"], 3)


def note_visits_ended(record: Dict[str, Any], context: str, dest: str) -> None:
    """The moment (``WALL``, epoch seconds) the visits of ``dest`` in ``context`` ended, appended to ``record["visits_ended"]`` in the order they ended. Registration only, for ours and for retail: the questions that the resolver of the machine
    received before and after such a moment are read by ``_dualstack_matrix.questions_between`` (the name of the proxy asked for by the first page against the whole workload, and what is asked after the last visit, when the browser closes)."""
    record.setdefault("visits_ended", []).append({"context": context, "dest": dest, "wall": WALL()})


def measure_tabs(opened: "Opened", case: Dict[str, Any], record: Dict[str, Any]) -> None:
    if case["session"]:
        measure_session(opened.default, record)
    for index, dest in enumerate(case["destinations"]):
        # The reads of the rollouts are made once, on the first visit of the first destination of the default context.
        reads = (lambda: measure_model(opened.default, case, record)) if case["model_reads"] and index == 0 else None
        visit_destination(opened.default, case, record, DEFAULT_CONTEXT, dest, after_first=reads)
        note_visits_ended(record, DEFAULT_CONTEXT, dest)
    for context in case["contexts"]:
        opening = WALL()      # registration only: the seconds the page of a context with a road of its own took (``contexts_opened``); the judgement is ``_dualstack_deadlines``
        tab = opened.new_tab(context["road"])
        record.setdefault("contexts_opened", {})[context["name"]] = round(WALL() - opening, 3)
        for dest in context["destinations"]:
            visit_destination(tab, case, record, context["name"], dest)
            note_visits_ended(record, context["name"], dest)
        if context.get("webrtc") is not None:
            measure_webrtc(tab, case, record, context["name"], context["webrtc"])
    if case["webrtc"] is not None:
        measure_webrtc(opened.default, case, record)


class Opened:
    """A launched browser: its default tab, and how to make a tab in a context with a road of its own (ours only)."""

    def __init__(self, default: Tab, new_tab: Optional[Callable[[Dict[str, Any]], Tab]] = None) -> None:
        self.default = default
        self._new_tab = new_tab
        #: A browser that came back and was asked when its rollout pref arrived (``wait_for_rollout``): what it answered; None where nothing can be read (ours has no Marionette).
        self.rollout: Optional[Dict[str, Any]] = None
        #: A browser started with ``-first-startup``, and what it held of the rollout pref on the default branch when its first window existed (``read_default_pref``); None for any other run.
        self.rollout_at_first_window: Optional[Dict[str, Any]] = None
        #: The same run, and how the wait of its first startup ended (``read_first_startup``): the event ``_dualstack_deadlines`` reads the launch of retail beyond; None for any other run.
        self.first_startup: Optional[Dict[str, Any]] = None
        #: What the core measured of the UDP of the exit of the launch (``exit_udp_record``), read from the session in process and copied to the record by ``run_side``; None where nothing can be read (retail, ours-remote).
        self.exit_udp: Optional[Dict[str, Any]] = None
        #: The version of the retail build this launch started, read by ``open_retail`` next to the executable it ran and copied to the record by ``run_side``; None for ours.
        self.retail_version: Optional[str] = None

    def new_tab(self, road: Dict[str, Any]) -> Tab:
        if self._new_tab is None:
            raise CaseError("contexts: this side has no context with a road of its own")
        return self._new_tab(road)


#: The key of the case of a run, written by the run and never given (``parse_case`` refuses it), that holds the wall clock (``WALL``) at which the launch of its browser started (``launch_starts``).
LAUNCH_STARTED = "launch_started_at"


def launch_starts(case: Dict[str, Any]) -> None:
    """The browser of the run starts now: the clock of the launch (``launch.returned_seconds``, the ``timeline``) is read here, after what the lab does first. Every opener calls it once, between the profile of the run and its browser.

    What the lab does first is the profile that trusts its CA (``trusting_retail_model``, ``trusting_profile``): on Windows a retail browser of its own makes the databases and is closed (``prepare_trust_model_by_retail``). The close of a
    Firefox, retail as much as ours, takes about 30 s in a few runs of a thousand: the shutdown of Glean waits up to 30 s for its uploader (``uploader_shutdown``, third_party/rust/glean-core/src/lib.rs, FIREFOX_159_0_RELEASE; of the
    2520 retail runs of 15 rounds of 21 and 22 December 2026, 8 lasted 24 s or more above the median of their cell, on Linux always between the phases ``closing`` and ``closed``). Counted in the launch, the close of that other browser was read
    as a launch of ours that missed the deadline of the measurement of the exit: cell http-525-late, run 50977119429, 47.648 s against 7.639 s of retail, with 31.5 s in which no browser asked the DNS of the lab a name."""
    phases.phase("browser")
    case[LAUNCH_STARTED] = WALL()


def _extra_prefs_of(prefs: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    return dict(prefs) if prefs else None


def context_tab(browser: Any, stack: contextlib.ExitStack, road: Dict[str, Any]) -> Tab:
    """A page of a new context of ``browser`` with ``ignore_https_errors`` and, for a road that is a proxy, the proxy of the context (a direct road leaves the context on the launch's own)."""
    options: Dict[str, Any] = {"ignore_https_errors": True}
    proxy = ours_proxy(road)
    if proxy is not None:
        options["proxy"] = proxy
    context = browser.new_context(**options)
    stack.callback(context.close)
    return OursTab(context.new_page())


def open_retail(stack: contextlib.ExitStack, case: Dict[str, Any]) -> Opened:
    executable = retail.retail_executable()
    opened = launch_retail(stack, case, executable)
    opened.retail_version = retail.retail_version(executable)
    return opened


def launch_retail(stack: contextlib.ExitStack, case: Dict[str, Any], executable: str) -> Opened:
    prefs = side_prefs("retail", case)
    prefs.update(retail_road_prefs(case["road"]))
    if case["first_startup"]:
        # A new profile, as every retail run with no model (the trust model), started with ``-first-startup``: no wait for any pref, the first window is the event (Marionette answers once it exists). The rollout pref is read once.
        trust_model = trusting_retail_model(stack, executable, case)
        launch_starts(case)
        session = stack.enter_context(CellRetailSession(executable, prefs, RETAIL_CAPABILITIES, trust_model=trust_model, first_startup=True))
        opened = Opened(RetailTab(session))
        opened.rollout_at_first_window = read_default_pref(session, heorder.ENABLED_PREF)
        opened.first_startup = read_first_startup(session)
        return opened
    if case["profile_model"] is None:
        trust_model = trusting_retail_model(stack, executable, case)
        launch_starts(case)
        session = stack.enter_context(CellRetailSession(executable, prefs, RETAIL_CAPABILITIES, trust_model=trust_model))
        return Opened(RetailTab(session))
    # A browser that comes back: the profile is a copy of the model, whose database of roots already trusts the CA of the lab. The tab is handed back once the rollout that the enrollment of the model sets again is in the browser.
    model = Path(case["profile_model"])
    rollout = nimbus.enrolled_pref(model, heorder.ENABLED_PREF)
    launch_starts(case)
    session = stack.enter_context(CellRetailSession(executable, prefs, RETAIL_CAPABILITIES, profile_model=model))
    opened = Opened(RetailTab(session))
    opened.rollout = wait_for_rollout(session, rollout)
    return opened


def road_is_given_by_name(road: Dict[str, Any]) -> bool:
    """Whether the road of a case is a proxy given to the browser by the NAME of the gateway of the lab (``services.GATEWAY_HOST``: ``Road.by_name`` in the matrix, ``_road_json``) and not by an address."""
    return road.get("host") == services.GATEWAY_HOST


#: How long the retail browser of a run has to end after ``Marionette:Quit``: a guard against a browser that hangs, never the pace of one that ends (``RetailSession.quit`` waits for the exit of the process, an event).
RETAIL_CLOSE_SECONDS = 90.0
#: ``record["retail_close"]["how"]``: the browser ended by itself after ``Marionette:Quit`` (``CLOSED_BY_QUIT``: what a user does, and its pings ran as they do for a user), or it did not and its tree was ended (``CLOSED_BY_KILL``: its close and its pings never ran).
CLOSED_BY_QUIT, CLOSED_BY_KILL = "quit", "killed"


def close_retail(session: retail.RetailSession, record: Dict[str, Any], seconds: float = RETAIL_CLOSE_SECONDS) -> None:
    """Ends the retail browser of a run the way a user's ends (``RetailSession.quit``: ``Marionette:Quit`` with ``eAttemptQuit``, then the wait for its exit), so that its close and its pings run as they do for a user, and ours is compared with a retail that did them.
    The record says how it ended (``retail_close``: ``how``, the ``exit_code`` and the ``error``): a browser that did not end in ``seconds`` is left to ``RetailSession.__exit__``, which ends its whole tree, and the record says ``CLOSED_BY_KILL`` with the words of the failure,
    so that the cell is judged against a retail whose close did not run (``_dualstack_matrix.retail_close_problems``) and never in silence. It never raises: the close of a browser is not the end of the run."""
    try:
        code = session.quit(seconds)
    except BaseException as failure:      # noqa: BLE001  a browser that did not end, or whose session was already gone: the tree is ended by the exit of the stack, and the record says so
        record["retail_close"] = {"how": CLOSED_BY_KILL, "exit_code": None, "error": error_of(failure)}
        return
    record["retail_close"] = {"how": CLOSED_BY_QUIT, "exit_code": code, "error": None}


def trusting_retail_model(stack: contextlib.ExitStack, executable: str, case: Dict[str, Any]) -> Optional[Path]:
    """The files that make a retail profile trust the CA of the case, in the profile before the browser starts, for every retail run of the lab (never ``trusted_ca``, the import after the start: ``CellRetailSession``
    says why it races the trust cache, and the lab answers the production names of Mozilla, so every retail browser opens a TLS connection to the lab at start). Made as ``trusting_profile`` makes ours: by
    ``prepare_trust_model``, in the process that runs the cell (on Linux inside the namespace of its network), and removed when ``stack`` closes. None for a case with no ``ca_bundle``."""
    if not case["ca_bundle"]:
        return None
    model = Path(tempfile.mkdtemp(prefix="invpw-retail-trust-model-"))
    stack.callback(shutil.rmtree, model, ignore_errors=True)
    return prepare_trust_model(executable, case["ca_bundle"], model)


def trusting_profile(stack: contextlib.ExitStack, case: Dict[str, Any]) -> Optional[Path]:
    """The profile directory of ours (in process and served, ``open_ours_remote``) for a case that has a CA to trust: the model is prepared by the retail browser (``prepare_trust_model``, the executable of ``retail_executable``) and copied into a directory of this
    session; both are removed when ``stack`` closes. None for a case with no ``ca_bundle``: ours then starts as it always did."""
    if not case["ca_bundle"]:
        return None
    model = Path(tempfile.mkdtemp(prefix="invpw-trust-model-"))
    stack.callback(shutil.rmtree, model, ignore_errors=True)
    profile = Path(tempfile.mkdtemp(prefix="invpw-ours-profile-"))
    stack.callback(shutil.rmtree, profile, ignore_errors=True)
    prepare_trust_model(retail.retail_executable(), case["ca_bundle"], model)
    return copy_trust_model(model, profile)


def returning_profile(stack: contextlib.ExitStack, case: Dict[str, Any]) -> Path:
    """The profile directory of ours for a case that has a ``profile_model``: a copy of the model (made by ``prepare_ours_model``: it trusts the CA of the lab and holds the enrollments of Nimbus), removed when ``stack`` closes."""
    profile = Path(tempfile.mkdtemp(prefix="invpw-ours-profile-"))
    stack.callback(shutil.rmtree, profile, ignore_errors=True)
    return nimbus.copy_profile_model(Path(case["profile_model"]), profile)


def launch_profile(stack: contextlib.ExitStack, case: Dict[str, Any]) -> Optional[Path]:
    """The profile directory of ours for ``case``, chosen in ONE place for the launch of the run (``open_ours``) and the launch that reads the prefs (``read_ours_prefs``): a case with a ``profile_model`` comes back
    (``returning_profile``), any other gets the profile that trusts the CA of the lab (``trusting_profile``, None for a case with no ``ca_bundle``)."""
    return returning_profile(stack, case) if case["profile_model"] is not None else trusting_profile(stack, case)


def token_of(session: Any) -> str:
    """The token of the launch of ``session``, read while it is open (the teardown empties the session's own); empty for a session that has none, and then there is nothing to wait for."""
    return getattr(getattr(session, "_session_token", None), "value", "")


def wait_until_ended(token: str) -> None:
    """Waits until the session ``token``, already closed, has ENDED. Its close returns when the browser has exited, while the senders of the shutdown pings it started still read their prefs and their ping files in the profile
    (``_session_end``): a profile the lab removes right after (``trusting_profile``, ``returning_profile``) leaves them nothing, and they exit without opening a connection."""
    if token:
        from _session_end import ensure_ended

        ensure_ended(token)


@contextlib.contextmanager
def until_ended(session: Any) -> Iterator[Any]:
    """``session`` entered, and on the way out ended and not only closed (``wait_until_ended``)."""
    token = ""
    try:
        with session as entered:
            token = token_of(session)
            yield entered
    finally:
        wait_until_ended(token)


def ours_session(case: Dict[str, Any], profile: Optional[Path], probe: bool = False) -> Any:
    """The wrapper in process for ``case``, as every cell of ours launches it (``profile`` None: no persistent profile). ``probe``: the launch of ``read_ours_prefs``, the same one with Marionette (``_marionette.launch``)."""
    from invisible_playwright import InvisiblePlaywright

    prefs = _extra_prefs_of(effective_prefs(case))
    marionette = _marionette.launch(prefs) if probe else {"extra_prefs": prefs}
    return InvisiblePlaywright(case["seed"], headless=True, proxy=ours_proxy(case["road"]), humanize=False, show_cursor=False,
                               udp_stun_servers=case["udp_stun"] or None, binary_path=os.environ.get("INVPW_BINARY_PATH") or None, profile_dir=profile, **marionette)


def ours_browser(session: Any, entered: Any, profile: Optional[Path]) -> Any:
    """The browser that makes the pages of the cell, from what entering ``session`` (``ours_session``) gave: that browser itself, or for a persistent launch (``profile``) the browser that owns the default context. The contexts
    of the cell are made by it, and ``new_context`` / ``new_page`` of that browser get the defaults of the profile (viewport, locale, timezone) only when the session patches them, as it does for a launch that is not persistent.
    One function for the launch of the run (``open_ours``) and the launch that reads the prefs (``read_ours_prefs``)."""
    if profile is None:
        return entered
    root = entered.browser
    if root is None:
        raise RuntimeError("the persistent session has no browser to make a context with")
    session._patch_new_context_defaults(root)
    return root


def exit_udp_record(exit: Any, udp_stun: Optional[Sequence[str]], proxy: Optional[Dict[str, str]]) -> Optional[Dict[str, Any]]:
    """What the core reports of the UDP of the exit of a launch, as the record of the run holds it (``record["exit_udp"]``; reported, never judged): None for no exit (a session that measured none), else
    ``verdict`` (``Exit.udp_verdict``: ``coherent``, ``no``, ``unmeasured`` or None for a road with no relay), ``probe`` (None, or ``{"outcome", "v4", "v6"}`` of ``Exit.udp``, the exchange through the relay), ``exit`` (``{"v4", "v6"}``,
    what the core measured for the exit), ``road`` (the ``exit`` field of ``Exit.to_road`` on the road of ``proxy``, built as the launch builds it, ``road_of(parse_proxy(proxy))``: the ``v4`` family and the ``udp``, ``whole`` or ``none``, that
    the engine is told, and the ``v6`` of the road, which the core writes as the IPv6 address it measured for the exit or None (``_exit.py`` ``to_road``, core ba6fb9d), written here as its class like the addresses of ``exit``) and ``servers_asked`` (the STUN servers the launch ASKED, not the ones the session used: rebuilt from the launch, ``stun_servers(udp_stun or None)``, the list of the launch or ``DEFAULT_STUN_SERVERS`` of the core installed when the launch names none, each as
    ``<who>/<family>/<port>``: ``lab-stun`` for the lab's STUN, else the class of its address, the family 4 or 6, the port as the core asked it; the session does not keep the list it measured with). No address is written, in the record or in an error: the addresses of the exit and of the probe
    are written as their class (``address_class``; None stays None), as a WebRTC candidate is."""
    if exit is None:
        return None
    from invisible_core._proxy import parse_proxy, road_of
    from invisible_core._udp_exit import stun_servers

    def classed(address: Optional[str]) -> Optional[str]:
        return None if address is None else address_class(address)

    def road_classed(road: Dict[str, Any]) -> Dict[str, Any]:
        """The ``exit`` field of the road the core builds, with its ``v6`` (the address of the exit, or None: ``_exit.py`` ``to_road``, core ba6fb9d) as its class: an address never enters the record."""
        return {**road, "v6": classed(road["v6"])}

    def server_text(host: str, port: int) -> str:
        ours = host in (str(ipaddress.ip_address(services.STUN4)), str(ipaddress.ip_address(services.STUN6)))
        return "%s/%d/%d" % ("lab-stun" if ours else address_class(host), 6 if ":" in host else 4, port)

    probe = None if exit.udp is None else {"outcome": exit.udp.outcome, "v4": classed(exit.udp.v4), "v6": classed(exit.udp.v6)}
    return {"verdict": exit.udp_verdict, "probe": probe, "exit": {"v4": classed(exit.v4), "v6": classed(exit.v6)}, "road": road_classed(exit.to_road(road_of(parse_proxy(proxy)))["exit"]),
            "servers_asked": [server_text(host, port) for host, port in stun_servers(udp_stun or None)]}


def open_ours(stack: contextlib.ExitStack, case: Dict[str, Any]) -> Opened:
    """The wrapper in process: ``InvisiblePlaywright``, a page of a new context with ``ignore_https_errors``, and a context for each road a case adds. With a ``ca_bundle`` the launch is persistent, on a profile that
    trusts the CA (``trusting_profile``): the root is the browser's, so its own requests trust it too; the pages stay in new contexts of the browser, as they are without a profile."""
    profile = launch_profile(stack, case)
    launch_starts(case)
    session = ours_session(case, profile)
    browser = ours_browser(session, stack.enter_context(until_ended(session)), profile)
    if case["mark_channel"] and ours_proxy(case["road"]) is not None:
        ask_for_mark()      # the launch has returned and the first page is not made: what the proxy of the road has received up to here (the launch of the core) is told from the requests of the run by the mark
    opened = Opened(OursTab(browser.new_page(ignore_https_errors=True)), lambda road: context_tab(browser, stack, road))
    # What the core measured of the UDP of the exit: the session holds the exit it measured (``session._exit``, None for a session that measured none). The other sides read none: retail has no core, and the served browser of ours-remote
    # measures in the process of the server, which this process cannot read.
    # A reading that fails is a record of its own failure: it never makes the launch fail.
    try:
        opened.exit_udp = exit_udp_record(getattr(session, "_exit", None), case["udp_stun"], ours_proxy(case["road"]))
    except Exception as failure:      # noqa: BLE001  reported, never judged: the launch has returned and the cell measures what it measures
        opened.exit_udp = {"error": error_of(failure)}
    return opened


def open_ours_remote(stack: contextlib.ExitStack, case: Dict[str, Any]) -> Opened:
    """The road of the clients in production: ``launch_server`` of the wrapper, and the stock Playwright client that connects to its WebSocket (as ``test_networkidle_through_a_served_browser_with_routes_e2e.py``).
    With a ``ca_bundle`` the served browser starts on the profile of ``trusting_profile`` too, as ours in process does: the lab answers the production names of Mozilla (Remote Settings among them) with a certificate of its
    CA, and a browser that does not trust it reads SEC_ERROR_UNKNOWN_ISSUER where retail does not (mozlog main.18628:10271 of run 49853965544). ``launch_server`` has no option for the directory of the profile: its launch goes
    through ``remote._launch_params`` to ``op_launch``, which takes ``userDataDir`` (a directory of the caller, which ``SessionFiles`` does not remove: ``trusting_profile`` registers its removal in ``stack``), so the lab puts it
    in the params of that one call. The profile is new (only the files of ``TRUST_DATABASE_FILES``): the served browser does not come back from a model."""
    import importlib

    from invisible_playwright._juggler import remote as remote_module

    profile = trusting_profile(stack, case)
    launch_starts(case)
    launch_params = remote_module._launch_params

    def with_the_profile(*args: Any, **kwargs: Any) -> Dict[str, Any]:
        params = launch_params(*args, **kwargs)
        params["userDataDir"] = str(profile)
        return params

    # The patch lasts for this one call: the launch of this cell and no other.
    with (mock.patch.object(remote_module, "_launch_params", with_the_profile) if profile is not None else contextlib.nullcontext()):
        server = remote_module.launch_server(headless=True, binary_path=os.environ.get("INVPW_BINARY_PATH") or None, seed=case["seed"], proxy=ours_proxy(case["road"]), humanize=False, show_cursor=False,
                                             extra_prefs=_extra_prefs_of(effective_prefs(case)), udp_stun_servers=case["udp_stun"] or None)
    stack.callback(wait_until_ended, token_of(getattr(server, "_session", None)))      # runs after the close below, before the profile is removed
    stack.callback(server.close)
    client = stack.enter_context(importlib.import_module("playwright.sync_api").sync_playwright())
    browser = client.firefox.connect(server.ws_endpoint)
    stack.callback(browser.close)

    return Opened(context_tab(browser, stack, {"kind": ROAD_DIRECT}), lambda road: context_tab(browser, stack, road))


OPENERS = {"retail": open_retail, "ours": open_ours, "ours-remote": open_ours_remote}


def run_side(side: str, case: Dict[str, Any], record: Dict[str, Any]) -> None:
    """Launches the browser of ``side`` and measures; everything it opened is closed when this returns. A launch that fails is ``launch.ok = false`` with the class and message, and no visit. Either way ``launch.returned_seconds`` is the seconds from the start of the browser of the run (``launch_starts``: what the lab does first is not in them) to the return of its launch, and ``measure_tabs`` writes ``contexts_opened`` (judged by ``_dualstack_deadlines``, never here)."""
    record["prefs_that_differ"] = side_prefs(side, case)
    record["road"] = road_record(case["road"])
    record["declaration"] = case["declaration"]
    if case["ca_bundle"]:
        record["tls"] = TLS_WITH_CA.get(side, record["tls"])
    with contextlib.ExitStack() as stack:
        stack.callback(phases.phase, "closed")      # the first callback registered is the last to run: after the browser and everything it opened are closed
        try:
            stack.enter_context(mock.patch.dict(os.environ, cell_environment(case, side), clear=True))
            phases.phase("launching")
            waiting = case["wait_for_record"]
            before = records_waited_for(waiting) if waiting else 0      # counted before the browser starts: only a record that arrives after counts
            refusing = case["wait_for_refusal"]
            refusal_before = (records_waited_for(refusing["refused"]), records_waited_for(refusing["mark"]), records_waited_for(refusing["questions"])) if refusing else (0, 0, 0)
            case[LAUNCH_STARTED] = WALL()      # the opener reads it again when its browser starts, after what the lab does first (``launch_starts``): this one is of an opener that failed before
            try:
                opened = OPENERS[side](stack, case)
            except Exception as failure:      # noqa: BLE001  a refusal of the core, a missing binary, a road the side cannot be given: the cell says so and measures nothing
                record["launch"] = {"ok": False, "error": error_of(failure), "returned_seconds": round(WALL() - case[LAUNCH_STARTED], 3)}
                return
            started, returned = case[LAUNCH_STARTED], WALL()      # the one reading of the end of the launch: ``returned_seconds`` and the timeline have it
            record["launch"] = {"ok": True, "error": None, "returned_seconds": round(returned - started, 3)}
            record["exit_udp"] = opened.exit_udp
            if side == "retail":      # what a retail browser does with a failure can change with its version (``_dualstack_matrix.no_gathering_problems``)
                record["retail_version"] = opened.retail_version
            if side == "retail":      # registered after the session entered the stack, so it runs before the session ends its tree: the browser is closed as a user closes it, and the tree only if it did not close
                stack.callback(close_retail, opened.default.session, record)
            if side == "retail" and case["read_prefs"]:
                record["build_prefs"] = read_retail_prefs(opened.default.session, case["read_prefs"], record["errors"])
            if case["profile_model"] is not None:
                record["timeline"] = start_timeline(started, returned, opened)
            elif case["first_startup"]:
                record["timeline"] = first_startup_timeline(started, returned, opened)
                record["first_startup"] = opened.first_startup
            measure_tabs(opened, case, record)
            if waiting:      # the request the double's rule acts on may come from the browser's own background after the page was read: the browser stays open until the double has recorded it (an event; the guard only ends a hang)
                phases.phase("waiting")
                wait_for_record(opened.default, waiting, before)
            refusal = case["wait_for_refusal"]
            if refusal:      # the browser stays open until the refusal was answered and the request of the mark reached a server of the lab (``wait_for_refusal``); the guard only ends a hang
                phases.phase("waiting")
                record["refusal_wait"] = wait_for_refusal(opened.default, refusal, refusal_before)
        finally:
            phases.phase("closing")


def write_record(path: Path, record: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(record, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def model_main(side: str, case_file: Path, out: Path) -> int:
    """The command ``model``: ``make_model`` and the file ``model_result_path(out)``. Exit code: 0 when the model was made, 1 when it was not (the file says what was missing), 2 when the case could not be read."""
    result: Dict[str, Any] = {"side": side, "ok": False, "error": None}
    diagnostics: Dict[str, Any] = {}      # filled by ``make_model`` as it goes: the result carries it whatever the end
    code = 1
    model_result_path(out).parent.mkdir(parents=True, exist_ok=True)
    try:
        case = parse_case(json.loads(Path(case_file).read_text(encoding="utf-8")), side)
        result = make_model(side, case, out, diagnostics)
        code = 0
    except CaseError as failure:
        result["error"], code = error_of(failure), 2
    except BaseException as failure:      # noqa: BLE001  the result is written whatever happened; what the model started was closed by its own stack
        result["error"] = error_of(failure)
    result["diagnostics"] = diagnostics
    model_result_path(out).write_text(json.dumps(result, indent=2, sort_keys=True, default=list) + "\n", encoding="utf-8")
    return code


def prefs_main(side: str, case_file: Path, out: Path) -> int:
    """The command ``prefs``: ``read_ours_prefs`` and its answer written to ``out``. A launch or a read that failed is the answer too (``build_prefs`` ``unmeasured`` for each name and the error in ``errors``): exit code 0 when the answer was
    written, 2 when the case could not be read."""
    try:
        case = parse_case(json.loads(Path(case_file).read_text(encoding="utf-8")), side)
    except CaseError as failure:
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps({"build_prefs": {}, "errors": [str(failure)]}, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        return 2
    try:
        answer = read_ours_prefs(case)
    except BaseException as failure:      # noqa: BLE001  the answer is written whatever happened; the browser was closed by the stack of the launch
        answer = {"build_prefs": {name: pref_reading(None) for name in case["read_prefs"]}, "errors": ["build_prefs: the launch that reads them failed: %s: %s" % (type(failure).__name__, redact(str(failure)))]}
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(answer, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return 0


def main(argv: Optional[Sequence[str]] = None) -> int:
    """Exit code: 0 when the record was written (a launch that failed is a record), 1 when the measurement crashed (the record has the crash in ``errors``), 2 when the case could not be read."""
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    run = sub.add_parser("run")
    run.add_argument("--side", choices=SIDES, required=True)
    run.add_argument("--case", type=Path, required=True)
    run.add_argument("--out", type=Path, required=True)
    model = sub.add_parser("model")
    model.add_argument("--side", choices=("retail", "ours"), required=True)
    model.add_argument("--case", type=Path, required=True)
    model.add_argument("--out", type=Path, required=True, help="the directory the model profile is made in; what was made is written beside it, %s" % model_result_path(Path("<out>")).name)
    prefs = sub.add_parser("prefs")
    prefs.add_argument("--side", choices=("ours", "ours-remote"), required=True)
    prefs.add_argument("--case", type=Path, required=True)
    prefs.add_argument("--out", type=Path, required=True, help="the file the answer of ``read_ours_prefs`` is written to")
    args = parser.parse_args(argv)
    if args.command == "model":
        return model_main(args.side, args.case, args.out)
    if args.command == "prefs":
        return prefs_main(args.side, args.case, args.out)
    phases.start(args.out)      # the phase file is derived from --out: a case has no key for it (parse_case refuses an unknown one)
    raw = json.loads(args.case.read_text(encoding="utf-8"))
    record = new_record(args.side, str(raw.get("name")) if isinstance(raw, dict) else "unreadable")
    try:
        case = parse_case(raw, args.side)
    except CaseError as failure:
        record["errors"].append(str(failure))
        record["launch"]["error"] = error_of(failure)
        write_record(args.out, record)
        return 2
    code = 0
    try:
        run_side(args.side, case, record)
    except BaseException as failure:      # noqa: BLE001  the record is written whatever happened; the browser was closed by the stack
        record["errors"].append("the measurement crashed: %s: %s" % (type(failure).__name__, redact(str(failure))))
        code = 1
    write_record(args.out, record)
    return code


if __name__ == "__main__":
    raise SystemExit(main())
