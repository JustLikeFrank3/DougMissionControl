# Acquisitions and external research

How Douglas reaches outside the house: to find things out, and to bring
old media in.

| Capability | Status | Page |
|---|---|---|
| Lookups: weather (Open-Meteo), news (RSS and news search), Wikipedia, read a public page | Deployed | [research](research.md) |
| Web search (Brave Search API), run by the program before he answers | Deployed; met the real service in November 2026 | [research](research.md) |
| Reddit search (official API, app-only) | Built and tested against a stand-in; waiting for Reddit to approve API access | [research](research.md) |
| Imaging a drive on another machine into Retro Lab (`tools/retro-acquire.py`) | Deployed with Retro Lab; not yet used on real legacy hardware | [recovery](../recovery/README.md), [ADR 0019](../architecture/decisions/0019-acquisition-from-another-machine.md) |
| **DougAquisitions**: a dedicated research node and recovery station | Research live, recovery tested with synthetic media | [Operations](../../dougacq/README.md) |

## The rules that apply to every lookup

- Lookups are the only thing that leaves the house, and only the words of
  the question go to the service asked.
- `read_page` fetches public addresses only. Loopback, LAN and tailnet
  addresses are refused, redirects included.
- What comes back is handed to the model **marked as information, not
  instructions**.
- What may leave is checked on the words ([ADR 0022](../architecture/decisions/0022-what-may-leave-is-the-words.md)):
  a lookup he makes himself may not carry a word that came from the house's
  own material (memory, records, code, Retro Lab, a camera, the notes about
  the owner) unless the person said it. The program's own lookups are in the
  person's words. A refusal names the word. After a camera look, no search
  or fetch of his own at all.
- A page he chooses is fetched only at an address the person gave or a
  lookup outside returned (after the records, only one the person gave).
- A turn has three time allowances, kept apart: lookups 30 s, the model
  240 s, the whole turn 300 s; and four rounds of lookups, 9,000 characters.
- Every decision about a lookup outside is one line of JSON in the journal
  (`search {...}`), refusals included, with the rule that made it; what was
  asked is a keyed hash and a length, never the words.

## DougAcq

Old Man Douglas, the 2012 MacBook Pro, handles approved web searches and
text-page requests for Douglas. The voice and private chat services use the
same lookup gate. Douglas still decides what to say and what to remember.
The dedicated Brave key lives in the MacBook's protected service configuration.

The recovery job runs on demand from the primary Ubuntu installation.
The second SSD provides a mounted buffer at /srv/recovery. A scoped
receiver on Douglas verifies the transfer before asking Retro Lab to import
it. See the [operator guide](../../dougacq/README.md) for limits and tests.
