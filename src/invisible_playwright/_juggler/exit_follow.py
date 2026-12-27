"""The exits that the contexts given a proxy of their own are behind, followed while the session is open (decision wrapper-08).

A context given a proxy of its own (``new_context(proxy=...)``, ``browser.new_page(proxy=...)``) is born with the zone, the language and the position of
the exit of THAT proxy (``invisible_core._udp_exit.own_proxy_context``, called by ``BrowserDispatcher._apply_context_options``). This registry keeps the
exit that each endpoint was born with, and makes the contexts behind it follow it the way the session follows its own (``_session.egress_ancora_valido``,
``_session.geo_of_exit``):

* the session of the page goes on, whatever the exit does;
* at most every ``INTERVAL_S`` seconds per endpoint, a new page of a context behind it and a new context given it measure the exit again;
* the exit holds (``regge``): the zone and the position of the birth; the exit changed (``derivata``): the zone and the position that
  ``invisible_core._geo.session_geo_of`` decides for the exit now (the function that decides them at birth: no second formula), given the zone the
  caller wrote or ``"auto"`` and the language ALREADY decided for the context; it cannot be measured (``non_misurabile``): they stay what they were;
* a context is followed from the moment it is registered, and while it is born (``born`` to ``birth_done``) the exit that moves sends it nothing: it is
  marked, and ``birth_done`` sends what the exit it is at decides once the last command of the birth (``Browser.setContextProxy``) has gone;
* what the caller wrote for the context stays (the rule is ``invisible_core._udp_exit._written``, imported, not rewritten), and the language never moves;
* a context born after the exit changed is born with the zone, the position AND THE ROAD of the exit it is at, not with those of the exit the core kept
  for the endpoint when it first measured it (``ExitCache`` keeps the first conclusive exit for the life of the browser).

THE ROAD FOLLOWS TOO (``_session.road_to_follow``, the rule the session of the launch and the served browser follow their own exit by). The road is what the engine was
told when the context was born (``Browser.setContextProxy``: the forms the proxy accepts, the families of the exit with its IPv6 address, the UDP road). When the exit
changed and keeps the families of the birth, the UDP of the new exit is measured again, once for the endpoint (one UDP ASSOCIATE more at the proxy; from the STUN servers of
the browser), and every live context of the endpoint is sent ``Browser.setContextProxy`` with the road of that exit (``context_proxy_command`` of the core); when the exit
comes back, the road of the birth, with no measurement. The command a context is born with stays the LAST command about it (`BrowserDispatcher._apply_context_options`).

KNOWN LIMIT. The families of the exit of the birth (IPv4, IPv6) are the engine's, read once from its environment, and the declared network is drawn from them: an exit that
changes to another set of families keeps the road and the network of the birth, and only the zone and the position follow.

THE CHECK BLOCKS ITS THREAD, up to 20 s (the measurement of the exit through the proxy) every ``INTERVAL_S`` seconds per endpoint. ``newContext`` and
``newPage`` with a proxy are answered from a thread of their own already (``BrowserDispatcher.answers_later``), and so is the ``newPage`` of a context
whose check is due (``BrowserContextDispatcher.answers_later``): the worker that took the command is free.

Nothing here refuses: a check that fails for any reason leaves the contexts as they were, and the page opens.
"""
from __future__ import annotations

import threading
from typing import Any, Dict, Optional, Tuple

from invisible_core import SessionLocale
from invisible_core._exit import Exit
from invisible_core._udp_exit import ExitCache, _written, context_proxy_command

from .way_out import leave_the_place

#: Twin of `launcher._INTERVALLO_CONTROLLO_USCITA_S` and of the async class's: how often, at most, the exit of an endpoint is measured again. The
#: check costs one request THROUGH the proxy, i.e. the user's bandwidth.
INTERVAL_S = 120.0


class _NotKept(Exception):
    """The core has no conclusive exit for the endpoint (a measurement that saw no address is not kept): there is nothing to follow."""


