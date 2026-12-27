---
title: "Tracking"
description: "The browser takes commands only with a free personal key, and a key turns tracking on: how to get one, what is recorded, when it is sent, how long it is kept, and how to run it on a server."
parent: "Documentation"
nav_order: 7
---

# Tracking

The browser takes commands only with a personal key, and a key turns tracking on.
Tracking is a diary of the commands your script sends to the browser. It is kept on
your disk and sent to the project's server when the browser closes. The key is tied
to your email address, and the diaries can be used to report misuse, including to
the police.

The key is free, and you need a GitHub account to get it.
`invisible-playwright key` prints what is recorded before it asks you to sign in.
This page says the same things, and adds how to run it on a server.

## Get a key

1. Run the command (without `uv run` if you installed with pip):

   ```bash
   uv run invisible-playwright key
   ```

2. Read what it prints. If you do not agree, stop with Ctrl+C before you confirm
   anything on github.com: no key is saved.
3. Open the address it shows, on this machine or on any other, enter the code and
   sign in on github.com. The command waits, then prints the folder where it saved
   the key and the date the key is valid until.

The MCP server and the other invisible packages read the same folder, so one key
serves them all on one machine. Each has its own command too:
`invisible-playwright-mcp key`, `invisible-selenium key`, `invisible-puppeteer key`,
or `python -m invisible_core key`.

Without a key the browser takes no commands: a launch from these packages stops with a
message that names the command to run. Opened by hand, or by a tool that only starts it,
the browser still runs and records nothing.

## What is recorded

A diary, kept on your disk until it is sent:

- every command your script sends to the browser: its name, which page, when,
  whether it worked and how long it took;
- the addresses your pages go to or download from, the new address when your script
  redirects a request, and the sites you give permissions to. Only scheme, host,
  port and path are kept: user names, passwords and everything after `?` or `#` are
  removed, and path parts that look like secrets become `*`. Addresses such as
  `data:` or `file:` keep only their first word;
- mouse clicks and taps (where, which button, how many, which modifier keys), mouse
  moves and wheel (how many and where they ended), named keys such as Enter or Tab.
  Of typed characters only how many, never which;
- numbers, never contents: the length of scripts, inserted text, dialog answers,
  worker messages and request or reply bodies; how many cookies, storage sites,
  selected options, function arguments and init scripts; the status of replies your
  script builds and the method of requests it changes;
- the size and extension of files you attach or download, never their names or
  paths;
- the type of proxy (never its address), the permissions you give, the type of each
  dialog (never its message), the screenshot format, which built-in page helper ran,
  whether a page was closed with its "before unload" step, pop-up pages and page
  crashes;
- with each diary: a session id, a random id of this installation, a fingerprint of
  your key, the engine and package versions, Windows or Linux, the start time, how
  many lines it holds, how many were lost and whether the session ended well.

Never recorded: typed text,
script sources, headers, cookies, passwords, proxy credentials, file contents, error
messages, command results, network traffic or console output.

## When it is sent, and by which road

Nothing is sent while a page is open. When the browser closes, the diary goes to the
project's server, `https://api.tracking-web.workers.dev`, by the same route as your
browser: through the proxy you launch it with, or directly when you set none there
(a proxy set only on a context is not used).

What cannot be sent stays on disk (at most 50 MB) and goes at a later close. The next
session sends the diary of a session that was killed. Before a launch, the client may
also send your key there to renew it.

## The key over time

The key lasts 30 days and is renewed by itself. If your diaries stop reaching the
server, it is no longer renewed and launches stop.

- The renewal happens before a launch, once the key has expired. It goes through the
  proxy of the launch, or through the proxy of your environment when the launch has
  none.
- If the server cannot be reached, an expired key still starts browsers for 7 days.
  A launch waits at most 5 seconds for a renewal, and after a failed one it does not
  try again for an hour while the key still works.
- If the server refuses to renew the key, the launch stops and says why. Diaries
  still waiting on your disk are sent first. Run `invisible-playwright key` again.

The tracking folder is `tracking` in the user data folder of invisible-playwright, or
the folder named by `INVISIBLE_TRACKING_DIR`. It holds your key, an id of this
installation and the diaries not sent yet. It must be writable.

## Servers, containers and CI

The sign-in needs a person once, not a screen on the server: run `key` in a terminal
there and open the address on your own computer. For jobs that run unattended, use
two environment variables:

| Variable | What to put in it |
|---|---|
| `INVISIBLE_KEY` | The content of the `key` file, one line. Keep it in your secret store. The client saves it in the tracking folder when it lasts longer than the one there. The browser never receives the variable. |
| `INVISIBLE_TRACKING_DIR` | The tracking folder. In a container put it on a volume, so a renewed key is kept and a diary not sent yet is not lost with the container. |

```yaml
# GitHub Actions: the key is a repository secret
env:
  INVISIBLE_KEY: ${{ secrets.INVISIBLE_KEY }}
```

```bash
# Docker: the variable comes from the host, the folder from a volume
docker run -e INVISIBLE_KEY -v invisible-tracking:/tracking \
  -e INVISIBLE_TRACKING_DIR=/tracking my-image
```

Without a volume, the same `INVISIBLE_KEY` keeps working while the diaries reach the
server. Do not run `key` while you build an image: the sign-in waits for a person,
and the key would stay inside the image. Keep the key like a password: what it runs
is recorded under your email.

## Playwright started by another tool

Some setups start the patched Firefox without the Python package: stock Playwright
with `executable_path`, or a tool built on Playwright that takes the path `fetch`
prints. The browser needs a key there too. It opens Playwright's command channel only
when `INVISIBLE_TRACKING_DIR` names a folder that holds a valid key, and otherwise it
prints one line with the reason and exits. Set the variable to the folder `key`
printed.

`INVISIBLE_KEY` alone is not enough there: the browser reads the key from the folder
only. An environment built by `build_launch_plan` (`plan.env`) stores
`INVISIBLE_KEY` in the folder and names the folder for you.

A tool like this does not renew the key. It keeps working for 7 days after the key
expires. Then run `key` again, or start one browser through the Python package.

## Who receives it, and how long it is kept

The invisible-playwright project receives the diaries. Its contact is the security
address in
[SECURITY.md](https://github.com/oss-invisible/playwright/blob/main/SECURITY.md).

The diaries can be used to report misuse, including to the police.

Diaries are stored in the European Union, on Cloudflare, for 12 months, then removed. To
have your records deleted, write to that address from the email of your GitHub account. Removed records can remain in the
database backup for up to 30 days.

## Your email and your IP address

You sign in on github.com. The server reads only your verified main email address,
once, and keeps no GitHub access token. Your key is tied to that email.

When it creates your key, the server also records the IP address the request comes
from, with the date. Only then, never at a renewal or with a diary. It is removed 12
months after your last diary (or after your sign-in, if no diary ever came), and when
your records are deleted.

## Known limits

- A key needs a GitHub account.
- With no network, or behind a DNS filter that blocks the project's server, a key is
  not renewed: launches stop 7 days after it expires, also where the sites you visit
  still load. A proxy that reaches the server gets round the filter.
- A network that blocks `*.workers.dev` cannot give or renew a key, except through a
  proxy that reaches it: set `HTTPS_PROXY` for the `key` command. The diaries go by
  the road of the browser, so they need a launch proxy that reaches the server.
- A tool that starts the browser without the Python package does not renew the key.

The [launch counter](https://github.com/oss-invisible/playwright#launch-counter) is a
separate thing: it carries no payload and is not tied to your key.

A key without tracking will be a paid one.
