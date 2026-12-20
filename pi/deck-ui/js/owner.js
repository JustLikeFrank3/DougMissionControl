/* owner.js — the two things only the owner's screens do to Douglas.

   An answer. What he may not do without a yes (push, change the owner's
   records, forget, start a job made of somebody else's words) he reads back
   and leaves waiting. The yes can be said to him on the line it was asked
   on, or given here: a hold on APPROVE, bound to the number of exactly what
   was read back, or a tap on REFUSE. From the chat page a typed yes does
   not count at all, and here is the only place to give one.

   A page. Where he is set up to, he can ring the owner's phone about a
   change that is waiting. The card says so, and the owner can say they
   have seen it: SEEN is a tap, and it is not an answer. Nothing about a
   page approves, changes or refuses what is waiting; only the two buttons
   beside it do. What became of a change that was on this screen, answered
   here or anywhere else, stays up for a short while after.

   What his code editor has. In the editor's agent mode he hands the editor
   calls to its tools and the editor asks the owner, in the editor, before
   it runs what they have not allowed. When it has had them a while and not
   come back, the card says so, and where he has a doorbell the owner is
   paged. It has SEEN and nothing else: the answer is given in the editor,
   and no button here can give it.

   A switch. Each thing he could use, and whether he has it. A tap switches
   it off; switching it on again takes a hold. It is written down on
   Douglas by a program of its own that he cannot reach, and he finds out
   at his next turn. A switch takes a tool away, not a subject: with web
   pages or the search still on, he can read by them what the tool read.

   One view of each for the phone page and the panel, like memory.js. */

import { wireHold } from './ui.js';
import { fmtAgo } from './format.js';
import { cardView } from './fleet.js';

var WHERE = { webui: 'the chat page', editor: 'the code editor', phone: 'the phone', deck: 'the panel', voice: 'by voice', chat: 'a chat window' };
var WHAT = { push: 'A PUSH', job: 'A JOB', forget: 'FORGETTING', records: 'A CHANGE TO YOUR RECORDS' };
/* Where an answer or a "seen" was given, as it reads after the verb. */
var GIVEN = { phone: 'ON THE PHONE', deck: 'ON THE PANEL', voice: 'BY VOICE', chat: 'IN A CHAT WINDOW',
              webui: 'ON THE CHAT PAGE', editor: 'IN THE CODE EDITOR' };
/* What became of a change that waited. */
var HOW = { approved: 'APPROVED', refused: 'REFUSED', expired: 'NOT ANSWERED IN TIME · NOTHING WAS CHANGED',
            dropped: 'SET ASIDE · NOTHING WAS CHANGED' };
/* What became of what his code editor had. */
var HOW_EDITOR = { returned: 'THE EDITOR CAME BACK', left: 'THE EDITOR WENT ON TO SOMETHING ELSE',
                   expired: 'THE EDITOR DID NOT COME BACK · NO LONGER WAITED ON' };
/* Under what the editor has: where the answer is, and that this is a guess. */
var HANDED_SAYS = 'If the editor is asking you whether to run them, the answer is given there: nothing on this ' +
  'screen can give it. A tool that is still running looks the same from here.';
/* For how long an outcome stays on the screen that was showing the change. */
var OUTCOME_S = 30;
/* A page that no phone has been told of after this long is said to be late. */
var PAGE_LATE_S = 20;
/* What each tool is, in a few words, and whether it can change anything. */
export var TOOLS = [
  ['memory', 'his memory', 'notes and recalls'],
  ['fleet', 'the machines at home', 'reads'],
  ['camera', 'the Ring cameras', 'looks through the ones switched on under CAMERAS'],
  ['retro', 'Retro Lab', 'reads old drives into the archive; cannot remove from it'],
  ['self', 'his own machine', 'reads'],
  ['weather', 'the weather', 'reads'],
  ['news', 'the news', 'reads'],
  ['wikipedia', 'the Wikipedia lookup', 'reads; with web pages on he can still read its pages'],
  ['read_page', 'web pages', 'reads'],
  ['search', 'web search', 'reads; what is searched for leaves the house'],
  ['reddit', 'Reddit search', 'reads; what is searched for leaves the house'],
  ['look', 'looking at pictures', 'reads'],
  ['draw', 'drawing', 'makes pictures'],
  ['edit', 'editing pictures', 'makes pictures'],
  ['jobcontext', 'your records', 'changes them on a yes'],
  ['repo', 'the workshop', 'clones, runs jobs, pushes on a yes'],
  ['page_frank', 'paging you', 'rings your phone about a change that is waiting; cannot answer it'],
  ['walle', 'WALL-E', 'reads; a clean, a pause or a dock, as his own card allows']
];

