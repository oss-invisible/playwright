"""A press on a button that goes away as it is pressed: what the page hears of the release."""

PAGE = """<!doctype html><meta charset=utf-8><title>leaving target</title>
<style>body{margin:0}#go{position:absolute;left:100px;top:100px;width:120px;height:40px}#under{position:absolute;left:60px;top:60px;width:300px;height:200px;z-index:-1}</style>
<button id=go>go</button><div id=under>under</div>
<script>go.addEventListener('pointerdown', () => { go.style.display = 'none'; });</script>"""
POINTS = {"go": (160, 120)}
HEAR = "pointerover mouseover pointerdown mousedown focus pointerup mouseup click".split()
READ = ["document.activeElement.tagName", "navigator.userActivation.hasBeenActive"]
STEPS = [("click", "go", 90)]
MUST = ["pointerdown"]
# the order here is a race in the retail Firefox too: with 8 the order only ours has stays on the edge of compare.py's chance
TRIALS = 24
