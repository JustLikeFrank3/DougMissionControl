/* picture.ts — a picture Douglas drew in the owner's conversation.

   It comes as an id on his turn (pi/deck-ui/js/conversation.js is the page's
   side of this, and says the same). The picture itself is asked for through
   the owner's own channel, op "picture", and comes back as base64 with its
   kind. Nothing here trusts either: an id is one only in his own form, on
   his own turn, and an answer is a picture only when it is the one asked
   for, a JPEG or a PNG, and no larger than Douglas sends. */

export const PICTURE_ID = /^p-[0-9a-f]{12}$/;
// Douglas sends at most 6 MiB (PICTURE_MAX in douglas_private_chat.py); base64 adds a third.
const B64_MAX = Math.ceil(6 * 1024 * 1024 / 3) * 4;
const KINDS: Record<string, string> = { 'image/jpeg': 'jpg', 'image/png': 'png' };

export type Got = { kind: 'image/jpeg' | 'image/png'; b64: string; name: string };

/** The id of the picture on a turn, or null: only on a turn of his own,
    never on the owner's and never on one that was only overheard. */
export function pictureId(turn: any): string | null {
  if (!turn || turn.role === 'user' || turn.external) return null;
  return typeof turn.image === 'string' && PICTURE_ID.test(turn.image) ? turn.image : null;
}

/** The ids of every picture in the log, to know which are still wanted. */
export function pictureIds(turns: any[] | null | undefined): string[] {
  const ids: string[] = [];
  for (const t of turns || []) {
    const id = pictureId(t);
    if (id && ids.indexOf(id) < 0) ids.push(id);
  }
  return ids;
}

/** The answer to op "picture", as a picture, or null when it is not the one
    asked for or not a picture this app will draw. */
export function pictureOf(r: any, id: string): Got | null {
  if (!r || r.ok !== true || r.id !== id || !PICTURE_ID.test(id)) return null;
  const ext = typeof r.kind === 'string' && Object.prototype.hasOwnProperty.call(KINDS, r.kind) ? KINDS[r.kind] : '';
  const b64 = r.picture;
  if (!ext || typeof b64 !== 'string' || !b64 || b64.length > B64_MAX || b64.length % 4 ||
      !/^[A-Za-z0-9+/]+={0,2}$/.test(b64)) return null;
  return { kind: r.kind, b64, name: 'douglas-' + id + '.' + ext };
}

/** Why there is no picture, in his words when he gave any. */
export function pictureWhy(r: any): string {
  const said = r && r.ok === false && typeof r.text === 'string' ? r.text.trim() : '';
  return (said ? said.slice(0, 120) : 'His picture did not load.') + ' Tap to try again.';
}
