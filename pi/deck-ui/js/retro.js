/* retro.js — Retro Lab, for the owner's screens.

   One view for the phone page and the panel, like memory.js and notices.js.
   Retro Lab is the archive of old drives, floppies and cartridges that
   douglas-retro keeps on Douglas: each read once into an image that is
   never changed afterwards. Four things to look at:

     OVERVIEW   how full the archive is, what Retro Lab can do right now and
                what it cannot, and why (a program missing, hardware not
                connected, a part not built yet: three different things)
     HARDWARE   the drives connected to Douglas, and imaging one
     ARCHIVE    what is waiting in the incoming directory, uploading an
                image, and the images that are kept
     JOBS       what is running, waiting and over

   Nothing here remembers anything: every line is what the service said, and
   what could not be read is said so, never shown as empty.

   Imaging a drive only reads it, so it takes a tap. Removing a master and
   keeping an acquisition that has holes in it cannot be taken back, so each
   takes a hold, like everything else on this deck that cannot. Douglas can
   do neither: both go through a door he has no key to. */

import { wireHold } from './ui.js';
import { fmtAgo } from './format.js';

var ROUTE = '/api/douglas/retro';
var TABS = [['overview', 'OVERVIEW'], ['hardware', 'HARDWARE'], ['archive', 'ARCHIVE'], ['games', 'GAMES'],
            ['machines', 'MACHINES'], ['jobs', 'JOBS']];
var NAMED_KEYS = ['enter', 'esc', 'tab', 'up', 'down', 'left', 'right', 'backspace', 'f1', 'ctrl+alt+delete'];
var PIECE = 512 * 1024;                  // of an upload: well inside what the relays carry
var VERB = { import: 'bringing in', acquire: 'imaging', verify: 'checking', recover: 'recovering the files of',
             cartridge: 'reading the cartridge in',
             backup: 'backing up', check_backup: 'checking', export: 'exporting', convert: 'converting the documents of',
             bundle: 'putting together' };
var PROOF = { synthetic: 'tested on images the tests make', reference: 'tested on volumes other programs made',
              checked: 'tested on a volume Apple\u2019s fsck passes, against The Sleuth Kit',
              partly: 'tested with LibreOffice on Word and RTF; no Macintosh word processor\u2019s file yet',
              booted: 'run with the real QEMU on a test boot disk; no old system started in it yet',
              untried: 'the emulator starts; no Macintosh system has been booted in it',
              started: 'run in the real FS-UAE as far as its built-in Kickstart\u2019s Workbench screen',
              osx: 'tested on a volume made here that Apple\u2019s fsck passes; no volume a Macintosh wrote yet',
              played: 'played in the real RetroArch on a game the test makes; no cartridge from the shelf yet',
              realtool: 'run with the real programs on files those programs made',
              simulated: 'tested against a stand-in, not real hardware', physical: 'verified on real hardware' };
var CELL = { ready: 'yes', not_built: 'not built', na: 'n/a' };
var STATE = { queued: 'WAITING', running: 'RUNNING', done: 'DONE', partial: 'NOT WHOLE', failed: 'FAILED',
              cancelled: 'STOPPED' };
var STATE_CLS = { running: '', queued: '', done: 'over', partial: 'warn', failed: 'bad', cancelled: 'over' };
var CAP_HEAD = { ready: 'WORKING', no_software: 'A PROGRAM IS MISSING', no_hardware: 'NOTHING CONNECTED',
                 no_permission: 'NOT ALLOWED', no_setting: 'A SETTING IS MISSING', not_built: 'NOT BUILT YET' };
var CAP_ORDER = ['ready', 'no_software', 'no_hardware', 'no_permission', 'no_setting', 'not_built'];

function el(tag, cls, text) {
  var e = document.createElement(tag);
  if (cls) e.className = cls;
  if (text != null) e.textContent = text;
  return e;
}

/** A number of bytes as a person says it. "—" for one that is not known. */
export function fmtBytes(n) {
  if (n == null || isNaN(n)) return '—';
  var units = [['TB', 1099511627776], ['GB', 1073741824], ['MB', 1048576], ['KB', 1024]];
  for (var i = 0; i < units.length; i++) {
    if (n >= units[i][1]) {
      var v = n / units[i][1];
      return (v >= 100 ? v.toFixed(0) : v.toFixed(1)) + ' ' + units[i][0];
    }
  }
  return Math.round(n) + ' B';
}

/** How long, in the few characters a row has. */
export function fmtSpan(s) {
  if (s == null || isNaN(s) || s < 0) return '';
  if (s < 90) return Math.round(s) + ' s';
  if (s < 5400) return Math.round(s / 60) + ' min';
  return (s / 3600).toFixed(1) + ' h';
}

/** How far a job is, 0 to 100, or null where it does not say. */
export function jobPct(j) {
  var p = (j && j.progress) || {};
  if (j && j.state === 'done') return 100;
  return p.total > 0 && p.done != null ? Math.max(0, Math.min(100, Math.floor(100 * p.done / p.total))) : null;
}

/** One line under a job's name: where it is, how fast, what could not be read. */
export function jobLine(j, now) {
  var p = j.progress || {}, parts = [];
  if (j.state === 'running') {
    if (p.phase) parts.push(p.phase);
    if (p.total > 0 && p.done != null) parts.push(fmtBytes(p.done) + ' of ' + fmtBytes(p.total));
    if (p.rate > 0) parts.push(fmtBytes(p.rate) + '/s');
    if (p.eta > 0) parts.push(fmtSpan(p.eta) + ' to go');
    if (p.bad > 0) parts.push(fmtBytes(p.bad) + ' unreadable in ' + (p.areas || 1) + (p.areas === 1 ? ' place' : ' places'));
  } else if (j.state === 'queued') {
    parts.push('waiting its turn');
  } else {
    if (j.state === 'failed' && j.error) parts.push(j.error);
    if (j.state === 'partial' && j.result && j.result.gone) {
      parts.push('the drive went away after ' + fmtBytes(j.result.rescued || 0) +
                 ': connect it again and try again');
    }
    if (j.state === 'partial' && j.result && j.result.bad) {
      parts.push(fmtBytes(j.result.bad) + ' could not be read: the drive is failing there');
    }
    if (j.state === 'partial' && j.result && j.result.untried > 0) {
      parts.push(fmtBytes(j.result.untried) + ' not tried yet');
    }
    if (j.state === 'done' && j.image) parts.push('image ' + j.image);
    if (j.state === 'done' && j.result && j.result.duplicate) parts.push('the archive already had it');
    if (j.result && j.result.verified === false) parts.push('the drive did not read the same twice');
    if (j.ended) parts.push(fmtAgo(j.ended, now) + ' ago');
  }
  return parts.join(' · ');
}

/** What can be done with a job, by its state: [op, words, how]. A hold for
    what cannot be taken back. */
export function jobActions(j) {
  if (j.state === 'running' || j.state === 'queued') return [['cancel', 'STOP', 'tap']];
  if (j.state === 'partial') return [['retry', 'TRY AGAIN', 'tap'], ['keep', 'HOLD TO KEEP', 'hold']];
  if (j.state === 'failed' || j.state === 'cancelled') return [['retry', 'TRY AGAIN', 'tap']];
  return [];
}

/** An image, in one line under its name. */
export function imageLine(i, now) {
  var parts = [fmtBytes(i.size), i.kind];
  if (i.machine) parts.push(i.machine);
  if (i.summary) parts.push(i.summary);
  if (!i.complete) parts.push(fmtBytes(i.bad_bytes) + ' unread');
  parts.push(i.sound === false ? 'NO LONGER MATCHES ITS CHECKSUM'
    : i.verified ? 'checked ' + fmtAgo(i.verified, now) + ' ago' : 'not checked yet');
  return parts.join(' · ');
}