class _Follower:
    """One live context behind an endpoint: what it was born with, what it declares now, and what the caller wrote for it."""

    def __init__(self, params: Dict[str, Any], born: Dict[str, Any], declared: Dict[str, Any], session: bool = False) -> None:
        #: The default context of a persistent launch with a persona file, behind the proxy of the launch: a context of the SESSION, whose zone and position are the
        #: session's (`ExitFollow.default_is_the_session`). What moves them is told to the browser (`BrowserDispatcher.op_set_session_geo`), which holds the values.
        self.session = session
        #: The proxy the caller gave the context (the command of its road is made from it).
        self.proxy = params["proxy"]
        #: What the caller wrote (`_written`): such a field is never sent again. The zone the core is asked about is the one written, else "auto".
        self.zone_written = _written(params.get("timezoneId"))
        self.zone_request = params["timezoneId"] if self.zone_written else "auto"
        self.position_written = bool(params.get("geolocation"))
        #: The language already decided for the context (the primary tag of what `own_proxy_context` handed back), never decided again.
        self.language = SessionLocale.of(born["locale"]).primary if _written(born.get("locale")) else "auto"
        #: What the core decided for the exit the endpoint was born with (the cache's), and what the context declares now.
        self.birth_zone, self.birth_position = born.get("timezoneId"), born.get("geolocation")
        self.zone, self.position = declared.get("timezoneId"), declared.get("geolocation")
        #: True from the registration until the last command of the birth has gone (`birth_done`): the context is not complete, the engine may not
        #: know it yet, and what it is sent is decided when the birth ends. `resend` says that the exit moved while it was born.
        self.in_birth = True
        self.resend = False
        #: The exit whose road the command of the birth carries (`born`), and whether the road of the endpoint moved while the context was born (`_send_road`).
        self.road_sent: Optional[Exit] = None
        self.resend_road = False


class _Endpoint:
    """One proxy endpoint (`ExitCache.key`): the exit it was born with, the exit it is at, when it was last measured, and its live contexts."""

    def __init__(self, proxy: Dict[str, Any], birth: Exit, checked_at: float) -> None:
        self.proxy = dict(proxy)
        self.birth = birth
        #: The exit the endpoint is at now: the birth's until a check finds another, and the birth's again when the exit comes back.
        self.exit_now = birth
        #: The exit whose road the contexts of the endpoint have now: the birth's until a check sends another (`_session.road_to_follow`), and the birth's again when
        #: the exit comes back. A context born later is born with this one.
        self.road_exit = birth
        self.checked_at = checked_at
        self.followers: Dict[Optional[str], _Follower] = {}


