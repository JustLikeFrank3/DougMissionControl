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
| `pickup` | pickup, in-store, collect | whether the shop's page says it can be collected | which store nearby has it: that needs a place, and no place is sent to the worker |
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

## More than one retailer

A comparison across the large retailers cannot be made by reading their pages, and will not be attempted any other way than they permit: no browser impersonation, no proxies, no header tricks, nothing that gets round a "are you a person" page. What is left is each retailer's own published API, where there is one. Looked into on 2026-12-20; "read" means read in the retailer's own documentation that day, "ran" means run from the workstation with the worker's own reader.

**What the pages do (ran, 2026-12-20, one product page each, the worker's own `User-Agent`).**

| Shop | Answer |
|---|---|
| lifx.com (the maker) | read: 19.44 USD, in stock. Its structured data says shipping 0 to the US and its banner says free shipping over $79: the worker's rule (a rate with a destination is not taken) kept a wrong figure out |
| Ace Hardware, Crutchfield | 403 |
| Walmart | no answer in 5 s |
| Home Depot, Amazon, Best Buy, eBay | refused or unanswered in the live job that afternoon (not asked again) |
| a small shop found by search | read, but its "offer" was Amazon's price behind an affiliate link: not kept, because an offer at another address is nobody's on this page |
| Lowe's, Target | never asked: their product addresses end in a ten-digit number, which the worker's own address check takes for a phone number (`url_rejected`). Both forbid automated reading in their terms, so nothing was lost; it is noted because the reason shown is not the real one |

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

**What is built for it (needs no key).** A shop's API is a source of offers beside the pages, behind one small interface (`sources.Api`): `offers(product, region)` returns rows of plain values, and the worker does the rest (`research.api_offer`):

- An offer from an API has the same things a page's offer has (seller, price, currency, shipping where given, the product's own address at that shop, when it was retrieved) and is marked `origin: api`, `via: <which>`, `quality: retailer_api` or `marketplace_api`. Douglas is told to say that it is the shop's API answer and not a page that was read.
- The API is a source under its documented address, never with a key in it, with nothing quoted as if from a page; asking it is an attempt of its own kind (`api`), so a refusal shows as one.
- The rule for whose price it is holds: a row is kept only when its address is the shop's own and its own name and model are the product's (`related()`), as for an offer on a page with several products. An API's answer vouches for nothing by being one.
- It is asked once per job, for price work only (`prices`, `listings`, `availability`), and the worker says which APIs are set up when asked who he is (`apis`, by name).

None is set up: `apis = ()` in `shopping/mcp.py`. The interface is held by `test_a_shops_own_api_is_a_source_of_offers_and_is_marked_as_one` with a made-up shop.

**What each one would add, once the owner has decided.** A class of some sixty lines and its key in the worker's private settings (`WORKER_SETTINGS`), plus three things the interface does not do yet and the terms require:

1. *A shelf life.* Best Buy's answers may be kept 72 hours and eBay's 6; the ledger keeps a job's findings until a hundred newer jobs have pushed it out. Each API has to say how long its offers may stay, and the ledger has to drop them after that (and say that it did).
2. *Attribution.* Best Buy wants its name on what is shown. `via` carries it; the line under Douglas's reply would have to say it.
3. *A word on Mission Control.* A job asking an API is at stage `api`, which is not in the collector's list of stages (`tools/peer-health/acq.py`, `deck-api`, the two crew pages), so its row would show its kind and its time and no stage for that moment.

And one decision that is not about a retailer: **local pickup needs a place.** Best Buy's stores query, Walmart's price and eBay's shipping all take a postal code. None is sent to the worker today, and the pickup part says so. Whether one may go to the laptop and on to a retailer, and which, is the owner's to say.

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

Since that run, and not on the machines yet (worker 1.2.0): the parts travel with the job and come back each answered or not, a shop is asked once in a job, and one seller's price says of itself that it is not a comparison. Run on the workstation against the real pages, with a fixed list of addresses in place of the search (there is no search key there): Ace Hardware asked once and not again at its second address, Crutchfield refused, the maker's page read; one offer, 19.44 USD; `prices` in part (`one_seller`, two shops turned him away), `shipping` no (`not_given`), `pickup` no (`no_place`), `compatibility` no (`not_said`); 1.1 s. Not run: the same through Brave on the laptop, and a turn of Douglas's with the parts in it.

A Cloud run retrieved the three Apple documents in 194–287 ms. The live AGV case reported that search was unconfigured. These figures describe Cloud verification. Benchmark real search latency and resource use on Old Man Doug after deployment.