/** A drive, in one line under its name. */
export function deviceLine(d) {
  var parts = [fmtBytes(d.size)];
  if (d.interface) parts.push(d.interface.toUpperCase());
  if (d.serial) parts.push('serial ' + d.serial);
  if (d.type === 'rom') parts.push('optical');
  if (d.parts && d.parts.length) parts.push(d.parts.length + (d.parts.length === 1 ? ' partition' : ' partitions'));
  parts.push(d.system ? 'the system’s own disk' : d.can_image ? 'can be imaged' : 'cannot be imaged: ' + d.why_not);
  return parts.join(' · ');
}

/** What Retro Lab can do, in the order it is read: what works, what is
    missing now and why, what is not built. [[heading, [capability...]]...] */
export function capGroups(caps) {
  var out = [];
  CAP_ORDER.forEach(function (state) {
    var rows = (caps || []).filter(function (c) { return c.state === state; });
    if (rows.length) out.push([CAP_HEAD[state], rows]);
  });
  return out;
}

/** A file that was found, in one line under its name: what it is, when, and
    where it came from. */
export function hitLine(h, now) {
  var parts = [h.type || 'no type', fmtBytes(h.size)];
  if (h.modified) parts.push('last changed ' + new Date(h.modified * 1000).toISOString().slice(0, 10));
  parts.push(h.path);
  parts.push('on ' + h.label + (h.machine ? ' (' + h.machine + ')' : ''));
  if (h.state === 'damaged') parts.push('DAMAGED');
  if (h.words === 'salvaged') parts.push('words salvaged, not converted');
  if (h.converted) parts.push('converted to PDF');
  if (h.words === 'read') parts.push('words read off the picture');
  if (h.media) parts.push('converted to ' + (h.media.split('.').pop() || '').toUpperCase());
  return parts.join(' · ');
}

/** How far a working part has been proven. Never more than was shown. */
export function proofWord(p) { return PROOF[p] || ''; }

/** One filesystem of the compatibility table, in a line: identified,
    recovered, metadata kept, encrypted volumes opened. */
export function matrixLine(r) {
  return 'identified ' + CELL[r.identify] + ' · files ' + CELL[r.extract] + ' · metadata ' + CELL[r.metadata] +
    ' · encrypted ' + CELL[r.encrypted] + (r.encrypted === 'not_built' ? ' (' + r.encrypted_how + ')' : '');
}

/** For the card's pill: what is running, or how much is kept. "—" for
    "could not be read", which is not "empty". */
/** A game, in one line under its title. */
export function gameLine(g, now) {
  var parts = [g.platform];
  if (g.region) parts.push(g.region);
  if (g.revision) parts.push('revision ' + g.revision);
  parts.push(fmtBytes(g.size));
  parts.push(g.known ? 'a known good copy' : 'not in any catalogue brought in');
  if (g.saves) parts.push(g.saves + (g.saves === 1 ? ' save' : ' saves'));
  if (g.last_played) parts.push('played ' + fmtAgo(g.last_played, now) + ' ago');
  return parts.join(' · ');
}

/** The games, a console at a time: [[console, [game...]]...], consoles by name. */
export function byConsole(games) {
  var by = {};
  (games || []).forEach(function (g) { (by[g.platform] = by[g.platform] || []).push(g); });
  return Object.keys(by).sort().map(function (k) { return [k, by[k]]; });
}

/* ── a running machine, live: what the keyboard, a controller and the sound are made into ── */

var KEY_NAMES = { Enter: 'enter', Escape: 'esc', Tab: 'tab', ' ': 'space', Backspace: 'backspace', Delete: 'delete',
                  ArrowUp: 'up', ArrowDown: 'down', ArrowLeft: 'left', ArrowRight: 'right', Home: 'home', End: 'end',
                  PageUp: 'pageup', PageDown: 'pagedown', Control: 'ctrl', Alt: 'alt', Shift: 'shift', Meta: 'cmd' };
var KEY_MARKS = '-=[];\'`\\,./';
/** The service's name for the key of a keyboard event, or '' for one it has none for. */
export function keyName(e) {
  var k = (e && e.key) || '';
  if (KEY_NAMES[k]) {
    if (e.code === 'ControlRight') return 'rctrl';
    if (e.code === 'AltRight') return 'ralt';
    if (e.code === 'ShiftRight') return 'rshift';
    return KEY_NAMES[k];
  }
  if (/^F([1-9]|1[0-2])$/.test(k)) return k.toLowerCase();
  if (e && /^Key[A-Z]$/.test(e.code || '')) return e.code.slice(3).toLowerCase();   // the key, whatever Shift makes of it
  if (e && /^Digit[0-9]$/.test(e.code || '')) return e.code.slice(5);
  if (k.length === 1 && /[a-z0-9]/i.test(k)) return k.toLowerCase();
  return k.length === 1 && KEY_MARKS.indexOf(k) >= 0 ? k : '';
}

// A controller's buttons, by the numbers the browser's "standard" layout gives them.
var PAD_BUTTONS = { 0: 'b', 1: 'a', 2: 'y', 3: 'x', 4: 'l', 5: 'r', 8: 'select', 9: 'start',
                    12: 'up', 13: 'down', 14: 'left', 15: 'right' };
/** Which of a controller's buttons are down, as the service names them: the stick counts as the cross. */
export function padButtons(gp) {
  var down = {};
  if (!gp) return [];
  (gp.buttons || []).forEach(function (b, i) {
    if (PAD_BUTTONS[i] && (b === 1 || (b && (b.pressed || b.value > 0.5)))) down[PAD_BUTTONS[i]] = true;
  });
  var ax = gp.axes || [];
  if (ax[0] < -0.5) down.left = true;
  if (ax[0] > 0.5) down.right = true;
  if (ax[1] < -0.5) down.up = true;
  if (ax[1] > 0.5) down.down = true;
  return Object.keys(down).sort();
}

/** What changed between two looks at a controller: [name, down], the ones let go first. */
export function padChanges(before, now) {
  var out = [];
  (before || []).forEach(function (b) { if ((now || []).indexOf(b) < 0) out.push([b, false]); });
  (now || []).forEach(function (b) { if ((before || []).indexOf(b) < 0) out.push([b, true]); });
  return out;
}

/** Samples as they come (16 bits, low byte first) made into what a browser plays. A piece
    may end half way through a sample: that byte is `carry`, and begins the next. */
export function pcmFloats(bytes, carry) {
  var all = bytes;
  if (carry && carry.length) {
    all = new Uint8Array(carry.length + bytes.length);
    all.set(carry, 0);
    all.set(bytes, carry.length);
  }
  var n = all.length >> 1, out = new Float32Array(n);
  for (var i = 0; i < n; i++) {
    var v = all[2 * i] | (all[2 * i + 1] << 8);
    out[i] = (v >= 32768 ? v - 65536 : v) / 32768;
  }
  return { floats: out, carry: all.length & 1 ? all.slice(all.length - 1) : null };
}

/** The measuring of Douglas's own model, in a few words: whether it is going on, and how far. */
export function evalTitle(ev) {
  if (!ev || !ev.installed) return 'Not set up on Douglas';
  if (ev.running) return 'Being measured now' + (ev.of > 0 ? ' · ' + ev.done + ' of ' + ev.of : '');
  if (ev.waiting) return 'Asked for: about to start';
  return ev.when ? 'Measured ' + ev.when : 'Not measured yet';
}

