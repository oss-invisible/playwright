"""An accented letter on the French layout, which has a key for it."""

PAGE = """<!doctype html><meta charset=utf-8><title>key_accent</title>
<style>body{margin:0}#t{position:absolute;left:100px;top:100px;width:200px;height:30px}</style>
<input id=t value="">"""
POINTS = {"t": (200, 115)}
HEAR = "keydown keypress beforeinput input keyup selectionchange select".split()
READ = ["t.value", "t.selectionStart + '-' + t.selectionEnd", "navigator.userActivation.hasBeenActive"]
BEFORE = [("click", "t", 60)]
STEPS = [("down", "Digit2", "é"), ("wait", 80), ("up", "Digit2", "é")]
MUST = ["keydown", "keyup"]
TRIALS = 8
LAYOUT = "fr"
