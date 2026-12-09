/* robotface.js — the robot portrait, moved, on the screen's own graphics.

   The same moves avatar/douglas-avatar.py's Robot makes on the workstation
   (the eyes' glass shifted for gaze, the metal shutter for a blink, the
   brow and the mouth's corners lifted, the antennas swayed, the head turned
   about the neck, the eyes and the forehead plate lit), in the same places
   on the same picture, done as one pass of one small shader. What it is told
   to draw is a pose from demeanor.js; it decides nothing.

   One quad, one texture (the still already on screen), a few uniforms. A
   frame is drawn only when asked, and the caller asks only when the pose
   has moved. Where WebGL is missing or is lost, create() says so and the
   face keeps the loops it had. */

export var VERT = 'attribute vec2 p; varying vec2 v; void main(){ v = vec2(p.x*.5+.5, .5-p.y*.5); gl_Position = vec4(p,0.,1.); }';

/* Coordinates are fractions of the picture (x of its width, y of its height,
   y down), as the Python has them; `px` turns them into pixels where the
   Python works in pixels. Each move is undone in the reverse of the order
   the Python does it in, so a pixel here is the pixel there. */
export var FRAG = [
  'precision mediump float;',
  'varying vec2 v;',
  'uniform sampler2D tex;',
  'uniform vec2 size;',                 // the picture in pixels
  'uniform vec2 gaze; uniform float vg;',
  'uniform vec2 lid; uniform vec2 brow;',
  'uniform float smile; uniform float jaw;',
  'uniform vec4 head;',                 // tilt (rad), dx, dy, lean
  'uniform vec2 ant;',
  'uniform vec4 light;',                // glow, plate, flickL, flickR
  'uniform float dim;',
    'void main(){',
  '  vec2 q = v;',
  // head: about the neck, the body below it held
  '  vec2 c = vec2(.5, .78);',
  '  float neck = clamp((.883-q.y)/.107, 0., 1.);',
  '  float s = 1.+head.w, a = s*cos(head.x), b = s*sin(head.x);',
  '  vec2 pp = q*size - c*size - vec2(head.y, head.z)*size;',
  '  vec2 src = (vec2(a*pp.x - b*pp.y, b*pp.x + a*pp.y)/(a*a+b*b) + c*size)/size;',
  '  q = q + neck*(src - q);',
  // antennas: tips swayed, bases still
  '  if (q.y < .238) {',
  '    float t0 = clamp((q.x-.27)/.16, 0., 1.), t1 = clamp((q.x-.58)/.14, 0., 1.);',
  '    float yt = 1.-q.y/.238; yt *= yt;',
  '    if (q.x > .27 && q.x < .43) q.x -= ant.x*.013*pow(sin(3.14159*t0),2.)*yt;',
  '    else if (q.x > .58 && q.x < .72) q.x -= ant.y*.013*pow(sin(3.14159*t1),2.)*yt;',
  '  }',
  '  vec2 at = q;',                     // where the lights and shutters are measured
  // brows and the mouth's corners: lifted
  // A brow sits on its eye's ring (brow .37-.445, ring from .435), so it
  // goes up as one piece and the band from it to the iris (.425-.462) is
  // stretched: the ring's top widens with it, as a surprised eye does,
  // instead of being uncovered and copied. Even across the whole ring, so
  // nothing in the eye is sheared; faded out in the plain face either side.
  '  float by = smoothstep(.31, .37, q.y)*(1.-smoothstep(.425, .462, q.y));',
  '  vec2 bw = clamp(brow, -1.2, 1.2);',
  '  q.y += .016*bw.x*by*smoothstep(.245, .28, q.x)*(1.-smoothstep(.478, .505, q.x));',
  '  q.y += .016*bw.y*by*smoothstep(.51, .537, q.x)*(1.-smoothstep(.712, .745, q.x));',
  // The mouth's line bent: corners (.385 / .62, .65) up, the middle held.
  '  float mu = (q.x-.5)/.125, my = (q.y-.665)/.06;',
  '  q.y += .022*smile*mu*mu*(1.-smoothstep(1., 1.5, abs(mu)))*pow(max(0., 1.-my*my), 2.);',
  // gaze: the iris moved inside each round glass
  '  for (int i = 0; i < 2; i++) {',
  // The eyeballs themselves, measured on the portrait (the Python's .392 /
  // .605 are the irises, which look a little inward). The shift fades to
  // nothing well inside the ball, fast enough that no gaze asked of it
  // (|gaze| <= 1) reaches the bezel: the rim is never dragged in.
  '    float cx = i == 0 ? .381 : .616;',
  '    vec2 d = vec2((q.x-cx)/.060, (q.y-.495)/.062);',
  '    float glass = clamp((1.-length(d))/.55, 0., 1.);',
  '    float gx = gaze.x + (i == 0 ? -vg : vg);',
  '    q += vec2(-.022*gx, .017*gaze.y + .004*abs(gx))*glass;',
  '  }',
  // jaw: the plates parted along the smile seam
  '  if (jaw > .01 && q.x > .38 && q.x < .63 && q.y > .638 && q.y < .786) {',
  '    float u = clamp((q.x-.387)/.234, 0., 1.);',
  '    float seam = (.659-.007*u+.033*4.*u*(1.-u))*size.y;',
  '    float gap = .041*size.y*jaw*pow(max(0., sin(3.14159*u)), .85);',
  '    float y = q.y*size.y, dist = y-seam, bottom = .786*size.y;',
  '    float lower = clamp((bottom-y)/max(1., bottom-seam-gap), 0., 1.);',
  '    float sy = dist < 0. ? y : dist < gap ? seam : y-gap*lower;',
  '    q.y = sy/size.y;',
  '  }',
  '  vec3 col = texture2D(tex, clamp(q, vec2(0.), vec2(1.))).rgb;',
  '  if (jaw > .01 && at.x > .38 && at.x < .63 && at.y > .638 && at.y < .786) {',
  '    float u = clamp((at.x-.387)/.234, 0., 1.);',
  '    float seam = (.659-.007*u+.033*4.*u*(1.-u))*size.y;',
  '    float gap = .041*size.y*jaw*pow(max(0., sin(3.14159*u)), .85);',
  '    float dist = at.y*size.y-seam;',
  '    col *= 1.-.63*clamp(min(dist, gap-dist), 0., 1.);',
  '  }',
  // shutters, then the eyes' light
  '  for (int i = 0; i < 2; i++) {',
  '    float cx = i == 0 ? .381 : .616;',
  '    float l = i == 0 ? lid.x : lid.y;',
  '    vec2 d = vec2((at.x-cx)/.067, (at.y-.495)/.070);',
  '    if (l > .002 && abs(d.x) < 1. && abs(d.y) < 1.) {',
  '      float edge = clamp((1.-dot(d,d))*5., 0., 1.);',
  '      float cover = clamp((abs(d.y)-(1.-l)*.96)*12., 0., 1.)*edge;',
  '      vec3 metal = (vec3(58.,54.,50.) + 14.*(1.-abs(d.y)))/255.;',
  '      col = mix(col, metal, cover);',
  '    }',
  '    float g = light.x + (i == 0 ? light.z : light.w);',
  '    vec2 e = vec2((at.x-cx)/.068, (at.y-.495)/.071);',
  '    if (abs(e.x) < 1. && abs(e.y) < 1.) col *= 1.+g*pow(max(0., 1.-dot(e,e)), 2.);',
  '  }',
  '  vec2 f = vec2((at.x-.49)/.06, (at.y-.233)/.023);',
  '  if (abs(f.x) < 1. && abs(f.y) < 1.) col *= 1.+light.y*pow(max(0., 1.-dot(f,f)), 2.);',
  '  col *= 1.-.38*dim;',
  '  gl_FragColor = vec4(clamp(col, 0., 1.), 1.);',
  '}',
].join('\n');