/** And what it came to, in a line: how often the router and the model by itself were right. */
export function evalLine(ev) {
  if (!ev || !ev.installed) return 'sudo ./douglas/retro-setup.sh on Douglas sets it up';
  if (ev.running) return ev.part || 'starting';
  var p = ev.parts || {}, out = [];
  if (p.router && p.router.of) out.push('the router right ' + p.router.right + ' of ' + p.router.of);
  if (p.tools && p.tools.of) out.push('by himself ' + p.tools.right + ' of ' + p.tools.of);
  if (p.live && p.live.of) out.push(p.live.answered + ' of ' + p.live.of + ' lookups answered');
  if (ev.stopped) out.push('stopped before it was through');
  return out.join(' · ') || 'how his own model does with Retro Lab, and whether to switch its router on';
}

/** A machine reading a drive elsewhere, in a line: what it has connected, or how far it has got. */
export function stationLine(s, idle) {
  if (idle) return (s.drives || '') + ' · read there with tools/retro-acquire.py, and sent here';
  var out = s.what || 'a drive';
  if (s.total > 0 && s.phase !== 'done') out += ' · ' + fmtBytes(s.done) + ' of ' + fmtBytes(s.total);
  if (s.bad > 0) out += ' · ' + fmtBytes(s.bad) + ' could not be read';
  return out;
}

/** What a running machine has used, and what it has been lent, in a few words. */
export function machineUse(m) {
  var u = (m && m.used) || {}, out = '';
  if (u.cpu_s !== undefined && u.mb !== undefined) out += ' · ' + u.cpu_s + ' s of the processor, ' + u.mb + ' MB held';
  if (m && m.lent) out += ' · lent the files of image ' + m.lent;
  return out;
}

/** A FileVault recovery key is six groups of four letters and digits; anything else is a password. */
export function looksLikeRecoveryKey(text) {
  return /^[A-Z0-9]{4}(-[A-Z0-9]{4}){5}$/.test(String(text || '').trim());
}

/** Where on a machine's screen a touch on its picture lands: the picture's
    own pixels, whatever size it is shown at. Null for a touch off it. */
export function screenPoint(x, y, shownW, shownH, w, h) {
  if (!(shownW > 0) || !(shownH > 0) || !(w > 0) || !(h > 0)) return null;
  var px = Math.floor(x * w / shownW), py = Math.floor(y * h / shownH);
  return px < 0 || py < 0 || px >= w || py >= h ? null : { x: px, y: py };
}

export function summary(storage, jobs) {
  if (!storage || !storage.ok) return { text: storage && storage.absent ? 'NOT INSTALLED' : '—', cls: '' };
  var s = storage.storage || {}, js = (jobs && jobs.jobs) || [];
  var live = js.filter(function (j) { return j.state === 'running' || j.state === 'queued'; }).length;
  var waits = js.filter(function (j) { return j.state === 'partial'; }).length;
  if (s.unsound) return { text: s.unsound + ' DAMAGED', cls: 'bad' };
  if (waits) return { text: waits + ' WAITING FOR YOU', cls: 'busy' };
  if (live) return { text: live + ' RUNNING', cls: 'busy' };
  if (s.low) return { text: 'NEARLY FULL', cls: 'busy' };
  return { text: (s.images || 0) + (s.images === 1 ? ' IMAGE' : ' IMAGES'), cls: 'ok' };
}

/** A piece of a file as base64, without holding more than the piece. */
function pieceOf(file, at) {
  return file.slice(at, at + PIECE).arrayBuffer().then(function (buf) {
    var bytes = new Uint8Array(buf), s = '';
    for (var i = 0; i < bytes.length; i += 0x8000) {
      s += String.fromCharCode.apply(null, bytes.subarray(i, i + 0x8000));
    }
    return btoa(s);
  });
}

/**
 * Retro Lab, in `host`.
 *   opts.get(path)        -> Promise of deck-api's JSON, or null for no answer
 *   opts.post(path, body) -> the same
 *   opts.count            an element that says how it stands, in a few words
 *   opts.countClass       its class, where it is not a pill
 *   opts.upload           false: no file to choose on this screen (the panel)
 * Returns { refresh(), glance() }: look again at the tab that is up; or only
 * at how it stands, for a card that is closed.
 */
