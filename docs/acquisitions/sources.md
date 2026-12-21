# Which sources may be asked

Old Man Doug is a research worker. Shopping is one of the things he researches, not the only one. One table says which sources he may ask and how: `douglas/shopping/policy.py`. Nothing else decides it. His page reader asks it at every address, his research before a page is spent, his API adapters before they ask anything, and Douglas's own page reader asks the same table.

Nothing described here is deployed.

## How a source stands

| Standing | What it means | What is done |
|---|---|---|
| `permitted` | its terms were read and do not forbid reading its pages with a program, or it gave its permission | its pages are read where its `robots.txt` allows, and on the conditions its terms set |
| `api_only` | its terms forbid reading its pages with a program, and it publishes an API | its pages are never asked for. Its API is asked only through an adapter written for it, set up by the owner, with nothing still held against it |
| `prohibited` | its terms forbid reading its pages with a program, and it has no API this house may use | nothing is asked of it |
| `unreviewed` | nobody here has read its terms. Everything that is not in the table is this | a commercial one is never read. Any other is read only where its `robots.txt` allows, and is said to have been read with nobody having read its terms |

`DOUG_SHOPPING_UNREVIEWED=never` in the worker's private settings reads no unreviewed source at all. No setting opens an unreviewed commercial source: the way to read a seller is to read its terms and give it a row.

## What kind of source it is