/* canvas: where to draw; image: the still, loaded. Returns null where this
   screen cannot do it, which is never an error. */
export function createRobotFace(canvas, image, opts) {
  opts = opts || {};
  var gl;
  try {
    gl = canvas.getContext('webgl', { alpha: false, antialias: false, depth: false, stencil: false,
                                      preserveDrawingBuffer: false, powerPreference: 'low-power' });
  } catch (e) { gl = null; }
  if (!gl) return null;
  function shader(type, text) {
    var s = gl.createShader(type);
    gl.shaderSource(s, text);
    gl.compileShader(s);
    if (!gl.getShaderParameter(s, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(s) || 'shader');
    return s;
  }
  var prog, U = {}, tex, lost = false, ready = false;
  try {
    prog = gl.createProgram();
    gl.attachShader(prog, shader(gl.VERTEX_SHADER, VERT));
    gl.attachShader(prog, shader(gl.FRAGMENT_SHADER, FRAG));
    gl.linkProgram(prog);
    if (!gl.getProgramParameter(prog, gl.LINK_STATUS)) throw new Error(gl.getProgramInfoLog(prog) || 'link');
  } catch (e) {
    if (opts.log) opts.log('robotface: ' + e.message);
    return null;
  }
  gl.useProgram(prog);
  var buf = gl.createBuffer();
  gl.bindBuffer(gl.ARRAY_BUFFER, buf);
  gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 1, -1, -1, 1, 1, 1]), gl.STATIC_DRAW);
  var loc = gl.getAttribLocation(prog, 'p');
  gl.enableVertexAttribArray(loc);
  gl.vertexAttribPointer(loc, 2, gl.FLOAT, false, 0, 0);
  ['tex', 'size', 'gaze', 'vg', 'lid', 'brow', 'smile', 'jaw', 'head', 'ant', 'light', 'dim'].forEach(function (n) {
    U[n] = gl.getUniformLocation(prog, n);
  });
  canvas.addEventListener('webglcontextlost', function (e) { e.preventDefault(); lost = true; if (opts.onLost) opts.onLost(); });

  function upload() {
    if (!image || !image.naturalWidth) return false;
    tex = gl.createTexture();
    gl.bindTexture(gl.TEXTURE_2D, tex);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
    try {
      gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGB, gl.RGB, gl.UNSIGNED_BYTE, image);
    } catch (e) { return false; }                  // a picture this page may not read
    gl.uniform1i(U.tex, 0);
    gl.uniform2f(U.size, image.naturalWidth, image.naturalHeight);
    ready = true;
    return true;
  }

  /* The canvas is as many pixels as it is shown at, and no more than the
     picture has. */
  function fit() {
    if (!image || !image.naturalWidth) return;
    var shown = canvas.clientWidth || image.naturalWidth;
    var dpr = (typeof devicePixelRatio === 'number' && devicePixelRatio) || 1;
    var w = Math.min(image.naturalWidth, Math.round(shown * dpr * (opts.scale || 1)));
    var h = Math.round(w * image.naturalHeight / image.naturalWidth);
    if (canvas.width !== w || canvas.height !== h) { canvas.width = w; canvas.height = h; }
    gl.viewport(0, 0, canvas.width, canvas.height);
  }

  function draw(p) {
    if (lost) return false;
    if (!ready && !upload()) return false;
    fit();
    gl.uniform2f(U.gaze, p.gx, p.gy);
    gl.uniform1f(U.vg, p.vg || 0);
    gl.uniform2f(U.lid, p.lidL, p.lidR);
    gl.uniform2f(U.brow, p.browL, p.browR);
    gl.uniform1f(U.smile, p.smile);
    gl.uniform1f(U.jaw, p.jaw);
    gl.uniform4f(U.head, p.tilt * Math.PI / 180, p.dx, p.dy, p.lean);
    gl.uniform2f(U.ant, p.antL, p.antR);
    gl.uniform4f(U.light, p.glow, p.plate, p.flickL || 0, p.flickR || 0);
    gl.uniform1f(U.dim, p.dim);
    gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);
    return true;
  }

  return {
    draw: draw,
    /* A different picture: drawn from the next frame. */
    reload: function () { ready = false; },
    get lost() { return lost; },
    finish: function () { gl.finish(); },
  };
}
