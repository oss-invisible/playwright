"""What this package deliberately does NOT do, and why - one name at a time.

⛔ THIS FILE EXISTS SO A REFUSAL CAN NAME THE FEATURE. Without it an
out-of-perimeter call reaches a guid that was never created and comes back as
`no object 'artifact@3' to answer 'read'` - technically true, useless to read,
and indistinguishable from a bug in this package. With it the caller is told
that reading an artifact is tracing, that tracing is outside the automation
core, and that the refusal is a decision rather than a gap.

⛔ AND IT LIVES HERE, IN THE SHIPPED PACKAGE, not in the workbench. The
perimeter was written first in a workbench script that measures how much work
is left, and that is the wrong home for it twice over: the thing that has to
REFUSE is this package, and a list kept somewhere that is never shipped is a
second copy of a fact. The workbench inventory now reads this module (rule 16).

The perimeter itself was chosen by the owner on 2026-08-27: the automation
core, with tracing, HAR, video, codegen and the recorder, `APIRequestContext`,
`CDPSession` and the clock left out.
"""
from __future__ import annotations

#: operation name -> the FEATURE it belongs to. The feature, not a sentence:
#: the sentence a caller reads is built below, and one word per name keeps this
#: table something a person can check against `_impl` by eye.
OUTSIDE = {
    # APIRequestContext
    "disposeAPIResponse":              "APIRequestContext",
    "fetch":                           "APIRequestContext",
    "fetchLog":                        "APIRequestContext",
    "fetchResponseBody":               "APIRequestContext",
    "newRequest":                      "APIRequestContext",
    # artifacts: traces, videos and downloads
    "cancel":                          "artifacts: traces, videos and downloads",
    "delete":                          "artifacts: traces, videos and downloads",
    # CDP
    "connectOverCDP":                  "CDP",
    "detach":                          "CDP",
    "newBrowserCDPSession":            "CDP",
    "newCDPSession":                   "CDP",
    "send":                            "CDP",
    # HAR
    "harClose":                        "HAR",
    "harExport":                       "HAR",
    "harLookup":                       "HAR",
    "harOpen":                         "HAR",
    "harStart":                        "HAR",
    "harUnzip":                        "HAR",
    # an artifact stream
    "read":                            "an artifact stream",
    # WebAuthn
    "credentialsCreate":               "WebAuthn",
    "credentialsDelete":               "WebAuthn",
    "credentialsGet":                  "WebAuthn",
    "credentialsInstall":              "WebAuthn",
    # capture
    "pdf":                             "capture",
    # clock
    "clockFastForward":                "clock",
    "clockInstall":                    "clock",
    "clockPauseAt":                    "clock",
    "clockResume":                     "clock",
    "clockRunFor":                     "clock",
    "clockSetFixedTime":               "clock",
    "clockSetSystemTime":              "clock",
    # recorder
    "cancelPickLocator":               "recorder",
    "createSelectorForTest":           "recorder",
    "hideHighlight":                   "recorder",
    "highlight":                       "recorder",
    "next":                            "recorder",
    "pickLocator":                     "recorder",
    "registerLocatorHandler":          "recorder",
    "requestPause":                    "recorder",
    "resolveLocatorHandlerNoReply":    "recorder",
    "resume":                          "recorder",
    "runTo":                           "recorder",
    "unregisterLocatorHandler":        "recorder",
    # the driver's WebSocket server, which is what is being removed
    "closePage":                       "the driver's WebSocket server, which is what is being removed",
    "closeServer":                     "the driver's WebSocket server, which is what is being removed",
    "connect":                         "the driver's WebSocket server, which is what is being removed",
    "ensureOpened":                    "the driver's WebSocket server, which is what is being removed",
    "sendToPage":                      "the driver's WebSocket server, which is what is being removed",
    "sendToServer":                    "the driver's WebSocket server, which is what is being removed",
    "startServer":                     "the driver's WebSocket server, which is what is being removed",
    "stopServer":                      "the driver's WebSocket server, which is what is being removed",
    # tracing
    "__waitInfo__":                    "tracing",
    "addStackToTracingNoReply":        "tracing",
    "pathAfterFinished":               "tracing",
    "saveAsStream":                    "tracing",
    "startTracing":                    "tracing",
    "stopTracing":                     "tracing",
    "stream":                          "tracing",
    "traceDiscarded":                  "tracing",
    "tracingGroup":                    "tracing",
    "tracingGroupEnd":                 "tracing",
    "tracingStart":                    "tracing",
    "tracingStartChunk":               "tracing",
    "tracingStarted":                  "tracing",
    "tracingStop":                     "tracing",
    "tracingStopChunk":                "tracing",
    "zip":                             "tracing",
    # video annotations. ⛔ `screencastStart` and `screencastStop` are NOT
    # here any more: since the engine's screencast came back (firefox-28) the
    # server answers them with live JPEG frames of the window. What stays out
    # is the overlay the driver used to paint on the recording - chapters,
    # action captions - which needs the recorder this package does not ship.
    "screencastChapter":               "video",
    "screencastHideActions":           "video",
    "screencastRemoveOverlay":         "video",
    "screencastSetOverlayVisible":     "video",
    "screencastShowActions":           "video",
    "screencastShowOverlay":           "video",
}

