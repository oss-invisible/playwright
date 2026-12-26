---
title: "Record a video of a Playwright browser session"
description: "invisible_playwright does not write video files with record_video_dir. Receive JPEG frames with page.screencast and encode them with ffmpeg."
parent: "The Automation Layer"
grand_parent: "Guides"
nav_order: 34
---

# Record a video of a Playwright browser session

With `invisible_playwright` you record a session by receiving its frames and encoding
them yourself: `page.screencast.start(on_frame=...)` hands your callback one JPEG at a
time, and ffmpeg turns the files into a video. The package does not write video files,
so Playwright's `record_video_dir` option is refused with an error that says so.

This page shows the capture, the encoding step, what the frames contain and what the
recording costs, so you can scope it to the runs you are debugging.

## What differs from stock Playwright

Stock Playwright records a context to a `.webm` when you pass
[`record_video_dir`](https://playwright.dev/python/docs/api/class-browser#browser-new-context-option-record-video-dir)
to `new_context`. That encoder is not part of this package: the engine streams JPEG
frames and has no video encoder. The same is true of
`page.screencast.start(path="run.webm")`, which raises an `Error` naming `on_frame=`
as the alternative.

If your pipeline needs Playwright's built-in file recording exactly as documented
upstream, run that job on stock Playwright. If you need a recording of what an
`invisible_playwright` run saw, collect the frames as below.

## Collect the frames with page.screencast

The callback receives a dictionary with the JPEG bytes in `data`, a `timestamp` in
seconds, and the captured size in `viewportWidth` and `viewportHeight`. Store each
frame as a file and keep its timestamp:

```python
import pathlib

from invisible_playwright import InvisiblePlaywright

frames = pathlib.Path("frames")
frames.mkdir(exist_ok=True)
index = []  # (file name, timestamp in seconds)

def keep(frame):
    name = f"{len(index):06d}.jpg"
    (frames / name).write_bytes(frame["data"])
    index.append((name, frame["timestamp"]))

with InvisiblePlaywright(seed=42) as browser:
    page = browser.new_page()
    page.screencast.start(on_frame=keep, quality=80, fps=10)
    try:
        page.goto("https://example.com")
        page.wait_for_timeout(2000)
    finally:
        page.screencast.stop()

with open(frames / "list.txt", "w", encoding="utf-8") as listing:
    for (name, start), (_, end) in zip(index, index[1:]):
        listing.write(f"file '{name}'\nduration {end - start:.3f}\n")
    if index:
        listing.write(f"file '{index[-1][0]}'\n")
```

`fps` defaults to 10, `quality` to 80 and the frame bounds to 1280x800. The frame is
scaled inside those bounds with its aspect ratio kept, so a different `size=` changes
the resolution without distorting the picture. In the synchronous API the callback
runs while your script is inside a Playwright call, so wait with
`page.wait_for_timeout()` rather than `time.sleep()` while recording.

## Turn the frames into a video

ffmpeg reads the list and keeps the timing of the capture:

```bash
ffmpeg -f concat -safe 0 -i frames/list.txt \
  -vf "pad=ceil(iw/2)*2:ceil(ih/2)*2" -pix_fmt yuv420p run.mp4
```

The `pad` filter rounds odd dimensions up, which the common H.264 encoders require
with `yuv420p`. Use `run.webm` as the output name if you want WebM. The `timestamp`
values are what make the durations right: the rate is not constant, a still window
delivers fewer frames than a moving one, so assuming a fixed rate would distort the
playback.

## What the frames show

The capture is of the browser window, not only the page: the tab strip and the address
bar are in the picture. `page.screenshot()` gives you the page content alone. Use the
screenshot when you want the pixels of the page, and the screencast when you want to
watch the run as a person standing at the screen would.

It works with the default headless mode, where the window sits on a hidden desktop or
virtual display rather than on your screen.

## The recording is for you, and it costs resources

No script runs in the page and nothing is injected into the document to make the
capture. The frames are taken from the window by the browser process. A recording is
not a stealth feature: it changes nothing about how a site judges a run, and that is
decided by the engine, the exit address and the behaviour of the script.

Every frame is a JPEG produced while the browser is working, then written to disk by
your script, on the same machine. On a busy server or a large fleet that load is real
and can push a tight [launch and navigation budget](slow-browser-launch-timeout-budget.md)
over. Record the failing job, read the video, then turn it off for the rest.

A recording is also sensitive. It contains whatever was on screen, including logged-in
text and anything typed into a visible field, so treat the files like a screenshot
and delete them when the question is answered.

## Conclusion

Call `page.screencast.start(on_frame=...)`, save each JPEG with its timestamp, stop the
screencast, and encode with ffmpeg. Video files written by Playwright itself are not
available in this package. Keep the capture to the runs you are debugging and handle
the output as private data.

## Short answers to the questions that lead here

**Does record_video_dir work with invisible_playwright?** No video file is written and
`page.video` is `None`. Use `page.screencast.start(on_frame=...)` and encode the frames.

**Can screencast write a .webm directly?** No. `path=` is refused with an `Error` that
tells you to pass `on_frame=` instead.

**Does the recording work in headless mode?** Yes, the default headless mode renders
the window on a hidden desktop or virtual display and the frames are captured from it.

**Does recording help me avoid detection?** No. It is a record for your own review.

**Why does my callback receive nothing?** In the synchronous API, frames are delivered
while your script is inside a Playwright call. Use `page.wait_for_timeout()` instead of
`time.sleep()`, and stop the screencast after the work, not before it.

## Sources

- [Playwright screencast API](https://playwright.dev/python/docs/api/class-screencast)
  and the [`record_video_dir` option](https://playwright.dev/python/docs/api/class-browser#browser-new-context-option-record-video-dir),
  checked 2026-12-26.
- [Playwright's note on `time.sleep()`](https://playwright.dev/python/docs/library#timesleep-leads-to-outdated-state),
  checked 2026-12-26.
- The screencast behaviour of this package: `op_screencast_start` in
  [`server.py`](https://github.com/oss-invisible/playwright/blob/main/src/invisible_playwright/_juggler/server.py),
  read 2026-12-26.

**See also:** [the detection checklist](playwright-detected-as-bot.md) for working out
what a recorded failure is really about, [how to test bot detection without a false
pass](how-to-test-bot-detection.md) for measuring what the site sees rather than what
you saw, and [when a screenshot comes back as noise](playwright-screenshot-returns-noise.md)
for the still-image cousin of this problem.

---

*Written while maintaining [invisible_playwright](https://github.com/oss-invisible/playwright),
a Firefox patched at the C++ level with a Playwright-compatible API. The recording is an
honest mirror of what the automation saw; it is not a disguise, and it does not pretend
to be one.*
