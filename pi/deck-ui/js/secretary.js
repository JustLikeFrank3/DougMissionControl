/* secretary.js — meetings: recorded when the owner asks, and read afterwards.

   One module for both screens. The phone page records: it holds the
   microphone, cuts what it hears into pieces of twenty seconds, keeps each
   on the phone until Douglas has said he has it, and sends them one after
   another. The panel has no microphone and records nothing: it shows that a
   recording is under way, can stop one, and reads what was made of it.

   Where the house's own microphones are switched on for meetings on Douglas
   (SECRETARY_HOUSE=1), either screen can begin one with them, with the same
   word, and pause, mark and stop it: the sound goes from DougVoice to
   Douglas and through no screen. And either screen says who has the
   house's microphone, and can mute it.

   The rules that are not negotiable are kept here, not left to a caller:

     - Nothing is recorded without the word that those present have agreed.
       That word is a hold on one button, and douglas-secretary refuses a
       recording that comes without it.
     - A recording shows on every screen for as long as it goes on, counted
       from the service's clock and not this screen's.
     - The microphone is never taken by the page itself. After a reload the
       page says what it still holds and waits to be told: send it and
       finish, record on, or throw it away. Sound already recorded is sent
       by itself; listening again takes a touch.
     - What was said is shown with its times, and a note with the lines it
       was written from. Something proposed for his memory goes there by a
       hold on this screen and no other way: giving takes a hold, taking
       away a touch, as everywhere else on this deck.

   Nothing here decides what a meeting said. Every line is as
   douglas-secretary gave it, and a meeting that could not be read is said
   so, never shown as an empty one. */

import { wireHold } from './ui.js';
import { fmtClock } from './format.js';

export var RATE = 16000;         // what is sent: 16 bits, one channel, this many a second
export var PIECE_S = 20;         // a piece of sound, kept on the phone until Douglas has it
var ROUTE = '/api/douglas/secretary';
var MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
var PAGE = 120;
var LETTERS = 'abcdefghijklmnopqrstuvwxyz0123456789';
// A piece the service will never take, however often it is sent.
var UNUSABLE = { empty: 1, odd: 1, 'too long': 1, number: 1 };

/* ── what a number means, before anything is drawn ─────────────────────── */

/** A session's name: this device's own, new each time, and the same if the
    asking is sent twice. */
export function sessionId(nowMs, rand) {
  var r = '';
  for (var i = 0; i < 8; i++) r += LETTERS[Math.floor((rand || Math.random)() * 36) % 36];
  return 'm' + Math.floor((nowMs === undefined ? Date.now() : nowMs) / 1000).toString(36) + '-' + r;
}

/** 12:07, or 1:02:07 past the hour. */
export function count(s) {
  s = Math.max(0, Math.floor(s || 0));
  var h = Math.floor(s / 3600), m = Math.floor(s % 3600 / 60);
  return (h ? h + ':' : '') + String(m).padStart(2, '0') + ':' + String(s % 60).padStart(2, '0');
}

function span(s) {
  return s < 90 ? Math.round(s) + ' s' : Math.round(s / 60) + ' min';
}

/**
 * The mark every screen shows while a recording is under way: null when
 * none is. `cur` is the service's own account of it; `heardMs` is when this
 * screen was told, so that the count goes on between tellings without this
 * screen's clock ever being taken for the service's.
 */
export function recMark(cur, heardMs, nowMs) {
  if (!cur || (cur.state !== 'recording' && cur.state !== 'paused')) return null;
  var t = (cur.elapsed_s || 0) + (heardMs && nowMs ? Math.max(0, (nowMs - heardMs) / 1000) : 0);
  var state = cur.state === 'paused' ? 'paused' : cur.interrupted ? 'interrupted' : 'recording';
  return {
    state: state, scope: cur.scope || '', asked: !!cur.asked,
    text: (state === 'paused' ? 'PAUSED ' : state === 'interrupted' ? 'REC · NO SOUND ' : 'REC ') + count(t),
  };
}

/**
 * Who has the house's microphone, as his pipeline says it (`voice.audio` in
 * his status), in words for a screen and as what a switch may do. null where
 * the pipeline does not say: an older one, or none.
 */
export function micView(audio) {
  if (!audio || typeof audio.mode !== 'string') return null;
  var m = audio.mode, s = audio.session || {};
  var meeting = m === 'recording' || m === 'recording_paused', house = meeting && s.scope === 'house';
  var word = audio.word === 'on' ? 'The wake word is listened for.'
    : audio.word === 'away' ? 'The wake word is switched on, but its detector is not answering.' : '';
  var text, short;
  if (house) {
    short = m === 'recording' ? 'a meeting has it' : 'a meeting, paused';
    text = (m === 'recording' ? 'A meeting is being recorded with it.'
                              : 'A meeting recorded with it is paused: it is not being listened to.') +
      (s.fed === false ? ' douglas-secretary is not taking the sound: it waits on Douglas, in memory, until it does.' : '');
  } else if (meeting) {
    short = 'silent for a meeting';
    text = 'A meeting is being recorded on a phone. Douglas says nothing in the house, and takes no press, until it is over.';
  } else if (audio.muted) {
    short = 'muted';
    text = 'Muted: no press is heard' + (word ? ', and no wake word' : '') + '.';
  } else if (m === 'listening') {
    short = 'he is listening';
    text = 'Douglas is listening.';
  } else {
    short = audio.word === 'on' ? 'the wake word' : audio.word === 'away' ? 'no detector' : 'on a press';
    text = word || 'It is heard on a press of the button, and not otherwise.';
  }
  return {
    text: text, short: short, muted: !!audio.muted, meeting: meeting,
    warn: s.fed === false || (!meeting && !audio.muted && audio.word === 'away'),
    canMute: !house,                    // a meeting that has it is paused or stopped, not muted from under
    press: meeting ? 'A MEETING IS BEING RECORDED' : audio.muted ? 'THE MICROPHONE IS MUTED' : '',
  };
}

export function whenOf(ts) {
  var d = new Date(ts * 1000);
  return d.getDate() + ' ' + MONTHS[d.getMonth()] + ', ' + fmtClock(ts);
}

/** What a meeting is called: its title, or the day and hour it was begun. */
export function sessionName(s) {
  return s.title || 'Meeting of ' + whenOf(s.started);
}

/** Where a kept meeting stands, in a few words. */
export function sessionLine(s) {
  var yes = s.waiting ? ' · ' + s.waiting + ' waiting for your yes' : '';
  if (s.state === 'recording') {
    return s.interrupted ? { text: 'recording · no sound has arrived for some time', cls: 'bad' }
      : { text: 'recording', cls: 'live' };
  }
  if (s.state === 'paused') return { text: 'paused', cls: 'live' };
  if (s.stage === 'failed') return { text: 'could not be written down' + (s.why ? ': ' + s.why : ''), cls: 'bad' };
  if (!s.stage) {
    return { text: s.awaited ? 'waiting for ' + s.awaited + ' more piece' + (s.awaited === 1 ? '' : 's') + ' of its sound'
      : 'waiting for the last of its sound', cls: 'busy' };
  }
  if (s.stage === 'preparing' || s.stage === 'transcribing') {
    return { text: 'being written down' + (s.progress != null ? ' · ' + Math.round(s.progress * 100) + '%' : ''),
             cls: 'busy' };
  }
  if (s.stage === 'summarizing') return { text: 'written down · being summarized' + yes, cls: 'busy' };
  return { text: 'written down' + (s.summary === 'partial' ? ' · incomplete synopsis' : s.summary === 'done' ? ' · summarized' : '') +
                 (s.holes ? ' · ' + s.holes + ' part' + (s.holes === 1 ? '' : 's') + ' missing' : '') + yes,
           cls: s.holes || s.summary === 'partial' ? 'warn' : '' };
}

