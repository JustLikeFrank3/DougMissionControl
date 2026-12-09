/* The face the phone draws between words is the panel's: the same
   demeanor and the same shader, file for file. */

declare const require: any, __dirname: string;   // the test runner's, not the phone's
const fs = require('fs'), path = require('path');

const here = path.join(__dirname, '..', 'src', 'live');
const deck = path.join(__dirname, '..', '..', 'pi', 'deck-ui', 'js');

describe('the live face', () => {
  for (const f of ['demeanor.js', 'robotface.js']) {
    test(`${f} is the panel's own`, () => {
      expect(fs.readFileSync(path.join(here, f), 'utf8')).toBe(fs.readFileSync(path.join(deck, f), 'utf8'));
    });
  }
});
