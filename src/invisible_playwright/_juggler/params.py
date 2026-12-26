"""What this server does with every parameter of the Playwright protocol.

A client may send any parameter its version of the protocol has. A handler that
does not read one and answers anyway has done something else than what was
asked, and the caller cannot tell. So every command the server serves is listed
here with each parameter the protocol gives it, in one group, and a parameter
that asks for something and is in no served group is refused by name before the
handler runs. A parameter nobody has decided about is refused too.

  served      the handler reads it.
  by_handler  the handler, or `variants`, decides by its value and says why when it refuses.
  refused     not served: a call that asks for it is refused.
  declared    refused unless the value asks for nothing (`Refuse.unless`), with
              the sentence of `perimeter.REFUSED_PARAMETERS` where one is named.
  ignored     read by nobody, and why that changes nothing:
              NOT_SENT the Python client never sends it, NO_EFFECT Playwright
              itself does nothing with it on Firefox, INTERNAL it is bookkeeping
              between the client and the server that changes no result.
  difference  read by nobody, and written in the page it names.
  wire        written by the served client beside the protocol, and dropped by
              Playwright's server: LABEL names the call in the client's log,
              FOLDED is already in another name of the message, DEPRECATED is an
              argument the client documents as having no effect.

A name that neither the protocol of a served version has (`PROTOCOL_VERSIONS`) nor
the served client writes beside it (`wire`) is what a newer client sends: it is
refused with a sentence that says so. The table is read into names and paths once,
at import.

"Asks for something" means: not None, False, "" or an empty list or object.
`timeout` is never refused: `variants` adds it to any command from the call's
metadata. `tests/test_every_protocol_parameter_is_decided.py` holds this table to
the protocol (`tests/data/playwright_protocol.json`) and to the handlers.
"""
from __future__ import annotations

from typing import Any, Dict, Mapping, NamedTuple, Optional, Tuple

from . import perimeter

NOT_SENT = "the Python client never sends it"
NO_EFFECT = "Playwright does nothing with it on Firefox"
INTERNAL = "bookkeeping between client and server, no result depends on it"
NO_TRACE = "only a trace is written there, and tracing is refused"
IGNORED_REASONS = (NOT_SENT, NO_EFFECT, INTERNAL, NO_TRACE)
LABEL = "the name of the call in the client's log"
FOLDED = "the client has put what it says in another name of the same message"
DEPRECATED = "the client documents it as having no effect, and the protocol has it for click and press"
WIRE_REASONS = (LABEL, FOLDED, DEPRECATED)

#: The versions of Playwright whose protocol the table decides (`tests/data/playwright_protocol.json`).
PROTOCOL_VERSIONS = ("1.61", "1.62")


class Refuse(NamedTuple):
    #: A key of `perimeter.REFUSED_PARAMETERS`, or None for the general sentence.
    sentence: Optional[Tuple[str, str]] = None
    #: Values that ask for what this server does anyway.
    unless: tuple = ()


class Command(NamedTuple):
    served: tuple
    by_handler: tuple
    refusals: Mapping[str, Refuse]
    ignored: Mapping[str, str]
    difference: Mapping[str, str]
    #: Added by this package's own client or remote server: not in the protocol, and not a parameter of a caller.
    own: tuple
    #: Written by the served client beside the protocol, each with one of `WIRE_REASONS`.
    wire: Mapping[str, str]
    #: The names a message may carry at its top level.
    known: frozenset
    #: `refusals`, with each path split into its steps.
    checks: tuple

    def paths(self) -> list:
        """Every parameter path of the protocol this command is decided about."""
        return [*self.served, *self.by_handler, *self.refusals, *self.ignored, *self.difference]


def _steps(path: str) -> Tuple[str, ...]:
    """"a.b" and "a[].b" as the steps into a message: ("a", "b") and ("a", "[]", "b")."""
    return tuple(path.replace("[]", ".[]").split("."))


