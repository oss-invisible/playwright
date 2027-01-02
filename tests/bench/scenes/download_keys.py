"""A file saved from a link, then a key, a click on the page and a key."""

PAGE = """<!doctype html><meta charset=utf-8><title>download_keys</title>
<style>body{margin:0}#get{position:absolute;left:100px;top:100px;width:120px;height:40px;display:block}
#next{position:absolute;left:100px;top:300px;width:120px;height:40px}</style>
<a id=get download="notes.htm" href="__SELF__&step=2">file</a>
<button id=next>next</button>"""
POINTS = {"get": (160, 120), "next": (160, 320)}
HEAR = "keydown keyup click blur focus".split()
READ = ["document.hasFocus()", "document.activeElement.id"]
STEPS = [("click", "get", 80), ("wait", 2000), ("down", "KeyA", "a"), ("wait", 80), ("up", "KeyA", "a"), ("wait", 500),
         ("click", "next", 80), ("wait", 500), ("down", "KeyA", "a"), ("wait", 80), ("up", "KeyA", "a"), ("wait", 300)]
MUST = ["click"]
TRIALS = 8