#: ⛔ ANSWERED THOUGH OUTSIDE. These are the ones the CLIENT sends on its own
#: while closing a session or annotating a wait. Refusing them would turn every
#: clean `close()` into an error about a feature the caller never asked for, and
#: would fill the handler log on every `expect()`. They answer the minimum and
#: do nothing.
#:
#: The list is short on purpose: an entry here is a piece of perimeter coming
#: back in through the window, so each one names who calls it.
COURTESY = {
    "tracingStop": "the client calls it inside context.close()",
    "tracingStopChunk": "the client calls it inside context.close()",
    "addStackToTracingNoReply": "the client sends it while tracing is off",
    "traceDiscarded": "the client sends it at the end of a session",
    "__waitInfo__": "the client annotates every wait for the trace viewer",
}


#: ⛔ TEN OPERATIONS REFUSE WITHOUT BEING IN `OUTSIDE`, AND UNTIL NOW NO
#: INVENTORY KNEW THEM. They raise `ProtocolException` inline in their
#: dispatcher, with a good sentence beside the code and nothing anywhere that
#: says they exist. That is the same defect this module was written to remove:
#: the docstring above says a refusal must name the feature "so that the refusal
#: is a decision rather than a gap", and for these nine there was no way to tell
#: which of the two it was without reading `server.py` end to end.
#:
#: ⛔ AND THEY ARE NOT ALL THE SAME THING, which is why this is three sets and
#: not one. Folding them into `OUTSIDE` would have said "outside by decision"
#: about four operations that are simply not written yet, and about three that
#: the engine gives us no way to honour. The distinction is the information.
#:
#: What is NOT repeated here is the explanation: each of these raises with a
#: sentence that says exactly why, next to the code that knows. These sets carry
#: the NAME and the CATEGORY only, so there is no second copy of a fact.

#: The engine offers no command at all. Not our debt, and not a decision we can
#: revisit on our own: honouring them would mean inventing an answer.
NO_ENGINE_COMMAND = {
    "drop",
    "setWebSocketInterceptionPatterns",
}

#: One sentence for every way a caller can hand a selector engine of their own: the client's `selectors.register()`, and the protocol's
#: `selectorEngines` of a context and `registerSelectorEngine`, which a standard Playwright client sends through `launch_server()`. The
#: injected script is built with no engine of the caller's, so one that was accepted would fail only at the first selector that names it.
SELECTOR_ENGINES_REFUSED = (
    "selectors.register() is not supported: the injected script of this package takes no selector engine of the caller's, so a selector "
    "that named it would find nothing. Use a built-in selector (css, xpath, text, role, test id).")