def _m(served: str = "", by_handler: str = "", refused: str = "", declared: Optional[dict] = None,
       ignored: Optional[dict] = None, difference: Optional[dict] = None, own: str = "",
       wire: Optional[dict] = None) -> Command:
    """One command. Each string holds parameter paths separated by spaces."""
    refusals = {path: Refuse() for path in refused.split()}
    for paths, refuse in (declared or {}).items():
        refusals.update({path: refuse for path in paths.split()})
    command = Command(
        served=tuple(served.split()),
        by_handler=tuple(by_handler.split()),
        refusals=refusals,
        ignored={path: why for paths, why in (ignored or {}).items() for path in paths.split()},
        difference={path: page for paths, page in (difference or {}).items() for path in paths.split()},
        own=tuple(own.split()),
        wire={path: why for paths, why in (wire or {}).items() for path in paths.split()},
        known=frozenset(),
        checks=tuple((path, _steps(path), refuse) for path, refuse in refusals.items()),
    )
    return command._replace(known=frozenset(_steps(path)[0] for path in (*command.paths(), *command.own, *command.wire)))


_PROXY = "proxy proxy.bypass proxy.password proxy.server proxy.username "
_GEOLOCATION = "geolocation geolocation.accuracy geolocation.latitude geolocation.longitude "
_CREDENTIALS = "httpCredentials httpCredentials.origin httpCredentials.password httpCredentials.username "
#: `no_wait_after`, on the actions that have it only in the client.
_NO_WAIT = {"noWaitAfter": DEPRECATED}
#: `send` is for Playwright's request client; Playwright's server does not give it to the browser.
_CONTEXT_IGNORED = {"httpCredentials.send": NO_EFFECT}
_RECORD_VIDEO = ("recordVideo recordVideo.dir recordVideo.showActions recordVideo.showActions.cursor "
                 "recordVideo.showActions.duration recordVideo.showActions.fontSize "
                 "recordVideo.showActions.position recordVideo.size recordVideo.size.height recordVideo.size.width ")
_CERTIFICATES = ("clientCertificates clientCertificates[].cert clientCertificates[].key "
                 "clientCertificates[].origin clientCertificates[].passphrase clientCertificates[].pfx")
#: The options of a context, the same for `newContext` and `launchPersistentContext`.
_CONTEXT = (_PROXY + _GEOLOCATION + _CREDENTIALS +
            "acceptDownloads baseURL bypassCSP colorScheme contrast deviceScaleFactor extraHTTPHeaders forcedColors "
            "hasTouch ignoreHTTPSErrors javaScriptEnabled locale noDefaultViewport offline permissions "
            "reducedMotion serviceWorkers strictSelectors testIdAttributeName timezoneId userAgent ")
_CONTEXT_DECLARED = {
    _CERTIFICATES: Refuse(("new_context", "clientCertificates")),
    "isMobile": Refuse(("new_context", "isMobile")),
}
_LAUNCH_REFUSED = "channel ignoreAllDefaultArgs ignoreDefaultArgs"
_LAUNCH_IGNORED = {"cdpPort chromiumSandbox": NO_EFFECT, "handleSIGHUP handleSIGINT handleSIGTERM": INTERNAL,
                   "tracesDir": NO_TRACE}

#: `scroll` is 1.62's: every pointer action here scrolls its target into view first, which is what "auto" asks.
_SCROLL = {"scroll": Refuse(unless=("auto",))}
_SCROLL_STEPS = {"scroll": Refuse(unless=("auto",)), "steps": Refuse(unless=(1,))}
_EVALUATE_IGNORED = {"isFunction": NOT_SENT}
#: The server intercepts every request while there is any pattern, and the client, which has the routes, picks: what a
#: pattern says changes no result.
_PATTERN_IGNORED = {"patterns[].glob patterns[].regexFlags patterns[].regexSource patterns[].urlPattern": INTERNAL}
_SCREENSHOT_BY_HANDLER = "animations caret mask mask[].frame mask[].selector omitBackground style"
_DIFFERENCES = "docs/differences-from-playwright.md"