class ExitFollow:
    """The registry of a served browser: one per ``BrowserDispatcher``, dying with it."""

    def __init__(self, browser: Any) -> None:
        self._browser = browser
        self._lock = threading.RLock()
        self._endpoints: Dict[Tuple[Any, ...], _Endpoint] = {}
        #: The endpoint of each live context, by its id (the default context is `None`).
        self._of_context: Dict[Optional[str], Tuple[Any, ...]] = {}
        #: The params the user of the launch wrote for the default context being made, when it is a context of the session (`BrowserDispatcher.op_default_context`, the launch
        #: of a persistent context with a persona file); None when it is not. The zone and the position in them are the user's (`timezone=`); a field that is not in them
        #: follows the session (`born`).
        self.default_written: Optional[Dict[str, Any]] = None

    # ── birth ───────────────────────────────────────────────────────────────
    def born(self, context_id: Optional[str], params: Dict[str, Any], options: Dict[str, Any],
             command: Dict[str, Any]) -> Tuple[Dict[str, Any], Dict[str, Any]]:
        """A context given a proxy of its own has been decided its zone, language and position, and its road (``own_proxy_context``, which gave ``options`` and
        ``command``, the params of ``Browser.setContextProxy``): keep it, and return the options and the command it is born with.

        When the endpoint is due its exit is measured first (a context given an endpoint a while after its last check is the call that measures it). When the exit it is
        at is not the one it was born with, the zone and the position the caller did not write are the ones of the exit it is at, and the command carries the road of the exit
        the endpoint's contexts have now (``context_proxy_command``, the core's, from the proxy this context was given): it is still the command sent last, by the caller."""
        proxy = params["proxy"]
        key = ExitCache.key(proxy)
        try:
            birth = self._browser.exit_cache.exit_for(proxy, self._not_kept)
        except _NotKept:
            return options, command
        written = self.default_written if context_id is None else None
        session = written is not None
        if session:
            # docs/decisions/wrapper-18: what the user of the launch wrote is what the follower takes as written, as it arrived (`op_default_context`, before the session's values were put into
            # what it left out): a zone the user wrote is theirs, even when it is the very one the exit has, and a field they did not write follows.
            params = {**{key: value for key, value in params.items() if key not in ("timezoneId", "timezone_id", "geolocation")},
                      **{key: written[key] for key in ("timezoneId", "geolocation") if written.get(key)}}
        # Registered BEFORE the check, so that an exit that moves from now on (this check, or the check of another thread) finds the context and marks it.
        follower = _Follower(params, options, options, session)
        with self._lock:
            endpoint = self._endpoints.get(key)
            if endpoint is None:
                endpoint = self._endpoints[key] = _Endpoint(proxy, birth, self._now())
            endpoint.followers[context_id] = follower
            self._of_context[context_id] = key
        self._check(key)
        decided = dict(options)
        with self._lock:
            if endpoint.exit_now is not endpoint.birth:
                try:
                    zone, position = self._target(endpoint, follower)
                except Exception:                   # noqa: BLE001 - the context is born as the core decided it
                    zone, position = None, None
                if not follower.zone_written and zone:
                    decided["timezoneId"] = zone
                if not follower.position_written and position is not None:
                    decided["geolocation"] = position
            follower.zone, follower.position = decided.get("timezoneId"), decided.get("geolocation")
            # Under the same lock that registers the context, so a road that is sent to the endpoint from now on reaches it, and one that was sent before is its own.
            follower.road_sent = endpoint.birth     # the road of the command the core made, unless the endpoint's contexts have another now
            if endpoint.road_exit is not endpoint.birth:
                try:
                    command = dict(context_proxy_command(proxy, endpoint.road_exit))
                    follower.road_sent = endpoint.road_exit
                except ValueError:                  # a proxy the core cannot read was refused already: the context is born as the core decided it
                    pass
        return decided, command

    def birth_done(self, context_id: Optional[str]) -> None:
        """The last command of the birth of the context has gone (``Browser.setContextProxy``): it is followed like any live context. When the exit moved
        while it was born, what the exit it is at decides is sent now, over what the birth sent (``_send`` sends only what differs)."""
        with self._lock:
            key = self._of_context.get(context_id)
            endpoint = self._endpoints.get(key) if key is not None else None
            follower = endpoint.followers.get(context_id) if endpoint is not None else None
            if follower is None:
                return                              # the context is not followed (its exit was not kept) or is gone already
            follower.in_birth = False
            resend, resend_road = follower.resend, follower.resend_road
            follower.resend = follower.resend_road = False
            road = endpoint.road_exit if resend_road and endpoint.road_exit is not follower.road_sent else None
            try:
                zone, position = self._target(endpoint, follower) if resend else (None, None)
            except Exception:                       # noqa: BLE001 - the context stays as it was born
                resend = False
        if resend:
            self._send(endpoint, context_id, follower, zone, position)
        if road is not None:
            self._send_road(context_id, follower, road)

    @staticmethod
    def _not_kept() -> Exit:
        raise _NotKept()

    # ── the check ───────────────────────────────────────────────────────────
    def is_due(self, context_id: Optional[str]) -> bool:
        """Whether a page asked of this context measures the exit of its endpoint (and so waits for it)."""
        with self._lock:
            key = self._of_context.get(context_id)
            endpoint = self._endpoints.get(key) if key is not None else None
            return endpoint is not None and self._now() - endpoint.checked_at >= INTERVAL_S

    def check_context(self, context_id: Optional[str]) -> None:
        """Before a page of a context: the exit of its endpoint, measured again when the interval has gone by; never refuses."""
        with self._lock:
            key = self._of_context.get(context_id)
        if key is not None:
            self._check(key)

    def _check(self, key: Tuple[Any, ...]) -> None:
        with self._lock:
            endpoint = self._endpoints.get(key)
            if endpoint is None or self._now() - endpoint.checked_at < INTERVAL_S:
                return
            endpoint.checked_at = self._now()       # taken before the measurement: a second caller meanwhile does not measure again
        try:
            from invisible_playwright import _session
            outcome, current = _session.egress_ancora_valido(endpoint.proxy, endpoint.birth)
            self._follow(endpoint, outcome, current)
        except Exception:                           # noqa: BLE001 - the page goes on, and the contexts stay as they were
            return

    def _follow(self, endpoint: _Endpoint, outcome: str, current: Optional[Exit]) -> None:
        from invisible_playwright import _session
        with self._lock:
            if outcome == _session.USCITA_REGGE:
                endpoint.exit_now = endpoint.birth
            elif outcome == _session.USCITA_DERIVATA and current is not None:
                endpoint.exit_now = current
            else:
                return                              # nothing was measured: what they declare stays
            followers = list(endpoint.followers.items())
            road_now = endpoint.road_exit
        for context_id, follower in followers:
            zone, position = self._target(endpoint, follower)
            self._send(endpoint, context_id, follower, zone, position)
        # The road: the same rule as the session of the launch (`_session.road_to_follow`), measured outside the lock (the UDP exchange runs on the network). The check
        # that brought us here is the one of this endpoint, so no other measurement of it runs meanwhile (`_check`).
        road = _session.road_to_follow(endpoint.proxy, endpoint.birth, road_now, outcome, current, self._browser.udp_stun_servers)
        if road is None:
            return
        with self._lock:
            endpoint.road_exit = road
            followers = list(endpoint.followers.items())
        for context_id, follower in followers:
            self._send_road(context_id, follower, road)

    def _target(self, endpoint: _Endpoint, follower: _Follower) -> Tuple[Optional[str], Optional[Dict[str, float]]]:
        """The zone and the position (None: the exit has no point) the context declares for the exit the endpoint is at."""
        if endpoint.exit_now is endpoint.birth:
            return follower.birth_zone, follower.birth_position
        from invisible_playwright import _session
        decided = _session.decided_geo_of(endpoint.exit_now, follower.zone_request, endpoint.proxy, follower.language, self._browser.geo_seed)
        return (follower.zone, follower.position) if decided is None else decided

    def _send(self, endpoint: _Endpoint, context_id: Optional[str], follower: _Follower, zone: Optional[str],
              position: Optional[Dict[str, float]]) -> None:
        """The commands `op_set_session_geo` sends, about this context: only the fields it did not write, and only those that changed. A position
        of None is not sent (it would clear the override: the position stays what it was).

        A context that is still being born is sent nothing and is never forgotten here: it is marked, and ``birth_done`` sends it. Only a context that
        failed a command after its birth has ended is forgotten (it is gone)."""
        with self._lock:
            if follower.in_birth:
                follower.resend = True
                return
        if follower.session:
            self._send_to_the_session(context_id, follower, zone, position)
        else:
            try:
                if not follower.zone_written and zone and zone != follower.zone:
                    self._browser._context_send("Browser.setTimezoneOverride", {"browserContextId": context_id, "timezoneId": zone})
                    follower.zone = zone
                if not follower.position_written and position is not None and position != follower.position:
                    self._browser._context_send("Browser.setGeolocationOverride", {"browserContextId": context_id, "geolocation": dict(position)})
                    follower.position = dict(position)
            except Exception:                       # noqa: BLE001 - a context that is gone has nothing to follow
                self.forget(context_id)
        # The commands above are the follow's own: the reply of the running call answers none of them. The engine answering one takes the place of that reply
        # (`way_out.Answer.answered`), and what may come next waits (the road of the new exit is measured on the network): the place is left here (F429).
        leave_the_place()

    def _send_to_the_session(self, context_id: Optional[str], follower: _Follower, zone: Optional[str], position: Optional[Dict[str, float]]) -> None:
        """What `_send` does for the context of the session: the exit now is told to the browser (`op_set_session_geo`), which holds the values the session declares,
        gives the contexts that follow them the two commands and writes the persona file with them. The follower keeps what the browser was told only once it went, so a
        command that failed is sent again at the next check."""
        fields: Dict[str, Any] = {}
        if not follower.zone_written and zone and zone != follower.zone:
            fields["timezoneId"] = zone
        if not follower.position_written and position is not None and position != follower.position:
            fields["geolocation"] = dict(position)
        if not fields:
            return
        try:
            self._browser.op_set_session_geo(fields)
        except Exception as error:                  # noqa: BLE001 - the contexts stay as they were, and the next check carries the same target again
            from .server import _target_is_gone
            if _target_is_gone(error):
                self.forget(context_id)
            return
        follower.zone = fields.get("timezoneId", follower.zone)
        follower.position = fields.get("geolocation", follower.position)

    def _send_road(self, context_id: Optional[str], follower: _Follower, road: Exit) -> None:
        """``Browser.setContextProxy`` about this context, for the road of ``road``: the very command it was born with (``context_proxy_command``, the core's), made from the
        proxy the context was given, sent again.

        A context that is still being born is sent nothing and is never forgotten here: it is marked, and ``birth_done`` sends the road of the exit the endpoint is at
        then, if it is not the one the command of the birth carried (that command is the last of the birth: a road sent before it would be overwritten by it)."""
        with self._lock:
            if follower.in_birth:
                follower.resend_road = True
                return
            follower.road_sent = road
        try:
            self._browser._context_send("Browser.setContextProxy", {"browserContextId": context_id, **context_proxy_command(follower.proxy, road)})
        except Exception:                           # noqa: BLE001 - a context that is gone has nothing to follow
            self.forget(context_id)

    # ── the end of a context ────────────────────────────────────────────────
    def forget(self, context_id: Optional[str]) -> None:
        """The context ended (or never came to be): it leaves the registry. The endpoint stays, with the exit it is at."""
        with self._lock:
            key = self._of_context.pop(context_id, None)
            endpoint = self._endpoints.get(key) if key is not None else None
            if endpoint is not None:
                endpoint.followers.pop(context_id, None)

    def _now(self) -> float:
        return self._browser.exit_clock()
