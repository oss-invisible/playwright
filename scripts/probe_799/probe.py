"""#799 study: two pages of one context, the press of two clicks sent together. Each turn is a new browser.

Usage: python probe.py <label> <instrumented firefox> <seal> <out dir> <turns> <budget seconds>
"""
import asyncio
import glob
import json
import os
import shutil
import sys
import time

# As the upstream test (tests/async/test_emulation_focus.py), plus a list of what each document got.
COUNTER = """() => {
  document.onclick = () => window.click_count = (window.click_count || 0) + 1;
  window.seen = [];
  for (const t of ['mousemove', 'mousedown', 'mouseup', 'click', 'focus', 'blur'])
    window.addEventListener(t, e => window.seen.push([t, Math.round(performance.timeOrigin + performance.now())]), true);
}"""
STATE = "() => [window.click_count || 0, window.seen || [], document.hasFocus(), document.visibilityState]"


async def turn(binary, folder):
    from invisible_playwright.async_api import InvisiblePlaywright

    os.environ["INVISIBLE_JUGGLER_TRACE_DIR"] = folder
    async with InvisiblePlaywright(4242, headless=True, timezone="UTC", locale="en-US", humanize=False, binary_path=binary) as browser:
        context = await browser.new_context()
        page = await context.new_page()
        page2 = await context.new_page()
        await asyncio.gather(page.evaluate(COUNTER), page2.evaluate(COUNTER), page.focus("body"), page2.focus("body"))
        error = None
        try:
            await asyncio.gather(page.mouse.click(1, 1), page2.mouse.click(1, 1))
        except Exception as e:
            error = str(e).splitlines()[0]
        states = []
        for p in (page, page2):
            try:
                states.append(await asyncio.wait_for(p.evaluate(STATE), 10))
            except Exception as e:
                states.append("evaluate failed: %s" % (str(e).splitlines() or [type(e).__name__])[0])
    return error, states


def trace_lines(folder):
    lines = []
    for path in glob.glob(os.path.join(folder, "*.jsonl")):
        with open(path, encoding="utf-8", errors="replace") as f:
            lines += [line.rstrip() for line in f if '"p799"' in line]
    return lines


def sequence(lines):
    """Every mouse event of the turn: id, type, page it was sent for > page that got its ack. A is the page of the first event."""
    sent, acks = {}, {}
    for line in lines:
        entry = json.loads(line)
        detail = entry.get("detail") or {}
        if entry.get("what") == "sent":
            sent[detail["id"]] = (detail["type"], detail["target"])
        elif entry.get("what") == "ack-parent" and detail.get("id"):
            acks.setdefault(detail["id"], []).append(detail["target"])
    first = sent[min(sent)][1] if sent else None
    name = lambda target: "A" if target == first else "B"
    cross = [(kind, name(target)) for _id, (kind, target) in sorted(sent.items())][:3] == [("mousemove", "A"), ("mousedown", "A"), ("mousemove", "B")]
    text = ", ".join("%s %s %s>%s" % (i, kind, name(target), "+".join(name(a) for a in acks.get(i, [])) or "-")
                     for i, (kind, target) in sorted(sent.items()))
    return cross, text


async def main():
    label, binary, seal, out, turns, budget = sys.argv[1:]
    os.environ.update(INVISIBLE_SEAL_FILE=seal, INVPW_BINARY_PATH=binary, INVISIBLE_CORE_AUTOFIX="off", INVISIBLE_CORE_PIN="allow")
    started, reds, done, traced, crossed = time.monotonic(), 0, 0, 0, 0
    for i in range(int(turns)):
        if time.monotonic() - started > float(budget):
            break
        folder = os.path.join(out, "turn%04d" % i)
        os.makedirs(folder)
        try:
            error, states = await asyncio.wait_for(turn(binary, folder), 90)
        except Exception as e:
            error, states = "turn failed: %s %s" % (type(e).__name__, e), []
        done += 1
        lines = trace_lines(folder)
        traced += bool(lines)
        counts = [s[0] for s in states if isinstance(s, list)]
        if i == 0:
            print("first turn: error", error, "states", json.dumps(states))
            print("\n".join(lines[:60]))
        red = bool(error) or counts != [1, 1]
        cross, text = sequence(lines)
        crossed += cross
        print("SEQ %s turn %d red %d cross %d: %s | error: %s" % (label, i, red, cross, text, error), flush=True)
        if red:
            reds += 1
            print("RED %s turn %d error: %s" % (label, i, error))
            print("RED states", json.dumps(states))
            if reds <= 5:
                print("\n".join(line[:3000] for line in lines[-80:]))
        else:
            shutil.rmtree(folder)
    print("DONE %s turns %d reds %d crossed %d traced %d seconds %d" % (label, done, reds, crossed, traced, time.monotonic() - started), flush=True)
    if not traced:
        sys.exit("no trace line was written: the probe measured nothing")


asyncio.run(main())