COMMANDS: Dict[str, Dict[str, Command]] = {
    "Artifact": {
        "cancel": _m(),
        "delete": _m(),
        "failure": _m(),
        "pathAfterFinished": _m(),
        "saveAs": _m(served="path"),
        "saveAsStream": _m(),
        "stream": _m(),
    },
    "BindingCall": {
        "reject": _m(served="error"),
        "resolve": _m(served="result"),
    },
    "Browser": {
        "close": _m(served="reason"),
        "newContext": _m(
            served=_CONTEXT + "storageState storageState.cookies storageState.origins",
            by_handler=_RECORD_VIDEO + "screen screen.height screen.width selectorEngines "
                       "storageState.credentials viewport viewport.height viewport.width",
            declared=_CONTEXT_DECLARED,
            ignored=_CONTEXT_IGNORED),
    },
    "BrowserContext": {
        "addCookies": _m(served="cookies"),
        "addInitScript": _m(served="source"),
        "clearCookies": _m(served="domain domainRegexFlags domainRegexSource name nameRegexFlags nameRegexSource path "
                                  "pathRegexFlags pathRegexSource"),
        "clearPermissions": _m(),
        "close": _m(served="reason"),
        "cookies": _m(served="urls"),
        "createTempFiles": _m(served="items items[].lastModifiedMs items[].name rootDirName"),
        "exposeBinding": _m(served="name", refused="noGlobal"),
        "grantPermissions": _m(served="origin permissions"),
        "newPage": _m(own="pageNumber"),      # `remote.py`, for a standard client
        "setGeolocation": _m(served=_GEOLOCATION),
        "setNetworkInterceptionPatterns": _m(by_handler="patterns", ignored=_PATTERN_IGNORED),
        "setOffline": _m(served="offline"),
        "setStorageState": _m(served="storageState storageState.cookies storageState.origins",
                              by_handler="storageState.credentials"),
        "setTestIdAttributeName": _m(served="testIdAttributeName"),
        "updateSubscription": _m(ignored={"enabled event": INTERNAL}),
        "storageState": _m(by_handler="credentials indexedDB"),
    },
    "BrowserType": {
        "launch": _m(
            served=_PROXY + "args artifactsDir downloadsPath env executablePath firefoxUserPrefs headless slowMo timeout",
            refused=_LAUNCH_REFUSED,
            ignored=_LAUNCH_IGNORED),
        "launchPersistentContext": _m(
            served=_CONTEXT + "args artifactsDir downloadsPath env executablePath firefoxUserPrefs headless screen screen.height "
                   "screen.width slowMo timeout userDataDir viewport viewport.height viewport.width",
            by_handler=_RECORD_VIDEO + "selectorEngines",
            refused=_LAUNCH_REFUSED,
            declared=_CONTEXT_DECLARED,
            ignored=dict(_LAUNCH_IGNORED, **_CONTEXT_IGNORED)),
    },
    "Dialog": {
        "accept": _m(served="promptText"),
        "dismiss": _m(),
    },
    "Disposable": {
        "dispose": _m(),
    },
    # A `JSHandle` command is answered by the same object as an `ElementHandle` one.
    "ElementHandle": {
        "boundingBox": _m(),
        "check": _m(served="force position timeout trial", declared=_SCROLL, wire=_NO_WAIT),
        "click": _m(served="button clickCount delay force modifiers noWaitAfter position timeout trial",
                    declared=_SCROLL_STEPS),
        "contentFrame": _m(),
        "dblclick": _m(served="button delay force modifiers position timeout trial", declared=_SCROLL_STEPS,
                       wire=_NO_WAIT),
        "dispatchEvent": _m(served="eventInit type"),
        "dispose": _m(),
        "evalOnSelector": _m(served="arg expression selector strict", ignored=_EVALUATE_IGNORED),
        "evalOnSelectorAll": _m(served="arg expression selector", ignored=_EVALUATE_IGNORED),
        "evaluateExpression": _m(served="arg expression", ignored=_EVALUATE_IGNORED),
        "evaluateExpressionHandle": _m(served="arg expression", ignored=_EVALUATE_IGNORED),
        "fill": _m(served="force timeout value", wire=_NO_WAIT),
        "focus": _m(),
        "getAttribute": _m(served="name"),
        "getProperty": _m(served="name"),
        "getPropertyList": _m(),
        "hover": _m(served="force position timeout trial", refused="modifiers", declared=_SCROLL, wire=_NO_WAIT),
        "innerHTML": _m(),
        "innerText": _m(),
        "inputValue": _m(),
        "isChecked": _m(),
        "isDisabled": _m(),
        "isEditable": _m(),
        "isEnabled": _m(),
        "isHidden": _m(),
        "isVisible": _m(),
        "jsonValue": _m(),
        "ownerFrame": _m(),
        "press": _m(served="delay key noWaitAfter timeout"),
        "querySelector": _m(served="selector strict"),
        "querySelectorAll": _m(served="selector"),
        "screenshot": _m(served="quality scale timeout type", by_handler=_SCREENSHOT_BY_HANDLER,
                         ignored={"maskColor": NO_EFFECT}),
        "scrollIntoViewIfNeeded": _m(served="timeout"),
        "selectOption": _m(
            served="force options options[].index options[].label options[].value options[].valueOrLabel timeout",
            refused="elements"),
        "selectText": _m(served="force timeout"),
        "setInputFiles": _m(
            served="localDirectory localPaths payloads payloads[].buffer payloads[].name streams timeout",
            by_handler="directoryStream",
            difference={"payloads[].mimeType": _DIFFERENCES}),
        "textContent": _m(),
        "type": _m(served="delay text timeout", wire=_NO_WAIT),
        "uncheck": _m(served="force position timeout trial", declared=_SCROLL, wire=_NO_WAIT),
        "waitForElementState": _m(served="state timeout"),
        "waitForSelector": _m(served="selector state strict timeout"),
    },
    "Frame": {
        "addScriptTag": _m(served="content type url"),
        "addStyleTag": _m(served="content url"),
        "ariaSnapshot": _m(served="boxes depth mode selector timeout", ignored={"track": NOT_SENT}),
        "blur": _m(served="selector strict timeout"),
        "check": _m(served="force position selector strict timeout trial", declared=_SCROLL, wire=_NO_WAIT),
        "click": _m(
            served="button clickCount delay force modifiers noWaitAfter position selector strict timeout trial",
            declared=_SCROLL_STEPS),
        "content": _m(),
        "dblclick": _m(served="button delay force modifiers position selector strict timeout trial",
                       declared=_SCROLL_STEPS, wire=_NO_WAIT),
        "dispatchEvent": _m(served="eventInit selector strict timeout type"),
        "dragAndDrop": _m(served="force source sourcePosition strict target targetPosition timeout trial",
                          declared=_SCROLL_STEPS, wire=_NO_WAIT),
        "evalOnSelector": _m(served="arg expression selector strict", ignored=_EVALUATE_IGNORED),
        "evalOnSelectorAll": _m(served="arg expression selector", ignored=_EVALUATE_IGNORED),
        "evaluateExpression": _m(served="arg expression", ignored=_EVALUATE_IGNORED,
                                 own="repeatable"),      # `_pw/_impl/_frame.py`, `evaluate_read`
        "evaluateExpressionHandle": _m(served="arg expression", ignored=_EVALUATE_IGNORED),
        "expect": _m(
            served="expectedNumber expectedText expectedValue expression expressionArg isNot pseudo selector timeout "
                   "useInnerText"),
        "fill": _m(served="force selector strict timeout value", wire={**_NO_WAIT, "title": LABEL}),
        "focus": _m(served="selector strict timeout"),
        "frameElement": _m(),
        "getAttribute": _m(served="name selector strict timeout"),
        "goto": _m(served="referer timeout url waitUntil"),
        "hover": _m(served="force position selector strict timeout trial", refused="modifiers", declared=_SCROLL,
                    wire=_NO_WAIT),
        "innerHTML": _m(served="selector strict timeout"),
        "innerText": _m(served="selector strict timeout"),
        "inputValue": _m(served="selector strict timeout"),
        "isChecked": _m(served="selector strict timeout"),
        "isDisabled": _m(served="selector strict timeout"),
        "isEditable": _m(served="selector strict timeout"),
        "isEnabled": _m(served="selector strict timeout"),
        "isHidden": _m(served="selector strict"),
        "isVisible": _m(served="selector strict"),
        "press": _m(served="delay key noWaitAfter selector strict timeout"),
        "queryCount": _m(served="selector"),
        "querySelector": _m(served="selector strict"),
        "querySelectorAll": _m(served="selector"),
        "resolveSelector": _m(served="selector"),
        "selectOption": _m(
            served="force options options[].index options[].label options[].value options[].valueOrLabel "
                   "selector strict timeout",
            refused="elements"),
        "setContent": _m(served="html timeout waitUntil"),
        "setInputFiles": _m(
            served="localDirectory localPaths payloads payloads[].buffer payloads[].name selector streams "
                   "strict timeout",
            by_handler="directoryStream",
            difference={"payloads[].mimeType": _DIFFERENCES}),
        "textContent": _m(served="selector strict timeout"),
        "title": _m(),
        "type": _m(served="delay selector strict text timeout", wire=_NO_WAIT),
        "uncheck": _m(served="force position selector strict timeout trial", declared=_SCROLL, wire=_NO_WAIT),
        "waitForFunction": _m(served="arg expression pollingInterval timeout", by_handler="selector",
                              ignored={"isFunction strict": NOT_SENT}, wire={"polling": FOLDED}),
        "waitForSelector": _m(served="selector state strict timeout", ignored={"omitReturnValue": NOT_SENT}),
        "waitForTimeout": _m(served="waitTimeout"),
    },
    "JSHandle": {
        "dispose": _m(),
        "evaluateExpression": _m(served="arg expression", ignored=_EVALUATE_IGNORED),
        "evaluateExpressionHandle": _m(served="arg expression", ignored=_EVALUATE_IGNORED),
        "getProperty": _m(served="name"),
        "getPropertyList": _m(),
        "jsonValue": _m(),
    },
    "LocalUtils": {
        "addStackToTracingNoReply": _m(ignored={"callData": INTERNAL}),
        "traceDiscarded": _m(ignored={"stacksId": INTERNAL}),
    },
    "Page": {
        "addInitScript": _m(served="source"),
        "bringToFront": _m(),
        "clearConsoleMessages": _m(),
        "clearPageErrors": _m(),
        "close": _m(served="reason"),
        "consoleMessages": _m(served="filter"),
        "emulateMedia": _m(served="colorScheme contrast forcedColors media reducedMotion"),
        "exposeBinding": _m(served="name", refused="noGlobal"),
        "goBack": _m(served="timeout waitUntil"),
        "goForward": _m(served="timeout waitUntil"),
        "keyboardDown": _m(served="key"),
        "keyboardInsertText": _m(served="text"),
        "keyboardPress": _m(served="delay key"),
        "keyboardType": _m(served="delay text"),
        "keyboardUp": _m(served="key"),
        "mouseClick": _m(served="button clickCount delay x y", wire={"title": LABEL}),
        "mouseDown": _m(served="button clickCount"),
        "mouseMove": _m(served="steps x y", own="humanise"),      # `_cursor.py`
        "mouseUp": _m(served="button clickCount"),
        "mouseWheel": _m(served="deltaX deltaY"),
        "pageErrors": _m(served="filter"),
        "reload": _m(served="timeout waitUntil"),
        "requestGC": _m(),
        "requests": _m(),
        "runBeforeUnload": _m(),
        "screencastFrameAck": _m(ignored={"frameId": INTERNAL}),
        "screencastStart": _m(served="quality size size.height size.width", by_handler="record sendFrames",
                              own="fps"),      # `_pw/_impl/_screencast.py`
        "screencastStop": _m(),
        "screenshot": _m(served="clip fullPage quality scale timeout type", by_handler=_SCREENSHOT_BY_HANDLER,
                         ignored={"maskColor": NO_EFFECT}),
        "setNetworkInterceptionPatterns": _m(by_handler="patterns", ignored=_PATTERN_IGNORED),
        "setViewportSize": _m(served="viewportSize viewportSize.height viewportSize.width"),
        "updateSubscription": _m(served="enabled event"),
        "webStorageClear": _m(served="kind"),
        "webStorageGetItem": _m(served="kind name"),
        "webStorageItems": _m(served="kind"),
        "webStorageRemoveItem": _m(served="kind name"),
        "webStorageSetItem": _m(served="kind name value"),
    },
    "Request": {
        "rawRequestHeaders": _m(),
        "response": _m(),
    },
    "Response": {
        "body": _m(),
        "httpVersion": _m(),
        "rawResponseHeaders": _m(),
        "securityDetails": _m(),
        "serverAddr": _m(),
        "sizes": _m(),
    },
    # Answered by `handle_root`, before the gate: listed so that the protocol is decided whole.
    "Root": {
        "initialize": _m(ignored={"sdkLanguage": INTERNAL}),
    },
    "Route": {
        "abort": _m(served="errorCode"),
        "continue": _m(served="headers method postData url", ignored={"isFallback": INTERNAL}),
        "fulfill": _m(served="body headers isBase64 status", refused="fetchResponseUid",
                      wire={"contentType json": FOLDED}),
        "redirectNavigationRequest": _m(served="url"),
    },
    "Stream": {
        "close": _m(),
        "read": _m(served="size"),
    },
    "Tracing": {
        "tracingStop": _m(),
        "tracingStopChunk": _m(ignored={"mode": INTERNAL}),
    },
    "WritableStream": {
        "close": _m(),
        "write": _m(served="binary"),
    },
}

