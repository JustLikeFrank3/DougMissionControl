# Doug Shopping

An authenticated owner conversation can delegate product identification, research, listing and value assessment, fit checks, price and product comparisons, and stock checks. Douglas queues the work, can answer other questions while it runs, and can read the results in a later turn. The Shopping tab in Flight Deck shows the same owner-only work and lets the owner cancel a job or price watch. Use **Attach photo** on the unlocked owner conversation for a listing screenshot or product photograph.

## Deployment

The worker is a separate Python 3.10+ process with two background threads for research and a private SQLite ledger. It uses the existing owner agent and paired-panel or owner bearer credentials for user access. The worker bearer is a service credential and belongs only on the worker and trusted client. Shopping history and state stay out of the shared Deck status and event feeds.

On the already provisioned Douglas host, run these commands from the repository's `main` checkout.

```sh
git pull --ff-only origin main
sudo ./douglas/update.sh
sudo ./douglas/shopping-setup.sh
systemctl is-active doug-shopping douglas-agent
curl --fail --silent --show-error http://127.0.0.1:9116/health
```

On the Flight Deck Pi, run these commands from its `main` checkout.

```sh
git pull --ff-only origin main
sudo ./pi/setup-deck.sh
systemctl is-active deck-api
```

Unlock the owner conversation and ask Douglas to find a photochromic visor for the AGV K6 S. Open **Shopping** to see the job.

The shopping installer creates private configuration files on first install and loads the existing Brave key and loopback eyes endpoint when those are configured in `voice.env`. Edit `/etc/douglas/shopping-worker.env` to set or rotate `SEARCH_KEY` and `DOUG_SHOPPING_VISION_URL`, then run `sudo systemctl restart doug-shopping`. Use a local vision endpoint that accepts image messages at `/v1/chat/completions`. Install `pdftotext` for text extraction from public manuals in PDF. The worker can fetch public URLs without a search key, and explicitly reports search or vision as unconfigured when appropriate.

The service listens on loopback port 9116. Check service health at `/health`. Its six tools are advertised over stateless Streamable HTTP at `/mcp`. Supply a Bearer credential and `Accept: application/json, text/event-stream` in a non-browser client. `shopping_research` accepts a `mode` for each research capability and returns a job ID. `shopping_research_status` takes that ID for complete structured findings, or returns a recent overview. Research and watch cancellation are separate tools. Watches have region, currency, item-price threshold, and cadence. Their latest observations and threshold matches appear in the owner panel. A threshold match requires an observed available offer with an unambiguous model.

The same service can run with `shopping-setup.sh --worker-only` on another machine. Put a TLS reverse proxy in front of the loopback listener. Copy the service credential securely, set `DOUG_SHOPPING_URL` to the new HTTPS `/mcp` endpoint in Douglas's `/etc/douglas/shopping-client.env`, and restart the agent. The public fetcher needs DNS and direct access to public HTTPS or HTTP. It pins the validated public address for each request and redirect. If preserving the ledger, stop the old and new worker before moving the SQLite state. Run one worker process per ledger. When moving it, preserve state-directory ownership using systemd's state-directory permissions.

## Evidence and limits

The worker generates successive queries from public product labels, trusted terminology, region, intent, and a bounded set of recognized model patterns. It reads manufacturer and retailer pages, parses product and offer metadata, follows permitted redirects and extracts short evidence excerpts. Exact fit statements and model-specific dimensional mismatches carry more weight than shared product names. Matching lug width on its own leaves fitted end links unresolved. GPU length is one check in a workstation assessment that also needs slot, power, cooling and Linux evidence. Marketplace sale prices require explicit completed-sale evidence, and pricing comparisons keep currencies and asking versus sale prices distinct.

Douglas sends public product context gated against the current owner turn and existing private-name and egress checks. He uses ownership, preferences and purchase context locally when forming the recommendation. Shopping inquiries do not create passive preference records. Uploaded photographs may be sent to the loopback worker for the local vision model. When the worker is remote, Douglas can supply a fixed Apple tower hint or owner-authorized public product terms. Image observations are provisional. Catalog matches can drive additional search, while arbitrary OCR and listing text stay out of search queries.

The worker reads public information only. Login walls, interactive listings, missing provider credentials, unavailable pages and unsupported documents appear as limitations. Some pages expose price or shipping only by destination or after sign-in. Such values stay unknown. Watches compare observed available asking prices against an item-price threshold and report the latest check in the owner panel. They do not send messages or purchase anything. Cancelled jobs stop at the next checkpoint and their state stays cancelled if an active network call returns afterwards. The ledger keeps recent jobs and marks interrupted jobs on restart.

## Evaluation

```sh
python3 douglas/test_shopping.py
python3 douglas/test_shopping_routes.py
python3 douglas/eval_shopping.py
```

The recorded suite covers the K6 S typo and fit search, three Apple tower candidates and an inconclusive image, used CUDA workstation constraints, watch bracelet dimensions, owner attribution, failed and empty lookups, and watches. The route evaluation runs the real tool loop and local HTTP relays with a scripted conversational model and recorded providers. It checks authorization at all three hops and confirms that a conversation turn can complete while research is blocked in a provider. The live runner uses the service's public transport by default. In a managed environment that requires an HTTPS proxy, `--official-proxy` tests only fixed Apple documentation URLs through that proxy. Vision hints in this run are scripted.

A Cloud run retrieved the expected official document for each Apple tower sample in 194–287 ms through the proxy. Across the four evaluation cases, three had verified source evidence. The AGV case reported search unconfigured and yielded no live fit or price. The worker used 14–25 ms of CPU per Apple job and peaked at about 27 MiB RSS for the evaluation process. The recorded owner route took 15 ms for delegation and 3 ms for the concurrent scripted reply. These are small-sample measurements for the worker and orchestration, with production inference, search latency and photo classification still to measure on Douglas.

The deterministic workflow uses zero worker text-model calls. The optional existing vision model handles image observations, and Douglas's primary model chooses tools and writes the recommendation. Start with the colocated service on existing hardware. Compare live research success and source verification against a scored sample before testing a separate small text model. For production inference time and prompt tokens use the existing `knowledge inference` and `knowledge broker_complete` records. Per-job metrics include workflow, search, retrieval, vision and CPU times and provider call counts. Compare normal owner-turn latency with and without a job in flight.
