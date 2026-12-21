# Doug Shopping

Old Man Doug, the 2012 MacBook Pro, runs the research worker. Douglas delegates product identification, listing and value research, compatibility, price comparisons, and stock checks from an authenticated owner conversation. He can answer other questions while the worker runs. Ask Douglas for the findings, the sources behind a result, or to cancel a job or price watch.

## Handing work to Old Man Doug

Old Man Doug is the DougAcquisitions node: he researches, and nothing else. Ask Douglas in the owner conversation on the phone or the Flight Deck, in plain words:

> Have Old Man Doug find the cheapest LIFX E26 colour bulb. Report back with his findings. Do not purchase anything.

What happens, and which part does it ([ADR 0025](../architecture/decisions/0025-work-is-handed-to-a-worker-by-the-program.md)):

| Step | Who | What |
|---|---|---|
| The request is recognised | the program (`douglas_shopping.program_ask`) | "find me", "cheapest", "compare prices", or the worker named with "have … find", "delegate", "put … on the case". The model is asked one thing, shown only what the owner said: which product. |
| The job is submitted | the program (`owner_call`) | `shopping_research` with the product, the mode and a `request_key`. The worker answers with a job id and `queued`. A lost answer is asked for once more under the same key; the worker returns the same job, marked `duplicate`. |
| The turn waits a little | the program | Up to 12 s (`WAIT_S`). Most price jobs end inside it. |
| Douglas answers | the model | From the worker's findings and nothing else: each price with its seller, its shipping where given, the address of the source and when it was retrieved; what could not be verified. |
| Whose work it was | the program (`footer`) | One line under his reply: `(Research by Old Man Doug, DougAcquisitions: job 3e45fcdd, completed in 4.4 s.)`, unless he has said so himself. |
| A job that takes longer | the program (`Delegations`) | He says that Old Man Doug has the job and gives its id. The job is asked after every few seconds; when it ends, one line is written into the conversation it came from, and he is shown what was found. |

Other questions he answers by asking the worker first, not from memory: "who is Old Man Doug?", "is he online?", "did you use him?", "what did he find?", "is it done yet?". A job is named by the first eight characters of its id, here and on Mission Control.

**When it cannot be done.** If the worker does not answer, the job is not started and Douglas does not research in his place. He says which of these it was, and what would put it right; the program says it under his reply if he does not.

| What was found | What he says | What puts it right |
|---|---|---|
| no answer in time | he did not answer in time | the laptop being switched on, awake and on the tailnet |
| connection refused, or a 502 to 504 from the proxy | his machine answered, but the research service on it is not running | starting the `doug-shopping` service on the laptop |
| the name does not resolve | his name did not resolve on the network | the laptop being switched on and joined to the tailnet |
| no secure connection | the secure connection to him could not be made | Tailscale Serve being switched on for the worker on the laptop |
| 401 or 403 | he turned the request away: the key this machine holds is not the one he expects | the same `DOUG_SHOPPING_TOKEN` on both machines |
| something that is not the worker's answer | what came back was not an answer from the research service | a look at the `doug-shopping` service on the laptop |
| the queue is full | he has as many jobs as he takes at once | waiting for one to finish, or cancelling one |
| no address or key set here | this machine has not been given his address and key | `DOUG_SHOPPING_URL` and `DOUG_SHOPPING_TOKEN` in `/etc/douglas/shopping-client.env`, then a restart of `douglas-agent` |

The words are the program's (`WHY` in `douglas_shopping.py`), one of a fixed list chosen by how the request failed: nothing the other side sent is repeated.

**What survives.** A job outlives the conversation and both programs. The worker begins a job again, once, if his service was restarted under it (it keeps its id, and its `resumed` mark shows on Mission Control); a job that was only a picture, or was already begun again, ends as `interrupted`. Douglas keeps the jobs he handed over in `delegations.json` beside the owner's conversations (`DOUGLAS_OWNER_CHAT_DIR`; id, key, conversation, state, times; never the product), and goes on asking after them when `douglas-agent` is restarted.

**What he knows of the worker.** The worker answers `shopping_worker` with his machine, service, version, kinds of work, whether his search key is set, and his queue. The owner conversation's list of what Douglas can do is made from that every minute (`research by Old Man Doug (DougAcquisitions)`: working, down with the reason, or not set up), so it is in his instructions and not in his memory. See [capabilities](../agent/capabilities.md).

**A request with several parts.** "Find the cheapest bulb, with shipping, local pickup and whether it works with the LAN protocol" is one request and one job: one key, one row in Douglas's ledger, one line on Mission Control, of the kind it was asked as (`prices`). What is asked beside the kind of work goes with it as `parts`, from a fixed list:

