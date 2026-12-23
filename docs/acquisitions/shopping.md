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

A price is kept only when it is the product's. An offer is matched on its own name and model, and, on a page that sells one product, on that page's title, its address and the specifications it gives: a shop names one product several ways ("SuperColor Smart Light 1-Pack" on the price, "Color Smart Bulb" in the title, `color-800-e26` in the address). A page with several products vouches for none of them. Each search reads two pages; a shop that turns the request away, or answers with an "are you a person" page, has not been read, is not a source, and the next result is tried in its place, up to five. Large retailers commonly refuse a program: the findings name each site that was tried and not read (`could_not_read`), and Douglas says so, so that one shop's price does not pass for a comparison of them all.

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

A Cloud run retrieved the three Apple documents in 194–287 ms. The live AGV case reported that search was unconfigured. These figures describe Cloud verification. Benchmark real search latency and resource use on Old Man Doug after deployment.
