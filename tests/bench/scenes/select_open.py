"""A drop-down list opened by a click held 20 ms and closed with Escape."""

PAGE = """<!doctype html><meta charset=utf-8><title>select</title>
<style>body{margin:0}#s{position:absolute;left:20px;top:20px;width:200px;height:30px}</style>
<select id=s><option>one<option>two<option>three<option>four<option>five<option>six</select>"""
POINTS = {"s": (120, 35)}
HEAR = "pointerdown mousedown focus focusin pointerup mouseup click keydown keyup input change blur".split()
READ = ["document.activeElement.id", "s.value", "s.matches(':open')", "navigator.userActivation.hasBeenActive"]
STEPS = [("mouseclick", "s", 20), ("wait", 400), ("down", "Escape", "Escape"), ("wait", 60), ("up", "Escape", "Escape")]
MUST = ["pointerdown", "mousedown"]
TRIALS = 12
BREAK = "select"
