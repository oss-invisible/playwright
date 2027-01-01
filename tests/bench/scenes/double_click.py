"""A double click on a button: down, up, down, up with the same hold, as a hand does it and as ``page.dblclick`` does it."""

PAGE = """<!doctype html><meta charset=utf-8><title>double click</title>
<style>body{margin:0}#go{position:absolute;left:100px;top:100px;width:120px;height:40px}</style>
<button id=go>go</button>"""
POINTS = {"go": (160, 120)}
HEAR = "pointerover mouseover pointermove mousemove pointerdown mousedown selectstart focus pointerup mouseup click dblclick".split()
READ = ["document.activeElement.id", "navigator.userActivation.hasBeenActive", "go.matches(':active')"]
STEPS = [("dblclick", "go", 60)]
MUST = ["pointerdown", "mousedown", "pointerup", "mouseup", "click", "dblclick"]
TRIALS = 10
BREAK = "clicks"
