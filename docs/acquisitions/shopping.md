# Doug Shopping

Old Man Doug, the 2012 MacBook Pro, runs the research worker. Douglas delegates product identification, listing and value research, compatibility, price comparisons, and stock checks from an authenticated owner conversation. He can answer other questions while the worker runs. Ask Douglas for the findings, the sources behind a result, or to cancel a job or price watch.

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

The worker runs two background research threads and stores jobs and watches in a private SQLite ledger. Its six tools are advertised through Streamable HTTP at `/mcp` to clients with the worker Bearer credential. The agent checks the existing owner session before using that credential. Scope-checked product terms, region, and public URLs can travel to Old Man Doug. Douglas keeps memory, photos, and recommendation context local. Image-based research can use public product labels or supported Apple tower hints. The worker uses zero text-model calls.

The worker generates successive searches, retrieves public evidence, and records sources, prices, compatibility, and limitations. Completed sales require explicit sale evidence. Regional assumptions and unknown shipping are reported in the findings. Unsigned-in marketplace restrictions can leave the research incomplete. Watches compare available asking prices with a target for a specific region and currency. Douglas can report watch status in conversation. The worker performs read-only public research.

## Evaluation

```sh
python3 douglas/test_shopping.py
python3 douglas/test_shopping_routes.py
python3 douglas/eval_shopping.py
```

The recorded suite covers the K6 S typo and fit search, Apple towers, a used CUDA workstation, bracelet fit, owner attribution, lookup failure, and price watches. The route test uses the existing owner conversation and a separate TLS worker with recorded providers. It checks authorization, image privacy, and responsiveness during research. The live runner uses the worker's public transport by default. Its `--official-proxy` option checks the three fixed Apple documentation URLs through a managed proxy.

A Cloud run retrieved the three Apple documents in 194–287 ms. The live AGV case reported that search was unconfigured. These figures describe Cloud verification. Benchmark real search latency and resource use on Old Man Doug after deployment.