#: `page.pause()` on a browser whose window is on screen: Playwright opens its Inspector there and stops the script, and the
#: Inspector is not part of this package. With no window to see (`headless=True`) stock Playwright does nothing, and neither do we.
PAUSE_REFUSED = (
    "page.pause() is not supported with a visible window: it stops the script in Playwright's Inspector, and the Inspector is not "
    "part of invisible_playwright. Stop the script with input() or with Python's debugger (breakpoint()) instead. With "
    "headless=True, page.pause() does nothing.")

#: A word from the wrapper to the server it launches through, never the browser's: `_session.build_env` adds it when the window is on a
#: display of its own (`headless=True`), and `BrowserTypeDispatcher.op_launch` takes it out of the environment before the launch. The
#: engine is told it has a window either way, so this is the only place the server can learn that nobody sees it.
HIDDEN_WINDOW_ENV = "INVPW_HIDDEN_WINDOW"

#: Decided when the injected script is BUILT, so a later call cannot change it.
#: These are honourable at construction time, and the refusal says so.
FIXED_AT_BUILD = {
    "registerSelectorEngine",
    "setTestIdAttributeName",
}

#: Our debt, plainly. Nothing external blocks these: they are not written yet.
#: This set is the honest list of what "100% compatible" does not cover today.
NOT_WIRED_YET = {
    "setExtraHTTPHeaders",
}

#: Written, wired, and WITHDRAWN: the engine answers, and what it leaves behind
#: makes the method worse than its absence.
#:
#: ⛔ A FIFTH CATEGORY RATHER THAN A WRONG LABEL, and the four that existed are
#: why. `NO_ENGINE_COMMAND` is false here, the engine has `Page.goBack` and
#: performs it. `NOT_WIRED_YET` calls itself "our debt, simply not written",
#: and this is written. `OUTSIDE` says "left out by decision, not by omission"
#: and drives a sentence claiming the feature was never in scope. Filing these
#: under any of the three would have made the inventory say something untrue,
#: and an inventory that lies is worse than one with a gap, because nobody goes
#: looking behind it.
#:
#: ⛔ EMPTY TODAY, AND IT EMPTIED ITSELF, WHICH IS THE POINT OF HAVING IT.
#:
#: `goBack` and `goForward` lived here for one day, 2026-09-16. They were
#: withdrawn because a document restored from the back forward cache left the
#: client holding a stale handle for that page's world: locators raised
#: `Cannot find object with id` while `evaluate()` kept answering, so the method
#: was right once and wrong immediately afterwards. The cause was read as the
#: engine's, and it was not: the client cached the injected script per FRAME
#: while the script is an object inside one CONTEXT, and a frame outlives its
#: contexts. Handle and context are stored together now, so the question "is
#: this still mine" is decidable instead of inferred, and the two came back.
#:
#: The set stays, and stays declared, for the next operation that is written and
#: cannot be trusted yet. The four categories beside it would each have said
#: something untrue about that day - no engine command, decided at build time,
#: simply not written, left out by decision - and an inventory that lies is
#: worse than one with a gap, because nobody looks behind it.
WITHDRAWN: set = set()

#: Everything that answers with a refusal, whatever the reason. `OUTSIDE` is
#: kept separate because it carries a feature name and drives `refusal()`.
REFUSED = (set(OUTSIDE) | NO_ENGINE_COMMAND | FIXED_AT_BUILD | NOT_WIRED_YET
           | WITHDRAWN)


#: Where a refusal sends a caller: the public page that says what is served differently from Playwright.
DIFFERENCES_PAGE = "https://github.com/oss-invisible/playwright/wiki/differences-from-playwright"


