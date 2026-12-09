/* LiveFace.tsx — the robot between words, drawn on the phone.

   The same face the panel draws: live/demeanor.js decides where he looks,
   when he blinks, fidgets, gets bored or curious, and live/robotface.js's
   shader moves the portrait to match. Both are copies of the deck's files
   (pi/deck-ui/js), kept identical by a test; this file only does what the
   browser's avatar.js does around them: a clock, at most 30 frames a second,
   a frame drawn only when the pose has visibly moved, nothing at all while
   the app is in the background or his speaking frames are over it.

   If the phone cannot build the shader, onFail says so once and the face
   goes back to the loops. */

import { useEffect, useRef } from 'react';
import { AppState, StyleSheet } from 'react-native';
import { ExpoWebGLRenderingContext, GLView } from 'expo-gl';
import { Asset } from 'expo-asset';

// @ts-ignore: plain JavaScript shared with the panel
import { createDemeanor, poseDistance } from './live/demeanor';
// @ts-ignore: plain JavaScript shared with the panel
import { FRAG, VERT } from './live/robotface';

const FPS = 30;          // the most it draws a second
const STILL = 0.5;       // a pose closer than this to the last drawn one is not drawn
const PORTRAIT = require('../assets/douglas-robot.jpg');
const UNIFORMS = ['tex', 'size', 'gaze', 'vg', 'lid', 'brow', 'smile', 'jaw', 'head', 'ant', 'light', 'dim'];

type Props = { state: string; pending: boolean; muted: boolean; recorder: string; onFail: () => void };

type Drawer = { draw: (p: any) => void };

async function build(gl: ExpoWebGLRenderingContext): Promise<Drawer> {
  const shader = (type: number, text: string) => {
    const s = gl.createShader(type)!;
    gl.shaderSource(s, text);
    gl.compileShader(s);
    if (!gl.getShaderParameter(s, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(s) || 'shader');
    return s;
  };
  const prog = gl.createProgram()!;
  gl.attachShader(prog, shader(gl.VERTEX_SHADER, VERT));
  gl.attachShader(prog, shader(gl.FRAGMENT_SHADER, FRAG));
  gl.linkProgram(prog);
  if (!gl.getProgramParameter(prog, gl.LINK_STATUS)) throw new Error(gl.getProgramInfoLog(prog) || 'link');
  gl.useProgram(prog);
  const buf = gl.createBuffer();
  gl.bindBuffer(gl.ARRAY_BUFFER, buf);
  gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 1, -1, -1, 1, 1, 1]), gl.STATIC_DRAW);
  const loc = gl.getAttribLocation(prog, 'p');
  gl.enableVertexAttribArray(loc);
  gl.vertexAttribPointer(loc, 2, gl.FLOAT, false, 0, 0);
  const U: Record<string, WebGLUniformLocation | null> = {};
  for (const n of UNIFORMS) U[n] = gl.getUniformLocation(prog, n);

  const asset = Asset.fromModule(PORTRAIT);
  await asset.downloadAsync();
  const tex = gl.createTexture();
  gl.bindTexture(gl.TEXTURE_2D, tex);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
  // expo-gl decodes the picture to four bytes a pixel whatever it was: RGBA
  // here, or every row is read three quarters of a row along (the copies,
  // striped, the first build showed).
  gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, asset as any);
  gl.uniform1i(U.tex, 0);
  gl.uniform2f(U.size, asset.width || 768, asset.height || 750);
  gl.viewport(0, 0, gl.drawingBufferWidth, gl.drawingBufferHeight);

  return {
    draw(p: any) {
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
      gl.flush();
      gl.endFrameEXP();
    },
  };
}

export function LiveFace({ state, pending, muted, recorder, onFail }: Props) {
  const mood = useRef<any>(null);
  if (!mood.current) mood.current = createDemeanor({ now: performance.now() / 1000 });
  const drawer = useRef<Drawer | null>(null);
  const live = useRef({ state, raf: 0, last: 0, pose: null as any, awake: AppState.currentState === 'active' });

  // What he is told, as the panel tells him.
  useEffect(() => {
    live.current.state = state;
    mood.current.setContext({ state, pending, recorder, muted });
  }, [state, pending, recorder, muted]);

  useEffect(() => {
    const L = live.current;
    const tick = (ts: number) => {
      L.raf = 0;
      if (!L.awake) return;
      L.raf = requestAnimationFrame(tick);
      if (ts - L.last < 1000 / FPS - 3) return;
      L.last = ts;
      const p = mood.current.step(ts / 1000);
      if (!drawer.current || L.state === 'speaking') return;        // his speaking frames are over it
      if (L.pose && poseDistance(p, L.pose) < STILL) return;
      drawer.current.draw(p);
      L.pose = p;
    };
    const start = () => { if (!L.raf && L.awake) L.raf = requestAnimationFrame(tick); };
    const sub = AppState.addEventListener('change', (s) => {
      L.awake = s === 'active';
      if (L.awake) { L.pose = null; start(); }                      // redrawn on return
      else if (L.raf) { cancelAnimationFrame(L.raf); L.raf = 0; }
    });
    start();
    return () => { sub.remove(); if (L.raf) cancelAnimationFrame(L.raf); L.raf = 0; };
  }, []);

  return (
    <GLView
      style={st.gl}
      pointerEvents="none"
      onContextCreate={(gl) => {
        build(gl).then((d) => {
          drawer.current = d;
          live.current.pose = null;
          d.draw(mood.current.step(performance.now() / 1000));
        }, () => onFail());
      }}
    />
  );
}

/* The portrait is 768 × 750: drawn as the still is, contained and centred. */
const st = StyleSheet.create({
  gl: { position: 'absolute', left: 0, right: 0, top: '1.2%', aspectRatio: 768 / 750 },
});