function el(tag, cls, text) {
  var e = document.createElement(tag);
  if (cls) e.className = cls;
  if (text != null) e.textContent = text;
  return e;
}

/** How long a change still waits, in the few words there is room for. */
export function left(until, now) {
  var s = Math.floor((+until || 0) - now);
  if (!(s > 0)) return 'no longer waiting';
  return (s >= 60 ? Math.floor(s / 60) + ' m ' : '') + (s % 60) + ' s left';
}

/** The line over a change that is waiting: what it is and where it was asked for. */
export function waitingHead(p) {
  return (WHAT[p && p.kind] || 'A CHANGE') + ' · asked on ' + (WHERE[p && p.via] || 'another line');
}

/** The line over what his code editor has of his: how many calls, and
    that it has not come back with them. Never which calls. */
export function handedHead(h) {
  var n = h && h.calls > 0 ? h.calls : 0;
  return 'YOUR CODE EDITOR HAS ' + (n ? n + (n === 1 ? ' CALL' : ' CALLS') : 'CALLS') + ' OF HIS · IT HAS NOT COME BACK';
}

/** For how long something has been so, as a count that can tick: 0:07,
    2:41, 1:02:03. '' where it is not known since when. */
export function waited(since, now) {
  if (!since) return '';
  var s = Math.max(0, Math.floor(now - since));
  var two = function (n) { return (n < 10 ? '0' : '') + n; };
  var h = Math.floor(s / 3600), m = Math.floor(s % 3600 / 60);
  return (h ? h + ':' + two(m) : m) + ':' + two(s % 60);
}

/** How a change that is waiting stands with the owner. 'none': nothing
    waits. 'waiting': it waits, and he has not rung. 'paged': he has rung,
    and nobody has said they saw it. 'seen': the owner has. There is no
    state here for an answer: a page is not one, and an answered change is
    not waiting. Takes the change as his status has it, or the short of it
    that every frame carries. */
export function pageState(p) {
  if (!p || !p.id) return 'none';
  var g = p.page;
  if (!g || !g.at) return 'waiting';
  return g.acked ? 'seen' : 'paged';
}

/** The page about a change, in a line: when he rang, whether it reached a
    phone, and whether the owner has said they saw it. '' with no page. */
export function pageLine(p, now) {
  var st = pageState(p);
  if (st !== 'paged' && st !== 'seen') return '';
  var g = p.page, sent = g.sent, line = 'HE PAGED YOU ' + waited(g.at, now) + ' AGO';
  if (st === 'seen') {
    return line + ' · SEEN' + (GIVEN[g.acked_via] ? ' ' + GIVEN[g.acked_via] : '') + ' ' + waited(g.acked, now) + ' AGO';
  }
  if (!sent) return line + (now - g.at > PAGE_LATE_S ? ' · NOT DELIVERED TO A PHONE YET' : ' · ON ITS WAY TO YOUR PHONE');
  if (!sent.to) return line + ' · IT REACHED NO PHONE' + (sent.of ? '' : ': NONE IS REGISTERED');
  return line + ' · IT REACHED ' + (sent.of > 1 ? sent.to + ' OF ' + sent.of + ' PHONES' : 'YOUR PHONE');
}

/** The mark in the top bar while a change of his waits, whichever surface
    is up: that he is waiting, whether he has rung and whether that was
    seen, and for how long the change has waited. '' when nothing does.
    Kept short: the bar has little room, and where it was seen is on the card. */
export function cueText(w, now) {
  var st = pageState(w);
  if (st === 'none') return '';
  var t = waited(w.asked, now);
  // What waits at his code editor is said to be there: it is not answered here.
  return (st === 'paged' ? 'DOUGLAS PAGING' : 'DOUGLAS WAITING') + (w.what === 'editor' ? ' · EDITOR' : '') +
    (st === 'seen' ? ' · SEEN' : '') + (t ? ' · ' + t : '');
}

/** The same, in the two or three words there is room for under his name. */
export function cueShort(w) {
  var st = pageState(w);
  if (st !== 'none' && w.what === 'editor') {
    return { waiting: 'waiting at the editor', paged: 'paging you · the editor', seen: 'at the editor · seen' }[st];
  }
  return { none: '', waiting: 'waiting for a yes', paged: 'paging you', seen: 'waiting · seen' }[st];
}

/** What became of the change with this number, from the last few his
    status keeps: the row, or null. */
