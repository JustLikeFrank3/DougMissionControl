/* links.ts — the web addresses in something Douglas said, so that a line
   of his in the chat can be tapped where it names a page: the sources Old
   Man Doug brings back for him are addresses.

   Only http and https, written out in full: a name that merely looks like
   a site is left as words, and so is every other kind of address (a phone
   number, a file, another app's link). The address shown is the address
   opened, whole: there is no way here to show one and open another. What
   comes after an address and belongs to the sentence (a full stop, a
   closing bracket) is not part of it. */

export type Piece = { text: string; url?: string };

const ADDRESS = /https?:\/\/[^\s<>"'`]+/gi;
const CLOSERS: Record<string, string> = { ')': '(', ']': '[', '}': '{' };

/** Where the address ends and the sentence around it goes on. */
function trimmed(raw: string): string {
  let url = raw;
  for (;;) {
    const last = url.charAt(url.length - 1);
    if ('.,;:!?*_'.indexOf(last) >= 0) { url = url.slice(0, -1); continue; }
    const opener = CLOSERS[last];
    // A closing bracket is the address's own only when it was opened inside it.
    if (opener && url.split(opener).length <= url.split(last).length - 1) { url = url.slice(0, -1); continue; }
    return url;
  }
}

/** Is this an address this app will open? One with a host, and no name and password in it. */
export function opens(url: string): boolean {
  return /^https?:\/\/[a-z0-9]([a-z0-9.-]*[a-z0-9])?(:\d{1,5})?([/?#]|$)/i.test(url);
}

/** A line cut into its words and its addresses, in order. Joined back together it is the line, to the letter. */
export function linkPieces(text: string): Piece[] {
  const out: Piece[] = [];
  const words = (s: string) => {
    if (!s) return;
    const prev = out[out.length - 1];
    if (prev && !prev.url) prev.text += s; else out.push({ text: s });
  };
  let at = 0;
  const line = String(text == null ? '' : text);
  ADDRESS.lastIndex = 0;
  for (let m = ADDRESS.exec(line); m; m = ADDRESS.exec(line)) {
    const url = trimmed(m[0]);
    words(line.slice(at, m.index));
    if (opens(url)) out.push({ text: url, url }); else words(url);
    at = m.index + url.length;
    ADDRESS.lastIndex = at;
  }
  words(line.slice(at));
  return out;
}