/** How long things are kept, as the service is set. */
export function keepsText(o) {
  var k = o && o.keeps, d = o && o.disk;
  if (!k) return '';
  var day = function (n) { return n + ' day' + (n === 1 ? '' : 's'); };
  return (k.drop_audio ? 'The sound is dropped once it has been written down'
    : 'The sound is kept ' + day(k.keep_audio_d) + ' after it has been written down') +
    ', a meeting ' + day(k.keep_d) + '. On Douglas\'s own disk, and nowhere else' +
    (d && d.quota ? ' · ' + Math.round(d.used / 1048576) + ' of ' + Math.round(d.quota / 1048576) + ' MB used' : '') + '.';
}

/** The list of meetings, ready to draw. */
export function overviewView(o) {
  if (!o) return { error: 'node1 did not answer', rows: [] };
  if (o.absent) return { absent: true, text: o.text || 'douglas-secretary is not installed on Douglas.', rows: [] };
  if (!o.ok) return { error: o.text || 'douglas-secretary did not answer', rows: [] };
  return {
    text: o.text || '', current: o.current || null, waiting: o.waiting || 0, kept: o.kept || 0,
    full: !!(o.disk && o.disk.full), house: !!o.house, model: !!o.model, compute: !!o.compute,
    keeps: keepsText(o),
    rows: (o.sessions || []).map(function (s) {
      var line = sessionLine(s);
      return { id: s.id, name: sessionName(s), line: line.text, cls: line.cls, private: !!s.private,
               length: s.recorded_s ? span(s.recorded_s) : '' };
    }),
    gone: (o.gone || []).map(function (g) { return g.day + ': a meeting was ' + g.what; }),
  };
}

/** What is known of one meeting besides what was said in it. */
export function sessionFacts(a) {
  var s = a.session || {}, out = [], c = a.consent || {};
  var marks = (a.timeline || []).filter(function (e) { return e.kind === 'bookmark'; }).length;
  out.push('begun ' + whenOf(s.started) + (s.recorded_s ? ' · ' + span(s.recorded_s) + ' of sound' : ''));
  if (c.confirmed) {
    out.push('those present agreed to it: confirmed on the ' + (c.by || 'screen that began it') +
             (c.at ? ' at ' + fmtClock(c.at) : ''));
  }
  if (a.gaps) out.push(a.gaps + ' gap' + (a.gaps === 1 ? '' : 's') + ' in the sound, ' + span(a.gaps_s || 0) + ' in all');
  if (marks) out.push(marks + ' place' + (marks === 1 ? '' : 's') + ' marked');
  if (s.private) out.push('private: written down on Douglas only, and nothing is proposed from it');
  if (!s.audio) out.push('its sound has been dropped: the words are what is kept');
  return out;
}

/** One thing proposed for his memory, and what may be done about it. */
export function candidateView(c) {
  var state = c.written ? 'written' : c.state;
  return {
    n: c.n, text: c.text, stamp: c.stamp || '', due: c.due || '',
    kind: c.kind === 'reminder' ? 'TO DO' : 'TO REMEMBER',
    state: state,
    said: state === 'written' ? 'in his memory' : state === 'dismissed' ? 'dismissed'
      : state === 'approved' ? 'approved, and not in his memory yet' : '',
    acts: state === 'proposed' ? ['approve', 'reword', 'dismiss']
      : state === 'approved' ? ['approve', 'dismiss'] : [],
  };
}

/* ── sound: from what a microphone gives to what is sent ───────────────── */

/**
 * What the microphone gives (floats at the phone's own rate) as what is
 * sent: 16 bits at 16 kHz. Each sample out is the mean of what it spans,
 * which is filter enough for speech. It carries over from one buffer to the
 * next, so that an hour is as long at the end as at the start.
 */
export function createResampler(from, to) {
  var step = from / to, pos = 0, sum = 0, n = 0;
  return function (chunk) {
    var out = new Int16Array(Math.ceil((chunk.length + pos) / step) + 1), k = 0;
    for (var i = 0; i < chunk.length; i++) {
      sum += chunk[i];
      n++;
      pos++;
      if (pos >= step) {
        var v = Math.max(-1, Math.min(1, sum / n));
        out[k++] = v < 0 ? v * 32768 : v * 32767;
        pos -= step;
        sum = 0;
        n = 0;
      }
    }
    return out.subarray(0, k);
  };
}

/** Sound cut into pieces of `size` samples; `rest()` gives what is left. */
export function createCutter(size) {
  var buf = new Int16Array(size), at = 0;
  return {
    push: function (pcm) {
      var out = [], i = 0;
      while (i < pcm.length) {
        var take = Math.min(size - at, pcm.length - i);
        buf.set(pcm.subarray(i, i + take), at);
        at += take;
        i += take;
        if (at === size) {
          out.push(buf);
          buf = new Int16Array(size);
          at = 0;
        }
      }
      return out;
    },
    rest: function () {
      var r = buf.slice(0, at);
      at = 0;
      return r;
    },
    held: function () { return at; },
  };
}

export function toBase64(int16) {
  var bytes = new Uint8Array(int16.buffer, int16.byteOffset, int16.byteLength), s = '';
  for (var i = 0; i < bytes.length; i += 0x8000) {
    s += String.fromCharCode.apply(null, bytes.subarray(i, i + 0x8000));
  }
  return btoa(s);
}

/* ── what the phone holds until Douglas has it ─────────────────────────── */

/** A store that lasts no longer than the page: for tests, and for a phone
    that will not give the page one of its own. */
export function memoryStore() {
  var meta = null, pieces = [];
  var ok = function (v) { return Promise.resolve(v); };
  return {
    kept: false,
    meta: function () { return ok(meta ? JSON.parse(JSON.stringify(meta)) : null); },
    setMeta: function (m) { meta = JSON.parse(JSON.stringify(m)); return ok(); },
    add: function (p) { pieces.push(p); pieces.sort(function (a, b) { return a.k - b.k; }); return ok(); },
    first: function () { return ok(pieces[0] || null); },
    drop: function (k) { pieces = pieces.filter(function (p) { return p.k !== k; }); return ok(); },
    count: function () { return ok(pieces.length); },
    dropAll: function () { pieces = []; return ok(); },
    clear: function () { meta = null; pieces = []; return ok(); },
  };
}

/** The phone's own store (IndexedDB), which outlasts a reload and a closed
    page. Resolves to a store of the page's own where the phone refuses. */
export function openStore(idb) {
  if (!idb) return Promise.resolve(memoryStore());
  return new Promise(function (res) {
    var rq;
    try { rq = idb.open('douglas-meetings', 1); } catch (e) { return res(memoryStore()); }
    rq.onupgradeneeded = function () {
      rq.result.createObjectStore('meta');
      rq.result.createObjectStore('pieces', { keyPath: 'k' });
    };
    rq.onerror = rq.onblocked = function () { res(memoryStore()); };
    rq.onsuccess = function () {
      var db = rq.result;
      function tx(names, mode, fn) {
        return new Promise(function (done, fail) {
          var t = db.transaction(names, mode), out;
          t.oncomplete = function () { done(out); };
          t.onerror = t.onabort = function () { fail(t.error); };
          fn(t, function (v) { out = v; });
        });
      }
      function ask(names, store, how) {
        return tx(names, 'readonly', function (t, give) {
          var r = how(t.objectStore(store));
          r.onsuccess = function () { give(r.result); };
        });
      }
      res({
        kept: true,
        meta: function () { return ask(['meta'], 'meta', function (s) { return s.get('now'); }).then(function (m) { return m || null; }); },
        setMeta: function (m) { return tx(['meta'], 'readwrite', function (t) { t.objectStore('meta').put(m, 'now'); }); },
        add: function (p) { return tx(['pieces'], 'readwrite', function (t) { t.objectStore('pieces').put(p); }); },
        first: function () {
          return ask(['pieces'], 'pieces', function (s) { return s.openCursor(); })
            .then(function (c) { return c ? c.value : null; });
        },
        drop: function (k) { return tx(['pieces'], 'readwrite', function (t) { t.objectStore('pieces').delete(k); }); },
        count: function () { return ask(['pieces'], 'pieces', function (s) { return s.count(); }); },
        dropAll: function () { return tx(['pieces'], 'readwrite', function (t) { t.objectStore('pieces').clear(); }); },
        clear: function () {
          return tx(['meta', 'pieces'], 'readwrite', function (t) {
            t.objectStore('meta').clear();
            t.objectStore('pieces').clear();
          });
        },
      });
    };
  });
}

