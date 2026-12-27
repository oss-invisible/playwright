---
title: "Differences from Playwright"
description: "Where invisible-playwright deliberately behaves differently from upstream Playwright, what it refuses, and why each one is a choice rather than a gap."
parent: "Documentation"
nav_order: 6
---


# Differences from Playwright

invisible-playwright adds nothing to Playwright's API: every method, option and
argument is Playwright's own. Where it cannot do what Playwright does without leaving
something a page can see, or without claiming to have done something it did not, it
says so with an error instead of pretending. This page lists those places.

## Objects that are not implemented

These exist only so the object tree is well formed. Every call on them raises an error
that names the reason.

| Object | Why |
|---|---|
| `Tracing` | It records a session for the trace viewer and drives none of it. `tracing.stop()` is accepted and does nothing, so code that always stops a trace keeps working. |
| `APIRequestContext` (`context.request`, `playwright.request`) | It sends HTTP from outside the page, without the browser's fingerprint, which is the opposite of what this package is for. |

## Calls that are refused

| Call | What happens | Why |
|---|---|---|
| `set_input_files()` with a folder | Error | The engine takes files. Pass the files inside the folder. |
| `set_input_files()` with an in-memory payload | Works, but `mimeType` is ignored | The payload is written to a file and handed over the way a user's pick is, so Firefox derives the type from the file name, as it does for a real pick. |
| `drop()` with an explicit data payload | Error | The engine builds the `DataTransfer` from a real pointer drag. Use `drag_and_drop()`. |
| `route_web_socket()` | Error | The engine reports WebSocket frames but cannot hold or rewrite one, so a route would look like it worked and pass everything through. |
| `record_video_dir`, `record_video_size`, screencast to a video file | Error | The engine streams JPEG frames and has no encoder. Pass `on_frame=` to receive the frames. |
| `page.pause()` with a visible window | Error | Playwright stops the script in its Inspector, which is not part of this package. Stop it with `input()` or Python's debugger (`breakpoint()`). With `headless=True` it does nothing, as in Playwright. |
| `selectors.register()` | Error | The injected script takes no selector engine of yours. Use a built-in selector (css, xpath, text, role, test id). |
| `expose_binding()`, `expose_function()` | Error, not implemented yet | The page-facing half is easy; the reply path into the page's promise is not wired, and a binding that never answers would hang the page. |
| `set_storage_state()` with per-origin `localStorage` | Error, not implemented yet | Restoring only the cookies would look like success and leave half the session missing. |
| `response.body()` on a very large or old response | Error | The engine keeps at most 100 MB of response bodies per tab and 10 MB per response. Read the body sooner. |
| `launch()` with `channel`, `ignore_default_args` or `ignore_all_default_args` | Error | The engine is the one this package ships, started with the arguments it needs. |
| `is_mobile=True`, so also a phone or a tablet of `playwright.devices` | Error | The browser is a desktop Firefox on Windows, never a mobile device. |
| `client_certificates` | Error | This package has no way to hand a certificate to the engine, and a context made without it would reach the site unauthenticated. |
| `device_scale_factor` other than the seed's | Error | The scale a page reads is the one the seed declares. To change it, pin `screen.width`, `screen.height` and `screen.dpr` at launch. |
| `contrast="more"`, `"less"` or `"custom"` | Error | The engine takes only `"no-preference"`. |
| `hover(modifiers=)` | Error, not implemented yet | The hover would run with no key held. Hold the key with `page.keyboard.down()`. |
| `select_option(element=)` | Error, not implemented yet | Select by value, label or index. |
| `steps=` above 1 on `click()`, `dblclick()` or `drag_and_drop()` | Error | The path of the pointer to an element is drawn by this package. `page.mouse.move(x, y, steps=)` is served. |
| `context.clear_cookies()` with a filter that chooses a cookie partitioned by the top-level site | Error, after removing the others | A third party's partitioned cookie cannot be removed one by one. `clear_cookies()` without arguments removes every cookie. |

## Behaviour that differs on purpose

- **`service_workers="block"`** is honoured by the engine itself, per context, with
  no page script: `register()` fails the way it fails when the worker's script is
  unreachable, and `navigator.serviceWorker` stays native. Playwright does it with a
  page script whose source names Playwright. On a persistent profile, turning the
  block on removes the service workers the profile had saved for that context, and
  they do not come back when the block is turned off.
- **A response header written on more than one line** stays on its lines in
  `headers_array()`, one entry per line, where the site wrote them. Playwright's own
  Firefox folds them into one header, listed after the others, and its server splits it
  again at its commas.
- **`add_script_tag(content=)` and `add_style_tag(content=)` refused by the page's
  Content Security Policy** raise, as in Playwright, with an English message that names
  the directive. A `Content-Security-Policy-Report-Only` policy does not raise here,
  because the script ran or the style applies; Playwright reads the console line that
  says it would be blocked, and raises for such a script. A page that stops the
  `securitypolicyviolation` event on `window` before it is read hides the refusal here.
  Only a refusal of the tag you added raises here; Playwright raises for any Content
  Security Policy error the page logs while the tag is being added.
- **Language.** `locale="auto"` (the default) declares the language of a Firefox
  build people in the proxy's country actually run. An explicit `locale` is
  `navigator.language`, followed by the fallbacks Firefox itself adds
  (`en-AU, en-US, en`). A context with a language of its own
  (`browser.new_context(locale=...)`) changes the language its pages read
  (`navigator.language` and `languages`, `Intl`, the `Accept-Language` header, the
  `<switch>` of an SVG image, the fallback fonts for Chinese, Japanese and Korean
  text). The words Firefox itself writes into a page, such as form validation
  messages, XML parser errors and the title of an image document, stay in the
  session's language: a Firefox has one interface language per profile.
- **Human input.** With `humanize=True` (the default) the pointer moves along a paced
  path, typing pauses before the first key, and a file chooser waits as a person
  looking for the file does. Calls take longer than in Playwright, and the page sees a
  person's timing.
- **The server speaks to this client only.** The bundled Playwright client and the
  bundled server are versioned together; a stock Playwright client cannot drive the
  server directly.
