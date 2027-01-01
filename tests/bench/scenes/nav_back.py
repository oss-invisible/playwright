"""Back, after a link was followed."""

PAGE = """<!doctype html><meta charset=utf-8><title>nav_back</title>
<style>body{margin:0}#go{position:absolute;left:100px;top:100px;width:120px;height:40px}#go{display:block}</style>
<a id=go href="__SELF__&step=2">next</a>"""
POINTS = {"go": (160, 120)}
HEAR = "click beforeunload pagehide visibilitychange pageshow DOMContentLoaded load popstate".split()
READ = ["document.referrer.replace(/:[0-9]+/, ':PORT').replace(/key=[^&]*/, 'KEY')", "performance.getEntriesByType('navigation')[0].type",
        "document.visibilityState", "navigator.userActivation.hasBeenActive", "location.search.includes('step')"]
BEFORE = [("click", "go", 80), ("wait", 600)]
STEPS = [("back",)]
MUST = ["pagehide", "pageshow"]
TRIALS = 8
