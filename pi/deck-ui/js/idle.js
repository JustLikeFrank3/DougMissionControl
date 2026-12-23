/* idle.js - the resting state: a clock, the boot tiles, and three dots.

   The panel spends most of its life with nothing happening. Its previous
   default was the densest surface it has - a full wallboard - which meant
   maximum pixels at minimum relevance, on an OLED-adjacent panel, all night.
   This is the opposite bet: when nothing is happening, show almost nothing,
   and make the one glanceable fact (is anything on?) readable from across
   the room.

   Everything here rides the SSE frame the page already holds, but for
   WALL-E's line under the fleet: what it says (and whether a clean of
   Douglas's waits for a yes) is the owner's reading, which js/walle.js
   asks /api/walle for while this surface shows, never faster than every
   few seconds. */

import { $, wireHold, post } from './ui.js';
import { fmtClock } from './format.js';
import { walleIdleTile, walleIdlePoll } from './walle.js';

var idleTimer = null;

export function wireIdle(fireBoot) {
  // Same hold-to-arm as the DECK tiles, driving the same endpoint through the
  // same callback deck.js already uses - one implementation of "start a boot".
  [].forEach.call(document.querySelectorAll('.idletile'), function (t) {
    wireHold(t, function () { fireBoot(t.dataset.intent); });
  });
}

export function idlePoll(on) {
  if (on && !idleTimer) { idleTickClock(); idleTimer = setInterval(idleTickClock, 1000); }
  else if (!on && idleTimer) { clearInterval(idleTimer); idleTimer = null; }
  walleIdlePoll(on);
}

function idleTickClock() {
  $('idle-clock').textContent = fmtClock();   // no arg = now
  $('idle-date').textContent = new Date().toLocaleDateString(undefined,
    { weekday: 'long', day: 'numeric', month: 'long' });
}

/** Painted from the frame by deck.js's render loop, same as every surface. */
export function paintIdle(s) {
  var ws = (s && s.workstation) || {};
  var mini = (s && s.mini) || {};
  var mobile = (s && s.mobile) || {};
  var douglas = (s && s.douglas) || {};
  var voice = (s && s.voice) || {};
  var acq = (s && s.dougacq) || {}, archive = (s && s.dougsilentpartner) || {};
  var boot = (s && s.boot) || {};

  // The tiles lock during a boot exactly as DECK's do - one action at a time
  // is a property of the system, not of whichever surface asked.
  [].forEach.call(document.querySelectorAll('.idletile'), function (t) {
    t.disabled = !!boot.in_flight;
  });

  // Eight hosts, four by two. Green only when up, muted when off - "off" is
  // this screen's normal, not a warning.
  var rows = [
    ['workstation', ws.os === 'off' ? 'off' : (ws.os || 'unknown'),
     ws.os !== 'off' && !!ws.os],
    ['doug prime', 'up', true],                       // the Pi is drawing this
    ['minidoug', mini.up ? 'up' : 'off', !!mini.up],
    // A laptop that is out of the house reads the same as one that is
    // asleep on the desk: off, and that is all this panel can honestly say.
    ['dougmobile', mobile.up ? 'up' : 'off', !!mobile.up],
    // Douglas is meant to be up: say what the model is doing, not just "up".
    ['douglas', !douglas.up ? 'off'
      : (douglas.model || {}).state === 'running' ? 'up'
      : (douglas.model || {}).state === 'loading' ? 'loading' : 'no model',
     !!douglas.up],
    ['dougvoice', voice.up ? 'up' : 'off', !!voice.up],
    ['old man douglas', acq.up ? 'up' : 'off', !!acq.up],
    ['silent partner', archive.up ? 'up' : 'off', !!archive.up],
  ];
  var el = $('idle-fleet');
  el.innerHTML = '';
  rows.forEach(function (r) {
    var d = document.createElement('div');
    d.className = 'idle-host' + (r[2] ? ' up' : '');
    d.innerHTML = '<i></i><b></b><span></span>';
    d.querySelector('b').textContent = r[0];
    d.querySelector('span').textContent = r[1];
    el.appendChild(d);
  });
  // WALL-E: a line of its own across the grid, the same element every frame.
  var wl = walleIdleTile();
  if (wl) el.appendChild(wl);
}
