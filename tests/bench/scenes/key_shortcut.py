"""Control and A: the text of the field is selected."""

PAGE = """<!doctype html><meta charset=utf-8><title>key_shortcut</title>
<style>body{margin:0}#t{position:absolute;left:100px;top:100px;width:200px;height:30px}</style>
<input id=t value="some words">"""
POINTS = {"t": (200, 115)}
HEAR = "keydown keypress beforeinput input keyup selectionchange select".split()
READ = ["t.value", "t.selectionStart + '-' + t.selectionEnd", "navigator.userActivation.hasBeenActive"]
BEFORE = [("click", "t", 60)]
STEPS = [("down", "ControlLeft", "Control"), ("wait", 60), ("down", "KeyA", "a"), ("wait", 80), ("up", "KeyA", "a"), ("wait", 40),
         ("up", "ControlLeft", "Control")]
MUST = ["keydown", "keyup"]
TRIALS = 8