export function settledFor(settled, id) {
  var rows = (Array.isArray(settled) ? settled : []).filter(function (r) { return r && id && r.id === id; });
  return rows.length ? rows[rows.length - 1] : null;
}

/** What became of a change, in a line: approved or refused and where, or
    that nobody answered in time, or that it was set aside. */
export function settledLine(row) {
  if (row && row.kind === 'editor') return HOW_EDITOR[row.how] || '';
  if (!row || !HOW[row.how]) return '';
  var answered = row.how === 'approved' || row.how === 'refused';
  return HOW[row.how] + (answered && GIVEN[row.via] ? ' ' + GIVEN[row.via] : '');
}

/** How the requirements a job was handed stand, in a few words; '' for a
    job that was handed none. Counted here from each one's own state, so a
    job that ended with some left never reads as done. */
export function needsLine(report) {
  var needs = (report && report.needs) || [];
  if (!needs.length) return '';
  var count = function (s) { return needs.filter(function (n) { return n.state === s; }).length; };
  var done = count('done'), blocked = count('blocked'), pending = count('pending');
  var out = needs.length - done - blocked - pending;
  if (pending === needs.length) return needs.length + ' REQUIREMENT' + (needs.length === 1 ? '' : 'S');
  return done + ' OF ' + needs.length + ' DONE' + (out ? ' · ' + out + ' OUTSTANDING' : '')
    + (blocked ? ' · ' + blocked + ' BLOCKED' : '');
}

/** The job in his workshop, in a line: that it is under way and for how
    long, or that it ended and how long ago, and where it was handed
    requirements, how many of them are done. */
export function jobLine(job, now) {
  if (!job) return '';
  var needs = needsLine(job.report);
  return (job.running ? 'IN THE WORKSHOP · under way' + (job.began ? ' for ' + fmtAgo(job.began, now) : '')
    : 'IN THE WORKSHOP · ended ' + (job.ended ? fmtAgo(job.ended, now) + ' ago' : 'a while ago'))
    + (needs ? ' · ' + needs : '');
}

/** Does a job that has ended fall short of what it was handed? */
export function jobShort(job) {
  var needs = (job && job.report && job.report.needs) || [];
  return !!job && !job.running && needs.some(function (n) { return n.state !== 'done'; });
}

/** What a job was handed and what became of it, as rows to show under its
    line: [kind, text, state]. kind is 'k' (a heading), 'v' (text under
    it) or 'n' (a requirement, with its state). Whose words each is, is in
    the heading: the person's, the workshop's own record, or the worker's. */
export function jobRows(report) {
  var r = report || {}, rows = [];
  var add = function (k, v) { if (v) { rows.push(['k', k]); rows.push(['v', v]); } };
  add('ASKED', r.asked);
  add('WHERE', r.repo ? r.repo + (r.base_branch ? ' · from ' + r.base_branch : '')
    + (r.base ? ' @ ' + r.base : '') + (r.branch ? ' · on ' + r.branch : '') : '');
  (r.before || []).forEach(function (b, i) { add(i ? '' : 'SAID JUST BEFORE', b); });
  (r.context || []).forEach(function (c) { add('HANDED OVER WITH IT · ' + (c.from || 'the conversation'), c.text); });
  if ((r.needs || []).length) rows.push(['k', 'REQUIREMENTS · ' + needsLine(r) + ' · his own word on each']);
  (r.needs || []).forEach(function (n) {
    rows.push(['n', n.n + '. ' + n.text + (n.accept ? '\nDone when: ' + n.accept : '')
      + (n.note ? '\n' + n.note : ''), n.state || 'outstanding']);
  });
  add('CHANGED', (r.stat || '') + ((r.files || []).length ? (r.stat ? '\n' : '') + r.files.join('\n') : ''));
  var ran = (r.checks || []).map(function (c) {
    return (c.ok ? 'passed' : 'FAILED') + ' · ' + c.what + (c.ok || !c.said ? '' : ' (' + c.said + ')');
  }).concat((r.ran || []).map(function (c) {
    return (c.code === null || c.code === undefined ? 'did not finish' : 'exit ' + c.code) + ' · ' + c.cmd;
  }));
  if (r.looked === 'ok') ran.push('a second look at the change found nothing to put right');
  if (r.looked === 'found') ran.push('a second look found things to put right, and he went back to them');
  if (r.state && r.state !== 'running' && r.state !== 'queued' && r.kind !== 'look') {
    add('CHECKS AND WHAT WAS RUN', ran.join('\n') || 'nothing was run on the result');
  }
  add('WHAT WENT WRONG', r.error);
  add('HIS OWN ACCOUNT · not checked', r.summary);
  add('PULL REQUEST', r.pr);
  return rows;
}