def refusal(operation):
    """The sentence a caller gets, or an empty string if it is in perimeter."""
    feature = OUTSIDE.get(operation)
    if not feature:
        return ""
    return (operation + " is part of " + feature + ", which "
            "invisible_playwright does not implement: the package covers the "
            "automation core, and " + feature + " is outside it by decision, "
            "not by omission. See " + DIFFERENCES_PAGE)


#: ⛔ WHY THE VIEWPORT IS REFUSED WHEN IT DOES NOT FIT THE SCREEN OF THE SEED. A window's content area is the work area of the
#: screen minus the browser's own interface, and a retail Firefox on Windows cannot be given a page bigger than that: its `innerHeight`
#: is at most the work area's height minus the interface, whatever size a client asks for. A viewport that is bigger than the usable
#: area of the declared screen would pass to the engine and a page would read an `innerHeight` beside an `outerHeight` that no retail
#: gives (a 1280x720 viewport on a 1366x768 screen, whose usable area is 1366x635, read 720 beside 736). The sentence names the
#: screen the seed declares, the area, and the three ways out. The fields are filled by `_refuse_parameter`.
_VIEWPORT_OUTSIDE_THE_SCREEN = (
    "the viewport does not fit the usable area {area_width}x{area_height} (CSS pixels) of the screen this seed declares "
    "({device_width}x{device_height} device pixels at {scale_percent}% scale, {screen_width}x{screen_height} CSS pixels), and a "
    "page in a window that big would read an innerWidth or innerHeight that no Windows Firefox gives on that screen. ")

