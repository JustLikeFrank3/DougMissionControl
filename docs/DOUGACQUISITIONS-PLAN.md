# DougAquisitions: findings and plan

A 2012 MacBook Pro becomes a fleet node with two jobs: an external research
service that Douglas delegates to (shopping is one use of it), and a recovery
station on its own drive that images old media into Retro Lab. Douglas stays
the one who talks, remembers and recommends. This document is the discovery
and the plan; **nothing on the MacBook has been formatted, and nothing will be
until the storage layout below is approved.**

## 1. What was found

### The machine (inventoried 2026-12-09, booted from the Ubuntu 24.04.5 live stick)

| | |
|---|---|
| Model | MacBookPro9,2 (13-inch, mid 2012), firmware 233.0.0.0.0 (2020-06-10, the last), boots UEFI |
| CPU / RAM | Core i5-3210M, 2 cores / 4 threads, 2.5 GHz; 16 GB |
| Ethernet | Broadcom BCM57765, gigabit (`tg3`): works in Ubuntu as installed |
| Wi-Fi | Broadcom BCM4331 (`b43`): the driver is there, its firmware is not (a download: `firmware-b43-installer`) |
| Ports | USB 3 (xHCI), Thunderbolt 1 (Light Ridge) |
| Sensors | `coretemp`, `applesmc` (fans), `BAT0`, `ADP1` |
| Battery | full, 96 %, 93 cycles, on mains |
| SATA | both bays link at 6.0 Gbps |

| Drive | Model | Size | Holds now |
|---|---|---|---|
| `ata1` | Samsung SSD 850 | 466 GB | EFI 200 MB; **"Old Doug" APFS 48 GB, not yet looked inside**; Windows C: (NTFS, 138 GB used) |
| `ata2` | Samsung SSD 860 | 466 GB | EFI 200 MB; Windows E: (NTFS, 105 GB used: Xbox/Store games only) |

The installer chooses each drive by its serial number and model. The serial
numbers, and the hardware address of the Ethernet card, are this one
machine's and are kept out of the repository: `dougacq/install.sh` reads
them from a file on the machine it runs on (`dougacq/drives.env.example`
shows its form) and stops without it.

C:'s user files (114,776 files, 50.6 GB: `Users`, `SOLIDWORKS Data`,
`Advantech`) are on Douglas in `/srv/old-files/MacBookPro-2012-Windows-C`, each
checked against a checksum taken on the MacBook (`SHA256SUMS` beside them).
E: was judged not worth keeping. Neither drive is BitLocker-encrypted.

Ubuntu 24.04 suits this model: Ethernet, graphics, sensors and SATA work on
the live stick unchanged. Wi-Fi needs the b43 firmware once there is a
network; a lid that is closed must be told not to suspend (`HandleLidSwitch=ignore`);
fan control is best left to `mbpfan` (the kernel default lets it run warm).

### Why Douglas has failed at research

Every one of the 15 Brave searches made since 2026-11-20 worked (6 results,
0.5 to 1.0 s, no errors, no timeouts). The failures are searches that were
never made, mostly stopped by Douglas's own gates, often without a word in
the journal:

1. **Owner chat's search gate** (`douglas_private_chat.py:137-152`): a search,
   page read, news or weather lookup is refused unless every argument appears
   word for word in the owner's last message, and a message that mentions
   family or a friend is refused unless it says "public", "web" or "online".
   That also refuses the program's own search, whose words are a restatement.
   Owner chat silences the log, so nothing shows. Since 2026-12-06 phone and
   deck turns take this path. *(The AGV visor question of 2026-12-07: three of
   his searches refused, honestly reported as not run.)*
2. **The "does this need the web" question is narrow** (`NOW_ASKED["web"]`):
   yes for products, office-holders and "latest", no for a named person or a
   general fact (a question about a named person was answered "I don't know"); it is only
   asked of a message shaped like a question or carrying a trigger word, and a
   no is not logged.
3. **His own searches are refused after a memory recall** (and after the job
   records or a camera look). Memory is consulted on nearly every turn, so
   since 2026-11-24 none of his own searches has run: all ten that did were
   the program's.
4. **One search, then stop:** after the program's search the turn has one
   round; the 20 s lookup budget counts from the turn's start, and the prompt
   read alone takes 70 to 87 s on long conversations. No page is read after a
   search.
5. The ChatGPT line has no search at all (by design).

Nothing was found of him claiming results he did not get.