/** The job in his workshop, in `host` (hidden when there is none): its
    line, what it was asked, and on a tap what it was handed and what became
    of it. Returns { paint(job) }. */
export function jobView(host) {
  var head = el('div', 'job-h'), what = el('div', 'job-t'), more = el('div', 'job-d'), open = false, last = '';
  host.classList.add('jobl');
  host.innerHTML = '';
  host.appendChild(head);
  host.appendChild(what);
  host.appendChild(more);
  host.hidden = true;
  more.hidden = true;
  host.addEventListener('click', function () {
    if (!more.childNodes.length) return;
    open = !open;
    more.hidden = !open;
    host.classList.toggle('open', open);
  });
  return {
    paint: function (job) {
      host.hidden = !job;
      if (!job) return;
      host.classList.toggle('on', !!job.running);
      host.classList.toggle('short', jobShort(job));
      var rows = job.report ? jobRows(job.report) : [];
      head.textContent = jobLine(job, Date.now() / 1000) + (rows.length ? (open ? ' · tap to close' : ' · tap for more') : '');
      what.textContent = job.what || '';
      var now = JSON.stringify(rows);
      if (now === last) return;          // nothing new: what is being read stays where it is
      last = now;
      more.innerHTML = '';
      rows.forEach(function (r) {
        var row = el('div', 'job-' + r[0] + (r[2] ? ' ' + r[2] : ''));
        if (r[0] === 'n') row.appendChild(el('span', 'job-s', String(r[2]).toUpperCase()));
        row.appendChild(el('span', '', r[1]));
        more.appendChild(row);
      });
      if (!rows.length) { open = false; more.hidden = true; host.classList.remove('open'); }
    }
  };
}

/** The switches as rows: every tool there is a word for, then any the
    pipeline has that this page has not heard of, so that none is hidden. */
export function switchRows(tools) {
  if (!tools) return [];
  var named = TOOLS.filter(function (t) { return t[0] in tools; }).map(function (t) {
    return { name: t[0], label: t[1], does: t[2], state: tools[t[0]] };
  });
  var known = TOOLS.map(function (t) { return t[0]; });
  Object.keys(tools).sort().forEach(function (k) {
    if (known.indexOf(k) < 0) named.push({ name: k, label: k, does: '', state: tools[k] });
  });
  return named;
}

/**
 * The mark shown while a change of his waits, in `cue` (hidden when none
 * does): in the panel's top bar and at the top of the phone page, so that
 * it is on the screen whatever else is. Its state is on the element for
 * the stylesheet: "waiting" and "seen" are steady, "paged" pulses. Between
 * frames it counts the seconds itself, and past the change's own time it
 * comes down without waiting for the frame that says so: a change that can
 * no longer be answered is not waiting.
 * Returns { paint(waiting) }: call it with every frame's douglas.waiting.
 * It gives back what it is showing, or null.
 */
export function cueView(cue) {
  var of = null, timer = null;
  function paint(w) {
    var now = Date.now() / 1000;
    var st = w && w.until > now ? pageState(w) : 'none';
    of = st === 'none' ? null : w;
    cue.hidden = !of;
    cue.dataset.state = st;
    cue.textContent = of ? cueText(of, now) : '';
    if (of && !timer) timer = setInterval(function () { paint(of); }, 1000);
    if (!of && timer) { clearInterval(timer); timer = null; }
    return of;
  }
  return { paint: paint };
}

/**
 * The change that is waiting, in `host` (hidden when there is none).
 *   opts.post(path, body), opts.via ('phone' or 'deck'); opts.changed():
 *   called when the owner has said they saw his page, to read his state again
 * Returns { paint(pending, settled, handed) }: call it with every frame of
 * his state. `settled` is what became of the last few changes, as his
 * status has it. `handed` is what his code editor has of his and has not
 * come back with: shown where no change is waiting, with SEEN and no way
 * to answer, since the answer is the editor's to take.
 */