/**
 * What the phone holds, sent to Douglas in order: first what was done (a
 * pause, a place marked, the stop), then the sound, a piece at a time, and
 * when a stopped recording has nothing left here, the word that this is all.
 *
 * A piece is dropped from the phone only when the service has said it has
 * it. One sent twice is said to be there already and is dropped then. A
 * hole (a piece the phone no longer has) does not stop what follows: the
 * pieces after it are numbered down, and their times say where they belong.
 *
 *   opts.meta()           what is written down of the recording: { id, made,
 *                         shift, todo, stopped }, the one copy of it, or null
 *   opts.save()           that, kept; opts.clear(): it and the sound, gone
 *   opts.store            first(), drop(k), count(): see memoryStore
 *   opts.post(body)       → Promise of the service's answer, or null
 *   opts.later(fn, ms)    setTimeout; opts.cancel(t): clearTimeout
 *   opts.changed(state)   called when something moved
 */
export function createSender(opts) {
  var busy = false, timer = null, tries = 0, again = false;
  var st = { blocked: '', failing: false, left: 0, done: false, id: '', cancelled: false, text: '' };

  function retry() {
    tries++;
    st.failing = true;
    if (!timer) {
      timer = opts.later(function () { timer = null; pump(); }, Math.min(30000, 1000 * Math.pow(2, Math.min(tries, 5))));
    }
  }

  function good() {
    tries = 0;
    st.failing = false;
    return true;
  }

  function block(why, text) {
    st.blocked = why;
    st.text = text || '';
    return false;
  }

  function over(meta, cancelled) {
    st.done = true;
    st.id = meta.id;
    st.cancelled = !!cancelled;
    st.left = 0;
    return opts.clear();
  }

  // One thing sent. Resolves true when there is more to do at once, false
  // when there is nothing more for now; rejects when it is to be tried later.
  function step() {
    var meta = opts.meta();
    if (!meta) return Promise.resolve(false);
    var t = (meta.todo || [])[0];
    if (t) {
      var ask = { op: t.op, id: meta.id };
      if (t.at != null) ask.at = t.at;
      if (t.note) ask.note = t.note;
      if (t.op === 'stop') ask.pieces = Math.max(0, (meta.made || 0) - (meta.shift || 0));
      return opts.post(ask).then(function (a) {
        // Done, or never to be done (it was stopped already, it is not
        // there): either way it is not asked again. No answer is.
        if (!a || (!a.ok && !a.why)) throw new Error('later');
        if (t.op === 'cancel') return over(meta, true).then(function () { return false; });
        if (a.why === 'unknown') {
          return over(meta, true).then(function () { return block('gone', 'That recording is no longer on Douglas.'); });
        }
        meta.todo = (meta.todo || []).filter(function (x) { return x !== t; });
        return opts.save().then(good);
      });
    }
    return opts.store.first().then(function (p) {
      if (!p) {
        if (!meta.stopped) return false;
        return opts.post({ op: 'finish', id: meta.id }).then(function (a) {
          if (!a || (!a.ok && !a.why)) throw new Error('later');
          good();
          return over(meta, false).then(function () { return false; });
        });
      }
      var shift = meta.shift || 0;
      return opts.post({ op: 'piece', id: meta.id, n: p.k - shift, t0: p.t0, last: !!p.last,
                         audio: toBase64(p.pcm) }).then(function (a) {
        if (a && a.ok) return opts.store.drop(p.k).then(good);
        var why = a && a.why;
        if (why === 'out of order' && typeof a.next === 'number' && p.k - a.next > shift) {
          meta.shift = p.k - a.next;
          return opts.save().then(function () { return true; });
        }
        if (UNUSABLE[why]) return opts.store.drop(p.k).then(function () { return true; });
        if (why === 'over') return block('over', a.text);
        if (why === 'unknown' || why === 'door') return block('gone', 'That recording is no longer on Douglas.');
        if (why === 'no room') return block('no room', a.text);
        throw new Error('later');
      });
    });
  }

  function run() {
    return step().then(function (more) { return more ? run() : null; });
  }

  function pump() {
    if (busy) { again = true; return Promise.resolve(); }
    if (timer || st.blocked) return Promise.resolve();
    busy = true;
    var after = function () {
      busy = false;
      return opts.store.count().then(function (n) {
        st.left = n;
        if (opts.changed) opts.changed(st);
        if (again) { again = false; return pump(); }
      });
    };
    return run().then(after, function () { retry(); return after(); });
  }

  return {
    pump: pump,
    state: function () { return st; },
    /** What stopped it has been dealt with (room was made, or it is being
        thrown away): try again. */
    unblock: function () {
      st.blocked = '';
      st.text = '';
      return pump();
    },
    /** Now, not when the wait is over: the phone is back on the network. */
    now: function () {
      if (timer && opts.cancel) { opts.cancel(timer); timer = null; }
      return pump();
    },
  };
}

/**
 * After a reload, a page closed and opened again, or Douglas refusing more:
 * what the phone still holds of a recording, and what may be done about
 * it. Never the microphone taken back by itself.
 *   meta      what the phone wrote down of it (null: nothing)
 *   left      how many pieces of its sound are still here
 *   answer    Douglas's account of that session (null: he could not be asked)
 *   blocked   why Douglas takes no more of it, if he has said so
 */
export function resumePlan(meta, left, answer, blocked) {
  if (!meta) return null;
  var n = left + ' piece' + (left === 1 ? '' : 's'), are = left === 1 ? ' is ' : ' are ';
  if (blocked === 'no room') {
    return { kind: 'full', acts: ['retry', 'discard'],
             text: 'Douglas has no room for more sound' + (left ? ', and ' + n + ' of this recording' + are + 'kept here' : '') +
                   '. Delete a meeting, then try again.' };
  }
  if (blocked === 'over') {
    return { kind: 'late', acts: ['forget'],
             text: 'Douglas closed that recording before the last ' + n + ' arrived. What did not arrive is still on this ' +
                   'phone, and cannot be added to it.' };
  }
  if (blocked === 'gone') {
    return { kind: 'gone', acts: ['forget'],
             text: 'A recording begun on this phone is no longer on Douglas' +
                   (left ? ': ' + n + ' of its sound' + are + 'here, with nowhere to go.' : '.') };
  }
  if (meta.stopped || meta.cancelled) {
    return { kind: 'sending', acts: [],
             text: meta.cancelled ? 'The recording is being thrown away.'
               : left ? 'The last ' + n + ' of a recording' + are + 'being sent to Douglas.' : 'A recording is being closed on Douglas.' };
  }
  if (!answer) {
    return { kind: 'unasked', acts: left ? ['discard'] : [],
             text: 'A recording was begun on this phone' + (left ? ', and ' + n + ' of it' + are + 'still here' : '') +
                   '. Douglas cannot be asked about it right now.' };
  }
  var s = answer.ok && answer.session;
  if (!s) return resumePlan(meta, left, null, 'gone');
  if (s.state === 'recording' || s.state === 'paused') {
    return { kind: 'live', acts: ['resume', 'finish', 'discard'],
             text: 'A recording begun on this phone is still open on Douglas, and this page is not listening. ' +
                   (left ? n + ' of it' + are + 'here, not yet sent. ' : '') +
                   'Record on, send what there is and finish, or throw it away.' };
  }
  if (s.stage) return left ? resumePlan(meta, left, null, 'over') : { kind: 'done', acts: [], text: '' };
  return { kind: 'unsent', acts: ['finish', 'discard'],
           text: 'A recording begun on this phone was stopped' +
                 (left ? ', and ' + n + ' of it' + are + 'here, not yet sent.' : '.') +
                 ' Send what there is and finish, or throw it away.' };
}