### What exists to reuse (deployed branch `deployed-work`)

| Need | Exists | Gap |
|---|---|---|
| Search | `tool_search` (Brave `/llm/context`, falls back to `/web/search`; honest failures via `said_no`, `refused`) | snippets only, one query |
| Page reading | `tool_read_page` (public addresses only, `is_public`; extraction) | one page, ~3,500 characters, no JavaScript |
| A remote MCP server as one tool | the jobContext pattern: `mcp_request`, `jc_refresh`, `jc_parse`, `jc_kind` (read / write-on-a-yes / refused), `LOOKED_UP` marking | written for jobContext only |
| MCP server conventions | `douglas-mcp.py`: Streamable HTTP, JSON, bearer token from a root-only env file, tailnet-only `IPAddressAllow`, `Origin` refused | — |
| Memory with attribution | `douglas-memory.py`: `source` (owner > said > observed > inferred), `via`, `evidence`, `provenance` | no other machine may write; `provenance` only on the owner's import path |
| Fleet | deck-api polls each machine it knows; `douglas-agent` `/status` (`host_metrics`, `disks`); `boot-agent.py` (token-guarded reboot/shutdown); `pin-fleet.sh` | a node is code in deck-api, not a registration |
| Remote recovery | `tools/retro-acquire.py` (ddrescue with map, SHA-256, resumable upload in pieces, progress as a *station*) | needs the full `DECK_TOKEN`; buffers the whole image first; a command, not a service |
| Retro Lab | catalogue, recovery of HFS/HFS+/APFS/FAT/NTFS/ext with forks and Finder info, content-addressed masters, search by sense, backup | — |

## 2. Storage layout (for approval)

Each drive gets its own EFI partition and its own complete Ubuntu, so either
boots without the other. The Mac's startup manager (hold Option at the chime)
lists both.

**Primary: the Samsung 850** (everything on it is erased)

| Partition | Size | Use |
|---|---|---|
| EFI | 512 MB | GRUB for the primary system |
| `dougacq-root` ext4 | rest (~465 GB) | Ubuntu Server 24.04; `/var/lib/dougacq` (research cache, price history, monitors); browser profile; swap file 8 GB |

**Recovery: the Samsung 860** (everything on it is erased)

| Partition | Size | Use |
|---|---|---|
| EFI | 512 MB | GRUB for the recovery system |
| `recovery-root` ext4 | 40 GB | a second, minimal Ubuntu Server: ddrescue, smartmontools, sleuthkit, hfsprogs/hfsutils, libfsapfs 20261030 (as on Douglas), `retro-acquire`, Tailscale, the fleet agent |
| `recovery-buffer` ext4 | rest (~425 GB) | images being read and sent: mounted by both systems at `/srv/recovery` |

The recovery system is kept current from the primary (`dougacq-update`
rsyncs its packages and code), and works alone if the primary drive fails.

**The limit this sets:** `retro-acquire` reads a whole drive into the buffer
before sending, so one drive of more than ~420 GB does not fit. A change to
send while reading (the map says what is final) lifts it; it is in phase 3.

**Before anything is erased:** the 48 GB "Old Doug" APFS partition is looked
inside (copied to Douglas over the cable and read with libfsapfs there), and
you say whether it is kept.

## 3. Services and their boundaries

```
           Douglas (talks, remembers, recommends)
   douglas-voice ── research tool ──▶ dougacq-research (MCP, MacBook)
        │                                  │  search: Brave (key on the MacBook)
        │ memory: remember, source+evidence│  fetch: urllib + trafilatura
        ▼                                  │  render: one Chromium (Playwright) worker
   douglas-memory                          │  sqlite: cache, prices, monitors
                                           ▼
   deck-api (node1) ◀── /status ── dougacq-agent (MacBook: vitals, drives, jobs)
        │  upload token (scoped)
        ▼
   douglas-agent ──▶ douglas-retro ◀── retro-acquire service (MacBook, recovery buffer)
```

**dougacq-research** (MacBook, own user, sandboxed unit like `douglas-mcp`):
an MCP server on the tailnet, bearer token, no persona and no memory of the
owner. Its tools, matched to the house's one-word style and read-only:

