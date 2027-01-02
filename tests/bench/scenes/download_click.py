"""A file saved from a link clicked as an element, then a click on the page."""

PAGE = """<!doctype html><meta charset=utf-8><title>download_click</title>
<style>body{margin:0}#get{position:absolute;left:100px;top:100px;width:120px;height:40px;display:block}
#next{position:absolute;left:100px;top:300px;width:120px;height:40px}</style>
<a id=get download="notes.htm" href="__SELF__&step=2">file</a>
<button id=next>next</button>"""
POINTS = {"get": (160, 120), "next": (160, 320)}
HEAR = "click blur focus".split()
READ = ["document.hasFocus()", "document.visibilityState", "document.activeElement.id"]
STEPS = [("click", "get", 80), ("wait", 2000), ("mouseclick", "next", 80), ("wait", 500)]
MUST = ["click"]
TRIALS = 8