/* ── the recording itself: only where there is a microphone ────────────── */

/**
 * The phone's recorder. It owns the microphone while a recording is under
 * way and nothing else does.
 *   opts.store       from openStore
 *   opts.post(body)  to the meetings route
 *   opts.get(query)  from it
 *   opts.changed()   something to draw
 *   opts.done(id)    a recording was closed and all of it is on Douglas
 *   opts.AudioCtx, opts.media (navigator.mediaDevices), opts.wake (navigator.wakeLock)
 */
export function createRecorder(opts) {
  var meta = null, mic = null, lock = null, away = 0, primed = null, since = 0;
  var writes = Promise.resolve();
  var st = { state: 'idle', note: '', plan: null, left: 0, failing: false, blocked: '', kept: !!opts.store.kept };

  // Everything written to the phone goes in one line, in the order it was
  // asked: a piece is never numbered before the one before it is kept.
  function queue(fn) {
    writes = writes.then(fn, fn);
    return writes;
  }

  function save() {
    var m = meta;
    return queue(function () { return m && meta === m ? opts.store.setMeta(m) : null; });
  }

  var sender = createSender({
    store: opts.store, post: opts.post,
    meta: function () { return meta; },
    save: save,
    clear: function () {
      meta = null;
      return queue(function () { return opts.store.clear(); });
    },
    later: function (fn, ms) { return setTimeout(fn, ms); },
    cancel: function (t) { clearTimeout(t); },
    changed: function (s) {
      st.left = s.left;
      st.failing = s.failing;
      st.blocked = s.blocked;
      if (s.done) {
        s.done = false;
        micOff();
        st.state = 'idle';
        st.plan = null;
        if (s.blocked) {
          st.note = s.text;
          s.blocked = st.blocked = '';
        } else if (!s.cancelled && opts.done) {
          opts.done(s.id);
        }
      } else if (s.blocked) {
        // Douglas takes no more of it: there is no use in listening on.
        micOff();
        st.state = 'left';
        plan();
      }
      draw();
    },
  });

  function draw() { if (opts.changed) opts.changed(); }

  function at() { return meta ? Math.max(0, (Date.now() - meta.t0ms) / 1000) : 0; }

  function wake(on) {
    if (!opts.wake) return;
    if (on && !lock) {
      opts.wake.request('screen').then(function (l) {
        lock = l;
        l.addEventListener('release', function () { if (lock === l) lock = null; });
      }, function () { /* the phone decides: the page says what to do about a dark screen */ });
    } else if (!on && lock) {
      try { lock.release(); } catch (e) { /* released already */ }
      lock = null;
    }
  }

  // A piece of sound, numbered now and written down on the phone before
  // anything else is done with it: when it began, and whether it is the last.
  function keep(pcm, endMs, last) {
    var m = meta;
    if (!m || !pcm.length) return writes;
    var p = { k: m.made++, t0: Math.max(0, (endMs - m.t0ms) / 1000 - pcm.length / RATE), last: !!last, pcm: pcm };
    return queue(function () {
      return opts.store.add(p).then(function () { return meta === m ? opts.store.setMeta(m) : null; })
        .then(function () { st.left++; sender.pump(); }, function () {
          st.note = 'This phone would not keep a piece of the recording: it has no room, or will not let the page have any.';
          draw();
        });
    });
  }

  function micOff() {
    var m = mic;
    mic = null;
    wake(false);
    if (!m) return null;
    if (m.node) {
      m.node.onaudioprocess = null;
      try { m.source.disconnect(); m.node.disconnect(); m.sink.disconnect(); } catch (e) { /* gone already */ }
    }
    if (m.stream) m.stream.getTracks().forEach(function (t) { t.stop(); });
    if (m.ctx && m.ctx.close) { try { m.ctx.close(); } catch (e) { /* closed already */ } }
    try { if (navigator.audioSession) navigator.audioSession.type = 'playback'; } catch (e) { /* its own business */ }
    return m;
  }

  // What the cutter still holds, kept as a short piece: at a pause, a stop,
  // or when the sound broke off.
  function flush(m, endMs, last) {
    return m && m.cut ? keep(m.cut.rest(), endMs, last) : writes;
  }

  function micOn() {
    var ctx = primed || new opts.AudioCtx();
    primed = null;
    if (ctx.state === 'suspended' && ctx.resume) ctx.resume();
    try { if (navigator.audioSession) navigator.audioSession.type = 'play-and-record'; } catch (e) { /* older phone */ }
    var mine = mic = { ctx: ctx, lastMs: 0 };
    // Speech as it is in the room: the phone's own cleaning is for a voice
    // held to the ear, and thins everyone else at the table.
    return opts.media.getUserMedia({ audio: { channelCount: 1, echoCancellation: false, noiseSuppression: false,
                                              autoGainControl: true } }).then(function (stream) {
      if (mic !== mine) { stream.getTracks().forEach(function (t) { t.stop(); }); return false; }
      mine.stream = stream;
      mine.resample = createResampler(ctx.sampleRate, RATE);
      mine.cut = createCutter(RATE * PIECE_S);
      mine.source = ctx.createMediaStreamSource(stream);
      mine.node = ctx.createScriptProcessor(4096, 1, 1);
      mine.node.onaudioprocess = function (e) {
        if (mic !== mine || st.state !== 'recording') return;
        var now = Date.now();
        // The sound broke off (the phone put the page to sleep): what was
        // held belongs before the break, and what comes now after it.
        if (mine.lastMs && now - mine.lastMs > 1500) flush(mine, mine.lastMs, false);
        mine.lastMs = now;
        mine.cut.push(mine.resample(e.inputBuffer.getChannelData(0))).forEach(function (piece) {
          keep(piece, now, false);
        });
      };
      // It has to lead somewhere to run at all, and that must not be the speaker.
      mine.sink = ctx.createGain();
      mine.sink.gain.value = 0;
      mine.source.connect(mine.node);
      mine.node.connect(mine.sink);
      mine.sink.connect(ctx.destination);
      // A phone call, another app, or the owner taking the microphone away.
      stream.getTracks().forEach(function (t) {
        t.addEventListener('ended', function () { if (mic === mine) api.pause('The microphone was taken away.'); });
      });
      wake(true);
      return true;
    }, function (err) {
      if (mic === mine) micOff();
      st.note = err && (err.name === 'NotAllowedError' || err.name === 'SecurityError')
        ? 'This page is not allowed the microphone. Allow it for this site in the browser\'s settings.'
        : 'The microphone would not start on this phone.';
      return false;
    });
  }

  function todo(t) {
    if (!meta) return writes;
    meta.todo = (meta.todo || []).concat([t]);
    return save().then(function () { sender.pump(); });
  }

  function plan() {
    var m = meta;
    if (!m) { st.plan = null; return Promise.resolve(); }
    return Promise.all([opts.store.count(), opts.get('op=session&id=' + encodeURIComponent(m.id))]).then(function (got) {
      if (meta !== m || st.state !== 'left') return;
      st.left = got[0];
      var answer = got[1] && (got[1].ok || got[1].why === 'unknown') ? got[1] : null;
      st.plan = resumePlan(m, got[0], answer, sender.state().blocked);
      if (st.plan && st.plan.kind === 'done') {
        meta = null;
        st.plan = null;
        st.state = 'idle';
        return queue(function () { return opts.store.clear(); });
      }
    }).then(draw);
  }

  var api = {
    view: function () {
      return { state: st.state, note: st.note, plan: st.plan, left: st.left, failing: st.failing,
               blocked: st.blocked, kept: st.kept, id: meta ? meta.id : '', elapsed: at(),
               private: !!(meta && meta.private) };
    },

    /** What the phone still holds, read once when the page opens. Sound
        already recorded goes on being sent; the microphone stays shut. */
    load: function () {
      return opts.store.meta().then(function (m) {
        meta = m;
        if (!meta) return;
        st.state = 'left';
        if (meta.stopped || meta.cancelled) sender.pump();
        return plan();
      });
    },

    /** Inside the press that begins the hold: a phone lets a page start
        sound only from a touch, and the hold ends a second after it. */
    prime: function () {
      if (primed || mic || !opts.AudioCtx) return;
      try {
        primed = new opts.AudioCtx();
        if (primed.state === 'suspended' && primed.resume) primed.resume();
      } catch (e) { primed = null; }
    },
    unprime: function () {
      if (primed && !mic) {
        try { primed.close(); } catch (e) { /* closed */ }
        primed = null;
      }
    },

    /** Those present have agreed: begin. Called from the end of the hold. */
    begin: function (title, priv) {
      if (st.state !== 'idle') return Promise.resolve();
      var id = sessionId();
      st.state = 'starting';
      st.note = '';
      draw();
      return opts.post({ op: 'start', id: id, scope: 'phone', consent: true, by: 'phone',
                         title: title || '', private: !!priv }).then(function (a) {
        if (!a || !a.ok || !a.session) {
          api.unprime();
          st.state = 'idle';
          st.note = (a && (a.text || a.message)) || 'Douglas did not answer: nothing is being recorded.';
          return draw();
        }
        meta = { id: id, started: a.session.started, t0ms: Date.now() - (a.session.elapsed_s || 0) * 1000,
                 made: 0, shift: 0, todo: [], private: !!priv };
        return save().then(micOn).then(function (ok) {
          if (!ok) {
            // Nothing was heard: the recording is taken back, so that no
            // screen goes on saying one is under way.
            meta.cancelled = true;
            meta.todo = [{ op: 'cancel' }];
            st.state = 'left';
            st.plan = resumePlan(meta, 0, null, '');
            return save().then(function () { sender.pump(); });
          }
          since = Date.now();
          st.state = 'recording';
        }).then(draw);
      });
    },

    pause: function (why) {
      if (st.state !== 'recording') return Promise.resolve();
      var m = micOff(), now = Date.now();
      st.state = 'paused';
      st.note = typeof why === 'string' ? why : '';
      draw();
      flush(m, now, false);
      return todo({ op: 'pause', at: at() });
    },

    /** A touch: the microphone is taken again, by the owner's hand. */
    resume: function () {
      if (!meta || mic) return Promise.resolve();
      if (st.state !== 'paused' && !(st.state === 'left' && st.plan && st.plan.kind === 'live')) return Promise.resolve();
      st.note = '';
      return micOn().then(function (ok) {
        if (!ok) return draw();
        since = Date.now();
        st.state = 'recording';
        st.plan = null;
        draw();
        // After a reload the service may be recording or paused: it is told
        // to go on either way, and one that was going on says so.
        return todo({ op: 'resume', at: at() });
      });
    },

    mark: function (note) {
      if (st.state !== 'recording' && st.state !== 'paused') return Promise.resolve();
      return todo({ op: 'bookmark', at: at(), note: note || '' });
    },

    /** Over: the microphone is let go at once, and what is left is sent. */
    stop: function () {
      if (!meta || meta.stopped || meta.cancelled) return Promise.resolve();
      var m = micOff(), now = Date.now();
      st.state = 'stopping';
      st.plan = null;
      draw();
      flush(m, now, true);
      meta.stopped = true;
      return todo({ op: 'stop' });
    },

    /** Thrown away: here at once, and on Douglas as soon as he can be told. */
    discard: function () {
      if (!meta) return Promise.resolve();
      micOff();
      meta.cancelled = true;
      meta.stopped = false;
      meta.todo = [{ op: 'cancel' }];
      st.state = 'left';
      st.plan = resumePlan(meta, 0, null, '');
      draw();
      queue(function () { return opts.store.dropAll(); });
      return save().then(function () { return sender.unblock(); });
    },

    /** What is here has nowhere to go: forgotten, on this phone only. */
    forget: function () {
      micOff();
      meta = null;
      st.state = 'idle';
      st.plan = null;
      st.note = '';
      sender.state().blocked = st.blocked = '';
      return queue(function () { return opts.store.clear(); }).then(draw);
    },

    /** Every frame of his state: a recording stopped from another screen
        is stopped here too, and the microphone let go. */
    heard: function (cur) {
      if (!meta || meta.stopped || (st.state !== 'recording' && st.state !== 'paused') || Date.now() - since < 6000) {
        away = 0;
        return;
      }
      var mine = cur && cur.id === meta.id && (cur.state === 'recording' || cur.state === 'paused');
      away = mine || cur === undefined ? 0 : away + 1;
      if (away >= 2) {
        away = 0;
        st.note = 'The recording was stopped from another screen.';
        api.stop();
      }
    },

    /** The page is in front again: is the phone still holding the screen
        awake, and is there anything to send? */
    front: function () {
      if (st.state === 'recording') wake(true);
      if (meta) sender.now();
      if (st.state === 'left') plan();
    },

    retry: function () {
      st.state = meta && meta.stopped ? 'stopping' : 'left';
      return sender.unblock().then(function () { if (st.state === 'left') return plan(); });
    },
  };
  return api;
}