| Tool | Does |
|---|---|
| `search` | one query; results with URL, title, date, passage, the time it was asked |
| `fetch` | one page: plain extraction first, the browser only when the page needs JavaScript; robots.txt respected; public addresses only |
| `research` | a question taken across several searches and pages, bounded (pages, seconds); every claim tied to the source it came from, and what could not be settled said |
| `products` | find listings for a product: retailer, price, currency, shipping, condition, availability, identifier (GTIN/MPN/model) |
| `compare` | several listings or products side by side, from their pages |
| `compatible` | whether A works with B, from the manufacturer's own documents, quoting them; "not found" when they say nothing |
| `prices` | price history kept here for a product or listing |
| `watch` / `watches` | a monitor (price below, back in stock) checked on a schedule; its state |

Every answer separates **what a source says** (quoted, with its URL and when
it was read) from **what is concluded**, carries a confidence and the open
questions, and when a search or fetch fails says how (HTTP status, blocked,
timed out, nothing found) instead of an answer.

*Weighed:* **trafilatura** for extraction (small, the best plain-text
extractor); **Playwright + Chromium** for pages that need a browser, one
worker, 1.5 GB memory cap, its own user and profile, no access to the LAN;
**SearXNG** not by default: it scrapes other engines, breaks when they block
it, and is a second service to keep alive; Brave already works (section 1).
It can be added behind `search` later if Brave falls short. **No local LLM**:
the i5 could not run a useful one, and Douglas already has one.

**Douglas's side** (`douglas-voice`): one `research` tool built on the
jobContext pattern, its results marked as lookups (`LOOKED_UP`). Douglas
decides what to ask, applies the owner's preferences and history, and says
what he recommends. What he learns is written to memory by him, `source`
observed (a page said it) or inferred (his conclusion), with the URL as
`evidence`; a small change lets `remember` carry `provenance` (URL, retrieved
at). A purchase is recorded as made only when the owner says it was.
**Nothing on either side can buy, bid, pay, make an account or write to a
seller.** There is no such tool.

**The search fixes** (in Douglas, separate from the MacBook): log every
refusal and every "no search needed"; owner chat's gate allows the program's
own restatement and Douglas's searches on a public topic; a recall no longer
blocks his searches; the yes/no question covers named people and facts; a
search may be followed by a page read in the same turn. Each is a change of
its own, tested with the cases in section 1.

**dougacq-agent** (MacBook): `/status` in the shape of `douglas-agent`'s
(CPU, memory, temperatures, fans, battery, both drives' SMART and free space,
units' health, research jobs, browser worker, recovery job, transfer rate,
time of the last good answer) and `/restart?unit=`, `/shutdown` behind its
own token, as `boot-agent.py`. deck-api gets `fetch_dougacq()` and a card on
the deck and the phone; `pin-fleet.sh` learns its address; Douglas's watch
learns it should be up.

**Recovery**: `retro-acquire` becomes a service that, when told, images a
named drive into `/srv/recovery` and sends it; deck-api gets an upload-only
token so that the MacBook does not hold the key that reboots machines.
Source drives are never mounted: Ubuntu's automounting is off on both
systems, and the service refuses a mounted drive (as Retro Lab does).

**Network**: Wi-Fi (the home network, after the b43 firmware) for the internet and
the tailnet; the cable to Douglas's spare port stays for images (gigabit,
private addresses 10.77.0.0/30). Until Wi-Fi works, Douglas shares its
connection over the cable for the installation only.

## 4. Decisions (2026-12-09)

- **Storage layout (section 2) approved**, on condition that the Old Doug
  import into Retro Lab and the Windows file copy are verified first.
- **The cable to Douglas stays** for archival transfers; Wi-Fi carries the rest.
- **DougAquisitions gets its own Brave API key** (made by the owner in Brave's
  dashboard, never passed through a chat or a command line), so its usage is
  counted apart from Douglas's. The service also keeps its own count of
  searches, failures and refusals, shown on its Mission Control card.
- **Douglas's search orchestration is fixed first**, with a tested baseline,
  before any distributed research exists (phase 1 below).

## 5. The search baseline (phase 1, in Douglas)

Each item is a change of its own, behind the existing tests, and keeps what
works today.

1. **Observability first.** Every decision about the outside world is one
   structured record (JSON in the journal and in memory's `events`): the
   turn, the line (voice, phone, owner chat, ChatGPT), what was asked, the
   decision (`search` / `no_search` / `refused` / `skipped`), the rule that
   made it, the attempt (query, endpoint, status, results, milliseconds) and
   the failure, if any. Owner chat keeps its private transcript, but its
   decisions are logged with the query's words withheld (a hash and a
   length), so a refusal is never silent again.