#: Commands this server does not serve at all: the dispatcher or the handler refuses the whole call, and no
#: parameter of theirs is decided one by one.
NOT_SERVED: Dict[str, str] = {
    "APIRequestContext": "dispose disposeAPIResponse fetch fetchLog fetchResponseBody storageState",
    "Android": "devices",
    "AndroidDevice": "close connectToWebView drag fill fling info inputDrag inputPress inputSwipe inputTap inputType "
                     "installApk launchBrowser longTap open pinchClose pinchOpen push screenshot scroll shell swipe "
                     "tap wait",
    "AndroidSocket": "close write",
    "Browser": "defaultUserAgentForTest disconnectFromReusedContext killForTests newBrowserCDPSession "
               "newContextForReuse startServer startTracing stopServer stopTracing",
    "BrowserContext": "clockFastForward clockInstall clockPauseAt clockResume clockRunFor clockSetFixedTime "
                      "clockSetSystemTime credentialsCreate credentialsDelete credentialsGet credentialsInstall "
                      "disableRecorder enableRecorder exposeConsoleApi newCDPSession pause registerSelectorEngine "
                      "setExtraHTTPHeaders setHTTPCredentials setWebSocketInterceptionPatterns",
    "BrowserType": "connectOverCDP connectToWorker",
    "CDPSession": "detach send",
    "DebugController": "hideHighlight highlight initialize kill resume setRecorderMode setReportStateChanged",
    "Debugger": "next requestPause resume runTo",
    "Electron": "launch",
    "ElectronApplication": "browserWindow evaluateExpression evaluateExpressionHandle updateSubscription",
    "ElementHandle": "tap",
    "Frame": "drop hideHighlight highlight tap",
    "JsonPipe": "close send",
    "LocalUtils": "connect globToRegex harClose harLookup harOpen harUnzip tracingStarted zip",
    "Page": "cancelPickLocator expectScreenshot hideHighlight pdf pickLocator registerLocatorHandler "
            "resolveLocatorHandlerNoReply screencastChapter screencastHideActions screencastRemoveOverlay "
            "screencastSetOverlayVisible screencastShowActions screencastShowOverlay setDockTile "
            "setExtraHTTPHeaders setWebSocketInterceptionPatterns startCSSCoverage startJSCoverage "
            "stopCSSCoverage stopJSCoverage touchscreenTap unregisterLocatorHandler",
    "Playwright": "newRequest",
    "SocksSupport": "socksConnected socksData socksEnd socksError socksFailed",
    "Tracing": "harExport harStart tracingGroup tracingGroupEnd tracingStart tracingStartChunk",
    "WebSocketRoute": "closePage closeServer connect ensureOpened sendToPage sendToServer",
    "Worker": "disconnect evaluateExpression evaluateExpressionHandle updateSubscription",
}