export function approvalView(host, opts) {
  var shown = null, timer = null, busy = false, was = '';
  var head = el('div', 'apv-h'), until = el('span', 'apv-u'), text = el('div', 'apv-t');
  var page = el('div', 'apv-p'), why = el('div', 'apv-w'), out = el('div', 'apv-o');
  var acts = el('div', 'mem-acts'), note = el('div', 'mem-note');
  var yes = el('button', 'go hold-btn'), no = el('button', '', 'REFUSE'), seen = el('button', 'apv-seen', 'SEEN');
  yes.type = no.type = seen.type = 'button';
  yes.appendChild(el('i', 'hold'));
  yes.appendChild(el('span', '', 'HOLD TO APPROVE'));
  // Saying his page was seen answers nothing, and the button says so to a
  // screen reader as the line above it does to the eye.
  seen.setAttribute('aria-label', 'say you have seen his page: this is not an answer');
  acts.appendChild(yes);
  acts.appendChild(no);
  acts.appendChild(seen);
  var waiting = [head, until, page, why, text, acts, note];
  host.classList.add('apv');
  host.innerHTML = '';
  waiting.concat([out]).forEach(function (e) { host.appendChild(e); });
  host.hidden = true;

  function answer(ok) {
    if (!shown || busy || shown.editor) return;      // what the editor has is not answered here
    busy = true;
    note.textContent = '';
    // The number is the one that was on the screen when it was pressed.
    opts.post('/api/douglas/approval', { id: shown.id, yes: ok, via: opts.via }).then(function (a) {
      busy = false;
      if (!a || !a.ok) {
        note.textContent = (a && (a.message || a.text)) || 'node1 did not answer';
        note.classList.add('bad');
      }
    });
  }
  wireHold(yes, function () { answer(true); });
  no.addEventListener('click', function () { answer(false); });

  // "I have seen it": the number of the change on the screen, and ack, and
  // never a yes. deck-api refuses a body that carries both.
  seen.addEventListener('click', function () {
    if (!shown || busy) return;
    busy = true;
    note.textContent = '';
    var elsewhere = !!shown.editor;
    opts.post('/api/douglas/approval', { id: shown.id, ack: true, via: opts.via }).then(function (a) {
      busy = false;
      note.classList.toggle('bad', !(a && a.ok));
      note.textContent = a && a.ok
        ? (elsewhere ? 'He knows you have seen it. The answer is still the editor\'s to take.'
          : 'He knows you have seen it. It still waits for your answer.')
        : (a && (a.message || a.text)) || 'node1 did not answer';
      if (a && a.ok && opts.changed) opts.changed();
    });
  });

  function tick() {
    if (!shown) return;
    var now = Date.now() / 1000;
    until.textContent = shown.editor ? 'handed over ' + waited(shown.asked, now) + ' ago'
      : (shown.asked ? 'asked ' + waited(shown.asked, now) + ' ago · ' : '') + left(shown.until, now);
    page.textContent = pageLine(shown, now);
  }

  return {
    paint: function (change, settled, handed) {
      change = change && change.id ? change : null;
      // With no change to answer: what his code editor has of his, if it
      // has anything. A change comes first, because it can be answered here.
      var h = !change && handed && handed.id ? handed : null;
      var p = change || (h ? { id: h.id, asked: h.asked, until: h.until, page: h.page, calls: h.calls, editor: true }
        : null);
      if ((p && p.id) !== (shown && shown.id)) {
        note.textContent = '';
        note.classList.remove('bad');
        if (p) {
          head.textContent = p.editor ? handedHead(p) : waitingHead(p);
          text.textContent = p.editor ? HANDED_SAYS : p.text || '';
        }
      }
      if (p) was = p.id;
      shown = p;
      var st = pageState(p);
      host.classList.toggle('editor', !!(p && p.editor));
      host.classList.toggle('paged', st === 'paged');
      host.classList.toggle('seen', st === 'seen');
      // His reason is his own words, and is headed as his.
      why.textContent = p && p.page && p.page.why ? 'HIS REASON FOR PAGING · ' + p.page.why : '';
      // What became of the change that was on this screen, for a short
      // while after it: an answer given on another screen is seen on this
      // one. Which change that was is kept until another takes its place:
      // the frame that no longer has it waiting may come before the one
      // that says what became of it.
      var row = !p && was ? settledFor(settled, was) : null;
      var gone = row && Date.now() / 1000 - (row.at || 0) < OUTCOME_S ? settledLine(row) : '';
      out.textContent = gone;
      out.hidden = !gone;
      out.className = 'apv-o' + (row && gone ? ' ' + row.how : '');
      waiting.forEach(function (e) { e.hidden = !p; });
      page.hidden = st !== 'paged' && st !== 'seen';
      why.hidden = !why.textContent;
      seen.hidden = st !== 'paged';
      // Nothing here answers the editor: the two buttons that answer are not there.
      yes.hidden = no.hidden = !p || !!p.editor;
      acts.hidden = !p || (p.editor && st !== 'paged');
      host.classList.toggle('done', !p && !!gone);
      host.hidden = !p && !gone;
      if (p && !timer) timer = setInterval(tick, 1000);
      if (!p && timer) { clearInterval(timer); timer = null; }
      tick();
    }
  };
}