| Part | Recognised by (the owner's words) | Answered from | Never answered here |
|---|---|---|---|
| `shipping` | shipping, shipped, postage, delivery, delivered | a shipping price on the offer, where the page gives one that holds for every buyer | a rate that depends on where the buyer is |
| `pickup` | pickup, in-store, collect | whether the shop's page says it can be collected | which store nearby has it, unless a ZIP code is set for the worker and a shop's own API can be asked ([below](#a-zip-code-and-nothing-more-of-a-place)) |
| `stock` | in stock, stock, available, availability | the offer's availability | |
| `compatibility` | compatible, works with, fits, protocol | the worker's fit check against `compare_to` (what it is to work with, in the owner's own words) | a verdict from a page that only mentions it: the line is passed on with its address, as a mention |

The worker's findings carry a `parts` list: the kind of work first, then each part, each `yes`, `partly` or `no` with one word of why from a fixed list (`one_seller`, `not_given`, `no_place`, `not_named`, `mentions`, …) and the counts it rests on. A part that was asked and not answered is in the list as `no`: it is never left out. Douglas is told to go through each part, and the program adds its own line under his reply whatever he wrote, in its own words (`PART_SAID` in `douglas_shopping.py`; nothing the worker wrote is repeated):

> (Asked for and not fully answered: the price comparison (in part: one seller's price was verified, which is not a comparison across retailers); shipping costs (not answered: no page he read gives a shipping price that holds for every buyer); local pickup (not answered: no page he read says it can be collected, and he is sent no place to ask about stores nearby).)

The same line is in what is told when a job ends after its turn, and when the job is read back later. The parts are chosen by the program from the owner's words with fixed patterns, as the request itself is; what it is to work with is asked of the model in the same one question as the product, and goes only if every word of it is the owner's. A worker from before parts (version 1.1.0) refuses the request; it is asked once more for the research alone under the same key, and the parts are said under the reply not to have been taken.

Why one job and not several: shipping, pickup and stock are properties of the same offers, not research of their own, so a job each would read the same pages three times; and the key, the ledger, "what did he find?" and the line on Mission Control all mean one job. Several jobs from one request is the right shape for several *products*, which is not built.

**Buying.** There is no operation that buys, orders, pays or signs in, and a product name that reads as an order ("… buy it") is refused. He researches; buying is the owner's.

## On Mission Control

Old Man Doug's card (the ACQUISITIONS button on Douglas's panel, and the crew block on the phone page) shows the counts it always did and, beneath them, a row for each of his last five jobs:

```
job 3e45fcdd   prices · reading a page · 8 s
job 91164071   research · waiting 6 s
job 0a1b2c3d   prices · finished 10 m ago · took 44 s
```

A job that is asking a shop's own API says so (`prices · asking a shop's API · 8 s`): the worker's stage word `api` is on the lists that pass it on.

The id is the one Douglas gives. A job's kind, stage and state are words from fixed lists and its times are numbers: nothing of what a job is about leaves the laptop this way (`tools/peer-health/acq.py`, and `deck-api`'s own list of what it will pass on). A failed job is red.

## Old Man Doug

Use Python 3.10 or newer. On macOS, sign in to the Mac with the account that will run the worker. From the checkout on Old Man Doug:

```sh
git pull --ff-only origin main
./douglas/shopping-setup.sh
curl --fail --silent --show-error http://127.0.0.1:9116/health
```

The macOS installer registers a LaunchAgent for that user. If Old Man Doug boots systemd Linux, run the same installer with `sudo` and check it with `systemctl is-active doug-shopping`. Configure `SEARCH_KEY` for Brave web search in the private worker settings file printed by the installer. On macOS the file is `~/Library/Application Support/doug-shopping/worker.env`. On Linux it is `/etc/doug-shopping/worker.env`. Keep the generated `DOUG_SHOPPING_TOKEN` in that file. Restart after a configuration change.

```sh
# macOS
launchctl kickstart -k "gui/$(id -u)/org.douglas.shopping"
# Linux
sudo systemctl restart doug-shopping
```

The worker listens on loopback. Expose it to Douglas over private HTTPS, for example with Tailscale Serve on Old Man Doug if both hosts are on the tailnet and HTTPS is enabled. Use a free HTTPS port.

```sh
tailscale serve status
tailscale serve --bg --https=8443 http://127.0.0.1:9116
```

Use the HTTPS URL shown by Serve for the client configuration. Verify that its `/health` responds from Douglas. The worker needs DNS and direct public HTTP(S) access to fetch evidence. `pdftotext` is optional for extracting text from public manuals.

## Douglas

Update the host that runs `douglas-agent` from its `main` checkout.

```sh
git pull --ff-only origin main
sudo ./douglas/update.sh
sudo test -e /etc/douglas/shopping-client.env || sudo install -m 600 /dev/null /etc/douglas/shopping-client.env
sudoedit /etc/douglas/shopping-client.env
```

Set `DOUG_SHOPPING_URL` to Old Man Doug's HTTPS URL with `/mcp` appended and `DOUG_SHOPPING_TOKEN` to the worker's token. Restart Douglas's agent.

```sh
sudo systemctl restart douglas-agent
systemctl is-active douglas-agent
```

In the existing authenticated owner conversation, ask Douglas to find a photochromic visor for the AGV K6 S, then ask for the shopping findings. This release has two deployment targets, Old Man Doug and Douglas.

## Evidence and authorization

The worker runs two background research threads and stores jobs and watches in a private SQLite ledger. Its seven tools are advertised through Streamable HTTP at `/mcp` to clients with the worker Bearer credential. The agent checks the existing owner session before using that credential. Scope-checked product terms, region, and public URLs can travel to Old Man Doug. Douglas keeps memory, photos, and recommendation context local. Image-based research can use public product labels or supported Apple tower hints. The worker uses zero text-model calls.

The worker generates successive searches, retrieves public evidence, and records sources, prices, compatibility, and limitations. Completed sales require explicit sale evidence. Regional assumptions and unknown shipping are reported in the findings. Unsigned-in marketplace restrictions can leave the research incomplete. Watches compare available asking prices with a target for a specific region and currency. Douglas can report watch status in conversation. The worker performs read-only public research.

A price is kept only when it is the product's. An offer is matched on its own name and model, and, on a page that sells one product, on that page's title, its address and the specifications it gives: a shop names one product several ways ("SuperColor Smart Light 1-Pack" on the price, "Color Smart Bulb" in the title, `color-800-e26` in the address). A page with several products vouches for none of them. Each search reads two pages; a shop that turns the request away, or answers with an "are you a person" page, has not been read, is not a source, and the next result is tried in its place, up to five. Large retailers commonly refuse a program: the findings name each site that was tried and not read (`could_not_read`), and Douglas says so, so that one shop's price does not pass for a comparison of them all. A shop that has refused once (a 401 or 403, or an "are you a person" page) is not asked again in the same job, and its other addresses do not use up the tries; a page that was only missing or slow says nothing of the shop's other pages. A search asks for ten results, so that there is somebody left to read after the shops that refuse. A price job with one seller's price in it says so itself (`one_seller`, and a line in `unresolved`).

Every offer says how it was obtained: `origin` is `page` (a page the worker read) or `api` (a shop's own API answered; `via` names which). See [More than one retailer](#more-than-one-retailer).

## Which sources may be asked

One table says which sources the worker may ask and how: `douglas/shopping/policy.py`. Nothing else in the worker decides it. A source stands in one of four ways:

| Standing | What it means | What is done |
|---|---|---|
| `permitted` | its terms were read and do not forbid reading its pages with a program, or it gave its permission | its pages are read where its `robots.txt` allows |
| `api_only` | its terms forbid reading its pages with a program, and it publishes an API | its pages are never asked for. Its API is asked only through an adapter written for it, set up by the owner, with nothing still held against it |
| `prohibited` | its terms forbid reading its pages with a program, and it has no API this house may use | nothing is asked of it |
| `unreviewed` | nobody here has read its terms. Everything that is not in the table is this | its pages are read only where its `robots.txt` allows, and the findings and the line under Douglas's reply say that its terms were not reviewed. Or never: `DOUG_SHOPPING_UNREVIEWED=never` in the worker's private settings |

**The table, 2026-12-21.** "Read" means the site's own terms were read that day, at the address the table gives; the wording is the site's own statement about robots, spiders, scraping or automated means. None of those read makes an exception for a `robots.txt`.

| Source | Standing | Why |
|---|---|---|
| Target | `prohibited` | read: forbids scraping, bots and spiders, and lets only its own approved agents query the site. No published API |
| LIFX (the maker's own shop) | `prohibited` | read: forbids scraping, crawling and automated extraction without written permission. Its API is for its lamps, not its prices |
| Apple | `prohibited` | read: forbids robots, spiders, page-scraping and other automatic devices on the site, support pages included |
| Best Buy | `api_only`, its adapter held | read: forbids spiders and robots; automated agents only by its published methods. Its Products API is the way, and is held (below) |
| eBay | `api_only`, no adapter | read: forbids robots, spiders, scrapers and other automated means without its permission. Its Browse API is the way, and no adapter is written |
| Amazon, Walmart, Home Depot, Lowe's, Ace Hardware, Crutchfield | `unreviewed`, by name | not read: on 2026-12-21 each one's terms page would not answer a program (403, 503, or a "robot or human?" page). They are named so that they are said by name, and as the list of what the owner would have to read in a browser |
| none | `permitted` | no source's terms have been read and found to allow it |

Every terms page that could be read forbids it: five of five, the maker's own shop among them. That is what reading shops' pages for prices comes to, and it is why the default for unreviewed sources is the owner's to look at again (below).

**Where it is asked.** Before anything is sent:

- *Every page request of the worker's.* The one reader (`sources.Reader`) puts each address to the policy before it sends anything to it: the first address, each address a site sends it on to (redirects are followed by hand, one at a time, for this reason), and the site's `robots.txt`. An address found by search and one the owner gave himself are the same call. A source that is not read is not asked for its `robots.txt` either.
- *Before a page is spent.* The research asks the table first, so an address that is left out costs no request and none of the job's pages.
- *Every question to a shop's API.* An adapter is asked only where the table names that adapter for that shop and holds nothing against it (`Policy.api`).
- *Douglas's own page reader.* `read_page` on Douglas's machine asks the same table before the first address and at every redirect, and says why when a source is closed. It asks the table only: see "Still open".

**`robots.txt`** is respected for every page that is read, by the standard (RFC 9309): the group that names this program (`DougShopping`), or else the group for everybody; the longest line that matches decides, and of two as long the one that allows; `*` and `$` as the standard gives them. It can only take away: a `robots.txt` that allows an address opens nothing the terms close. One file is asked for once in six hours, not for every page. A site that will not give a program its `robots.txt` (401, 403, 429) has refused, and that is said as a refusal; one that does not answer means nothing is read; one that has none closes nothing.

**Left out is not refused.** The findings keep the two apart, and so does Douglas:

| | In the findings | Under Douglas's reply |
|---|---|---|
| Left out by the policy: nothing was asked | `skipped`: the source, how it stands, one word of why, at how many addresses | "Left out by the house's source policy, and not asked: Target, LIFX (the terms of use forbid reading the pages with a program, and there is no API he may use); Best Buy (…the connection to the shop's own API is written and kept switched off until its answers are credited and removed in time wherever they could be kept)." |
| Asked, and it refused | `attempts`, as before; `could_not_read` in what Douglas is handed | he is told to say which shops he tried and could not read |
| Read with nobody having read its terms | `access: unreviewed` on the source | "Read where their robots.txt allows, with nobody having read their terms: (hosts)." |

The words are the program's own (`LEFT_OUT_SAID` in `douglas_shopping.py`); the worker sends one word from a fixed list and nothing he wrote is repeated. The price part of a job counts them apart as well: `turned_away` and `left_out`.

**What this closes that worked before.**

- *The one price of the 2026-12-20 run.* It came from lifx.com, whose terms forbid it. That page is no longer asked for.
- *Apple's support pages*, three of which the worker has built in as references for the Mac towers it knows (`research.TOWER_DOCUMENTS`). A tower is still told by its shape; no page of Apple's stands behind it, and "a Power Mac G5 cannot run CUDA" is no longer concluded from Apple's own page. The live sample (`eval_shopping.py`) read those three pages each time it was run, most recently on 2026-12-21 before Apple's terms had been read; it now reads nothing.
- *An eBay listing the owner gives by its address* (the `listing` and `value` kinds of work): left out, and said, until there is an adapter for eBay's API.

Held by `AccessPolicy` in `douglas/test_shopping.py` (the table, `robots.txt`, every address before anything is sent, left out apart from refused, Best Buy off whatever the settings say, the installers' file lists) and `test_a_source_left_out_by_policy_is_said_apart_from_a_shop_that_refused` in `douglas/test_delegation.py`; Douglas's own reader in `douglas/test_douglas_voice.py`.

## More than one retailer

A comparison across the large retailers cannot be made by reading their pages, and will not be attempted any other way than they permit: no browser impersonation, no proxies, no header tricks, nothing that gets round a "are you a person" page. What is left is each retailer's own published API, where there is one. Looked into on 2026-12-20; "read" means read in the retailer's own documentation that day, "ran" means run from the workstation with the worker's own reader.

**What the pages do (ran, 2026-12-20, one product page each, the worker's own `User-Agent`).**

| Shop | Answer |
|---|---|
| lifx.com (the maker) | (left out since 2026-12-21: its terms forbid it) read: 19.44 USD, in stock. Its structured data says shipping 0 to the US and its banner says free shipping over $79: the worker's rule (a rate with a destination is not taken) kept a wrong figure out |
| Ace Hardware, Crutchfield | 403 |
| Walmart | no answer in 5 s |
| Home Depot, Amazon, Best Buy, eBay | refused or unanswered in the live job that afternoon (not asked again) |
| a small shop found by search | read, but its "offer" was Amazon's price behind an affiliate link: not kept, because an offer at another address is nobody's on this page |
| Lowe's, Target | never asked that day: their product addresses end in a ten-digit number, which the worker's own address check took for a phone number (`url_rejected`). Corrected since (see below); neither has been asked live |

So more searching does not make a comparison. For this product, the maker's shop is the only page that gives a price to a program.

**What each retailer offers instead.**

| Retailer | Official way to a price | What it needs from the owner | What it returns | Terms that matter | For this house |
|---|---|---|---|---|---|
| Best Buy | Products API and its stores-by-product query (read) | a key from developer.bestbuy.com. New keys are reported not to be given to free-mail addresses (their own blog post, which could not be opened: not verified), so an address at a domain of his own | `salePrice`, `regularPrice`, `shippingCost`, `freeShipping`, `onlineAvailability`, `inStorePickup`, `sku`, `modelNumber`, `url`; stores that have it, given a postal code | kept no longer than 72 hours; the source attributed, with their logo; 5 calls a second, 50,000 a day; the licence is written for apps that sell Best Buy's products to customers, and says nothing of a private tool; the key travels in the address | **open, with a question**: the best fit (a real retailer, shipping and pickup), if he is content that a household tool is within their licence |
| eBay | Browse API, `item_summary/search` (read, from the published API description) | a developer account (free-mail addresses are reported rejected: forum posts, not verified), a production keyset, the opt-out from account-deletion notices as "not persisting eBay data" | price, `shippingOptions` (only when a country and postal code are sent), `pickupOptions`, seller and feedback, `condition`, `itemWebUrl` | listing data shown no more than 6 hours old, copies deleted when no longer needed; no price statistics or price modelling from it without written leave; 5,000 calls a day (not verified) | **open, with conditions**: its offers could not stay in the ledger or feed a price watch |
| Walmart | walmart.io Affiliates API, lookup and search (read) | a walmart.com login, an application, an RSA key pair (the public half uploaded). An affiliate id is optional | `salePrice`, `standardShipRate`, `freeShippingOver35Dollars`, `stock`, `availableOnline`, `shipToStore`; the price is for a postal code (their head office by default); per-store data needs a further approval | the terms page and the call limits could not be read (they need a browser): to be read at sign-up | **open, terms unread** |
| Amazon | Creators API; the Product Advertising API is retired (read) | an Associates account that keeps making qualifying sales: access lapses after 30 days without | price and availability | to be used "solely to send end users and sales to an Amazon Site"; kept 24 hours at most | **closed** to a house that sells nothing |
| Target | none published. Its site's own backend is not an API anybody is permitted to use; its terms forbid automated reading (read) | an approved affiliate site, for a product feed | | | **closed** |
| Home Depot | none published; a product feed for approved affiliates | the same | | | **closed** |
| Lowe's | none published; an API portal for approved partners (reported, not verified) | | | | **closed** |

Brave, whose search the worker already uses, is not a way either. Its results do have fields for a page's product and price (`product`, `product_cluster`, each with `name`, `price` and offers of `url`, `priceCurrency`, `price`; read), and `page_fetched` says how old its copy is; there is no shopping endpoint, and no shipping or stock. Whether those fields are filled for the large retailers was not checked: it takes a live query with the worker's key, which was not touched. It does not matter yet, because Brave's standard terms forbid keeping results in a database ("store, cache, or create a database of Search Results, in whole or in part"; storage rights are a custom plan, through their sales), and the worker's ledger is one. The price services that read the retailers' pages for a fee are the thing that is not done here, done by somebody else.

**What is built for it.** A shop's API is a source of offers beside the pages, behind one small interface (`sources.Api`): `offers(product, region)` returns rows of plain values, and the worker does the rest (`research.api_offer`):

- An offer from an API has the same things a page's offer has (seller, price, currency, shipping where given, the product's own address at that shop, when it was retrieved) and is marked `origin: api`, `via: <which>`, `quality: retailer_api` or `marketplace_api`. Douglas is told to say that it is the shop's API answer and not a page that was read.
- The API is a source under its documented address, never with a key in it, with nothing quoted as if from a page; asking it is an attempt of its own kind (`api`), so a refusal shows as one.
- The rule for whose price it is holds: a row is kept only when its address is the shop's own and its own name and model are the product's (`related()`), as for an offer on a page with several products. An API's answer vouches for nothing by being one.
- It is asked once per job, for price work only (`prices`, `listings`, `availability`), never for a price watch, and the worker says which APIs are set up when asked who he is (`apis`, by name).

### What is the worker's and what is the shop's

A job is the worker's own record: what was asked, how it went, which addresses were asked and when, what the pages gave. What a shop's API answered is the shop's, and is kept under the shop's terms. The two are kept apart in the ledger (`service.Store`):

| | Where | How long |
|---|---|---|
| The job, and what pages gave | `jobs` | until a hundred newer jobs have pushed it out, as before |
| What a shop's API answered (its offers, its stores) | `provider_data`, one row for each job and shop | the time that shop's adapter states (`keep_s`), from the moment it was retrieved; then the content is removed |
| That an API answered, when, until when it could be kept, how many offers, when it was removed | the same row, emptied | as long as the job |

- The findings a job keeps are concluded from the pages alone. When the job is read, whatever API answers are still within their time are put together with them and the conclusions are made again (`research.conclude`: the offers, the price range, the sellers, whether it is a comparison, each part's answer). After its time an answer is not read, whether or not it has been removed yet; the job then reads as the pages left it, and says that an answer was removed.
- Removal (`Store.expire`) runs when the worker starts, each minute, and whenever a job with such an answer is read. The ledger overwrites what it removes (`secure_delete`); the test reads the files afterwards and finds nothing of the answer. That is the database's own removal, not a wipe of the disk underneath it.
- An adapter that states no time is not asked at all, and an answer from a shop that is not on the worker's list (`contract.PROVIDERS`) is not kept. A price watch never asks an API and never tracks an API's price: a watch is exactly the keeping that the terms forbid.
- Under Douglas's reply the program says whose answer a price is, when it was retrieved and until when it is kept (`douglas_shopping.credits`); read after its time, it says the answer was removed and is not in the findings.

| Shop | Kept | Said under the reply | Where it comes from |
|---|---|---|---|
| Best Buy | 72 hours | "Prices from Best Buy are Best Buy's own API answer of (time), not a page he read; under Best Buy's terms it is kept until (time) and then removed." | their terms: "on a temporary basis not to exceed seventy-two (72) hours"; "clearly and conspicuously attribute the source of all Content" (read, 2026-12-20) |

Held by `test_what_an_api_answered_is_kept_apart_and_removed_when_its_time_is_up`, `test_an_answer_with_no_stated_time_limit_is_not_kept_at_all` and, on Douglas, `test_a_price_from_a_shops_own_api_is_credited_to_it_and_said_to_expire`.

**What this does not reach.** A price that Douglas repeats in his reply is kept with the conversation, as everything he says is, and the line the owner gets when a job ends names the lowest price. Neither is removed after 72 hours. Whether a price quoted in a private conversation is "storing Content" in Best Buy's sense is part of what the owner settles before switching it on. A copy of the ledger made by a backup would also outlive the limit; none is set up for it in this repository.

### Best Buy

`shopping/bestbuy.py` is written from Best Buy's published documentation and held by tests whose answers are made up in the documented shape. **It has never been run against Best Buy**: no key exists, and none was asked for.

**It is held off by the access policy, and no setting lifts that.** The table holds the adapter until what it answers is credited and removed in time everywhere it could come to rest, not only in the worker's ledger. With the owner's key and the owner's word both set, the worker starts, says in its log that the Best Buy API is set up and not asked anything, and asks nobody (`test_best_buy_stays_off_whatever_the_settings_say`). The hold is the `held` list on Best Buy's row in `policy.py`, and is lifted there, one surface at a time, as each is done:

| Surface | Where a Best Buy price comes to rest today | What "addressed" means |
|---|---|---|
| `conversations` | Douglas repeats it in a reply. The reply is kept with the conversation, in the Papers and in his memory, with no time limit | a price from an API is marked as such where it is kept and is removed, or replaced by a line saying it was removed, after 72 hours; the attribution stays with it for as long as it is kept |
| `notifications` | the line sent when a job ends names the lowest price and the seller, and is delivered to the phone | that line names no figure from an API (or is itself removed in time), and credits the shop |
| `logs` | the worker logs nothing of an answer. What Douglas's own programs log of a lookup's result has not been checked | checked, and nothing of an answer is written to a journal |
| `backups` | a copy of the ledger, or of Douglas's conversations, made by any backup | no backup holds an answer past its time: the table is left out of what is copied, or copies are not kept longer |

When the hold is lifted, the adapter still asks nobody unless the worker's private settings hold both of:

```
BESTBUY_KEY=...            # the owner's, from developer.bestbuy.com
BESTBUY_PERMITTED=yes      # the owner's word that this use is within Best Buy's terms
```

A key alone asks nobody. `yes` stands for these, which only the owner can settle:

1. That a household tool is within a licence written for apps that sell Best Buy's products to customers.
2. Their logo, which the terms ask for "on any page, screen, widget, or application where a Best Buy API has a presence". A line of text names them; it shows no logo.
3. Prices repeated in conversations that are kept (above).

What it asks, as the documentation gives it (read, 2026-12-20; not run):

- `GET https://api.bestbuy.com/v1/products(search=word&search=word)?format=json&show=…&pageSize=10&apiKey=…`: every word of the product must match. Kept from each row: `name`, `modelNumber`, `salePrice`, `condition`, `onlineAvailability`, `inStorePickup`, `freeShipping`, `shippingCost`, and `url` as it came (their terms forbid changing their links; one that could not be passed on unchanged is dropped). The documentation gives no type for `shippingCost` or the availability fields, so anything that is not a number or a true/false is taken as not said.
- The key travels in the address, as the API requires. The address that was asked is therefore never recorded, logged or put into an error: the source and the attempt carry the endpoint without it.
- A 403 is a bad key or a call limit (five a second, 50,000 a day); Best Buy does not say which, and neither does the worker. A job asks once for the product, and at most three times more for stores.
- Its links stop working after seven days (their documentation); the answer is gone after three.

### A ZIP code, and nothing more of a place

Which of a shop's stores have a product needs a place. One can be set for the worker, in the same private settings:

```
DOUG_SHOPPING_ZIP=55423    # five digits (this one is the example in Best Buy's documentation); anything else and the worker refuses to start
```

- It is a setting of the worker's, in a file only the worker reads. It is never taken from a request, a conversation or Douglas's memory, and a request has no field for a place.
- It is sent to one question only: a shop's own API, asked which of its stores near that ZIP code have a product for collection (`…/products/{sku}/stores.json?postalCode=NNNNN`), and only when the request asked about pickup. No street, no name, no nine-digit code: the adapter refuses to be made with anything but five digits, and the test checks every parameter that was sent.
- It is in nothing that comes back: the worker says only that a place is set (`place: true`). Of a store, the name, town, state and distance are kept, for stores within 50 miles; the store's street address is dropped.
- With it, the pickup part is answered for the shops that could be asked (`some_sellers`: "asked about for 1 of 2 sellers"), and says `no_store_source` when a ZIP is set and no shop that answered can be asked. Without it, as before: `no_place`.

Best Buy's is the only adapter. eBay and Walmart take a postal code too; when either is added it reads the same setting.

### The address check and product numbers

In an address, ten digits in a row were taken for a telephone number, so product pages whose address ends in a ten-digit product number were never asked for (`url_rejected`, shown to nobody as the reason). In an address a number is now a telephone number when it is written as one (`555-123-4567`, `555.1234567`) or said to be one (`/phone/5551234567`, `tel+15551234567`). Product words keep the stricter rule, and every other check on an address is as it was: secret words, long tokens, street addresses, sign-in and checkout paths, credentials, ports, private hosts.

The address check says whether an address is a public one. Whether its source may be asked is the access policy's ([above](#which-sources-may-be-asked)): Target's pages are left out by it, and Lowe's, whose terms nobody has read, are asked only where its `robots.txt` allows.

### Still open

1. *Sources nobody has reviewed.* They are read where their `robots.txt` allows, and said. Every terms page that could be read forbids reading by a program, so "allowed by `robots.txt`" is probably "forbidden by terms nobody read" for many of them. `DOUG_SHOPPING_UNREVIEWED=never` reads none: the worker then reads no page at all until a source is put in the table as `permitted`. Which of the two is the owner's to say.
2. *Six retailers' terms*, which would not answer a program: Amazon, Walmart, Home Depot, Lowe's, Ace Hardware, Crutchfield. Read in a browser, each becomes a row in the table.
3. *Douglas's own page reader and `robots.txt`.* `read_page` asks the table, not `robots.txt`: he reads addresses people give him and addresses his own search finds, on every subject, and asking for `robots.txt` there would change what he can read every day. Whether it should is the owner's to say.
4. *Everything under "Best Buy" above*: the four surfaces, then the sign-up, the three points behind `BESTBUY_PERMITTED`, and a first run against the real API, which may differ from its documentation.
5. *Price watches.* A watch on a source that is now left out finds nothing and never matches; it is not removed or reported. Whether any such watch exists on the laptop was not looked at.
6. *eBay* (6 hours, no price statistics: its offers would be kept out of `market_ranges`) and *Walmart* (terms unread) are not written.
7. *Brave.* Whether the ledger keeping addresses that came from Brave's results is within Brave's standard terms (above) is not settled by any of this.

Suggested order: Best Buy first (one sign-up, and it answers price, shipping and pickup for a retailer that refused the page), then eBay if second-hand prices are wanted, Walmart after its terms have been read. Amazon, Target, Home Depot and Lowe's stay "tried and not read".

## Evaluation

```sh
python3 douglas/test_shopping.py
python3 douglas/test_shopping_routes.py
python3 douglas/test_delegation.py
python3 tools/peer-health/test_acq.py
python3 douglas/eval_shopping.py
```

The recorded suite covers the K6 S typo and fit search, Apple towers, a used CUDA workstation, bracelet fit, owner attribution, lookup failure, and price watches. The route test uses the existing owner conversation and a separate TLS worker with recorded providers. It checks authorization, image privacy, and responsiveness during research. The live runner uses the worker's public transport by default. Its `--official-proxy` option checks the three fixed Apple documentation URLs through a managed proxy.

### On the house's machines, 2026-12-20

The request that had failed that afternoon, sent in the owner conversation as the phone sends it: "Douglas, have Old Man Doug find the cheapest compatible full-color LIFX E26 bulb for your desk lamp. Compare reputable retailers, shipping costs, local pickup availability and native LAN protocol compatibility. Report back with his findings. Do not purchase anything."

| What | Found |
|---|---|
| Handed over | job `c08911f0`, mode `prices`, product "LIFX E26 bulb", in the worker's own ledger on the laptop, with the key Douglas keeps for it |
| Run by | `dougacq`, 10.2 s: three searches, three pages read, eight refused or unanswered (Home Depot, Amazon, Best Buy, Reddit, eBay) |
| Reported | one asking price, 19.44 USD at the maker's own shop, in stock, with its address and the time it was retrieved; no shipping figure; which shops refused; that shipping, local pickup and LAN protocol compatibility were not covered; that nothing was bought |
| The turn | 77 s, most of it the model reading its instructions afresh after the restart |
| Mission Control | `job c08911f0  prices · finished 2 m ago · took 10 s` on Old Man Doug's card |
| After `douglas-agent` was restarted | "What did Old Man Doug find? Give me the source." read the same job back in 21 s, with the address |
| Who he is | "the research worker DougAcquisitions, on the dougacq node, version 1.1.0 … He answers and can take work right now" (12 s) |
| With `doug-shopping` stopped | "His machine answered, but the research service on it is not running, so nothing was queued … I will not do the research myself" (10 s); no job was made |

What that run does not show: a job that outlasts its turn told later on the real machines (every job ended inside the twelve seconds; the tests hold that path), and a comparison across retailers, which the worker cannot make while they refuse it. One request is one job: the parts of a request that a price job does not cover (shipping, pickup, compatibility) are said to be uncovered, not researched.

Since that run, and not on the machines yet (worker 1.2.0): the parts travel with the job and come back each answered or not, a shop is asked once in a job, and one seller's price says of itself that it is not a comparison. Run on the workstation against the real pages, with a fixed list of addresses in place of the search (there is no search key there): Ace Hardware asked once and not again at its second address, Crutchfield refused, the maker's page read; one offer, 19.44 USD; `prices` in part (`one_seller`, two shops turned him away), `shipping` no (`not_given`), `pickup` no (`no_place`), `compatibility` no (`not_said`); 1.1 s. Not run: the same through Brave on the laptop, and a turn of Douglas's with the parts in it. Nothing about a shop's own API was run against a shop: Best Buy's adapter, the keeping apart and the removal are held by tests with made-up answers ([above](#what-is-the-workers-and-what-is-the-shops)).

A Cloud run retrieved the three Apple documents in 194–287 ms. The live AGV case reported that search was unconfigured. These figures describe Cloud verification. Benchmark real search latency and resource use on Old Man Doug after deployment.
