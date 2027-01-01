"""A WebGL fragment shader that loops 100 times in mediump and writes what it counted."""

PAGE = """<!doctype html><meta charset=utf-8><title>paint_webgl</title>
<style>body{margin:0}#go{position:absolute;left:100px;top:100px;width:120px;height:40px}#c{position:absolute;left:300px;top:100px}</style>
<button id=go>go</button><canvas id=c width=200 height=60></canvas>
<script>
const sum = text => { let h = 0; for (let i = 0; i < text.length; i++) h = (h * 31 + text.charCodeAt(i)) | 0; return String(h >>> 0); };
var result = 'nothing';
try {
const gl = c.getContext('webgl');
if (!gl) throw new TypeError('no context');
const shader = (kind, source) => { const s = gl.createShader(kind); gl.shaderSource(s, source); gl.compileShader(s);
  if (!gl.getShaderParameter(s, gl.COMPILE_STATUS)) throw new SyntaxError('compile'); return s; };
const program = gl.createProgram();
gl.attachShader(program, shader(gl.VERTEX_SHADER, 'attribute vec2 p; void main() { gl_Position = vec4(p, 0.0, 1.0); }'));
gl.attachShader(program, shader(gl.FRAGMENT_SHADER, 'precision mediump float; uniform float one; void main() {'
  + ' float x = 1.0, n = 0.0; for (int i = 0; i < 100; i++) { x = x * 1.013 + one / 4096.0; n += one; }'
  + ' gl_FragColor = vec4(n / 255.0, fract(x), fract(x * 256.0), 1.0); }'));
gl.linkProgram(program); gl.useProgram(program);
gl.uniform1f(gl.getUniformLocation(program, 'one'), 1.0);
gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 3, -1, -1, 3]), gl.STATIC_DRAW);
const p = gl.getAttribLocation(program, 'p'); gl.enableVertexAttribArray(p); gl.vertexAttribPointer(p, 2, gl.FLOAT, false, 0, 0);
gl.drawArrays(gl.TRIANGLES, 0, 3);
const pixel = new Uint8Array(4); gl.readPixels(10, 10, 1, 1, gl.RGBA, gl.UNSIGNED_BYTE, pixel);
result = pixel.join(',');
} catch (e) { result = 'throws ' + e.name; }
</script>"""
POINTS = {"go": (160, 120)}
HEAR = ["click"]
READ = ["result"]
STEPS = [("click", "go", 60)]
MUST = ["click"]
TRIALS = 8