var CHAT_WHERE = { webui: 'chat page', editor: 'code editor', phone: 'phone', deck: 'panel', voice: 'voice', chat: 'chat window' };

/** His conversations as rows, the one last spoken in first: its name, how
    much was said in it and when, and whether it is the one in front of him. */
export function chatRows(chats, now) {
  if (!chats || !Array.isArray(chats.list)) return [];
  return chats.list.map(function (c) {
    var n = c.turns || 0;
    return { id: c.id, title: c.title || '(no name yet)', here: c.id === chats.id,
             sub: n + (n === 1 ? ' exchange' : ' exchanges')
               + (c.updated ? ' · ' + fmtAgo(c.updated, now) + ' ago' : '')
               + (CHAT_WHERE[c.via] ? ' · ' + CHAT_WHERE[c.via] : '') };
  });
}

/** What goes beside the tab or the card's name: how many are kept. */
export function chatsCount(chats) {
  return chats ? (chats.kept || 0) + ' KEPT' : '';
}

/**
 * His conversations, in `host`: a new one, another put in front of him, a
 * name for one, one deleted (a hold).
 *   opts.post(path, body); opts.name(title, done): asks for a name and calls
 *   done(text), where the screen has a way to type one; opts.changed()
 * Returns { paint(chats) }: call it with every frame of his state.
 */
export function chatsView(host, opts) {
  var last = '', note = el('div', 'mem-note'), list = el('div', 'ch-list'), bar = el('div', 'ch-bar');
  var fresh = el('button', 'sw-b on ch-new', 'NEW CONVERSATION');
  fresh.type = 'button';
  host.classList.add('swv');
  host.innerHTML = '';
  bar.appendChild(fresh);
  bar.appendChild(note);
  host.appendChild(bar);
  host.appendChild(list);

  function ask(body, done) {
    note.textContent = '';
    opts.post('/api/douglas/chat', body).then(function (a) {
      note.classList.toggle('bad', !(a && a.ok));
      note.textContent = a && a.ok ? done : (a && (a.message || a.text)) || 'node1 did not answer';
      if (a && a.ok && opts.changed) opts.changed();
    });
  }
  fresh.addEventListener('click', function () { ask({ op: 'new' }, 'A new one is in front of him.'); });

  function row(r) {
    var line = el('div', 'sw ch' + (r.here ? ' here' : ''));
    var words = el('div', 'sw-w');
    words.appendChild(el('b', '', r.title));
    words.appendChild(el('small', '', r.sub));
    line.appendChild(words);
    if (r.here) {
      line.appendChild(el('span', 'sw-b none ch-b', 'IN FRONT OF HIM'));
    } else {
      var open = el('button', 'sw-b on ch-b', 'OPEN');
      open.type = 'button';
      open.setAttribute('aria-label', 'open ' + r.title);
      open.addEventListener('click', function () { ask({ op: 'switch', id: r.id }, 'It is in front of him.'); });
      line.appendChild(open);
    }
    if (opts.name) {
      var name = el('button', 'sw-b ch-b', 'NAME');
      name.type = 'button';
      name.addEventListener('click', function () {
        opts.name(r.title, function (text) {
          if (text && text.trim()) ask({ op: 'rename', id: r.id, title: text }, 'Named.');
        });
      });
      line.appendChild(name);
    }
    // Opening one is a touch; deleting one takes a hold.
    var gone = el('button', 'sw-b off hold-btn ch-b');
    gone.type = 'button';
    gone.setAttribute('aria-label', 'hold to delete ' + r.title);
    gone.appendChild(el('i', 'hold'));
    gone.appendChild(el('span', '', 'HOLD · DELETE'));
    wireHold(gone, function () { ask({ op: 'delete', id: r.id }, 'Deleted.'); });
    line.appendChild(gone);
    return line;
  }

  return {
    paint: function (chats) {
      // Not the times: a list drawn again every second would let go of a hold.
      var key = JSON.stringify(chats ? [chats.id, chats.list.map(function (c) { return [c.id, c.title, c.turns]; })] : null);
      if (key === last) return;
      last = key;
      list.innerHTML = '';
      fresh.hidden = !chats;
      var rows = chatRows(chats, Date.now() / 1000);
      if (!chats) {
        list.appendChild(el('div', 'mem-empty', 'His conversations are not kept: the voice pipeline on Douglas ' +
          'is not answering, is older than this, or has VOICE_CHATS_DIR set to "-".'));
      } else if (!rows.length) {
        list.appendChild(el('div', 'mem-empty', 'None is kept yet. One is, from the first thing said in it.'));
      }
      rows.forEach(function (r) { list.appendChild(row(r)); });
    }
  };
}

