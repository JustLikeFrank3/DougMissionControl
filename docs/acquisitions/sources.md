# Which sources may be asked

**Status:** Deployed, not validated: on Douglas, the laptop and node1 since 24 December 2026. The worker has done a study handed to it directly; a study asked of Douglas in conversation does not reach it yet. See the [status legend](../README.md#status-legend).

Old Man Doug is a research worker. Shopping is one of the things he researches, not the only one. One table says which sources he may ask and how: `douglas/shopping/policy.py`. Nothing else decides it. His page reader asks it at every address, his research before a page is spent, his API adapters before they ask anything, and Douglas's own page reader asks the same table.

## How a source stands

| Standing | What it means | What is done |
|---|---|---|
| `permitted` | its terms were read and do not forbid reading its pages with a program, or it gave its permission | its pages are read where its `robots.txt` allows, and on the conditions its terms set |
| `api_only` | its pages are not read by a program: its terms forbid that, or do not plainly allow it, and it publishes an interface for programs | its pages are never asked for. Its interface is asked only by what is written for it and named in its row: a shop's API through an adapter the owner set up, with nothing still held against it; an approved source's documented interface through its access method |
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

The rows of the table that have an approved method. Each records three things: the **method** by which the source is read, the **restrictions** that method puts on a program, and the **day it was reviewed**, with the address of what was read. A row without all three is refused when the policy is built. The table below is made from `policy.py` by `registry_table()`, and a test holds this page to it.

There are two methods:

- **pages**: the source's webpages are read where its `robots.txt` allows. Its terms were read and do not forbid that.
- **API**: the source's own published interface is asked, by an access method written for it (`douglas/shopping/methods.py`). Its webpages are never asked for, by the worker or by Douglas.

<!-- registry: made by policy.registry_table() -->
| Source | Kind | Approved method | Restrictions | Reviewed |
|---|---|---|---|---|
| Python documentation (docs.python.org) | documentation | pages: its webpages, where its robots.txt allows | nothing: its legal statements have no terms of use. | 2026-12-21, [what was read](https://www.python.org/about/legal/) |
| MDN Web Docs (developer.mozilla.org) | documentation | pages: its webpages, where its robots.txt allows | not to disrupt the service, and not to gather anything about persons. | 2026-12-21, [what was read](https://www.mozilla.org/en-US/about/legal/terms/mozilla/) |
| Debian (www.debian.org, manpages.debian.org, packages.debian.org) | documentation | pages: its webpages, where its robots.txt allows | nothing: the site has a licence for its pages and no terms of use. | 2026-12-21, [what was read](https://www.debian.org/license) |
| Ubuntu (ubuntu.com) | documentation | pages: its webpages, where its robots.txt allows | personal, educational, non-commercial use, with its notices kept. | 2026-12-21, [what was read](https://canonical.com/legal/terms) |
| RFC Editor and IETF Datatracker (www.rfc-editor.org, datatracker.ietf.org) | documentation | pages: its webpages, where its robots.txt allows | nothing: both publish ways for programs to fetch what they hold. | 2026-12-21, [what was read](https://www.rfc-editor.org/retrieve/bulk/) |
| W3C (www.w3.org) | documentation | pages: its webpages, where its robots.txt allows | to slow down when it answers 429. | 2026-12-21, [what was read](https://www.w3.org/help/) |
| Read the Docs (readthedocs.io) | documentation | pages: its webpages, where its robots.txt allows | nothing of a reader; each project there has its own robots.txt and licence. | 2026-12-21, [what was read](https://about.readthedocs.com/terms-of-service/) |
| Microsoft Learn (learn.microsoft.com) | documentation | API: the Microsoft Learn MCP Server (learn.microsoft.com/api/mcp), without signing in: a documentation page as text, and a search of the documentation | the Learn terms of use: personal, non-commercial use, no load on its servers, its documents not copied on, its copyright notice kept; its tools are listed before one is called; its rate limits are not published, so one request at a time; credited as: Microsoft Learn, © Microsoft. | 2026-12-21, [what was read](https://learn.microsoft.com/en-us/training/support/mcp) |
| SQLite (sqlite.org) | documentation | pages: its webpages, where its robots.txt allows | nothing: code and documentation are in the public domain. | 2026-12-21, [what was read](https://www.sqlite.org/copyright.html) |
| Rust documentation (doc.rust-lang.org, docs.rs) | documentation | pages: its webpages, where its robots.txt allows | nothing: its policies have no terms of use. | 2026-12-21, [what was read](https://www.rust-lang.org/policies) |
| PostgreSQL (www.postgresql.org) | documentation | pages: its webpages, where its robots.txt allows | nothing: its policies have no terms of use. | 2026-12-21, [what was read](https://www.postgresql.org/about/policies/) |
| Wikipedia (wikipedia.org) | documentation | API: the MediaWiki REST API on the wiki itself (/w/rest.php/v1): an article's text, and a search for articles | a User-Agent that names the program and says how its owner can be reached; requests one after another; compressed answers; a wait when it answers 429 or 503; its text is under CC BY-SA 4.0 and is credited with the article's address; credited as: Wikipedia, under CC BY-SA 4.0 (https://creativecommons.org/licenses/by-sa/4.0/). **Not read yet: waits for a contact the owner sets.** | 2026-12-21, [what was read](https://foundation.wikimedia.org/wiki/Policy:Wikimedia_Foundation_API_Usage_Guidelines) |
| GitHub (github.com) | repository | API: its REST API (api.github.com), without signing in: a public repository's README, a file in it, its latest release, and a search for repositories | 60 requests an hour and ten searches a minute from one address; a User-Agent that names the program; when it answers 403 or 429, nothing more until the time it gives; nothing about persons gathered, sold or used to solicit. | 2026-12-21, [what was read](https://docs.github.com/en/rest/using-the-rest-api/getting-started-with-the-rest-api) |
| PyPI (pypi.org) | repository | pages: its webpages, where its robots.txt allows | no excessive use, and nothing about persons sold or used to solicit. | 2026-12-21, [what was read](https://policies.python.org/pypi.org/Acceptable-Use-Policy/) |
| SourceForge (sourceforge.net) | repository | pages: its webpages, where its robots.txt allows | that its pages' own text is not reproduced without its licence (open-source code excepted). | 2026-12-21, [what was read](https://slashdotmedia.com/terms-of-use/) |
| Launchpad (launchpad.net) | repository | pages: its webpages, where its robots.txt allows | that a program names itself in its User-Agent. | 2026-12-21, [what was read](https://launchpad.net/legal) |
| SourceHut (sr.ht) | repository | pages: its webpages, where its robots.txt allows | a User-Agent naming the program and its operator; indexing, open-access research or archiving only. **Not read yet: waits for the owner's own reading of its terms and a contact the owner sets.** | 2026-12-21, [what was read](https://man.sr.ht/terms.md) |
| arXiv (arxiv.org) | publication | pages: its webpages, where its robots.txt allows | no indiscriminate downloading; the time its robots.txt asks between requests; to stop at a 403. | 2026-12-21, [what was read](https://info.arxiv.org/help/robots.html) |
| PubMed (pubmed.ncbi.nlm.nih.gov) | publication | API: NCBI's E-utilities (eutils.ncbi.nlm.nih.gov): one record's citation and abstract, and a search | no more than three requests a second; the program's name and its owner's mailbox with each request; large jobs at night or at weekends; the National Library of Medicine credited; an abstract may be under its publisher's copyright, so short excerpts only; credited as: PubMed, courtesy of the U.S. National Library of Medicine. **Not read yet: waits for a contact the owner sets.** | 2026-12-21, [what was read](https://www.ncbi.nlm.nih.gov/home/about/policies/) |
| DOAJ (doaj.org) | publication | pages: its webpages, where its robots.txt allows | that its site's own text is not reproduced; its records are free. | 2026-12-21, [what was read](https://doaj.org/terms/) |
| Zenodo (zenodo.org) | publication | pages: its webpages, where its robots.txt allows | a User-Agent that names the program; no military use. | 2026-12-21, [what was read](https://about.zenodo.org/terms/) |
<!-- registry ends -->

A row covers the hosts it names and what is under them, and nothing else of the same organisation. Each source's terms and policies were read on 2026-12-21, by a program, twice and independently: the second reading was told to look for what the first had missed. Wikipedia is a general reference, filed with documentation.

### Read through their own interfaces

Four sources were first approved for their webpages on a reading of their terms that could be read another way. They stay in the registry, and each is now read only through the access its own documentation gives programs. The documentation of each was read on 2026-12-21; no approval of these four rests on how a sentence of its terms is taken any more.

| Source | Interface | What an address becomes | What its documentation asks | Stands |
|---|---|---|---|---|
| GitHub | its REST API, `api.github.com`, without signing in | a repository's address: its README. A file's address (`/blob/<branch>/<path>`): the file. `/releases`: the latest release. Its search: repositories that say the words of themselves, the most starred first | 60 requests an hour and ten searches a minute from one address; a `User-Agent` naming the program; after a 403 or 429 nothing more until the time it gives. Its acceptable use policies say what is had through the API is not scraping and is under the API terms | may be asked |
| Microsoft Learn | the Microsoft Learn MCP Server, `learn.microsoft.com/api/mcp`, without signing in | a documentation page's address: the page as text, by its tool `microsoft_docs_fetch` (an address that names no language is its English page; questions and answers, people's pages and the site's own are not documentation and are not covered). Its search: `microsoft_docs_search` | the Learn terms of use; tools are listed before one is called and are not taken for granted; rate limits are not published | may be asked |
| Wikipedia | the MediaWiki REST API on the wiki, `/w/rest.php/v1` | an article's address: the article. Its search: articles | a `User-Agent` that names the program and says how its owner can be reached; requests one after another; a wait after a 429 or 503; credit under CC BY-SA 4.0 | **waits for a contact** |
| PubMed | NCBI's E-utilities, `eutils.ncbi.nlm.nih.gov` | a record's address: its citation and abstract. Its search: records | no more than three requests a second; the program's name and its owner's mailbox with each request; credit to the National Library of Medicine | **waits for a contact that is a mailbox** |

How they are held to that:

- *Nothing else of the source is read.* An address the interface has nothing for (an issue, a person's page, a discussion, the site's own pages, `docs.github.com`) is left out and said: "it is read through its own published interface and never as a page, and that interface has nothing for the address". Nothing is sent for it.
- *Only the interface's own host is asked.* A method names its hosts, and the reader refuses any other. A redirect is followed inside the interface (a repository that was renamed) and nowhere else.
- *A page cannot lead to the page.* A page that sends the reader on to one of these sources hands the address to its access method.
- *Told to wait, it waits.* After a 403, 429 or 503 nothing more is asked of that interface until the time it gave (`Retry-After`, or GitHub's reset time), or a minute where it gave none, and never longer than an hour. At least a second is left between two questions to one interface, whichever job is asking.
- *Microsoft Learn's tools are asked for first.* The method lists the server's tools and goes on only if it offers the two it uses, each taking what the method gives it. A server that offers something else is not guessed at. The method speaks the Model Context Protocol's revision of 2026-07-28 (each request whole in itself, no session), which the server's release notes say it speaks.
- *What the server says to the program is not the document.* With every answer the server sends a second piece of text addressed to the program that asked: a session id, and an instruction to send it back with later requests. That piece is never passed on as what the source says, and it is not obeyed: nothing in the server's documentation asks for it, and the worker keeps no session. An address is taken only from a search result's own field for it, never picked out of a document's text.
- *Nothing signs in.* No key, token or account is used by any of the four. GitHub's limit without a token is 60 requests an hour; that is what the worker has.
- *The credit goes with the text.* Wikipedia's licence, the National Library of Medicine and Microsoft ask to be credited. Douglas's program says the credit under his reply from this table, by where a source is, and never from what came with the job.

**What was read, and what it says** (for the sources read as pages)

| Source | What was read |
|---|---|
| Python documentation | Legal statements. There are no terms of use |
| MDN Web Docs | Mozilla's website terms and acceptable use policy: silent on programs |
| Debian | The site's licence page. There are no terms of use |
| Ubuntu | Canonical's website terms: silent on programs |
| RFC Editor, IETF Datatracker | No site terms; both publish ways for programs to fetch what they hold |
| W3C | Its help pages: automated requests are rate-limited |
| Read the Docs | Terms of service: silent on reading hosted documentation |
| SQLite | Copyright page: public domain |
| Rust documentation | The project's policies. There are no terms of use |
| PostgreSQL | The policies index. There are no terms of use |
| PyPI | Terms of service and acceptable use policy: scraping is not restricted beyond load and misuse |
| SourceForge | Slashdot Media's terms: silent on programs |
| Launchpad | Its policies: scripts and robots are allowed on the website. Its `robots.txt` asks that nothing of it goes to an AI model, so while it says so nothing is read |
| SourceHut | Terms: a program is allowed for indexing, open-access research or archiving, never for profit or to train a model |
| arXiv | Its page for robots and its API terms: no indiscriminate downloading |
| DOAJ | Terms: silent on programs |
| Zenodo | Terms and developer pages: silent on reading |

"Silent" means the terms were read and say nothing of programs.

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

Respected for every webpage that is read, by the worker and by Douglas's own page reader, with the same code (`Policy.robots`). By the standard (RFC 9309): the group that names the program, or else the group for everybody; the longest line that matches decides, and of two as long the one that allows. It only takes away: a `robots.txt` that allows an address opens nothing the terms close, and a source that is not read is not asked for its `robots.txt` either.

Each program goes by its own name in a `robots.txt`: the worker is `DougShopping`, Douglas is the first word of his `User-Agent` (`Douglas-home-assistant`). A group that names one does not bind the other.

Two things beyond the standard are respected, as the site's own plainly written wish:

- **`Crawl-delay`.** The time is left between two page requests to that site. For the worker the wait is the job's own, and a site that asks for more than 30 seconds is left out after its first page. Douglas waits out up to eight seconds within a reply; past that he says the site asks for time and when it can be read again. A row of the table can ask for a time of its own (`pace`), where a source's terms state one.
- **`Content-Signal: ai-input=no`.** The site asks that nothing of it is given to an AI model. What either program reads does go to one, so nothing is read.

A file that will not be given to a program (401, 403, 429) is a refusal and is said as one; no answer means nothing is read; no file closes nothing. One file is asked for once in six hours.

**A source's own interface is not a webpage.** `robots.txt` is asked for webpage access. A request to a documented interface (GitHub's API, the Learn MCP server, the MediaWiki REST API, the E-utilities) is made under that interface's own terms, which the access method keeps to, and its host's `robots.txt` is not asked. One case is not reconciled and is the owner's to weigh before he sets a contact: Wikipedia's `robots.txt` closes `/w/` to crawlers, its robot policy says to honour `robots.txt`, and its API pages provide for programs that call the API under `/w/`. Nothing is asked of Wikipedia until he sets a contact.

## Where it is asked

- *Every page request of the worker's.* The one reader (`sources.Reader`): the first address, each address a site sends it on to, an address the owner gave, and the site's `robots.txt`.
- *Before a page is spent.* The research asks the table first, so an address that is left out costs no request and none of the job's pages. Of search results as near the subject, an approved source is read first.
- *Every question to an interface.* Only through what the table names for that source: an adapter with nothing held against it, or an access method.
- *Douglas's own page reader.* `read_page` asks the same table before the first address and at every redirect, then the site's `robots.txt` for the first address and for each address a page sends him on to, and reads the four sources above through the same access methods (`shopping/methods.py`, which his installer copies). What he is told when a page is not read is the program's words: "its robots.txt asks programs not to read that address", "it would not give a program its robots.txt", "its robots.txt could not be had just now".

Not changed, and not webpage access: Douglas's weather, news feeds and web search, which ask services the owner set up, and his Wikipedia lookup (see "Still open").

## A study

A kind of work about a subject and not a product: `mode: study`, the subject in `product`, optionally one address in `url`. It is what makes the worker useful for general research without touching a shop.

- It asks the approved sources first: each one whose interface has a search is asked for the subject, and two of what each finds are read, through the interface.
- It searches the open web only where that gave fewer than three sources. What a web search finds is put to the policy like any address: a commercial source nobody reviewed is never read, an unreviewed one of another kind is read where its `robots.txt` allows and is said to be unreviewed.
- Its findings are the sources with what they say: up to five excerpts of each, each with its address, when it was retrieved, how the source stands, the method it was read by (`pages` or `api`), its kind, and the credit its terms ask for. Nothing is said of models, prices or sellers.
- An excerpt is a line of the source that has words of the subject. A word counts for more the fewer lines of that source have it (on a page about SQLite every line says SQLite; the lines wanted say the rest), a sentence counts for more than a line of code or a name alone, a heading is passed over, and the excerpts stay in the order the source has them.
- A file read through an interface (a README, a page of documentation kept in a repository) is read by the paragraph, as a page is: lines indented alike are one paragraph, while a heading, an item of a list, a row of a table and a line of code each stay their own.
- A document an interface gave that says nothing of the subject is not a source and is not a refusal: the next thing found is still read.
- Douglas is handed a little of what each source says with the findings (as somebody else's words, quoted), and his program says the credit and which sources were read with nobody having read their terms under his reply.

Its limits: the worker does not answer the question, it gathers what the sources say; excerpts are chosen by the subject's words, not by understanding, and words are matched as they are written ("shared" does not find "share"); what a source's own search finds is that source's judgement of what is relevant, and GitHub's finds whatever repositories describe themselves in those words, whoever wrote them: "repository" says where a thing was read, not that it is an authority; an approved source that is read as pages and has no search of its own (the Python documentation, the RFC Editor, SQLite) is reached only by an address the owner gives or by the web search.

## Left out is not refused

| | In the findings | Under Douglas's reply |
|---|---|---|
| Left out by the policy: nothing was asked | `skipped`: the source, how it stands, one word of why, at how many addresses | "Left out by the house's source policy, and not asked: Amazon, dell.com (a seller, a marketplace or a maker's own site whose terms nobody here has read: those are not read until somebody has); Wikipedia (its terms allow a program on conditions that are not met for him yet)." |
| Read once and found to be a seller's | `skipped`, why `found_selling` | "Read once and found to be a seller's page, with nobody having read the seller's terms, so nothing from it was kept and it is not read again: (host)." |
| Asked, and it refused | `attempts`; `could_not_read` in what Douglas is handed | he is told to say which he tried and could not read |
| Read with nobody having read its terms | `access: unreviewed` on the source | "Read where their robots.txt allows, with nobody having read their terms: (hosts)." |

An address of a source that is read through its interface, which that interface has nothing for, is left out in the first way, with the word `not_covered`.

The words are the program's own; the worker sends one word from a fixed list.

## Settings

All in the worker's private file, all the owner's to set, none in the repository.

| Setting | What it does |
|---|---|
| `DOUG_SHOPPING_UNREVIEWED` | `robots` (as shipped): unreviewed sources that are not commercial are read where their `robots.txt` allows. `never`: none is |
| `DOUG_SHOPPING_CONTACT` | the address of a page or of a mailbox where the owner can be reached. Sent to the sources whose terms ask for it, and to no other: in the User-Agent to Wikipedia, with each request to PubMed. Without it those sources are not asked anything. PubMed asks for a mailbox: the address of a page opens Wikipedia and not PubMed |
| `DOUG_SHOPPING_ARCHIVES` | the local archives, each a short name and a directory's full path |
| `DOUG_SHOPPING_MANUFACTURERS` | more makers' domains: commercial sources like the ones named in the table |
| `DOUGLAS_CONTACT` (on Douglas, for his own reader) | the same contact, for the same sources |

At its start the worker says in its log which approved sources are not read yet and what each waits for. Its description of itself gives the registry's size by kind and how many archives are named: never a path, a name or the contact.

## What rests on a reading

The four approvals that depended on how a sentence was read (GitHub, Wikipedia, Microsoft Learn, PubMed) no longer do: each is read through an interface its own documentation gives programs. What is left:

1. **Wikipedia: `robots.txt` and the API.** See "`robots.txt`" above. Not reconciled by anything that was read.
2. **Microsoft Learn: keeping.** Its terms say its documents "will not be copied or posted on any network computer". The MCP server's page offers it to AI agents under the same terms and does not say how the two fit. What is kept of a document is its title and short excerpts with its address.
3. **PubMed: the help pages.** The E-utilities' own help pages showed a program a CAPTCHA and were not read. The row rests on NCBI's policies page and the National Library of Medicine's guide to them, which give the address, the rate and the `tool` and `email` parameters.
4. **Reproduction.** Several approved sources reserve the reproduction of their pages' text (SourceForge, DOAJ, Canonical, Microsoft). What is kept of a page is its title and short excerpts with the address: three for a product, five for a study.

## Still open

1. *A contact.* Until `DOUG_SHOPPING_CONTACT` is set the worker asks nothing of Wikipedia or PubMed, and until `DOUGLAS_CONTACT` is set neither does Douglas's page reader. It is the owner's to choose and set; none is in the repository.
2. *Douglas's own Wikipedia lookup* asks Wikipedia's Action API under his name with no contact, as it always has. It is not his page reader and was not changed. By the reading above it should wait for a contact too.
3. *The access methods against the real interfaces.* GitHub's and Microsoft Learn's were run: see "What was run" below. Wikipedia's and PubMed's have never asked the real interface anything, and will not until a contact is set.
4. *Douglas's part of a study.* What he is handed and what his tool says of the new kind of work are tested as the program's own text. Whether his model chooses it, and what he says with it, is not tested: that needs his model, on his machine.
5. *The makers.* Sixteen makers' sites are closed as commercial sources nobody has reviewed. Each needs its terms read to get a row of its own. A seventeenth, NVIDIA's, were read, and forbid it.
6. *Local archives:* everything under that heading.
7. *Other interfaces worth a method:* arXiv's API, Crossref, OpenAlex, Semantic Scholar, PyPI's JSON API, Software Heritage. None is written.
8. *What a source is found to be is forgotten at a restart.* A seller known only by having been read once is asked for one page again after the worker restarts.
9. *The names.* The module, the service and the name in the User-Agent still say "shopping".

## What was run

**In the tests.** Every test of the access methods, of `robots.txt` in Douglas's reader and of a study uses a stand-in for the network: no test asks a real interface or a real site anything. Since the run below, the stand-in for Microsoft Learn's server answers in the shapes the real one answered in.

**Against the real sources, on 2026-12-22.** Two small studies were run from this branch on a development machine: the worker's own server on loopback with a throwaway database, the job handed over by Douglas's own client code (`start`, then `status`), the worker's own reader with the house policy as shipped. No contact was set, no search key, no model. Nothing was deployed, so this is not the worker's machine and not Douglas: his model never saw the findings.

| | "SQLite write-ahead logging concurrency", given `https://www.sqlite.org/wal.html` | "Python sqlite3 connection shared between threads", given the address of `Doc/library/sqlite3.rst` in `python/cpython` on GitHub |
|---|---|---|
| Asked, in order | `www.sqlite.org/robots.txt`, then the page; GitHub's API: one search, two READMEs; Microsoft Learn's MCP server: its tools, one search, two pages | GitHub's API: the file, one search (nothing found); Microsoft Learn's MCP server: its tools, one search, two pages |
| Hosts | `www.sqlite.org`, `api.github.com`, `learn.microsoft.com` | `api.github.com`, `learn.microsoft.com` |
| Time | about 7 seconds | about 6 seconds |
| Found | 5 sources, all from the registry: SQLite's own page (pages), two repositories' READMEs (API), two Learn pages (API) | 3 sources, all from the registry: the file (API), two Learn pages (API) |
| The most useful thing it said | SQLite's page: "WAL provides more concurrency as readers do not block writers and a writer does not block readers." | The file: with `check_same_thread` false "the connection may be accessed in multiple threads; write operations may need to be serialized by the user to avoid data corruption" |
| Left out or refused | nothing | nothing |
| What Douglas would be handed | 3,245 characters: each source with its address, standing, method and two lines of what it says (each cut at 260 characters); credit "Microsoft Learn, © Microsoft" | 2,336 characters, the same shape and credit |

Neither Wikipedia nor PubMed was asked anything: both wait for a contact, and the worker said so at its start.

What the first run got wrong, and what was changed for it (each with a test):

1. *Microsoft Learn's search found pages and the worker could read none of them.* The server gives addresses without a language (`/dotnet/...`), with a view and a place in the page; the method only took addresses that named a language. Worse, it then picked an address out of a document's text (`/en-us/ef/core/`, a link inside a result) and asked for that. Now an address without a language is the English page, and an address comes only from a result's own field.
2. *The server's note to the program was read as part of the page.* See "What the server says to the program is not the document" above.
3. *A page that did not say the subject in its first forty lines was taken for a refusal* ("the site asked for a person"), and the whole source was shut for the job. That rule is for a shop's page; a document may say its subject anywhere, and one that never does is simply not a source.
4. *The excerpts were the lines with the most common word.* On SQLite's page that was any line saying SQLite; the sentence about readers and writers was not among them. See how an excerpt is chosen, above.
5. *A file's sentences were cut where the file wraps its lines.* "If ``False``, the connection may be accessed in multiple threads;" was an excerpt, without the half that says what to do about it.
6. *GitHub's search, asked to look in READMEs too, found the largest lists of other projects.* It now asks only for repositories that say the words of themselves.

What it still does badly, seen in these runs and not changed:

- GitHub's search found two small projects that use SQLite's write-ahead log, not anything about it. They are read correctly and say little. For the second subject it found nothing.
- Microsoft Learn's search answered the second subject with pages about another driver (`mssql-python`), which say a true thing about sharing connections and are not about `sqlite3`. Three of the five excerpts of one of them are lines of code.
- Nothing weighs one source against another: a maker's own documentation and a stranger's README are both "from the approved registry".

Not run: a study through Douglas himself (his model choosing the tool and saying the findings); the worker on its own machine; a web search (no key was set); Wikipedia and PubMed; a source telling the worker to wait (403, 429, 503), which only the stand-ins have done.

## Held by

`AccessPolicy`, `Registry` and `AccessMethods` in `douglas/test_shopping.py` (every interface there is a stand-in: no test asks a real one anything); `test_a_source_left_out_by_policy_is_said_apart_from_a_shop_that_refused` and `test_a_study_comes_back_as_what_the_sources_say_with_how_each_was_read_and_whose_text_it_is` in `douglas/test_delegation.py`; Douglas's own reader, its `robots.txt` and its access methods in `douglas/test_douglas_voice.py`; Mission Control's words for a study in `tools/peer-health/test_acq.py` and `pi/deck-api/test_fleet.py`.