#: ⛔ A PARAMETER OF A SERVED OPERATION THAT IS REFUSED, keyed by (operation, parameter), and the sentence a caller reads.
#: The operations above are refused whole; these are refused one parameter (or one value of it) at a time, and the call
#: without them is served. They are raised in `server.py` by `_refuse_parameter(operation, parameter)`, the one function
#: that reads this table, and `tests/test_every_refusal_is_declared.py` holds the two sides to each other.
#:
#: ⛔ WHY THESE FIVE. Stock Playwright honours `mask`, `style` and `animations="disabled"` by MODIFYING THE PAGE (an overlay,
#: an injected `<style>`, animations finished or cancelled) before the picture and putting it back after. This package does
#: not touch a page to photograph it, and until now it did not read them either: the call succeeded and the picture was as
#: if they had not been written, which a caller cannot see. `caret="initial"` asks for the text caret to be drawn, and the
#: engine never draws it (the capture does not set the flag that draws it), so the picture it takes is the one `"hide"`
#: asks for, which is also Playwright's default: `"hide"` and an absent `caret` are served. `omitBackground` with png is
#: Firefox's own `Not implemented` in stock (`FFPage.setBackgroundColor`), word for word; with jpeg stock does nothing and
#: neither do we.
REFUSED_PARAMETERS = {
    ("new_context", "selectorEngines"): SELECTOR_ENGINES_REFUSED,
    ("new_context", "recordVideo"):
        "record_video_dir is not served, in new_context, new_page and launch_persistent_context alike: the engine has no video "
        "encoder, so no video would be written and page.video would stay None. record_video_size goes with record_video_dir: it "
        "is refused with it and on its own. Take the frames with page.screencast.start(on_frame=...) and encode them yourself.",
    ("set_content", "bypass_csp"):
        "page.set_content() is not served in a context with bypass_csp=True when the document has a Content-Security-Policy "
        "that limits scripts or styles: the content is written with the page's own permissions, so the policy would still "
        "block what it blocks, and this package does not switch the policy off (a page can tell). Call set_content on a page "
        "without such a policy (about:blank has none), or add what the policy blocks with add_script_tag or add_style_tag.",
    ("clear_cookies", "filter"):
        "clear_cookies() with a filter removed the cookies it could, and {left} of the chosen ones are still there: a cookie "
        "partitioned by the top-level site (a third party's) cannot be removed one by one here. clear_cookies() without "
        "arguments removes every cookie.",
    ("new_context", "isMobile"):
        "is_mobile=True is not served: this browser is a desktop Firefox on Windows, which is never a mobile device, and "
        "the engine ignores the request. Leave is_mobile out; a device of playwright.devices that sets it (a phone or a "
        "tablet) cannot be used.",
    ("new_context", "clientCertificates"):
        "client_certificates is not served: this package has no way to hand a certificate to the engine, and a context made "
        "without it would reach the site unauthenticated. Leave client_certificates out.",
    ("screenshot", "mask"):
        "screenshot(mask=...) is not served: Playwright covers the masked elements by modifying the page (an overlay is "
        "put on it before the picture), and this package does not touch a page to take a picture. maskColor goes with "
        "mask and is refused with it. Hide the elements yourself before the screenshot (for example set their "
        "visibility to hidden in your own script) and restore them after.",
    ("screenshot", "style"):
        "screenshot(style=...) is not served: Playwright applies it by modifying the page (a <style> element is "
        "injected before the picture and removed after), and this package does not touch a page to take a picture. Add "
        "the style yourself with page.add_style_tag() before the screenshot and remove the element it returns after.",
    ("screenshot", "animations"):
        'screenshot(animations="disabled") is not served: Playwright does it by modifying the page (the finite '
        "animations are finished and the infinite ones cancelled), and this package does not touch a page to take a "
        "picture. Wait for the animations to end, or pause them in your own script (document.getAnimations()), before "
        'the screenshot. animations="allow" is what is served.',
    ("screenshot", "caret"):
        'screenshot(caret="initial") is not served: it asks for the text caret to be drawn in the picture, and the '
        'engine never draws it (the picture is the one caret="hide" asks for, which is the default of Playwright). Leave '
        'caret out or pass "hide".',
    ("screenshot", "omitBackground"):
        "Not implemented",
    ("new_context", "viewport"):
        "new_context(viewport={viewport_width}x{viewport_height}) is not served: " + _VIEWPORT_OUTSIDE_THE_SCREEN +
        "The viewport chooses the screen, and it can only do so before the session is made: give it at launch "
        "(InvisiblePlaywright(viewport=...)), which draws a screen it fits; use another seed; or pin the screen (the pin keys "
        "screen.width, screen.height and screen.dpr) to one it fits.",
    ("new_context", "screen"):
        "new_context(screen={screen_width}x{screen_height}) is not served: the screen a page reads is the one the seed declares "
        "({declared_width}x{declared_height} CSS pixels), and no page can be given another. Leave screen out; to change the screen, "
        "pin it at launch (the pin keys screen.width, screen.height and screen.dpr) or use another seed.",
    ("new_context", "deviceScaleFactor"):
        "new_context(device_scale_factor={asked}) is not served: the scale a page reads is the one the seed declares ({declared}), and no page can be "
        "given another. Leave device_scale_factor out; to change the scale, pin it at launch (the pin keys screen.width, screen.height and screen.dpr) "
        "or use another seed.",
    ("set_viewport_size", "viewport"):
        "page.set_viewport_size({viewport_width}x{viewport_height}) is not served: " + _VIEWPORT_OUTSIDE_THE_SCREEN +
        "Ask for a size inside the area; or give the viewport at launch (InvisiblePlaywright(viewport=...)), which draws a "
        "screen it fits; use another seed; or pin the screen (the pin keys screen.width, screen.height and screen.dpr) to one "
        "it fits.",
}


def parameter_refusal(operation, parameter, **fields):
    """The sentence for a refused (operation, parameter): `KeyError` for one that is not declared.

    A sentence that names values of the case (the viewport asked for and the screen of the seed) holds them as `{name}` fields, and
    the call that refuses gives them; one declared without fields is the same text for every caller."""
    sentence = REFUSED_PARAMETERS[(operation, parameter)]
    return sentence.format(**fields) if fields else sentence