/**
 * The workstation's card, in `host`: how it stands, as rows, and the
 * owner's two switches for it. What the rows say is fleet.js's cardView;
 * this only draws them.
 *   opts.post(path, body), opts.changed()
 *   opts.title: true puts its name and how it stands in a line of its
 *   own over the rows, for a screen where nothing else says so
 * Returns { paint(compute) }, which gives back the view it drew, or null
 * where douglas-compute is not installed and there is nothing to draw.
 */
export function cardPanel(host, opts) {
  var lastRows = '', lastSw = '', note = el('div', 'mem-note');
  var rowsEl = el('div', 'card-rows'), list = el('div', 'sw-list');
  var head = el('div', 'lbl card-lbl'), name = el('span', ''), state = el('span', 'card-state');
  head.appendChild(name);
  head.appendChild(state);
  head.hidden = true;
  host.classList.add('cardv');
  host.innerHTML = '';
  // The switches come first and the readings after: the readings change
  // every couple of seconds and take more or fewer lines as they do, and a
  // switch that moved under a thumb in the middle of a hold would be let go.
  if (opts.title) host.appendChild(head);
  host.appendChild(list);
  host.appendChild(note);
  host.appendChild(rowsEl);

  function set(sw, on) {
    note.textContent = '';
    opts.post('/api/douglas/compute', on ? sw.on : sw.off).then(function (a) {
      note.classList.toggle('bad', !(a && a.ok));
      note.textContent = a && a.ok ? '' : (a && (a.text || a.message)) || 'node1 did not answer';
      if (a && a.ok && opts.changed) opts.changed();
    });
  }

  function row(sw) {
    var line = el('div', 'sw ' + sw.state);
    var words = el('div', 'sw-w');
    words.appendChild(el('b', '', sw.label));
    words.appendChild(el('small', '', sw.does));
    line.appendChild(words);
    if (sw.state === 'on') {
      var off = el('button', 'sw-b on', 'ON');
      off.type = 'button';
      off.setAttribute('aria-label', 'switch ' + sw.label + ' off');
      off.addEventListener('click', function () { set(sw, false); });
      line.appendChild(off);
    } else if (sw.state === 'off') {
      // The same rule as his tools: taking away is a touch, giving back a hold.
      var on = el('button', 'sw-b off hold-btn');
      on.type = 'button';
      on.setAttribute('aria-label', 'hold to switch ' + sw.label + ' on');
      on.appendChild(el('i', 'hold'));
      on.appendChild(el('span', '', 'OFF · HOLD'));
      wireHold(on, function () { set(sw, true); });
      line.appendChild(on);
    } else {
      line.appendChild(el('span', 'sw-b none', '—'));
    }
    return line;
  }

  return {
    paint: function (c) {
      var v = cardView(c);
      // The readings change every frame and the switches hardly ever: each
      // is drawn again only when it differs, so a hold in progress on a
      // switch is not thrown away by the card's temperature moving a degree.
      var rk = JSON.stringify(v ? v.rows : null), sk = JSON.stringify(v ? v.switches : null);
      if (rk !== lastRows) {
        lastRows = rk;
        rowsEl.innerHTML = '';
        (v ? v.rows : []).forEach(function (r) {
          var d = el('div', 'card-row');
          d.appendChild(el('span', 'k', r.k));
          d.appendChild(el('span', 'v' + (r.bad ? ' bad' : ''), r.v));
          rowsEl.appendChild(d);
        });
      }
      if (sk !== lastSw) {
        lastSw = sk;
        list.innerHTML = '';
        note.textContent = '';
        (v ? v.switches : []).forEach(function (s) { list.appendChild(row(s)); });
      }
      head.hidden = !v;
      if (v) {
        name.textContent = v.title + ' · ';
        state.textContent = v.pill.text;
        state.className = 'card-state' + (v.pill.cls ? ' ' + v.pill.cls : '');
      }
      return v;
    }
  };
}

/**
 * What he may use, in `host`.
 *   opts.post(path, body)
 * Returns { paint(tools) }.
 */
