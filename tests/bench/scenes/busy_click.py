"""A click on a button of a busy page (50 ms of work every 100 ms, a message posted before each piece of it), at a random
moment of the period. ``ran >= posted`` says whether the page ran the waiting message before it handled the event."""

PAGE = """<!doctype html><meta charset=utf-8><title>busy_click</title>
<style>body{margin:0}#go{position:absolute;left:100px;top:100px;width:120px;height:40px}</style>
<button id=go>go</button>
<script>
const channel = new MessageChannel();
var posted = 0, ran = 0;
channel.port1.onmessage = e => { ran = e.data; };
setInterval(() => {
  channel.port2.postMessage(++posted);
  const end = performance.now() + 50;
  while (performance.now() < end);
}, 100);
</script>"""
POINTS = {"go": (160, 120)}
HEAR = "pointerover mouseover pointermove mousemove pointerdown mousedown focus pointerup mouseup click".split()
READ = ["ran >= posted", "navigator.userActivation.hasBeenActive", "go.matches(':active')"]
STEPS = [("phase", 100), ("click", "go", 90)]
MUST = ["pointerdown", "mousedown", "pointerup", "mouseup", "click"]
TRIALS = 14
