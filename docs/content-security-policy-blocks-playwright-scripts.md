---
title: "Content-Security-Policy Blocks Playwright's Injected Scripts"
description: "A page's CSP header can refuse addInitScript and evaluate the same way it refuses any other unauthorized script. bypass_csp lets the client add its own script and style tags while the page keeps enforcing its policy."
parent: "Testing and Troubleshooting"
grand_parent: "Guides"
nav_order: 23
---


# Content-Security-Policy Blocks Playwright's Injected Scripts

A page that ships a
[`Content-Security-Policy`](https://developer.mozilla.org/en-US/docs/Web/HTTP/Headers/Content-Security-Policy)
header restricting `script-src` does not treat Playwright's injected code as special. A
`page.add_init_script()` payload, or code passed to `page.evaluate()` in certain
injection paths, is just another script the page did not explicitly authorize, and a
strict `script-src` blocks unauthorized inline and dynamically-injected script
execution the same way it blocks a stray `<script>` tag or a compromised third-party
widget. The failure is silent in the way CSP failures usually are: no exception in your
Python code, a console warning in the browser you likely never read, and code that
simply never ran.

That is worth reading as a property of the layer, not an accident. An init script is
page JavaScript, and page JavaScript is the outermost of
[the three levels anything can be changed at](playwright-stealth-levels.md): it is the
level the page itself is allowed to have an opinion about, and CSP is the page
exercising that opinion.

## What CSP actually restricts

By default, a policy that sets `default-src` or `script-src` blocks inline `<script>`
tags, inline event-handler attributes, `javascript:` URLs, and dynamic evaluation via
`eval()`, `Function()`, or a string passed to `setTimeout()`. A page can loosen this with
a `'nonce-<value>'` that has to match between the header and the script tag, or with
`'unsafe-inline'`, which defeats the point of having the policy at all and is
correspondingly rare on a page that bothered to set one.

None of these exceptions are things Playwright can produce on your behalf. Your injected
code did not ship with the page's nonce, because the nonce is generated server-side per
request specifically so a script that was not part of that response cannot forge it.

## `bypass_csp` in this package

`browser.new_context(bypass_csp=True)` lets the client add its own script and style tags to a page whose policy would
refuse them. It does not switch the page's policy off:

```python
context = browser.new_context(bypass_csp=True)
page = context.new_page()
page.goto("https://example.com")
page.add_script_tag(content="window.fromClient = 1")   # runs, in the page's own global
```

The page enforces its policy exactly as without the option: its own forbidden inline scripts and `eval` stay blocked,
`securitypolicyviolation` still fires, reports still reach `report-uri`, and its iframes and workers keep the policy. A
page cannot tell the option is on by trying what its policy forbids. This differs from stock Playwright, where the option
turns enforcement off for the whole context, which a page can observe.

What the option covers:

- `add_script_tag` and `add_style_tag`, with `url`, `path` or `content`.
- A script given as `content` or `path` is loaded as a `blob:` URL of the page's origin, so the element carries a `src`
  attribute where a tag without `bypass_csp` carries its text.

What it does not cover:

- `set_content` on a document whose policy limits scripts or styles raises an error that names `bypass_csp`: the content
  is written with the page's own permissions.
- `eval()` inside the text of a script you add runs in the page's global and follows the page's policy.
- Requests that the page's policy limits, such as `fetch` inside `evaluate`, `@import` or `url()` in a stylesheet you add,
  stay subject to `connect-src`, `img-src` and the rest.

The element, the request for your URL and the globals your script defines are visible to the page, as with any tag you add.

## Diagnosing it before reaching for the flag

**Confirm CSP is actually the cause.** Open the browser console (or read
`page.on("console")` events in your script) and look for a message naming
`Content-Security-Policy` and the specific directive it refused. This distinguishes CSP
from a plain script error, which is a different bug with a different fix.

```python
page.on("console", lambda msg: print(msg.type, msg.text))
page.goto("https://example.com")
```

**Read the actual header**, not just the console message, to see which directives are
restrictive:

```python
response = page.goto("https://example.com")
print(response.headers.get("content-security-policy"))
```

**Check which directive refused it.** `bypass_csp` covers the tags the client adds; a refusal under `connect-src`,
`img-src` or `frame-ancestors` is not changed by it.

## Diagnostic checklist

1. Check the browser console for a `Content-Security-Policy` message naming the refused directive before assuming your
   injection code is broken.
2. Read the response's `content-security-policy` header to see the actual policy.
3. Confirm the refusal is of a tag the client adds (`script-src`, `style-src` or `default-src` covering them).
4. Set `bypass_csp=True` and re-check that the tag runs.

## Conclusion

A CSP-restricted page refuses a client's tags for the same reason it refuses any other unauthorized code.
`bypass_csp=True` lets those tags in and leaves the page's policy in force for everything the page itself does.

## Short answers to the questions that lead here

**Why does my `addInitScript` silently not run?** A page's Content-Security-Policy header
can block unauthorized script execution, including injected init scripts, the same way it
blocks any other script it did not explicitly allow. Check the browser console for a CSP
message before assuming the injection failed for another reason.

**Does `bypass_csp` fix a broken CSP header?** No. It does not repair the policy or approve your script's origin; it lets
the tags the client adds through.

**Can the page tell that `bypass_csp` is set?** Not by testing its own policy: it stays in force. It sees what you add,
as it would see any tag.

**Why doesn't a nonce fix my injected script?** Nonces are generated per request and embedded in the page's own script
tags server-side; code added afterward was never part of that response and cannot carry a nonce it never received.

**Does `bypass_csp` disable CORS?** No. Cross-origin resource sharing checks are a separate mechanism.

## Sources

- Playwright's own API reference, [`browser.new_context()`](https://playwright.dev/python/docs/api/class-browser#browser-new-context-option-bypass-csp),
  for the exact `bypass_csp` option description and its `false` default.
- Mozilla Developer Network, [Content-Security-Policy](https://developer.mozilla.org/en-US/docs/Web/HTTP/Headers/Content-Security-Policy),
  for what `script-src` restricts by default and how nonces and `'strict-dynamic'` work.

**See also:** [Playwright TargetClosedError: the causes and the fixes](playwright-targetclosederror-causes.md),
for another case where the page's own defenses are the actual variable rather than
anything wrong with the browser, and [How to test bot detection without a false pass](how-to-test-bot-detection.md),
for the broader discipline of checking a session against what a real visitor's browser does.

---

*Written while maintaining [invisible_playwright](https://github.com/oss-invisible/playwright),
a Firefox patched at the C++ level driven by stock Playwright.*