export function switchesView(host, opts) {
  var last = '', note = el('div', 'mem-note'), list = el('div', 'sw-list');
  host.classList.add('swv');
  host.innerHTML = '';
  host.appendChild(voicePresetControl(opts.post));
  host.appendChild(list);
  host.appendChild(note);

  function set(name, on) {
    note.textContent = '';
    opts.post('/api/douglas/switch', { tool: name, on: on }).then(function (a) {
      note.classList.toggle('bad', !(a && a.ok));
      note.textContent = a && a.ok ? 'He finds out at his next turn.'
        : (a && (a.message || a.text)) || 'node1 did not answer';
      if (a && a.ok && opts.changed) opts.changed();
    });
  }

  function row(r) {
    var line = el('div', 'sw ' + r.state);
    var words = el('div', 'sw-w');
    words.appendChild(el('b', '', r.label));
    words.appendChild(el('small', '', r.state === 'absent' ? 'not set up on Douglas' : r.does));
    line.appendChild(words);
    if (r.state === 'on') {
      var off = el('button', 'sw-b on', 'ON');
      off.type = 'button';
      off.setAttribute('aria-label', 'switch ' + r.label + ' off');
      off.addEventListener('click', function () { set(r.name, false); });
      line.appendChild(off);
    } else if (r.state === 'off') {
      // Giving something back takes a hold; taking it away, a touch.
      var on = el('button', 'sw-b off hold-btn');
      on.type = 'button';
      on.setAttribute('aria-label', 'hold to switch ' + r.label + ' on');
      on.appendChild(el('i', 'hold'));
      on.appendChild(el('span', '', 'OFF · HOLD'));
      wireHold(on, function () { set(r.name, true); });
      line.appendChild(on);
    } else {
      line.appendChild(el('span', 'sw-b none', '—'));
    }
    return line;
  }

  return {
    paint: function (tools) {
      var key = JSON.stringify(tools || null);
      if (key === last) return;                 // the same as is on the screen: a hold in progress is left alone
      last = key;
      list.innerHTML = '';
      var rows = switchRows(tools);
      if (!rows.length) {
        list.appendChild(el('div', 'mem-empty', 'His switches could not be read: the voice pipeline on Douglas ' +
          'is not answering, or is older than the switches.'));
        return;
      }
      rows.forEach(function (r) { list.appendChild(row(r)); });
    }
  };
}

function voicePresetControl(post) {
  var form = el('form', 'sw-w'), voiceLabel = el('label', '', 'Douglas voice ');
  var voice = el('select'), blendLabel = el('label', '', 'Daniel % ');
  var blend = el('input'), fable = el('output'), note = el('div', 'mem-note');
  var save = el('button', 'sw-b', 'Save voice'), load = el('button', 'sw-b', 'Load voice settings');
  ['Configured default', 'douglas_v1'].forEach(function (name, index) {
    var option = el('option', '', name);
    option.value = index ? 'douglas_v1' : 'default';
    voice.appendChild(option);
  });
  form.setAttribute('aria-label', 'Douglas voice');
  note.setAttribute('role', 'status');
  blend.type = 'number';
  blend.min = '0';
  blend.max = '100';
  blend.step = '1';
  blend.required = true;
  voiceLabel.appendChild(voice);
  blendLabel.appendChild(blend);
  load.type = 'button';
  save.type = 'submit';
  var fields = el('div');
  fields.hidden = true;
  [voiceLabel, blendLabel, fable, save].forEach(function (field) { fields.appendChild(field); });
  [load, fields, note].forEach(function (field) { form.appendChild(field); });

  function showBlend() {
    fable.textContent = blend.validity.valid ? 'Fable ' + (100 - Number(blend.value)) + '%' : 'Fable %';
  }

  async function request(body) {
    load.disabled = save.disabled = true;
    note.textContent = '';
    try {
      var result = await post('/api/douglas/voice-preset', body);
      if (!result || !result.ok) {
        note.textContent = (result && (result.text || result.message)) || 'Voice settings unavailable';
        return;
      }
      voice.value = result.voice;
      blend.value = result.daniel;
      showBlend();
      fields.hidden = false;
      fields.className = 'sw-w';
      load.textContent = 'Reload voice settings';
      if (body.op === 'set') note.textContent = 'Saved for the next spoken reply.';
    } catch (_) {
      note.textContent = 'Voice settings unavailable';
    } finally {
      load.disabled = save.disabled = false;
    }
  }

  load.addEventListener('click', function () { request({ op: 'show' }); });
  blend.addEventListener('input', showBlend);
  form.addEventListener('submit', function (event) {
    event.preventDefault();
    request({ op: 'set', voice: voice.value, daniel: Number(blend.value) });
  });
  return form;
}
