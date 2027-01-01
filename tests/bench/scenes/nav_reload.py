"""Reload. The wait before it is for the retail browser: its reload button stays disabled for 650 ms after a load
(``CombinedStopReload.switchToReload`` in ``browser/base/content/browser.js``), and an earlier click does nothing."""

PAGE = """<!doctype html><meta charset=utf-8><title>nav_reload</title>
<style>body{margin:0}#go{position:absolute;left:100px;top:100px;width:120px;height:40px}#go{display:block}</style>
<a id=go href="__SELF__&step=2">next</a>"""
POINTS = {"go": (160, 120)}
HEAR = "click beforeunload pagehide visibilitychange pageshow DOMContentLoaded load popstate".split()
READ = ["document.referrer.replace(/:[0-9]+/, ':PORT').replace(/key=[^&]*/, 'KEY')", "performance.getEntriesByType('navigation')[0].type",
        "document.visibilityState", "navigator.userActivation.hasBeenActive", "location.search.includes('step')"]
BEFORE = [("wait", 900)]
STEPS = [("reload",)]
MUST = ["pagehide", "pageshow"]
TRIALS = 8