#: Methods of this package's own client, or kept from an older one, that the protocol does not have: there is no list of
#: parameters to hold them to, so the gate does not look at them.
OWN_COMMANDS: Dict[str, str] = {
    "Browser": "newPage setSessionGeo setSessionRoad",
    "BrowserContext": "setSessionGeo setSessionRoad",
    "ElementHandle": "checkHitTarget",
    "Frame": "readAll registerSelectorEngine selectText setTestIdAttributeName waitForElementState",
    "Page": "__waitInfo__ addScriptTag addStyleTag",
    "Request": "failure",
}


#: The events of the protocol this server sends. An event is not asked for, so it cannot be refused: what a client may
#: subscribe to and never hear is listed below, with why.
EVENTS: Dict[str, str] = {
    "Browser": "close context",
    "BrowserContext": "bindingCall close console dialog page pageError request requestFailed requestFinished "
                      "response route",
    "Debugger": "pausedStateChanged",
    "Frame": "loadstate navigated",
    "Page": "bindingCall close crash download fileChooser frameAttached frameDetached route screencastFrame "
            "webSocket",
    "WebSocket": "close frameReceived frameSent socketError",
}

#: The events of the protocol this server does not send, by the reason.
EVENTS_NOT_SENT: Dict[str, str] = {
    "this server makes no object of this type":
        "AndroidDevice.close AndroidDevice.webViewAdded AndroidDevice.webViewRemoved AndroidSocket.close "
        "AndroidSocket.data CDPSession.close CDPSession.event DebugController.inspectRequested DebugController.paused "
        "DebugController.setModeRequested DebugController.sourceChanged DebugController.stateChanged "
        "ElectronApplication.close ElectronApplication.console JsonPipe.closed JsonPipe.message "
        "SocksSupport.socksClosed SocksSupport.socksData SocksSupport.socksRequested WebSocketRoute.closePage "
        "WebSocketRoute.closeServer WebSocketRoute.messageFromPage WebSocketRoute.messageFromServer Worker.close "
        "Worker.console",
    "the command that asks for it is refused (`NOT_SERVED`)":
        "BrowserContext.recorderEvent BrowserContext.webSocketRoute Page.locatorHandlerTriggered Page.webSocketRoute",
    "Playwright reports service workers on Chromium only":
        "BrowserContext.serviceWorker",
    "the preview of a handle is sent when the handle is made and is not updated":
        "ElementHandle.previewUpdated JSHandle.previewUpdated",
    "the Python client does not listen to it":
        "WebSocket.open",
    "the viewport of a page is told when the page is made: a change the client did not ask for is not reported":
        "Page.viewportSizeChanged",
    "the engine reports workers and this server does not make them objects of the protocol":
        "Page.worker",
}

