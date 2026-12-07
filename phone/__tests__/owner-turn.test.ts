import { act, createElement } from 'react';
import { createRoot } from 'test-renderer';
import { Douglas, useDouglas } from '../src/douglas';

const mockFrame = {agent:true, voice:{state:'idle'}};
const mockDeck = {get:jest.fn(async () => mockFrame), post:jest.fn()};
let mockActive = true;
const mockStream = {};
jest.mock('../src/deck', () => ({
  useDeck:() => ({deck:mockDeck, active:mockActive}), usePoll:() => [null, jest.fn()],
}));
jest.mock('expo-audio', () => ({useAudioStream:() => ({stream:mockStream})}));
jest.mock('expo-crypto', () => ({getRandomBytes:() => Array(12).fill(1)}));
jest.mock('../src/store', () => ({getPrefs:() => ({}), setPrefs:jest.fn()}));
jest.mock('../src/face', () => ({Face:class {stop() {}}}));

test('a buffered owner reply settles after backgrounding and the next send is available', async () => {
  let d!: Douglas;
  let finish!: (r:unknown) => void;
  const history = {ok:true, thread:'example', turns:[]};
  mockDeck.post.mockImplementation((_path, body) => body.op === 'history'
    ? Promise.resolve(history) : new Promise(resolve => {finish = resolve;}));
  function Screen() { d = useDouglas(); return null; }
  const root = createRoot();
  try {
    await act(async () => root.render(createElement(Screen)));
    await act(async () => d.setText('Who is my aunt?'));
    await act(async () => d.send());
    expect(d.view.go).toBe('STOP');
    expect(d.pendingText).toBe('Who is my aunt?');
    mockActive = false;
    await act(async () => root.render(createElement(Screen)));
    mockActive = true;
    await act(async () => root.render(createElement(Screen)));
    await act(async () => finish({...history, turns:[{role:'assistant',text:'She restored your clock.'}]}));
    expect([d.view.go,d.view.locked,d.pendingText,d.text]).toEqual(['SEND',false,'','']);
    await act(async () => d.setText('Another question'));
    await act(async () => d.send());
    expect(d.pendingText).toBe('Another question');
  } finally {
    await act(async () => root.unmount());
  }
});