2. **Regression cases from the real failures**: the AGV K6 S visor
   conversation (2026-12-07: three searches refused, said honestly), a question about a named person (2026-12-06: no search, "I don't know"), a research
   question after a memory recall, a question after the job records were
   read, and the ChatGPT line (where no search is by design). Each becomes a
   dry-run case with the search stubbed, checked for the decision, the
   attempt and an answer that neither invents results nor tells the owner to
   search themselves.
3. **Privacy kept, verbatim matching replaced.** Owner chat's gate becomes an
   egress check on the query itself: what may leave is what is public (a
   product, a company, a public person, a fact), and what may not is what
   came from the owner's private records, memory or a camera (names of
   family and friends, addresses, account numbers, anything recalled). The
   check compares the outgoing query against the private material in the
   turn, not against the owner's last message word for word. A refused query
   says which private term stopped it.
4. **Memory and research in the same turn.** A recall no longer forbids a
   search; the egress check of item 3 decides what may go out. The job
   records' and the camera's rules become the same check.
5. **Separate budgets.** Inference (the model reading and writing), tool
   execution (each lookup, and all of them in a turn) and the whole request
   each get their own limit, so a long prompt read no longer uses up the
   time for lookups. A search may be followed by reading its best pages in
   the same turn, within the tool budget.
6. **The "does this need the web" question widened** to named people and
   facts, measured against the house's existing question sets before it is
   switched on.

## 6. Streaming recovery (in phase 4, ahead of the rest of it)

A drive larger than the recovery buffer is read and sent in **extents**
(1 GiB by default), never held whole:

- ddrescue reads one extent at a time (`--input-position`, `--size`) into
  the buffer with that extent's own map; the job's map is the union of them.
- An extent whose map is all `+` is hashed and sent at its offset (the upload
  already takes pieces by offset), then deleted locally. Retro Lab records
  each extent's offset, length and SHA-256 as it arrives.
- An extent with bad or untried areas is sent as it is, and kept. Later
  passes (trim, scrape, retries) re-read only its missing areas; when they
  recover blocks, the extent is sent again, replacing the earlier copy, and
  its new hash recorded. A drive that went away resumes from the maps.
- Only when every extent is final does Retro Lab take the whole image's
  SHA-256 and admit it as a master; the per-extent hashes taken on the
  recovery node must all match what arrived. With `RETRO_VERIFY_SOURCE` the
  node re-reads the drive extent by extent and compares hashes, again
  without holding the image.
- The buffer then needs room for a few extents and the ones still being
  retried, not the drive.



## 7. Phases (each a change that can be reviewed alone)

| # | What | Ends with |
|---|---|---|
| 0 | Old Doug imported into Retro Lab and shown restorable; the Windows copy re-checked; then the erase | the conditions in section 4 met |
| 1 | the search baseline (section 5), in Douglas | the real failed conversations pass as regression cases |
| 2 | install both systems (autoinstall files in `dougacq/`), Wi-Fi, Tailscale, mbpfan, lid; the cable kept | both drives boot by Option; reachable over the tailnet and the cable |
| 3 | `dougacq-agent`, deck-api `fetch_dougacq`, cards, restart/shutdown | the MacBook on the deck with its drives and temperatures |
| 4 | streaming recovery (section 6), the recovery service, a scoped upload token | a disposable stick larger than a test buffer imaged from the MacBook, stopped half way and gone on with, bad areas recovered later and reconciled, its files searchable on Douglas |
| 5 | `dougacq-research` with `search`, `fetch`, `research`, its own Brave key and counts | Douglas answers a real research question from it, with sources, and remembers it next time |
| 6 | `products`, `compare`, `compatible`, `prices`, `watch` | a comparison across retailers, a compatibility answer quoting a manufacturer, a watch that fires |
| 7 | the acceptance list in the brief, run end to end | a report of what passed and what did not |

The findings of section 1 and the decisions of sections 4 to 6 go into the
README's refactor (Douglas's search, Retro Lab's recovery, the fleet) and
into ADRs as each phase lands.

## 8. Still open

- Whether Brave's dashboard counts usage per key or only per subscription:
  if only per subscription, DougAquisitions's own counts are the separate
  measure, or it gets a subscription of its own.
- Remote selection of the recovery system at boot (`efibootmgr --bootnext`
  on this Mac's firmware) is unverified; until it is, the recovery system is
  chosen at the machine with Option.
