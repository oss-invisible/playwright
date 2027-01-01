"""What a 2D canvas paints: a gradient, a rounded shape, a curve and text."""

PAGE = """<!doctype html><meta charset=utf-8><title>paint_canvas</title>
<style>body{margin:0}#go{position:absolute;left:100px;top:100px;width:120px;height:40px}#c{position:absolute;left:300px;top:100px}</style>
<button id=go>go</button><canvas id=c width=200 height=60></canvas>
<script>
// numbers and not a print of the picture: the retail browser draws a few pixels differently at every launch
var wide = 0, red = 0, green = 0, blue = 0;
try {
const g = c.getContext('2d');
const ramp = g.createLinearGradient(0, 0, 200, 60); ramp.addColorStop(0, '#f60'); ramp.addColorStop(1, '#06f');
g.fillStyle = ramp; g.fillRect(0, 0, 200, 60);
g.beginPath(); g.arc(40, 30, 21.5, 0, 5.1); g.fillStyle = 'rgba(10,200,90,0.6)'; g.fill();
g.beginPath(); g.moveTo(5, 55); g.bezierCurveTo(60, 2, 130, 62, 197, 7); g.lineWidth = 1.7; g.strokeStyle = '#222'; g.stroke();
const text = 'Fjord waltz, 0.5 @ ä';
g.fillStyle = '#fff'; g.font = '17px serif'; g.fillText(text, 58.3, 24.7);
wide = g.measureText(text).width;
const dots = g.getImageData(0, 0, 200, 60).data;
for (let i = 0; i < dots.length; i += 4) { red += dots[i]; green += dots[i + 1]; blue += dots[i + 2]; }
[red, green, blue] = [red, green, blue].map(sum => Math.round(sum / (dots.length / 4)));
} catch (e) { wide = 'throws ' + e.name; }
</script>"""
POINTS = {"go": (160, 120)}
HEAR = ["pointerdown", "click"]
READ = ["wide", "red", "green", "blue"]
STEPS = [("click", "go", 60)]
MUST = ["click"]
TRIALS = 8
BREAK = "paint"
