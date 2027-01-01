"""A click on a button in a frame of another site."""

PAGE = """<!doctype html><meta charset=utf-8><title>frame</title>
<style>body{margin:0}iframe{position:absolute;left:100px;top:100px;width:300px;height:200px;border:0}</style>
<iframe src="__OTHER____SELF__&inner=1"></iframe>"""
INNER = """<!doctype html><meta charset=utf-8><title>inner</title>
<style>body{margin:0}#go{position:absolute;left:50px;top:50px;width:120px;height:40px}</style>
<button id=go>go</button>"""
POINTS = {"go": (210, 170)}
HEAR = "pointerover mouseover pointerdown mousedown focus pointerup mouseup click".split()
READ = ["document.activeElement.tagName", "navigator.userActivation.hasBeenActive", "document.hasFocus()"]
BEFORE = [("wait", 600)]
STEPS = [("frameclick", "go", 80)]
MUST = ["pointerdown", "mousedown", "pointerup", "mouseup", "click"]
TRIALS = 8
BREAK = "frames"
