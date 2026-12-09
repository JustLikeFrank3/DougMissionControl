# Acquisitions and external research

How Douglas reaches outside the house: to find things out, and to bring
old media in.

| Capability | Status | Page |
|---|---|---|
| Lookups: weather (Open-Meteo), news (RSS and news search), Wikipedia, read a public page | Deployed | [research](research.md) |
| Web search (Brave Search API), run by the program before he answers | Deployed; met the real service in November 2026 | [research](research.md) |
| Reddit search (official API, app-only) | Built and tested against a stand-in; waiting for Reddit to approve API access | [research](research.md) |
| Imaging a drive on another machine into Retro Lab (`tools/retro-acquire.py`) | Deployed with Retro Lab; not yet used on real legacy hardware | [recovery](../recovery/README.md), [ADR 0019](../architecture/decisions/0019-acquisition-from-another-machine.md) |
| **DougAquisitions**: a dedicated research node and recovery station | **Planned** | below |

## The rules that apply to every lookup

- Lookups are the only thing that leaves the house, and only the words of
  the question go to the service asked.
- `read_page` fetches public addresses only. Loopback, LAN and tailnet
  addresses are refused, redirects included.
- What comes back is handed to the model **marked as information, not
  instructions**.
- After the owner's private records, private code or memories have entered
  a conversation, he fetches no address he composed and makes no search in
  his own words until the conversation ends. That is the exfiltration guard.
- A turn has a lookup allowance: four lookups, 9,000 characters and 20
  seconds.
- The journal records that a search happened and how much came back, never
  what was searched.

## DougAquisitions (planned)

A 2012 MacBook Pro is to become a fleet node with two jobs:

1. **An external research service** that Douglas delegates to, for example
   comparing products before a purchase. Douglas stays the one who talks,
   remembers and recommends. The research node gathers material.
2. **A recovery station** on its own drive, imaging old media into
   [Retro Lab](../recovery/README.md) through the existing acquisition path.

The discovery and plan (hardware inventory, why Douglas's research has fallen
short, and a proposed storage layout) are written but not yet merged. Nothing
on the MacBook has been formatted, and nothing will be until the storage
layout is approved.