def _asks(value: Any) -> bool:
    """A request for something. 0 is one; None, False and what is empty are not."""
    return not (value is None or value is False or value == "" or value == [] or value == {})


def _values(params: Dict, steps: Tuple[str, ...]) -> list:
    """Every value `params` holds at the path of `steps` (`_steps`)."""
    found: list = [params]
    for step in steps:
        if step == "[]":
            found = [item for value in found if isinstance(value, list) for item in value]
        else:
            found = [value[step] for value in found if isinstance(value, dict) and step in value]
    return found


def _sentence(type_: str, method: str, path: str, refuse: Refuse) -> str:
    if refuse.sentence is not None:
        return perimeter.parameter_refusal(*refuse.sentence)
    asked = "" if not refuse.unless else " other than %s" % ", ".join(repr(value) for value in refuse.unless)
    return ("%s.%s: the parameter `%s`%s is not served by this package. The call is refused rather than run "
            "without it." % (type_, method, path, asked))


def _unknown(type_: str, method: str, name: str) -> str:
    return ("%s.%s: this package serves the protocol of Playwright %s and does not know `%s`. The call is refused "
            "rather than run without it." % (type_, method, " and ".join(PROTOCOL_VERSIONS), name))


def refusal(type_: str, method: str, params: Dict) -> Optional[str]:
    """Why this call is not served as asked, or None."""
    command = COMMANDS.get(type_, {}).get(method)
    if command is None:
        return None
    known = command.known
    for name, value in params.items():
        if name not in known and name != "timeout" and _asks(value):
            return _unknown(type_, method, name)
    for path, steps, refuse in command.checks:
        if any(_asks(value) and value not in refuse.unless for value in _values(params, steps)):
            return _sentence(type_, method, path, refuse)
    return None


def check(type_: str, method: str, params: Dict) -> None:
    """Raise the refusal of this call, if there is one."""
    why = refusal(type_, method, params)
    if why is not None:
        # Imported here: `dispatcher.py` imports this module.
        from .dispatcher import ProtocolException
        raise ProtocolException(why)
