"""The long busy page clicked by the mouse of the client, which aims at no element, held 94 ms."""

PAGE = """<!doctype html><meta charset=utf-8><title>busy_mouse_long</title>
<style>body{margin:0}#go{position:absolute;left:100px;top:100px;width:120px;height:40px}</style>
<button id=go>go</button>
<script>
const channel = new MessageChannel();
var posted = 0, ran = 0;
channel.port1.onmessage = e => { ran = e.data; };
setInterval(() => {
  channel.port2.postMessage(++posted);
  const end = performance.now() + 200;
  while (performance.now() < end);
}, 400);
</script>"""
POINTS = {"go": (160, 120)}
HEAR = "pointerover mouseover pointermove mousemove pointerdown mousedown focus pointerup mouseup click".split()
READ = ["ran >= posted", "navigator.userActivation.hasBeenActive", "go.matches(':active')"]
STEPS = [("phase", 400), ("mouseclick", "go", 94)]
MUST = ["pointerdown", "mousedown", "pointerup", "mouseup", "click"]
TRIALS = 14
