/* The owner's conversation on the phone page and the panel: a picture Douglas
   drew there is shown under his line. Run with
   `node tests/test_owner_conversation_ui.mjs` (tests/test_deck_ui.sh runs it).

   The page's document is a stand-in that keeps what was put where: enough to
   say what the log holds, and nothing of how a browser lays it out. */

import assert from 'node:assert/strict';
import { fileURLToPath, pathToFileURL } from 'node:url';
import path from 'node:path';

const here = path.dirname(fileURLToPath(import.meta.url));

class El {
  constructor(tag) {
    this.tag = tag; this.children = []; this.dataset = {}; this.listeners = {}; this.attrs = {};
    this.className = ''; this.textContent = ''; this.hidden = false;
    this.scrollTop = 0; this.scrollHeight = 0; this.clientHeight = 0;
    const el = this;
    this.classList = {
      toggle(name) {
        const have = new Set(el.className.split(' ').filter(Boolean));
        have.has(name) ? have.delete(name) : have.add(name);
        el.className = [...have].join(' ');
      },
    };
  }
  append(...kids) { for (const k of kids) this.children.push(k); }
  replaceChildren(...kids) {
    this.children = [];
    for (const k of kids) k instanceof El && k.tag === '#fragment' ? this.children.push(...k.children) : this.children.push(k);
  }
  setAttribute(k, v) { this.attrs[k] = v; }
  addEventListener(name, fn) { this.listeners[name] = fn; }
  find(test, out = []) {
    for (const k of this.children) if (k instanceof El) { if (test(k)) out.push(k); k.find(test, out); }
    return out;
  }
}
globalThis.document = {
  hidden: false,
  createElement: tag => new El(tag),
  createDocumentFragment: () => new El('#fragment'),
};
globalThis.Option = function (text, value) { return Object.assign(new El('option'), {textContent: text, value}); };
const made = [], revoked = [];
URL.createObjectURL = blob => { made.push(blob); return 'blob:picture-' + made.length; };
URL.revokeObjectURL = url => revoked.push(url);

const { ownerConversation } = await import(pathToFileURL(path.join(here, '..', 'pi', 'deck-ui', 'js', 'conversation.js')));

let passed = 0;
const failures = [];
async function test(name, fn) {
  try { await fn(); passed++; } catch (e) { failures.push(name + '\n     ' + e.message); }
}
const settle = () => new Promise(r => setTimeout(r, 0));
const JPEG = Buffer.concat([Buffer.from([0xff, 0xd8, 0xff, 0xe0]), Buffer.from('a synthetic picture')]);
const ID = 'p-0123456789ab', OTHER = 'p-ba9876543210';

function page(pictures = {[ID]: JPEG, [OTHER]: JPEG}, held = null) {
  const asked = [];
  let view = {ok: true, thread: 'thread-one', turns: [], threads: [], approval: '', readback: ''};
  const post = async (url, body) => {
    asked.push(body);
    if (body.op === 'picture') {
      if (held) await held;                      // the answer is on its way for as long as the test says
      const data = pictures[body.id];
      return data ? {ok: true, id: body.id, kind: 'image/jpeg', picture: data.toString('base64')}
                  : {ok: false, text: 'That picture is no longer kept.'};
    }
    return view;
  };
  const chat = ownerConversation(post, 'phone');
  chat.root.hidden = false;
  const log = chat.root.children[0];
  return {chat, log, asked, show: async turns => { view = {...view, turns}; await chat.refresh(); await settle(); },
          imgs: () => log.find(e => e.tag === 'img'),
          fetched: () => asked.filter(b => b.op === 'picture').map(b => b.id)};
}
const said = (text, at) => ({role: 'user', text, at});
const his = (text, at, image) => ({role: 'assistant', text, at, ...(image ? {image} : {})});

await test('a line of his with a picture has the picture under it, asked for through the owner\'s conversation', async () => {
  const p = page();
  await p.show([said('Paint a robot.', 1), his('Done. A robot.', 2, ID)]);
  const imgs = p.imgs();
  assert.equal(imgs.length, 1);
  assert.equal(p.log.children[1].children[2], imgs[0], 'it is the third thing in his row, after who and what he said');
  assert.deepEqual(p.asked.filter(b => b.op === 'picture'), [{op: 'picture', id: ID, via: 'phone'}]);
  assert.equal(imgs[0].src, 'blob:picture-' + made.length);
  assert.equal(made.at(-1).type, 'image/jpeg');
  assert.deepEqual(Buffer.from(await made.at(-1).arrayBuffer()), JPEG, 'the bytes are the picture\'s, not text made of them');
  assert.equal(imgs[0].className, 'pic dgl-pic');
});

