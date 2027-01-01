"""One letter in a field."""

PAGE = """<!doctype html><meta charset=utf-8><title>key_letter</title>
<style>body{margin:0}#t{position:absolute;left:100px;top:100px;width:200px;height:30px}</style>
<input id=t value="">"""
POINTS = {"t": (200, 115)}
HEAR = "keydown keypress beforeinput input keyup selectionchange select".split()
READ = ["t.value", "t.selectionStart + '-' + t.selectionEnd", "navigator.userActivation.hasBeenActive"]
BEFORE = [("click", "t", 60)]
STEPS = [("down", "KeyA", "a"), ("wait", 80), ("up", "KeyA", "a")]
MUST = ["keydown", "keyup"]
TRIALS = 8
BREAK = "keys"