A source is commercial (a seller, a marketplace, a maker's own site, a publisher that sells what it publishes), or one of the four kinds the approved registry is kept for: technical documentation, open-source repositories, research publications, local archives.

Which sources are commercial is known in three ways, and none of them asks anybody anything:

1. **By name.** The table's own rows (Amazon, Walmart and the others whose terms pages would not answer a program), and four lists of domains in `policy.py`: the makers the research ranks first (`MAKERS`: Dell, HP, Lenovo, NVIDIA, AMD, Intel, the watch and audio makers, AGV), the marketplaces a listing may be on (`MARKETS`), other sellers a product search commonly finds (`SELLERS`), and publishers that sell what they publish (`PUBLISHERS`). A maker the owner adds with `DOUG_SHOPPING_MANUFACTURERS` joins them.
2. **By what the page is wanted for.** A page asked for in order to find a seller, a price or a listing is asked of its source as of a commercial one, whoever the source is. Every search of a job about prices is such a search, so is any search whose words are for sellers ("retailer price", "completed sales", "buy part number": `FOR_SELLERS`, with each phrase held to what it is by a test), and so is an address the owner gives as a listing. The purpose holds at every address the reader is sent on to.
3. **By what the page turned out to be.** A page read as something else that offers the thing for sale is a seller's page. Nothing of it is kept (no source, no product, no price), the source is closed for as long as the worker runs, and the findings say so apart: "Read once and found to be a seller's page ... nothing from it was kept".

The third is the limit of this. A seller nobody named, found by a search that was not for sellers, is asked for one page before it is known. A site that sells nothing on the page that was read (a maker's manual on a domain not on the list, a review site) is not taken for commercial at all and is read where its `robots.txt` allows.

**What this means for the work as it stands.** A job about prices reads no shop today: no seller is permitted, and the only API adapter that is written is held. It says which sellers were left out and why. Work about what a thing is or fits loses the makers' own pages until each maker has been reviewed; it still reads the approved registry and whatever is neither commercial nor reviewed.

## The approved registry

The rows of the table that are `permitted`. Each source's own terms and policies were read on 2026-12-21, by a program, twice and independently: the second reading was told to look for what the first had missed. "Silent" means the terms were read and say nothing of programs. A row covers the hosts it names and nothing else of the same organisation.

**Technical documentation and reference**

| Source | Hosts | What was read, and what it says | What it asks |
|---|---|---|---|
| Python documentation | docs.python.org | Legal statements. There are no terms of use | nothing |
| MDN Web Docs | developer.mozilla.org | Mozilla's website terms and acceptable use policy: silent on programs | not to disrupt the service; nothing gathered about persons |
| Debian | www.debian.org, manpages.debian.org, packages.debian.org | The site's licence page. There are no terms of use | nothing |
| Ubuntu | ubuntu.com and what is under it | Canonical's website terms: silent on programs | personal, educational, non-commercial use, with its notices kept |
| RFC Editor, IETF Datatracker | www.rfc-editor.org, datatracker.ietf.org | No site terms; both publish ways for programs to fetch what they hold | nothing |
| W3C | www.w3.org | Its help pages: automated requests are rate-limited | to slow down on a 429 |
| Read the Docs | readthedocs.io | Terms of service: silent on reading hosted documentation | each project's own `robots.txt` and licence |
| Microsoft Learn | learn.microsoft.com | Terms of use: silent on robots (see "What rests on a reading") | personal, non-commercial use; no load; documents not copied on |
| SQLite | sqlite.org | Copyright page: public domain | nothing |
| Rust documentation | doc.rust-lang.org, docs.rs | The project's policies. There are no terms of use | nothing |
| PostgreSQL | www.postgresql.org | The policies index. There are no terms of use | nothing |
| Wikipedia | wikipedia.org | Robot policy, User-Agent policy, terms of use: a program that follows the robot policy is allowed | **waiting: a contact.** A User-Agent that says how the owner can be reached; plain article addresses; compressed answers; slow down on a 429 |

Wikipedia is a general reference, filed with documentation: the owner named four kinds and it is none of them exactly.

**Open-source repositories and package indexes**

| Source | Hosts | What was read, and what it says | What it asks |
|---|---|---|---|
| GitHub | github.com, docs.github.com | Acceptable use policies and terms of service: allows on conditions (see "What rests on a reading") | public information that is not about persons, for research; nothing sold or used to solicit; no load |
| PyPI | pypi.org | Terms of service and acceptable use policy: scraping is not restricted beyond load and misuse | no excessive use |
| SourceForge | sourceforge.net | Slashdot Media's terms: silent on programs | its pages' own text not reproduced without its licence (open-source code excepted) |
| Launchpad | launchpad.net | Its policies: scripts and robots are allowed on the website | a User-Agent that names the program. Its `robots.txt` asks that nothing of it goes to an AI model, so while it says so nothing is read |
| SourceHut | sr.ht | Terms: a program is allowed for indexing, open-access research or archiving, never for profit or to train a model | **waiting: a contact, and the owner's reading** of whether this worker's use is one of those |

**Research publications**

| Source | Hosts | What was read, and what it says | What it asks |
|---|---|---|---|
| arXiv | arxiv.org | Its page for robots and its API terms: no indiscriminate downloading | the 15 seconds its `robots.txt` asks between requests; stop at a 403 |
| PubMed | pubmed.ncbi.nlm.nih.gov | NCBI's policies: a script making many requests belongs to its E-utilities | single records, a few |
| DOAJ | doaj.org | Terms: silent on programs | its site's own text not reproduced; its records are free |
| Zenodo | zenodo.org | Terms and developer pages: silent on reading | a User-Agent that names the program; no military use |

**Read, and found closed**

| Source | Standing | What its terms say |
|---|---|---|
| Raspberry Pi (raspberrypi.com) | `prohibited` | bars text and data mining and web scraping of the site. The documentation's source is on GitHub |
| NVIDIA (nvidia.com, its documentation included) | `prohibited` | bars robots, spiders, scrapers and crawlers. Its documentation's `robots.txt` allows programs: the terms decide |
| Google Scholar | `prohibited` | automated access against its `robots.txt` is barred, and its `robots.txt` closes it; no API |
| PubMed Central | `api_only`, no adapter | articles may be fetched by a program only through its own services for that, the open ones too |
| Semantic Scholar | `api_only`, no adapter | its API licence bars copying the website by automated means; the API needs no key |
| NASA ADS | `api_only`, no adapter | bars robots without written permission; its API needs an account |
| Open Library | `api_only`, no adapter | says not to scrape its pages and to use its API |
| Elsevier (sciencedirect.com, elsevier.com) | `api_only`, no adapter | bars robots, spiders, crawlers and scrapers; its API needs registration |
| Springer (link.springer.com) | `api_only`, no adapter | bars systematic downloading and crawler programs; its API needs registration |
| Bitbucket | `api_only`, no adapter | bars access by anything but its published interfaces |
| npm (npmjs.com) | `api_only`, no adapter | bars automated access to the website; the registry's API is open |
| Docker Hub | `api_only`, no adapter | bars automated means except its documented APIs |

**Not in the table.** These are unreviewed, and are read where their `robots.txt` allows unless they are on a commercial list. Each is here as something for the owner to read in a browser, or to leave.

- *Would not answer a program on 2026-12-21:* ArchWiki (a bot check on the wiki itself), GNU (429), Stack Overflow and Stack Exchange (the reading tool would not fetch them), git.kernel.org (limited for the reader's network), GNU Savannah (answered with a page for scrapers), sources.debian.org, Europe PMC, bioRxiv and medRxiv, CORE, HAL, PLOS, the Internet Archive (a title and no text). Europe PMC's `robots.txt` turns away the AI agents it knows by name; this worker is not among them.
- *Read, with something left unread:* GitLab (its website terms), Codeberg (terms silent, not read a second time), Hugging Face (a supplement to its terms; its content policy names bots and bulk activity), crates.io (the live page is a program, read only from its draft), Software Heritage and OpenAlex and Crossref (their APIs are the way; no adapter).
- *No terms found to cite:* docs.kernel.org, man7.org.
- *Taken for commercial, never read:* Wiley Online Library, IEEE Xplore, the ACM Digital Library, SSRN, ResearchGate, nature.com.

## Local archives

A local archive is a directory on the worker's own machine that the owner names in its private settings: `DOUG_SHOPPING_ARCHIVES=manuals=/srv/manuals;papers=/srv/papers`. None is named in the repository, which is public. A file is in an archive by where it really is: `Policy.archive(path)` follows links and `..` first, so a link out of the archive is not in it.

That is the whole of it today. **No kind of work reads a local archive yet**: the registry holds the kind and the check, and there is no reader behind it. What is in the house's archives is personal, the worker's findings go on to conversations and notifications, and the archives are not on the worker's machine. Which archive, what may leave it and by which road are the owner's to decide first. Douglas's own archive search is another road with rules of its own.

## `robots.txt`

Respected for every page that is read, by the standard (RFC 9309): the group that names this program (`DougShopping`), or else the group for everybody; the longest line that matches decides, and of two as long the one that allows. It only takes away: a `robots.txt` that allows an address opens nothing the terms close, and a source that is not read is not asked for its `robots.txt` either.

Two things beyond the standard are respected, as the site's own plainly written wish:

- **`Crawl-delay`.** The time is left between two page requests to that site, whichever job is asking. The wait is the job's own. A site that asks for more than 30 seconds is left out after its first page. A row of the table can ask for a time of its own (`pace`), where a source's terms state one; none does yet.
- **`Content-Signal: ai-input=no`.** The site asks that nothing of it is given to an AI model. What this worker reads does go to one, so nothing is read.

A file that will not be given to a program (401, 403, 429) is a refusal and is said as one; no answer means nothing is read; no file closes nothing. One file is asked for once in six hours.

## Where it is asked

- *Every page request of the worker's.* The one reader (`sources.Reader`): the first address, each address a site sends it on to, an address the owner gave, and the site's `robots.txt`.
- *Before a page is spent.* The research asks the table first, so an address that is left out costs no request and none of the job's pages. Of search results as near the subject, an approved source is read first.
- *Every question to an API.* Only through an adapter the table names for that source, with nothing held against it.
- *Douglas's own page reader.* `read_page` asks the same table before the first address and at every redirect. It does not ask `robots.txt` (see "Still open").

## Left out is not refused

| | In the findings | Under Douglas's reply |
|---|---|---|
| Left out by the policy: nothing was asked | `skipped`: the source, how it stands, one word of why, at how many addresses | "Left out by the house's source policy, and not asked: Amazon, dell.com (a seller, a marketplace or a maker's own site whose terms nobody here has read: those are not read until somebody has); Wikipedia (its terms allow a program on conditions that are not met for him yet)." |
| Read once and found to be a seller's | `skipped`, why `found_selling` | "Read once and found to be a seller's page, with nobody having read the seller's terms, so nothing from it was kept and it is not read again: (host)." |
| Asked, and it refused | `attempts`; `could_not_read` in what Douglas is handed | he is told to say which he tried and could not read |
| Read with nobody having read its terms | `access: unreviewed` on the source | "Read where their robots.txt allows, with nobody having read their terms: (hosts)." |

The words are the program's own; the worker sends one word from a fixed list.

## Settings

All in the worker's private file, all the owner's to set, none in the repository.

| Setting | What it does |
|---|---|
| `DOUG_SHOPPING_UNREVIEWED` | `robots` (as shipped): unreviewed sources that are not commercial are read where their `robots.txt` allows. `never`: none is |
| `DOUG_SHOPPING_CONTACT` | the address of a page or of a mailbox where the owner can be reached. Sent in the User-Agent to the sources whose terms ask for it, and to no other. Without it those sources are not read |
| `DOUG_SHOPPING_ARCHIVES` | the local archives, each a short name and a directory's full path |
| `DOUG_SHOPPING_MANUFACTURERS` | more makers' domains: commercial sources like the ones named in the table |
| `DOUGLAS_CONTACT` (on Douglas, for his own reader) | the same contact, for the same sources |

At its start the worker says in its log which approved sources are not read yet and what each waits for. Its description of itself gives the registry's size by kind and how many archives are named: never a path, a name or the contact.

## What rests on a reading

Four approvals depend on how a sentence is read. Each is the owner's to strike.

1. **GitHub.** Its acceptable use policies say what information from the service may be used for, however it was obtained: by researchers, where it is public and not about persons, and by archivists. This worker's use is read as that research. A stricter reading takes those two for the only uses allowed.
2. **Wikipedia.** Its terms of use bar automated uses "not approved by the community". Its robot policy sets out what a reading program must do and allows one that does. The first is read here as being about what the second does not cover. Its User-Agent policy words the contact as something a program "should" give, and says one that does not may be blocked without notice: that is taken here for a condition, so nothing is read without one.
3. **Microsoft Learn.** Material is not to be obtained "through any means not intentionally made available". Its pages are public and it publishes an index for programs, so reading them is taken for a means it made available.
4. **PubMed.** Its guidelines send scripts to its E-utilities and are addressed to those making many requests. A record now and then is read here as outside them.

Several approved sources reserve the reproduction of their pages' text (SourceForge, DOAJ, Canonical, Microsoft). What the worker keeps of a page is its title and up to three short excerpts with the address; whether it should keep less is open.

## Still open

1. *The four readings above*, and the sources not in the table.
2. *A contact.* Until `DOUG_SHOPPING_CONTACT` is set the worker does not read Wikipedia, and until `DOUGLAS_CONTACT` is set neither does Douglas's page reader. His own Wikipedia lookup, which asks Wikipedia's API under his name, is not part of this and is unchanged; it would send the contact once one is set.
3. *The makers.* Sixteen makers' sites are closed as commercial sources nobody has reviewed. Each needs its terms read to get a row of its own. A seventeenth, NVIDIA's, were read, and forbid it.
4. *Local archives:* everything under that heading.
5. *APIs worth an adapter* for research that is not shopping: arXiv, PubMed's E-utilities, Crossref, OpenAlex, Semantic Scholar, GitHub, PyPI, Software Heritage. None is written. Each has terms on rate, attribution and keeping that an adapter would have to hold, as Best Buy's does.
6. *Douglas's own page reader and `robots.txt`.* It asks the table and not `robots.txt`: he reads addresses people give him on every subject. Whether it should is the owner's to say.
7. *What a source is found to be is forgotten at a restart.* A seller known only by having been read once is asked for one page again after the worker restarts.
8. *The names.* The module, the service and the name in the User-Agent still say "shopping".

## Held by

`AccessPolicy` and `Registry` in `douglas/test_shopping.py`; `test_a_source_left_out_by_policy_is_said_apart_from_a_shop_that_refused` in `douglas/test_delegation.py`; Douglas's own reader in `douglas/test_douglas_voice.py`.