await test('lines without a picture have none, and a line of the owner\'s never has one', async () => {
  const p = page();
  await p.show([{...said('Look at this.', 1), image: ID}, his('I see it.', 2), his('Anything else?', 3, 'not-an-id')]);
  assert.equal(p.imgs().length, 0);
  assert.deepEqual(p.fetched(), []);
});

await test('drawn again with more said, the picture is the same element and is not fetched again', async () => {
  const p = page();
  await p.show([said('Paint a robot.', 1), his('Done. A robot.', 2, ID)]);
  const first = p.imgs()[0];
  await p.show([said('Paint a robot.', 1), his('Done. A robot.', 2, ID), said('Thanks.', 3), his('Any time.', 4)]);
  assert.equal(p.imgs()[0], first);
  assert.deepEqual(p.fetched(), [ID]);
});

await test('a picture that arrives after its line (an edit) is fetched then, and the one it replaces is let go of', async () => {
  const p = page();
  await p.show([said('Make it night.', 1), his('On its way.', 2)]);
  assert.equal(p.imgs().length, 0);
  await p.show([said('Make it night.', 1), his('On its way.', 2, ID)]);
  const url = p.imgs()[0].src;
  await p.show([said('Make it night.', 1), his('On its way.', 2, OTHER)]);
  assert.deepEqual(p.fetched(), [ID, OTHER]);
  assert.ok(revoked.includes(url), 'the first picture\'s memory is given back');
  assert.notEqual(p.imgs()[0].src, url);
});

await test('a picture that is no longer kept says so and is asked for again only after a while', async () => {
  const p = page({});
  await p.show([said('Paint a robot.', 1), his('Done. A robot.', 2, ID)]);
  const img = p.imgs()[0];
  assert.equal(img.alt, 'his picture did not load');
  assert.equal(img.src, undefined);
  await p.show([said('Paint a robot.', 1), his('Done. A robot.', 2, ID), said('Hm.', 3), his('Hm.', 4)]);
  assert.deepEqual(p.fetched(), [ID], 'not again at once');
  const now = Date.now;
  Date.now = () => now() + 16000;
  try { await p.show([said('Paint a robot.', 1), his('Done. A robot.', 2, ID), said('Hm.', 3), his('Hm!', 4)]); }
  finally { Date.now = now; }
  assert.deepEqual(p.fetched(), [ID, ID]);
});

await test('a tap fills the screen with it and another puts it back', async () => {
  const p = page();
  await p.show([said('Paint a robot.', 1), his('Done. A robot.', 2, ID)]);
  const img = p.imgs()[0];
  img.onclick(); assert.equal(img.className, 'pic dgl-pic big');
  img.onclick(); assert.equal(img.className, 'pic dgl-pic');
});

await test('putting the conversation away lets go of its pictures, and one still on its way is not shown', async () => {
  const p = page();
  await p.show([said('Paint a robot.', 1), his('Done. A robot.', 2, ID)]);
  const url = p.imgs()[0].src;
  p.chat.clear();
  assert.ok(revoked.includes(url));
  assert.equal(p.log.children.length, 0);
  // Locked while a picture is being fetched: what comes back belongs to nobody.
  let arrive;
  const q = page(undefined, new Promise(r => { arrive = r; })), before = made.length;
  await q.show([said('Paint a robot.', 1), his('Done. A robot.', 2, ID)]);
  assert.deepEqual(q.fetched(), [ID], 'it was asked for');
  assert.equal(q.imgs()[0].src, undefined, 'and has not come yet');
  q.chat.clear();
  arrive(); await settle(); await settle();
  assert.equal(made.length, before, 'no picture is made for a page that was locked meanwhile');
});

console.log(`${passed} passed`);
if (failures.length) {
  console.error(`${failures.length} failed:\n`);
  for (const f of failures) console.error('  ✗ ' + f + '\n');
  process.exit(1);
}