export function retroView(host, opts) {
  var stream = opts.href || opts.stream;      // how this screen reaches a picture that keeps coming, if it can
  var st = { evaluation: null, lend: 0, live: null, games: null, readers: null, game: 0, gameDetail: null, emus: null, shot: null, shotFor: '',
             tab: 'overview', storage: null, caps: null, devices: null, images: null, incoming: null,
             jobs: null, history: null, open: 0, detail: null, sending: null, matrix: null, q: '', hits: null,
             file: 0, fileDetail: null };
  var tabs = el('div', 'mem-states'), body = el('div', 'ntc-list rl-body'), note = el('div', 'mem-note');
  host.classList.add('rlv');
  host.innerHTML = '';
  [tabs, body, note].forEach(function (e) { host.appendChild(e); });
  note.setAttribute('role', 'status');

  function say(text, bad) {
    note.textContent = text || '';
    note.classList.toggle('bad', !!bad);
    st.saidAt = text ? Date.now() : 0;
  }

  function chip(text, on, fire) {
    var b = el('button', 'mem-chip' + (on ? ' on' : ''), text);
    b.type = 'button';
    b.addEventListener('click', fire);
    return b;
  }

  function act(words, cls, how, fire) {
    var b = el('button', cls || '');
    b.type = 'button';
    b.appendChild(el('span', '', words));
    if (how === 'hold') {
      b.appendChild(el('i', 'hold'));
      wireHold(b, fire);
    } else {
      b.addEventListener('click', fire);
    }
    return b;
  }

  /** Ask for a change, say what came of it, and look again. */
  function change(ask, then) {
    say('…');
    return opts.post(ROUTE, ask).then(function (r) {
      if (!r || !r.ok) say((r && r.text) || 'node1 did not answer', true);
      else say(r.text || '');
      if (then) then(r);
      return refresh(true);
    });
  }

  function row(cls, top, strong, text, meta) {
    var r = el('div', 'ntc ' + (cls || ''));
    if (strong) {
      var head = el('div', 'ntc-top');
      head.appendChild(el('b', 'ntc-s', strong));
      r.appendChild(head);
    }
    r.appendChild(el('div', 'ntc-t', top));
    if (text) r.appendChild(el('div', 'ntc-m rl-pre', text));
    if (meta) r.appendChild(el('div', 'ntc-m', meta));
    return r;
  }

  function heading(text) { body.appendChild(el('div', 'rl-h', text)); }

  /** What could not be read, said: never an empty list in its place. */
  function unread(got, what) {
    if (got && got.ok) return false;
    body.appendChild(el('div', 'mem-empty', (got && got.text) || 'node1 did not answer' + (what ? ' (' + what + ')' : '')));
    return true;
  }

  function paintOverview() {
    if (unread(st.storage)) return;
    var s = st.storage.storage || {};
    var used = s.total ? Math.round(100 * (s.total - s.free) / s.total) : null;
    heading('THE ARCHIVE');
    var r = row(s.unsound ? 'bad' : s.low ? 'warn' : '', (s.images || 0) + (s.images === 1 ? ' image' : ' images') +
      ' · ' + fmtBytes(s.held), null, st.storage.text,
      'room for ' + fmtBytes(s.left) + ' more' + (used != null ? ' · its disk is ' + used + '% full' : ''));
    if (used != null) {
      var bar = el('div', 'rl-bar' + (s.low ? ' warn' : ''));
      bar.appendChild(el('i'));
      bar.firstChild.style.width = used + '%';
      r.appendChild(bar);
    }
    body.appendChild(r);
    var acts = el('div', 'mem-acts');
    acts.appendChild(act('CHECK THE ARCHIVE', '', 'tap', function () { change({ op: 'verify' }); }));
    acts.appendChild(act('BACK IT UP', '', 'tap', function () { change({ op: 'backup' }); }));
    acts.appendChild(act('CHECK THE BACKUP', '', 'tap', function () { change({ op: 'check_backup' }); }));
    body.appendChild(acts);
    if (st.evaluation && st.evaluation.evaluation) {       // how his own model does with it, measured
      var ev = st.evaluation.evaluation;
      heading('DOUGLAS, MEASURED');
      var er = row(ev.running || ev.waiting ? '' : ev.verdict && ev.verdict.indexOf('RETRO_ROUTE=on') === 0 ? '' : 'over',
        evalTitle(ev), null, null, evalLine(ev));
      if (ev.running && ev.of > 0) {
        var eb = el('div', 'rl-bar');
        eb.appendChild(el('i'));
        eb.firstChild.style.width = Math.min(100, Math.round(100 * ev.done / ev.of)) + '%';
        er.appendChild(eb);
      }
      if (ev.verdict) er.appendChild(el('div', 'ntc-m', ev.verdict));
      if (ev.installed && !ev.running && !ev.waiting) {
        var ea = el('div', 'mem-acts');
        ea.appendChild(act('HOLD TO MEASURE DOUGLAS', '', 'hold', function () { change({ op: 'evaluate' }); }));
        er.appendChild(ea);
        er.appendChild(el('div', 'ntc-m', 'Some minutes of questions put to his own model. Nothing is changed. He answers slowly meanwhile.'));
      }
      body.appendChild(er);
    }
    if (st.caps && st.caps.ok) {
      capGroups(st.caps.capabilities).forEach(function (g) {
        heading(g[0]);
        g[1].forEach(function (c) {
          body.appendChild(row(c.state === 'ready' ? '' : c.state === 'not_built' ? 'over' : 'warn', c.what, null, null,
            c.state === 'ready' ? proofWord(c.proof) : c.why + (c.installed && c.installed.length
              ? ' · already installed: ' + c.installed.join(', ') : '')));
        });
      });
    }
    if (st.matrix && st.matrix.ok) {
      heading('FILESYSTEMS');
      st.matrix.matrix.forEach(function (m) {
        body.appendChild(row(m.extract === 'ready' ? '' : 'over', m.fs, null, null,
          matrixLine(m) + ' · ' + proofWord(m.proof)));
      });
    }
    if (st.history && st.history.ok && (st.history.events || []).length) {
      heading('LATELY');
      var now = Date.now() / 1000;
      st.history.events.slice(0, 8).forEach(function (e) {
        body.appendChild(row(e.ok ? 'over' : 'bad', e.what, null, null,
          fmtAgo(e.ts, now) + ' ago' + (e.ok ? '' : ' · failed' + (e.detail ? ': ' + e.detail : ''))));
      });
    }
  }

  /** The machines reading a drive elsewhere, as they last said: under JOBS what they are doing, under HARDWARE what they have. */
  function paintStations(list, idle) {
    var ss = (list || []).filter(function (s) { return idle ? s.drives : s.phase !== 'idle'; });
    if (!ss.length) return;
    heading(idle ? 'CONNECTED TO OTHER MACHINES' : 'ON OTHER MACHINES');
    ss.forEach(function (s) {
      var r = row(s.phase === 'failed' ? 'bad' : '', s.name, idle ? 'TO BE READ THERE' : s.phase.toUpperCase(), null, stationLine(s, idle));
      if (!idle && s.phase !== 'done' && s.total > 0) {
        var bar = el('div', 'rl-bar'), fill = el('span');
        fill.style.width = Math.min(100, Math.round(100 * s.done / s.total)) + '%';
        bar.appendChild(fill);
        r.appendChild(bar);
      }
      body.appendChild(r);
    });
  }

  function paintHardware() {
    if (unread(st.devices)) return;
    paintStations(st.devices.stations, true);
    var ds = st.devices.devices || [];
    var others = ds.filter(function (d) { return !d.system; });
    if (!others.length) {
      body.appendChild(el('div', 'mem-empty', 'No drive is connected to Douglas besides his own. Connect one by ' +
        'USB, or through an IDE, SATA or SCSI adapter, and it appears here.'));
    }
    ds.forEach(function (d) {
      var name = [d.vendor, d.model].filter(Boolean).join(' ') || 'a drive that gives no name';
      var r = row(d.system ? 'over' : d.can_image ? '' : 'warn', name, d.name.toUpperCase(), null, deviceLine(d));
      if (d.can_image) {
        var acts = el('div', 'mem-acts');
        acts.appendChild(act('IMAGE THIS DRIVE', 'go', 'tap', function () {
          change({ op: 'acquire', name: d.name }, function (a) { if (a && a.ok) st.tab = 'jobs'; });
        }));
        r.appendChild(acts);
        r.appendChild(el('div', 'ntc-m', 'The drive is only read. The image goes into the archive; it can be ' +
          'stopped and gone on with.'));
      }
      body.appendChild(r);
    });
  }

  function send(file) {
    var up = { name: file.name, size: file.size, id: '', at: 0, tries: 0 };
    st.sending = up;
    function fail(text) { st.sending = null; say(text, true); paint(); }
    function step() {
      if (up.at >= up.size) {
        return opts.post(ROUTE, { op: 'upload_end', id: up.id }).then(function (r) {
          st.sending = null;
          if (!r || !r.ok) return fail((r && r.text) || 'node1 did not answer');
          say(r.text);
          st.tab = 'jobs';
          return refresh(true);
        });
      }
      say('sending ' + up.name + ' · ' + fmtBytes(up.at) + ' of ' + fmtBytes(up.size));
      return pieceOf(file, up.at).then(function (data) {
        return opts.post(ROUTE, { op: 'upload_piece', id: up.id, offset: up.at, data: data });
      }).then(function (r) {
        if (r && r.ok) {                       // taken, or already had: either way, where to go on from
          up.at = r.received;
          up.tries = 0;
          return step();
        }
        if (r && r.text && up.tries >= 1) return fail(r.text);
        if (++up.tries > 5) return fail('The upload stopped: node1 did not answer. What arrived is kept for a week.');
        // A piece that did not get through is sent again from where the service says it is.
        return new Promise(function (go) { setTimeout(go, 1500 * up.tries); }).then(function () {
          return opts.get(ROUTE + '?op=upload_status&id=' + up.id);
        }).then(function (s) {
          if (s && s.ok) up.at = s.received;
          return step();
        });
      });
    }
    opts.post(ROUTE, { op: 'upload_begin', name: up.name, size: up.size }).then(function (r) {
      if (!r || !r.ok) return fail((r && r.text) || 'node1 did not answer');
      up.id = r.upload;
      return step();
    });
    paint();
  }

  /** A link that hands a file over to keep, where this screen can keep one. */
  function link(words, what, id) {
    var a = el('a', 'mem-chip rl-link', words);
    a.href = opts.href(ROUTE + '/file?what=' + what + '&id=' + id);
    a.setAttribute('download', '');
    a.addEventListener('click', function (e) { e.stopPropagation(); });
    return a;
  }

  function search(q, kind) {
    st.q = q;
    st.kind = kind || '';
    st.file = 0;
    if (!q && !kind) { st.hits = null; paint(); return; }
    opts.get(ROUTE + '?op=search&limit=30&q=' + encodeURIComponent(q) + (kind ? '&kind=' + kind + '&order=newest' : '')).then(function (r) {
      st.hits = r || { ok: false };
      paint();
    });
  }

  function paintSearch(now) {
    heading('FIND A RECOVERED FILE');
    if (opts.type) {                       // no keyboard of its own: this screen's way of typing
      body.appendChild(chip(st.q ? 'SEARCHED: ' + st.q : 'SEARCH', !!st.q, function () {
        opts.type('SEARCH THE RECOVERED FILES', st.q, function (text) { search((text || '').trim()); return null; });
      }));
    } else {
      var form = el('form', 'mem-find'), box = el('input');
      box.type = 'search';
      box.placeholder = 'Words in it, or in its name…';
      box.autocomplete = 'off';
      box.maxLength = 120;
      box.value = st.q;
      box.setAttribute('enterkeyhint', 'search');
      form.appendChild(box);
      form.addEventListener('submit', function (e) { e.preventDefault(); box.blur(); search(box.value.trim()); });
      body.appendChild(form);
    }
    var kinds = el('div', 'mem-states');             // to look through, without a word to look for
    [['pictures', 'PICTURES'], ['music', 'SOUND'], ['movies', 'FILM'], ['documents', 'DOCUMENTS']].forEach(function (k) {
      kinds.appendChild(chip(k[1], st.kind === k[0], function () { search('', st.kind === k[0] ? '' : k[0]); }));
    });
    body.appendChild(kinds);
    if (!st.hits) return;
    if (!st.hits.ok || !(st.hits.hits || []).length) {
      body.appendChild(el('div', 'mem-empty', st.hits.text || 'node1 did not answer'));
      return;
    }
    if (opts.href) {
      body.appendChild(chip('ALL OF THESE AS ONE ZIP', false, function () {
        change({ op: 'bundle', q: st.q, kind: st.kind }, function (a) { if (a && a.ok) st.tab = 'jobs'; });
      }));
    }
    st.hits.hits.forEach(function (h) {
      var r = row(h.state === 'damaged' ? 'warn' : '', h.name, 'FILE ' + h.id, h.snippet || null, hitLine(h, now));
      r.classList.add('tap');
      if (h.preview && opts.href) {                    // its small picture, where it has one
        var thumb = el('img', 'rl-thumb');
        thumb.loading = 'lazy';
        thumb.alt = '';
        thumb.src = opts.href(ROUTE + '/file?what=preview&id=' + h.id);
        r.insertBefore(thumb, r.firstChild);
      }
      r.addEventListener('click', function () {
        st.file = st.file === h.id ? 0 : h.id;
        st.fileDetail = null;
        if (st.file) {
          opts.get(ROUTE + '?op=file&id=' + h.id).then(function (d) { st.fileDetail = d || { ok: false }; paint(); });
        }
        paint();
      });
      if (st.file === h.id) {
        var d = st.fileDetail;
        r.appendChild(el('div', 'ntc-m rl-pre', !d ? '…' : d.text || 'node1 did not answer'));
        if (opts.href && h.state !== 'unread') {       // a screen that can keep a file: the file, and its PDF
          var links = el('div', 'mem-states');
          links.appendChild(link('DOWNLOAD IT', 'file', h.id));
          if (h.converted) links.appendChild(link('ITS PDF', 'pdf', h.id));
          if (h.media) links.appendChild(link(/\.png$/.test(h.media) ? 'AS A PNG' : /\.flac$/.test(h.media) ? 'AS FLAC' : 'AS MP4', 'media', h.id));
          r.appendChild(links);
        }
      }
      body.appendChild(r);
    });
  }

  function paintArchive() {
    var now = Date.now() / 1000;
    paintSearch(now);
    if (opts.upload !== false && typeof File !== 'undefined') {
      heading('BRING ONE IN FROM THIS DEVICE');
      var pick = el('label', 'mem-chip rl-pick', st.sending ? 'SENDING…' : 'CHOOSE AN IMAGE FILE');
      var input = el('input');
      input.type = 'file';
      input.disabled = !!st.sending;
      input.addEventListener('change', function () { if (input.files && input.files[0]) send(input.files[0]); });
      pick.appendChild(input);
      body.appendChild(pick);
    }
    if (st.incoming && st.incoming.ok && (st.incoming.incoming || []).length) {
      heading('WAITING IN INCOMING');
      st.incoming.incoming.forEach(function (f) {
        var r = row(f.image ? 'over' : '', f.name, null, null, fmtBytes(f.size) + ' · put there ' +
          fmtAgo(f.modified, now) + ' ago' + (f.image ? ' · already in the archive as #' + f.image +
          ': the file can be deleted' : ''));
        if (f.image) { body.appendChild(r); return; }
        var acts = el('div', 'mem-acts');
        acts.appendChild(act('BRING IT IN', 'go', 'tap', function () {
          change({ op: 'import', name: f.name }, function (a) { if (a && a.ok) st.tab = 'jobs'; });
        }));
        r.appendChild(acts);
        body.appendChild(r);
      });
    }
    heading('IN THE ARCHIVE');
    if (unread(st.images)) return;
    var imgs = st.images.images || [];
    if (!imgs.length) {
      body.appendChild(el('div', 'mem-empty', 'Nothing kept yet. An image arrives by imaging a drive under ' +
        'HARDWARE, by a file copied into the incoming directory on Douglas, or by choosing one here.'));
    }
    imgs.forEach(function (i) {
      var r = row(i.sound === false ? 'bad' : i.complete ? '' : 'warn', i.label, '#' + i.id, null, imageLine(i, now));
      r.classList.add('tap');
      r.addEventListener('click', function (e) {
        if (e.target.closest('button')) return;
        st.open = st.open === i.id ? 0 : i.id;
        st.detail = null;
        if (st.open) {
          opts.get(ROUTE + '?op=image&id=' + i.id).then(function (d) { st.detail = d || { ok: false }; paint(); });
        }
        paint();
      });
      if (st.open === i.id) {
        var d = st.detail;
        r.appendChild(el('div', 'ntc-m rl-pre', !d ? '…' : d.ok ? d.text : (d.text || 'node1 did not answer')));
        var acts = el('div', 'mem-acts');
        acts.appendChild(act('CHECK IT', '', 'tap', function () { change({ op: 'verify', id: i.id }); }));
        acts.appendChild(act('LOOK AGAIN', '', 'tap', function () {
          change({ op: 'inspect', id: i.id }, function (a) { if (a && a.ok) st.detail = a; });
        }));
        if (opts.href) {
          var keep = el('div', 'mem-states');
          keep.appendChild(chip('ITS FILES AS ONE ZIP', false, function () {
            change({ op: 'bundle', image: i.id }, function (a) { if (a && a.ok) st.tab = 'jobs'; });
          }));
          keep.appendChild(link('THE IMAGE ITSELF', 'master', i.id));
          r.appendChild(keep);
        }
        acts.appendChild(act(st.lend && st.lend !== i.id ? 'RUN IT, WITH THE FILES OF IMAGE ' + st.lend : 'RUN IT', '', 'tap', function () {
          var ask = { op: 'start', id: i.id };
          if (st.lend && st.lend !== i.id) ask.share = st.lend;
          change(ask, function (a) { if (a && a.ok) { st.tab = 'machines'; st.lend = 0; } });
        }));
        // Its recovered files put before the next machine that is started, as a second drive: to open a document
        // in the program that made it.
        acts.appendChild(act(st.lend === i.id ? 'NOT LENT AFTER ALL' : 'LEND ITS FILES TO THE NEXT MACHINE', '', 'tap', function () {
          st.lend = st.lend === i.id ? 0 : i.id;
          say(st.lend ? 'Now RUN IT on the image of the machine that is to open them.' : '');
          paint();
        }));
        acts.appendChild(act('RECOVER ITS FILES', 'go', 'tap', function () {
          change({ op: 'recover', id: i.id }, function (a) { if (a && a.ok) st.tab = 'jobs'; });
        }));
        if (i.lockable) {                       // FileVault may have locked it: what unlocks it is given here, for one recovery
          var unlock = function (secret) {
            if (!secret) return;
            var ask = { op: 'unlock', id: i.id };
            ask[looksLikeRecoveryKey(secret) ? 'recovery' : 'password'] = secret;
            change(ask, function (a) { if (a && a.ok) st.tab = 'jobs'; });
          };
          if (opts.type) {
            acts.appendChild(act('UNLOCK IT', '', 'tap', function () {
              opts.type('ITS FILEVAULT PASSWORD OR RECOVERY KEY', '', function (text) { unlock(text); return null; });
            }));
          } else {
            var lock = el('form', 'mem-find'), key = el('input');
            key.type = 'password';
            key.placeholder = 'FileVault password or recovery key';
            key.autocomplete = 'off';
            key.maxLength = 400;
            lock.appendChild(key);
            lock.addEventListener('submit', function (e) { e.preventDefault(); var v = key.value; key.value = ''; unlock(v); });
            r.appendChild(lock);
            r.appendChild(el('div', 'ntc-m', 'Used for the one recovery and kept nowhere. Douglas is never told it.'));
          }
        }
        acts.appendChild(act('CONVERT ITS DOCUMENTS', '', 'tap', function () {
          change({ op: 'convert', id: i.id }, function (a) { if (a && a.ok) st.tab = 'jobs'; });
        }));
        acts.appendChild(act('EXPORT', '', 'tap', function () {
          change({ op: 'export', id: i.id }, function (a) { if (a && a.ok) st.tab = 'jobs'; });
        }));
        acts.appendChild(act('HOLD TO REMOVE', 'bad', 'hold', function () {
          change({ op: 'remove', id: i.id, sure: true }, function () { st.open = 0; });
        }));
        r.appendChild(acts);
      }
      body.appendChild(r);
    });
  }

  function paintGames() {
    var now = Date.now() / 1000;
    if (st.readers && st.readers.ok && (st.readers.readers || []).length) {
      heading('A CARTRIDGE IN A READER');
      st.readers.readers.forEach(function (d) {
        var r = row(d.readable ? '' : 'warn', [d.vendor, d.model].filter(Boolean).join(' ') || 'a small removable drive',
                    d.name.toUpperCase(), null, fmtBytes(d.size) + (d.readable ? '' : ' · cannot be read'));
        if (d.readable) {
          var acts = el('div', 'mem-acts');
          acts.appendChild(act('READ THE CARTRIDGE', 'go', 'tap', function () {
            change({ op: 'cartridge', name: d.name }, function (a) { if (a && a.ok) st.tab = 'jobs'; });
          }));
          r.appendChild(acts);
          r.appendChild(el('div', 'ntc-m', 'The game is read twice and compared; its save is kept as a new version. ' +
            'The cartridge is only read.'));
        }
        body.appendChild(r);
      });
    }
    if (unread(st.games)) return;
    var games = st.games.games || [];
    if (!games.length) body.appendChild(el('div', 'mem-empty', st.games.text));
    byConsole(games).forEach(function (group) {
      heading(group[0].toUpperCase() + ' · ' + group[1].length);
      group[1].forEach(function (g) {
        var r = row(g.known ? '' : 'over', (g.favorite ? '★ ' : '') + g.title, 'GAME ' + g.id, null, gameLine(g, now));
        r.classList.add('tap');
        r.addEventListener('click', function (e) {
          if (e.target.closest('button')) return;
          st.game = st.game === g.id ? 0 : g.id;
          st.gameDetail = null;
          if (st.game) opts.get(ROUTE + '?op=game&id=' + g.id).then(function (d) { st.gameDetail = d || { ok: false }; paint(); });
          paint();
        });
        if (st.game === g.id) {
          var d = st.gameDetail;
          r.appendChild(el('div', 'ntc-m rl-pre', !d ? '…' : d.text || 'node1 did not answer'));
          var acts = el('div', 'mem-acts');
          acts.appendChild(act('PLAY IT', 'go', 'tap', function () {
            change({ op: 'play', id: g.id }, function (a) { if (a && a.ok) st.tab = 'machines'; });
          }));
          if (opts.href && g.saves) {           // its newest save, to keep or carry to another emulator
            var keepSave = el('div', 'mem-states');
            keepSave.appendChild(link('ITS NEWEST SAVE', 'save', g.id));
            r.appendChild(keepSave);
          }
          acts.appendChild(act(g.favorite ? 'NOT A FAVOURITE' : 'FAVOURITE', '', 'tap', function () {
            change({ op: 'favorite', id: g.id, on: !g.favorite });
          }));
          r.appendChild(acts);
        }
        body.appendChild(r);
      });
    });
  }

  function look(id) {
    return opts.get(ROUTE + '?op=screenshot&id=' + id).then(function (s) {
      st.shot = s || { ok: false };
      st.shotFor = id;
      // A machine being watched live is left as it is: what refresh() paints, it paints once it has looked at everything.
      if (!(st.live && body.contains(st.live.node))) paint();
    });
  }

  /** A running machine, live: its screen as it changes, its sound, and this
      screen's keyboard, mouse, controller and fingers as its own. Made once
      for a machine and kept while it runs, so that looking again at the
      rest of the tab lets go of no key that is held. */
  function liveFor(m) {
    if (st.live && st.live.id === m.id) return st.live;
    if (st.live) st.live.stop();
    var node = el('div', 'rl-live'), pic = el('img', 'rl-screen'), bar = el('div', 'mem-states');
    var queue = Promise.resolve(), held = {}, keys = false, sound = null, padWas = [], timer = null, moved = 0, moving = false;
    function press(key, down) {              // one after another, so that down and up arrive in that order
      if (!!held[key] === down) return;
      held[key] = down;
      queue = queue.then(function () { return opts.post(ROUTE, { op: 'press', id: m.id, key: key, down: down }); })
        .catch(function () { return null; });   // one that did not get through does not stop the ones after it
    }
    function letGo() {                       // everything that is down, let go: nothing is left held on the machine
      Object.keys(held).forEach(function (k) { if (held[k]) press(k, false); });
    }
    function onKey(e) {
      var t = e.target && e.target.tagName;
      // Only while the machine is on the screen: a card that is closed, or a tab that is not up, takes no keys.
      if (!keys || t === 'INPUT' || t === 'TEXTAREA' || !node.isConnected || node.offsetParent === null) {
        if (e.type === 'keyup' && held[keyName(e)]) press(keyName(e), false);
        return;
      }
      var name = keyName(e);
      if (!name) return;
      e.preventDefault();
      if (!e.repeat) press(name, e.type === 'keydown');
    }
    function point(e, click) {
      var box = pic.getBoundingClientRect();
      var at = screenPoint(e.clientX - box.left, e.clientY - box.top, box.width, box.height,
                           pic.naturalWidth || m.width, pic.naturalHeight || m.height);
      if (!at) return;
      if (!click) {                          // a move: the newest only, and none while one is on its way
        if (moving) return;
        moving = true;
        opts.post(ROUTE, { op: 'pointer', id: m.id, x: at.x, y: at.y, click: '' })
          .then(function () { moving = false; }, function () { moving = false; });
        return;
      }
      queue = queue.then(function () {
        return opts.post(ROUTE, { op: 'pointer', id: m.id, x: at.x, y: at.y, click: click });
      }).catch(function () { return null; });
    }
    pic.src = stream(ROUTE + '/screen?id=' + m.id);
    pic.alt = 'the screen of machine ' + m.id + ', live';
    pic.draggable = false;
    pic.addEventListener('click', function (e) { point(e, 'left'); });
    pic.addEventListener('contextmenu', function (e) { e.preventDefault(); point(e, 'right'); });
    if (m.kind !== 'console') {
      pic.addEventListener('mousemove', function (e) {     // the pointer follows, a few times a second
        if (Date.now() - moved < 120) return;
        moved = Date.now();
        point(e, '');
      });
    }
    node.appendChild(pic);
    function bars() {
      bar.innerHTML = '';
      if (!opts.type) {
        bar.appendChild(chip(keys ? 'KEYBOARD: THE MACHINE\u2019S' : 'KEYBOARD: THIS PAGE\u2019S', keys, function () {
          keys = !keys;
          if (!keys) letGo();
          bars();
        }));
      }
      if (m.sound && typeof fetch === 'function' && (window.AudioContext || window.webkitAudioContext)) {
        bar.appendChild(chip(sound ? 'SOUND: ON' : 'SOUND: OFF', !!sound, function () {
          if (sound) { sound.stop(); sound = null; } else sound = listen(stream(ROUTE + '/sound?id=' + m.id));
          bars();
        }));
      }
    }
    bars();
    node.appendChild(bar);
    if (m.pad) {                                // a controller for fingers: held while touched
      var pad = el('div', 'rl-pad');
      [['up', '\u25B2', 'u'], ['left', '\u25C0', 'l'], ['right', '\u25B6', 'r'], ['down', '\u25BC', 'd'],
       ['select', 'SELECT', 'se'], ['start', 'START', 'st'], ['b', 'B', 'b'], ['a', 'A', 'a']]
        .concat(m.kind === 'console' ? [['y', 'Y', 'y'], ['x', 'X', 'x'], ['l', 'L', 'sl'], ['r', 'R', 'sr']] : [])
        .forEach(function (b) {
          var btn = el('button', 'rl-btn rl-btn-' + b[2], b[1]);
          btn.type = 'button';
          btn.setAttribute('aria-label', b[0]);
          function to(down) { return function (e) { e.preventDefault(); press('pad:' + b[0], down); }; }
          btn.addEventListener('pointerdown', to(true));
          ['pointerup', 'pointercancel', 'pointerleave'].forEach(function (n) { btn.addEventListener(n, to(false)); });
          btn.addEventListener('contextmenu', function (e) { e.preventDefault(); });
          pad.appendChild(btn);
        });
      node.appendChild(pad);
    }
    document.addEventListener('keydown', onKey, true);
    document.addEventListener('keyup', onKey, true);
    window.addEventListener('blur', letGo);
    document.addEventListener('visibilitychange', letGo);
    if (m.pad && typeof navigator !== 'undefined' && navigator.getGamepads) {
      timer = setInterval(function () {         // a controller plugged in to this screen: looked at sixty times a second
        var gp = [].filter.call(navigator.getGamepads() || [], function (g) { return g && g.connected; })[0];
        var now = padButtons(gp);
        padChanges(padWas, now).forEach(function (c) { press('pad:' + c[0], c[1]); });
        padWas = now;
      }, 16);
    }
    st.live = {
      id: m.id, node: node,
      stop: function () {
        letGo();
        document.removeEventListener('keydown', onKey, true);
        document.removeEventListener('keyup', onKey, true);
        window.removeEventListener('blur', letGo);
        document.removeEventListener('visibilitychange', letGo);
        if (timer) clearInterval(timer);
        if (sound) sound.stop();
        pic.src = '';
        st.live = null;
      },
    };
    return st.live;
  }

  /** What a machine plays, heard here: the samples as they come, each piece
      played straight after the last, and a little behind so that none is late. */
  function listen(url) {
    var AC = window.AudioContext || window.webkitAudioContext, ctx = new AC();
    var ctl = typeof AbortController === 'function' ? new AbortController() : null, next = 0, carry = null, over = false;
    fetch(url, { signal: ctl ? ctl.signal : undefined, cache: 'no-store' }).then(function (r) {
      if (!r.ok || !r.body) throw new Error('no sound');
      var rate = Number(r.headers.get('X-Sound-Rate')) || 22050, reader = r.body.getReader();
      function pump() {
        return reader.read().then(function (got) {
          if (got.done || over) return null;
          var p = pcmFloats(got.value, carry);
          carry = p.carry;
          if (p.floats.length) {
            var buf = ctx.createBuffer(1, p.floats.length, rate), src = ctx.createBufferSource();
            buf.getChannelData(0).set(p.floats);
            src.buffer = buf;
            src.connect(ctx.destination);
            var now = ctx.currentTime;
            if (next < now + 0.02 || next > now + 0.4) next = now + 0.06;     // fallen behind, or too far ahead: begin again
            src.start(next);
            next += buf.duration;
          }
          return pump();
        });
      }
      return pump();
    }).catch(function () { if (!over) say('The machine\u2019s sound stopped coming.', true); });
    return { stop: function () { over = true; if (ctl) ctl.abort(); if (ctx.close) ctx.close(); } };
  }

  function paintMachines() {
    if (unread(st.emus)) return;
    var running = st.emus.running || [];
    if (st.live && !running.some(function (m) { return m.id === st.live.id; })) st.live.stop();
    running.forEach(function (m) {
      heading('RUNNING · ' + m.id.toUpperCase());
      var r = row('', m.label, m.kind.toUpperCase(), null, m.what + ' · ' + m.mb + ' MB · started ' +
                  fmtAgo(m.started, Date.now() / 1000) + ' ago · no network · its disk is its own, the image is not touched' +
                  machineUse(m));
      var s = st.shotFor === m.id ? st.shot : null;
      if (stream) {                              // a screen that can show a picture that keeps coming: live
        r.appendChild(liveFor(m).node);
        if (s && s.ok && s.screen) r.appendChild(el('div', 'ntc-m rl-pre rl-mono', s.screen));
      } else if (s && s.ok && s.png) {
        var pic = el('img', 'rl-screen');
        pic.src = 'data:' + (s.mime || 'image/png') + ';base64,' + s.png;
        pic.alt = 'the screen of machine ' + m.id;
        pic.addEventListener('click', function (e) {     // a touch on the picture is a click where it lands
          var box = pic.getBoundingClientRect();
          var at = screenPoint(e.clientX - box.left, e.clientY - box.top, box.width, box.height, s.width, s.height);
          if (at) opts.post(ROUTE, { op: 'pointer', id: m.id, x: at.x, y: at.y, click: 'left' }).then(function () { look(m.id); });
        });
        r.appendChild(pic);
        if (s.screen) r.appendChild(el('div', 'ntc-m rl-pre rl-mono', s.screen));
      } else {
        r.appendChild(el('div', 'ntc-m', s && !s.ok ? (s.text || 'node1 did not answer') : 'Looking at its screen…'));
      }
      var type = el('form', 'mem-find'), box = el('input');
      box.type = 'text';
      box.placeholder = 'Type on it…';
      box.autocomplete = 'off';
      box.autocapitalize = 'off';
      box.maxLength = 200;
      type.appendChild(box);
      type.addEventListener('submit', function (e) {
        e.preventDefault();
        var text = box.value;
        if (!text) return;
        box.value = '';
        opts.post(ROUTE, { op: 'keys', id: m.id, text: text }).then(function (a) {
          if (!a || !a.ok) say((a && a.text) || 'node1 did not answer', true);
          look(m.id);
        });
      });
      if (!opts.type) r.appendChild(type);
      var keys = el('div', 'mem-states');
      if (opts.type) {
        keys.appendChild(chip('TYPE', false, function () {
          opts.type('TYPE ON MACHINE ' + m.id.toUpperCase(), '', function (text) {
            if (text) opts.post(ROUTE, { op: 'keys', id: m.id, text: text }).then(function () { look(m.id); });
            return null;
          });
        }));
      }
      NAMED_KEYS.forEach(function (k) {
        keys.appendChild(chip(k.toUpperCase(), false, function () {
          opts.post(ROUTE, { op: 'keys', id: m.id, text: '<' + k + '>' }).then(function () { look(m.id); });
        }));
      });
      r.appendChild(keys);
      var acts = el('div', 'mem-acts');
      if (!stream) acts.appendChild(act('LOOK AGAIN', '', 'tap', function () { look(m.id); }));
      if (stream && document.fullscreenEnabled) {
        acts.appendChild(act('FULL SCREEN', '', 'tap', function () {
          var pic = st.live && st.live.node.querySelector('img');
          if (pic && pic.requestFullscreen) pic.requestFullscreen();
        }));
      }
      if (!m.live && !m.lent) {                   // a machine QEMU runs: kept as it stands, and put back
        acts.appendChild(act('KEEP IT AS IT STANDS', '', 'tap', function () { change({ op: 'snapshot', id: m.id }); }));
        acts.appendChild(act('PUT IT BACK', '', 'tap', function () { change({ op: 'revert', id: m.id }); }));
      }
      acts.appendChild(act('RESTART IT', '', 'tap', function () {
        if (st.live) st.live.stop();
        change({ op: 'restart', id: m.id });
      }));
      acts.appendChild(act('STOP IT', 'warn', 'tap', function () { change({ op: 'stop', id: m.id }); }));
      r.appendChild(acts);
      body.appendChild(r);
    });
    heading('WHAT AN IMAGE CAN BE RUN IN');
    (st.emus.kinds || []).forEach(function (k) {
      body.appendChild(row(k.why_not ? 'over' : '', k.what, k.kind.toUpperCase(), null,
        k.why_not ? 'cannot be started: ' + k.why_not
          : k.kind === 'console' ? 'can be started: PLAY IT on a game, under GAMES' : 'can be started: RUN IT on an image, under ARCHIVE'));
    });
    body.appendChild(el('div', 'ntc-m', 'Whether an old system really boots in one is not known until it is tried.'));
    if ((st.emus.history || []).length) {
      heading('BEFORE');
      st.emus.history.slice(0, 6).forEach(function (h) {
        body.appendChild(row('over', h.label, h.kind.toUpperCase(), null,
          fmtAgo(h.started, Date.now() / 1000) + ' ago · ' + (h.why || 'ended')));
      });
    }
  }

  function paintJobs() {
    if (unread(st.jobs)) return;
    var now = Date.now() / 1000, js = st.jobs.jobs || [];
    paintStations(st.jobs.stations, false);
    if (!js.length && !(st.jobs.stations || []).length) {
      body.appendChild(el('div', 'mem-empty', 'No job has been run yet. Imaging a drive, bringing an image in ' +
        'and checking the archive each run as one, and go on by themselves.'));
    }
    js.slice(0, 30).forEach(function (j) {
      var r = row(STATE_CLS[j.state] || '', (VERB[j.kind] || j.kind) + ' ' + j.what, STATE[j.state] || j.state,
                  null, jobLine(j, now));
      var pct = jobPct(j);
      if (j.state === 'running' && pct != null) {
        var bar = el('div', 'rl-bar');
        bar.appendChild(el('i'));
        bar.firstChild.style.width = pct + '%';
        r.appendChild(bar);
      }
      var todo = jobActions(j);
      if (todo.length) {
        var acts = el('div', 'mem-acts');
        todo.forEach(function (a) {
          acts.appendChild(act(a[1], a[0] === 'keep' ? 'warn' : '', a[2], function () { change({ op: a[0], id: j.id }); }));
        });
        r.appendChild(acts);
      }
      if (j.kind === 'bundle' && j.state === 'done' && opts.href && j.result && j.result.bundle) {
        var zip = el('div', 'mem-states');
        zip.appendChild(link('DOWNLOAD THE ZIP · ' + fmtBytes(j.result.size), 'bundle', j.result.bundle));
        r.appendChild(zip);
      }
      if (j.state === 'partial') {
        r.appendChild(el('div', 'ntc-m', 'Trying again reads only what is missing. Kept as it is, the unread ' +
          'parts are zeros in the image, and it is marked as not whole.'));
      }
      body.appendChild(r);
    });
  }

  function paint() {
    if (opts.count) {
      var s = summary(st.storage, st.jobs);
      opts.count.textContent = s.text;
      opts.count.className = (opts.countClass || 'pill') + (s.cls ? ' ' + s.cls : '');
    }
    tabs.innerHTML = '';
    TABS.forEach(function (t) {
      tabs.appendChild(chip(t[1], st.tab === t[0], function () {
        st.tab = t[0];
        if (st.live && st.tab !== 'machines') st.live.stop();      // not looked at: not watched, and its keys are this page's again
        paint();
        refresh();
      }));
    });
    body.innerHTML = '';
    if (st.storage && st.storage.absent) {
      body.appendChild(el('div', 'mem-empty', 'Retro Lab is not installed on Douglas yet. On Douglas, from a ' +
        'checkout: sudo ./douglas/retro-setup.sh'));
      return;
    }
    ({ overview: paintOverview, hardware: paintHardware, archive: paintArchive, games: paintGames,
       machines: paintMachines, jobs: paintJobs })[st.tab]();
  }

  function get(op, key) {
    return opts.get(ROUTE + '?op=' + op).then(function (r) { st[key] = r || { ok: false }; });
  }

  /** How it stands, for a card that is closed: two questions, not six. */
  function glance() {
    return Promise.all([get('storage', 'storage'), get('jobs', 'jobs')]).then(paint);
  }

  function refresh(quiet) {
    var asks = [get('storage', 'storage'), get('jobs', 'jobs')];
    if (st.tab === 'overview') {
      asks.push(get('capabilities', 'caps'));
      asks.push(get('history&limit=8', 'history'));
      asks.push(get('compatibility', 'matrix'));
      asks.push(get('evaluation', 'evaluation'));
    }
    if (st.tab === 'hardware') asks.push(get('devices', 'devices'));
    if (st.tab === 'archive') { asks.push(get('images', 'images')); asks.push(get('incoming', 'incoming')); }
    if (st.tab === 'games') { asks.push(get('games', 'games')); asks.push(get('readers', 'readers')); }
    if (st.tab === 'machines') {
      asks.push(get('emulators', 'emus').then(function () {
        var running = (st.emus && st.emus.running) || [];
        // Its screen, as often as the tab is looked at: where it is not shown live, or it is a PC whose text can be read.
        if (running.length && (!stream || running[0].kind === 'pc')) return look(running[0].id);
        st.shot = null;
        return null;
      }));
    }
    return Promise.all(asks).then(function () {
      // Something is being typed: what was read is kept, and painted at the next look.
      if (document.activeElement && body.contains(document.activeElement) && document.activeElement.tagName === 'INPUT') return;
      // A machine is being played: it is left as it is while it is still running, so that no button held is let go.
      if (st.tab === 'machines' && st.live && body.contains(st.live.node) &&
          ((st.emus && st.emus.running) || []).some(function (m) { return m.id === st.live.id; })) {
        if (opts.count) { var s = summary(st.storage, st.jobs); opts.count.textContent = s.text; }
        return;
      }
      // What a change came to stays long enough to be read.
      if (!quiet && st.storage && st.storage.ok && !st.sending && Date.now() - (st.saidAt || 0) > 20000) say('');
      paint();
    });
  }

  paint();
  /** The card is closed, or the screen has gone to another tab: a machine is no longer watched or played from here. */
  function close() { if (st.live) { st.live.stop(); paint(); } }
  return { refresh: refresh, glance: glance, close: close };
}