/* ── the view: both screens ────────────────────────────────────────────── */

function el(tag, cls, text) {
  var e = document.createElement(tag);
  if (cls) e.className = cls;
  if (text != null) e.textContent = text;
  return e;
}

function button(cls, text, fire) {
  var b = el('button', cls);
  b.type = 'button';
  b.appendChild(el('span', '', text));
  if (fire) b.addEventListener('click', fire);
  return b;
}

function holdButton(cls, text, fire) {
  var b = el('button', cls + ' hold-btn');
  b.type = 'button';
  b.appendChild(el('i', 'hold'));
  b.appendChild(el('span', '', text));
  wireHold(b, fire);
  return b;
}

/**
 * Meetings, in `host`.
 *   opts.get(path), opts.post(path, body)   the screen's own way of asking deck-api
 *   opts.type(title, text, save)            where the screen has no keyboard of its own
 *   opts.count                              an element for how many wait for a yes
 *   opts.recorder                           the phone's, where the page may have the microphone
 *   opts.why                                why this screen cannot record, said where the button would be
 *   opts.pdf(id, what)                      where the screen can save a file: resolves to {ok, name, url} or {ok: false, text}
 * Returns { refresh(), frame(secretary), close() }.
 */
export function meetingsView(host, opts) {
  var rec = opts.recorder || null;
  var recBox = el('div', 'mt-rec'), note = el('div', 'mem-note'), list = el('div', 'mt-list');
  var detail = el('div', 'mt-detail'), foot = el('div', 'mt-foot'), micBox = el('div', 'mt-mic');
  var open = '', lastList = '', lastRec = '', over = null, heard = { cur: null, at: 0 }, sheet = null, timer = null;
  var shown = 0, mic = null, lastMic = null;
  host.classList.add('mtv');
  host.innerHTML = '';
  [recBox, note, micBox, list, detail, foot].forEach(function (e) { host.appendChild(e); });
  micBox.hidden = true;
  detail.hidden = true;

  function get(query) { return opts.get(ROUTE + '?' + query); }
  function post(body) { return opts.post(ROUTE, body); }

  function say(a, good) {
    note.classList.toggle('bad', !(a && a.ok));
    note.textContent = a && a.ok ? (good || a.text || '') : (a && (a.text || a.message)) || 'node1 did not answer';
    return !!(a && a.ok);
  }

  /* -- the recording ---------------------------------------------------- */

  /** `house`: with the house's microphones, begun here and recorded on Douglas;
      otherwise with this phone's own. */
  function consentSheet(house) {
    var box = el('div', 'mt-sheet');
    box.appendChild(el('b', '', 'BEFORE YOU RECORD'));
    box.appendChild(el('p', '', 'Everyone who can be heard has to know that this is being recorded, and to have ' +
                                'agreed to it. Say so out loud before you hold the button.'));
    if (house) {
      box.appendChild(el('p', '', 'It is recorded with DougVoice\'s microphone, where that stands in the house. ' +
                                  'Douglas says nothing aloud, and takes no press, until it is over.'));
    }
    box.appendChild(el('p', 'mt-dim', (over && over.keeps ? over.keeps + ' ' : '') +
                                      'It shows on every screen while it goes on, and can be stopped from any of them.'));
    var title = el('input', 'mt-title');
    title.type = 'text';
    title.maxLength = 80;
    title.placeholder = 'what it is about (if you like)';
    title.autocomplete = 'off';
    box.appendChild(title);
    var priv = el('label', 'mt-priv'), tick = el('input');
    tick.type = 'checkbox';
    priv.appendChild(tick);
    priv.appendChild(el('span', '', 'PRIVATE: written down on Douglas only, never on the workstation, and nothing ' +
                                    'is proposed from it'));
    box.appendChild(priv);
    var acts = el('div', 'mem-acts');
    var go = holdButton('go', 'THEY HAVE AGREED · HOLD TO RECORD', function () {
      sheet = null;
      if (!house) return rec.begin(title.value.trim(), tick.checked);
      post({ op: 'start', id: sessionId(), scope: 'house', consent: true, by: opts.by || 'panel',
             title: title.value.trim(), private: tick.checked }).then(function (a) {
        say(a, 'Recording, with the house\'s microphones.');
        refresh();
      });
      paintRec(true);
    });
    // The sound has to be started inside a touch, and the hold ends after one.
    if (!house) go.addEventListener('pointerdown', function () { rec.prime(); });
    acts.appendChild(go);
    acts.appendChild(button('', 'NOT NOW', function () { sheet = null; if (rec) rec.unprime(); paintRec(true); }));
    box.appendChild(acts);
    return box;
  }

  function paintRec(force) {
    var v = rec ? rec.view() : null, cur = heard.cur;
    var mark = recMark(cur, heard.at, Date.now());
    var mine = v && (v.state === 'recording' || v.state === 'paused' || v.state === 'starting' || v.state === 'stopping');
    var key = JSON.stringify([v && [v.state, v.note, v.plan, v.left, v.failing, v.blocked], mark && [mark.state, mark.scope],
                              cur && cur.id, !!sheet, over && [over.absent, over.error, over.full]]);
    var live = recBox.querySelector('.mt-count');
    if (!force && key === lastRec) {
      if (live) live.textContent = mine && v.state !== 'starting' ? (v.state === 'paused' ? 'PAUSED ' : 'REC ') + count(v.elapsed)
        : mark ? mark.text : '';
      return;
    }
    // A button being held is not taken from under the finger: the next telling draws it.
    if (!force && recBox.querySelector('.arming')) return;
    lastRec = key;
    recBox.innerHTML = '';
    recBox.dataset.state = mine ? v.state : mark ? mark.state : 'none';
    if (sheet) { recBox.appendChild(sheet); return; }
    var acts = el('div', 'mem-acts');
    if (mine) {
      recBox.appendChild(el('div', 'mt-count', v.state === 'starting' ? 'STARTING…'
        : v.state === 'stopping' ? 'STOPPED' : (v.state === 'paused' ? 'PAUSED ' : 'REC ') + count(v.elapsed)));
      recBox.appendChild(el('div', 'mt-dim', v.state === 'stopping'
        ? (v.left ? v.left + ' piece' + (v.left === 1 ? '' : 's') + ' still to send to Douglas' +
                    (v.failing ? ': he is not answering, and they are kept here until he does' : '')
                  : 'the last of it is on its way to Douglas')
        : v.state === 'paused' ? 'This phone is not listening.'
        : 'This phone is listening' + (v.private ? ' · private' : '') +
          (v.left > 1 ? ' · ' + v.left + ' pieces here, not yet on Douglas' : '') +
          (v.failing ? ' · Douglas is not answering: the sound is kept here until he does' : '') +
          (v.kept ? '' : ' · this phone will not keep unsent sound if the page is closed')));
      if (v.state === 'recording') {
        acts.appendChild(button('warn', 'PAUSE', function () { rec.pause(); }));
        acts.appendChild(button('', 'MARK THIS PLACE', function () { rec.mark('').then(function () { note.textContent = 'Marked.'; }); }));
      } else if (v.state === 'paused') {
        acts.appendChild(button('go', 'RECORD ON', function () { rec.resume(); }));
      }
      if (v.state === 'recording' || v.state === 'paused') {
        acts.appendChild(holdButton('warn', 'HOLD TO STOP', function () { rec.stop(); }));
      }
    } else if (v && v.plan && v.plan.kind !== 'done') {
      recBox.appendChild(el('div', 'mt-plan', v.plan.text));
      v.plan.acts.forEach(function (a) {
        if (a === 'resume') acts.appendChild(button('go', 'RECORD ON', function () { rec.resume(); }));
        if (a === 'finish') acts.appendChild(button('', 'SEND IT AND FINISH', function () { rec.stop(); }));
        if (a === 'discard') acts.appendChild(holdButton('bad', 'HOLD TO THROW AWAY', function () { rec.discard(); }));
        if (a === 'forget') acts.appendChild(holdButton('bad', 'HOLD TO CLEAR IT FROM THIS PHONE', function () { rec.forget(); }));
        if (a === 'retry') acts.appendChild(button('', 'TRY AGAIN', function () { rec.retry(); }));
      });
    } else if (mark) {
      // Under way, and not by this screen: said, and stoppable.
      recBox.appendChild(el('div', 'mt-count', mark.text));
      var house = mark.scope === 'house';
      recBox.appendChild(el('div', 'mt-dim', (!house ? 'A phone is listening.'
        : mark.state === 'paused' ? 'The house\'s microphones are not listening.' : 'The house\'s microphones are listening.') +
        (mark.state === 'interrupted' ? ' No sound has arrived for some time.' : '') +
        (mark.asked ? ' It has been going a long time: is it still wanted?' : '')));
      // A phone's recording is paused and marked on that phone; the house's has no screen of its own.
      if (house && mark.state === 'paused') {
        acts.appendChild(button('go', 'RECORD ON', function () {
          post({ op: 'resume', id: cur.id }).then(function (a) { say(a, 'Recording.'); refresh(); });
        }));
      } else if (house) {
        acts.appendChild(button('warn', 'PAUSE', function () {
          post({ op: 'pause', id: cur.id }).then(function (a) { say(a, 'Paused.'); refresh(); });
        }));
        acts.appendChild(button('', 'MARK THIS PLACE', function () {
          post({ op: 'bookmark', id: cur.id, note: '' }).then(function (a) { say(a, 'Marked.'); });
        }));
      }
      acts.appendChild(holdButton('warn', 'HOLD TO STOP', function () {
        post({ op: 'stop', id: cur.id }).then(function (a) { say(a, 'Stopped.'); refresh(); });
      }));
    } else if (over && !over.absent && !over.error) {
      if (rec) {
        var start = button('go', 'RECORD A MEETING', function () { sheet = consentSheet(); paintRec(true); });
        start.disabled = !!over.full;
        acts.appendChild(start);
      }
      if (over.house) {
        // Switched on on Douglas (SECRETARY_HOUSE): any screen may begin one, since none of them is its microphone.
        var hs = button(rec ? '' : 'go', 'RECORD WITH THE HOUSE\'S MICROPHONES', function () {
          sheet = consentSheet(true);
          paintRec(true);
        });
        hs.disabled = !!over.full;
        acts.appendChild(hs);
      } else if (!rec && opts.why) {
        recBox.appendChild(el('div', 'mt-dim', opts.why));
      }
      if (over.full && acts.children.length) {
        recBox.appendChild(el('div', 'mt-dim bad', 'There is no room for more sound: delete a meeting first.'));
      }
    }
    if (v && v.note && !sheet) recBox.appendChild(el('div', 'mem-note bad', v.note));
    if (acts.children.length) recBox.appendChild(acts);
  }

  /* -- the house's microphone ------------------------------------------- */

  function paintMic(force) {
    var v = opts.mute ? micView(mic) : null;
    var key = JSON.stringify([v, !!open]);
    if (!force && key === lastMic) return;
    if (!force && micBox.querySelector('.arming')) return;     // not from under a finger
    lastMic = key;
    micBox.innerHTML = '';
    micBox.hidden = !v || !!open;
    if (micBox.hidden) return;
    micBox.appendChild(el('div', 'lbl', 'THE HOUSE\'S MICROPHONE'));
    micBox.appendChild(el('div', 'mt-dim' + (v.warn ? ' bad' : ''), v.text));
    var acts = el('div', 'mem-acts');
    function told(a) { say(a, a && a.ok ? (a.message === 'muted' ? 'Muted.' : 'No longer muted.') : ''); if (opts.changed) opts.changed(); }
    // A touch takes away, a hold gives back.
    if (v.muted) acts.appendChild(holdButton('go', 'HOLD TO UN-MUTE', function () { opts.mute(false).then(told); }));
    else if (v.canMute) acts.appendChild(button('warn', 'MUTE IT', function () { opts.mute(true).then(told); }));
    if (acts.children.length) micBox.appendChild(acts);
  }

  /* -- the list --------------------------------------------------------- */

  function paintList() {
    var key = JSON.stringify([over, open]);
    if (key === lastList) return;
    lastList = key;
    list.innerHTML = '';
    foot.textContent = '';
    if (opts.count) opts.count.textContent = over && over.waiting ? String(over.waiting) : '';
    if (!over) return;
    if (over.absent || over.error) {
      list.appendChild(el('div', 'mem-empty' + (over.error ? ' bad' : ''), over.absent ? over.text : over.error));
      return;
    }
    list.hidden = !!open;
    if (!over.rows.length) list.appendChild(el('div', 'mem-empty', 'No meeting has been recorded.'));
    over.rows.forEach(function (r) {
      var row = el('button', 'mt-row ' + (r.cls || ''));
      row.type = 'button';
      row.appendChild(el('b', '', r.name + (r.private ? ' · private' : '')));
      row.appendChild(el('small', '', (r.length ? r.length + ' · ' : '') + r.line));
      row.addEventListener('click', function () { show(r.id); });
      list.appendChild(row);
    });
    over.gone.forEach(function (g) { list.appendChild(el('div', 'mt-gone', g)); });
    foot.textContent = over.keeps + (over.compute ? '' : ' Nothing is set to write a meeting down.') +
      (over.model ? '' : ' Nothing is set to summarize one.');
  }

  function refresh() {
    return get('op=overview').then(function (o) {
      over = overviewView(o);
      if (o && o.ok) heard = { cur: o.current || null, at: Date.now() };
      paintList();
      paintRec();
      // A meeting that is open and still being made is read again, though
      // not from under a finger that is holding or typing.
      if (open && shownBusy && !detail.querySelector('.arming, .mt-edit, input.mt-title')) show(open, true);
    });
  }

  /* -- one meeting ------------------------------------------------------ */

  var shownBusy = false;

  function line(l) {
    var row = el('div', 'mt-line');
    row.appendChild(el('span', 'mt-at', l.at));
    row.appendChild(el('span', 'mt-said', l.text));
    return row;
  }

  function more(id, from, into, btn) {
    return get('op=transcript&id=' + encodeURIComponent(id) + '&from=' + from + '&limit=' + PAGE).then(function (t) {
      if (!t || !t.ok) { say(t); return; }
      if (open !== id) return;
      t.lines.forEach(function (l) { into.appendChild(line(l)); });
      shown = from + t.lines.length;
      btn.hidden = !t.more;
      (t.missing || []).forEach(function (m) {
        if (!from) into.parentNode.insertBefore(el('div', 'mt-miss', 'From ' + count(m.t0) + ' for ' + span(m.len) +
          ': could not be written down' + (m.why ? ' (' + m.why + ')' : '')), into);
      });
      if (!from && !t.lines.length) into.appendChild(el('div', 'mem-empty', 'Nothing has been written down yet.'));
    });
  }

  function candidate(id, c) {
    var v = candidateView(c), row = el('div', 'mt-cand ' + v.state);
    row.appendChild(el('span', 'mem-k', v.kind + (v.stamp ? ' · ' + v.stamp : '')));
    row.appendChild(el('div', 'mem-t', v.text + (v.due ? ' · by ' + v.due : '')));
    if (v.said) row.appendChild(el('div', 'mem-p', v.said));
    var acts = el('div', 'mem-acts');
    function answered(a) {
      say(a, a && a.ok && a.memory ? 'It is in his memory.' : '');
      show(id, true);
      refresh();
    }
    v.acts.forEach(function (a) {
      if (a === 'approve') {
        acts.appendChild(holdButton('go', 'HOLD TO PUT IN HIS MEMORY', function () {
          post({ op: 'approve', id: id, n: v.n }).then(answered);
        }));
      } else if (a === 'reword') {
        acts.appendChild(button('', 'REWORD', function () {
          var save = function (text) {
            text = (text || '').trim();
            if (text) post({ op: 'approve', id: id, n: v.n, text: text }).then(answered);
          };
          if (opts.type) opts.type('AS IT SHOULD BE REMEMBERED', v.text, save);
          else {
            var box = el('textarea', 'mt-edit');
            box.value = v.text;
            box.maxLength = 240;
            row.insertBefore(box, acts);
            acts.innerHTML = '';
            acts.appendChild(holdButton('go', 'HOLD TO PUT THIS IN HIS MEMORY', function () { save(box.value); }));
            acts.appendChild(button('', 'CANCEL', function () { show(id, true); }));
          }
        }));
      } else if (a === 'dismiss') {
        acts.appendChild(button('warn', 'DISMISS', function () {
          post({ op: 'dismiss', id: id, n: v.n }).then(answered);
        }));
      }
    });
    if (acts.children.length) row.appendChild(acts);
    return row;
  }

  function show(id, again) {
    open = id;
    lastList = '';
    paintList();
    paintMic();
    detail.hidden = false;
    if (!again) { detail.innerHTML = ''; detail.appendChild(el('div', 'mem-empty', 'Reading…')); note.textContent = ''; }
    var q = 'id=' + encodeURIComponent(id);
    return Promise.all([get('op=session&' + q), get('op=summary&' + q)]).then(function (got) {
      if (open !== id) return;
      var a = got[0], m = got[1];
      detail.innerHTML = '';
      var back = button('mt-back', '‹ ALL MEETINGS', close);
      detail.appendChild(back);
      if (!a || !a.ok) {
        detail.appendChild(el('div', 'mem-empty bad', (a && a.text) || 'node1 did not answer'));
        shownBusy = false;
        return;
      }
      var s = a.session, where = sessionLine(s);
      shownBusy = where.cls === 'busy' || where.cls === 'live';
      detail.appendChild(el('b', 'mt-name', sessionName(s)));
      detail.appendChild(el('div', 'mt-where ' + (where.cls || ''), where.text));
      sessionFacts(a).forEach(function (f) { detail.appendChild(el('div', 'mem-p', f)); });
      (a.timeline || []).forEach(function (e) {
        if (e.kind === 'bookmark') detail.appendChild(el('div', 'mt-mark', count(e.at) + ' · marked' + (e.note ? ': ' + e.note : '')));
      });

      var sum = m && m.ok && m.summary;
      if (sum) {
        detail.appendChild(el('div', 'lbl', (sum.by === 'extractive' || sum.by === 'synthesis') ? 'EXECUTIVE SUMMARY' : 'SUMMARY'));
        if (sum.state === 'done' || sum.state === 'partial') {
          if (sum.why) detail.appendChild(el('div', 'mt-where warn', sum.why));
          detail.appendChild(el('div', 'mt-sum', sum.text));
          var c = sum.counts || {}, d = c.dropped || {}, dropped = Object.keys(d).reduce(function (n, k) { return n + d[k]; }, 0);
          if (sum.by === 'extractive' || sum.by === 'synthesis') {
            detail.appendChild(el('div', 'mem-p', (m.items || []).length + ' verified findings from ' +
              sum.parts_done + ' of ' + sum.parts + ' transcript sections. ' + dropped + ' proposals failed evidence checks.'));
          } else {
            detail.appendChild(el('div', 'mem-p', 'Written by the model on Douglas from ' + (c.kept || 0) + ' note' +
              (c.kept === 1 ? '' : 's') + ', each checked against the lines it names' +
              (dropped ? '; ' + dropped + ' it proposed did not hold up and were left out' : '') + '.'));
          }
          var report = m.report && m.report.sections;
          (report || []).forEach(function (group) {
            if (group.kind === 'executive') return;
            detail.appendChild(el('div', 'lbl', group.title));
            group.claims.forEach(function (claim) {
              if (!claim.text || !claim.times || !claim.times.length) return;
              var row = el('div', 'mt-item');
              row.appendChild(el('span', 'mt-at', claim.times.map(count).join(', ')));
              row.appendChild(el('span', 'mt-said', claim.text + (claim.owner ? ' · ' + claim.owner : '') +
                (claim.due ? ' · by ' + claim.due : '')));
              detail.appendChild(row);
            });
          });
          var sections = report ? [] : m.sections || [{ title: '', items: (m.items || []).map(function (it) { return it.n; }) }];
          var notes = new Map((m.items || []).map(function (it) { return [it.n, it]; }));
          sections.forEach(function (section) {
            if (section.title) detail.appendChild(el('div', 'lbl', section.title));
            section.items.forEach(function (n) {
              var it = notes.get(n);
              if (!it) return;
              var row = el('div', 'mt-item');
              row.appendChild(el('span', 'mt-at', (it.times || []).map(count).join(', ') || it.stamp));
              row.appendChild(el('span', 'mt-said', (section.title ? '' : it.kind.toUpperCase() + ' · ') + it.text +
                (it.owner ? ' · ' + it.owner : '') + (it.due ? ' · by ' + it.due : '') +
                (it.superseded_at != null ? ' · superseded at ' + count(it.superseded_at) : '')));
              detail.appendChild(row);
            });
          });
        } else {
          detail.appendChild(el('div', 'mem-p', sum.state === 'none' ? 'Not summarized' + (sum.why ? ': ' + sum.why : '') + '.'
            : 'Being summarized' + (sum.parts ? ' · part ' + Math.min(sum.parts, (sum.parts_done || 0) + 1) + ' of ' + sum.parts : '') +
              (sum.why ? ' · ' + sum.why : '') + '.'));
        }
        if ((m.candidates || []).length) {
          detail.appendChild(el('div', 'lbl', 'PROPOSED FOR HIS MEMORY'));
          detail.appendChild(el('div', 'mem-p', 'Nothing of a meeting is in his memory unless you put it there.'));
          m.candidates.forEach(function (cnd) { detail.appendChild(candidate(id, cnd)); });
        }
      }

      if (s.stage) {
        detail.appendChild(el('div', 'lbl', m && m.report ? 'APPENDIX · FULL TIMESTAMPED TRANSCRIPT' : 'WHAT WAS SAID'));
        var lines = el('div', 'mt-lines'), btn = button('mem-more', 'MORE', function () { more(id, shown, lines, btn); });
        detail.appendChild(lines);
        detail.appendChild(btn);
        btn.hidden = true;
        more(id, 0, lines, btn);
      }

      var acts = el('div', 'mem-acts');
      var live = s.state === 'recording' || s.state === 'paused';
      acts.appendChild(button('', 'RENAME', function () {
        var save = function (t) {
          post({ op: 'title', id: id, title: (t || '').trim() }).then(function (r) { say(r); show(id, true); refresh(); });
        };
        if (opts.type) return opts.type('WHAT IT WAS ABOUT', s.title || '', save);
        var box = el('input', 'mt-title');
        box.type = 'text';
        box.maxLength = 80;
        box.value = s.title || '';
        acts.innerHTML = '';
        detail.insertBefore(box, acts);
        acts.appendChild(button('go', 'SAVE', function () { save(box.value); }));
        acts.appendChild(button('', 'CANCEL', function () { show(id, true); }));
        box.focus();
      }));
      if (!s.private) {
        acts.appendChild(button('', 'MAKE PRIVATE', function () {
          post({ op: 'private', id: id, on: true }).then(function (r) { say(r); show(id, true); refresh(); });
        }));
      }
      if (!live && (s.stage === 'failed' || s.holes)) {
        acts.appendChild(button('', 'TRY WRITING IT DOWN AGAIN', function () {
          post({ op: 'again', id: id }).then(function (r) { say(r); show(id, true); refresh(); });
        }));
      }
      if (s.stage === 'ready' && s.lines && over && over.model) {
        acts.appendChild(button('', sum && (sum.state === 'done' || sum.state === 'partial') ? 'SUMMARIZE AGAIN' : 'SUMMARIZE', function () {
          post({ op: 'summarize', id: id }).then(function (r) { say(r); show(id, true); refresh(); });
        }));
      }
      if (!s.stage && !live) {
        acts.appendChild(button('', 'WRITE DOWN WHAT IS THERE', function () {
          post({ op: 'finish', id: id }).then(function (r) { say(r); show(id, true); refresh(); });
        }));
      }
      // As a document, where this screen has somewhere to save one.
      var filed = el('div', 'mt-filed');
      if (opts.pdf && !live && (s.lines || sum)) {
        acts.appendChild(button('', 'SAVE AS PDF', function () { hand(id, 'all', filed); }));
        if (s.lines && sum && (sum.state === 'done' || sum.state === 'partial')) {
          acts.appendChild(button('', 'PDF OF THE NOTES ONLY', function () { hand(id, 'notes', filed); }));
        }
      }
      if (!live) {
        acts.appendChild(holdButton('bad', 'HOLD TO DELETE: SOUND, WORDS AND ALL', function () {
          post({ op: 'delete', id: id }).then(function (r) {
            if (say(r, 'Deleted.')) close();
            refresh();
          });
        }));
      }
      detail.appendChild(acts);
      detail.appendChild(filed);
    });
  }

  /* The meeting as a PDF: asked for, and then offered to be saved. The
     offer stays where it is, to be touched, since not every phone saves a
     file that a page hands it without being asked twice. */
  function hand(id, what, into) {
    into.classList.remove('bad');
    into.textContent = 'Making the document…';
    opts.pdf(id, what).then(function (r) {
      if (open !== id) return;
      into.textContent = '';
      if (!r || !r.ok) {
        into.classList.add('bad');
        into.textContent = (r && r.text) || 'node1 did not answer';
        return;
      }
      var a = el('a', 'mt-file', 'SAVE ' + r.name);
      a.href = r.url;
      a.download = r.name;
      into.appendChild(a);
      a.click();
    });
  }

  function close() {
    open = '';
    shownBusy = false;
    detail.hidden = true;
    detail.innerHTML = '';
    lastList = '';
    paintList();
    paintMic();
  }

  // The count goes on between tellings, on whichever screen this is.
  timer = setInterval(function () { paintRec(); }, 1000);

  return {
    refresh: refresh,
    /** His state, as every frame of it has it: for the count, and so that
        a recording stopped elsewhere is stopped here. */
    frame: function (sec) {
      if (sec && sec.ok) heard = { cur: sec.current || null, at: Date.now() };
      if (rec) rec.heard(sec && sec.ok ? (sec.current || null) : undefined);
      paintRec();
    },
    /** Who has the house's microphone (`voice.audio`), as every frame has it. */
    mic: function (audio) { mic = audio || null; paintMic(); },
    paint: function () { paintRec(true); },
    open: function (id) { return show(id); },
    close: function () { if (timer) clearInterval(timer); close(); },
  };
}
