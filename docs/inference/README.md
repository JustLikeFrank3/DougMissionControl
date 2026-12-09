# Local inference on Douglas

**Status:** Deployed. See the [status legend](../README.md#status-legend).

The workstation no longer runs a model. Douglas — a headless GEEKOM A9 Mega
(Ryzen AI Max+ 395, 128 GB unified memory) on the tailnet — is the home of
the assistants, so the workstation's GPU belongs to the games and the old
"a game's boot keeps its VRAM" juggling is gone. Re-running `setup.ps1`
removes the `LlamaServer` logon task and its firewall rule. On the Linux
boot, disable the old unit by hand (it was never installed by this repo):

    sudo systemctl disable --now 'llama-server@*'

Douglas serves llama.cpp on `:8081` (start it with `--metrics` for the
tok/s meters), Open WebUI on `:8080`, and Wyoming speech-to-text/text-to-speech
on `:10300`/`:10200` for DougVoice, with his own voice (`douglas-tts`) on
`:10210`. `douglas/setup.sh`, run on Douglas,
installs `douglas-agent` (`:9111`) — the panel's one window into it — and
mints the token that goes into the Pi's `boot.env` as `DOUGLAS_AGENT_TOKEN`.
The Pi reaches Douglas and DougVoice by MagicDNS name (`douglas`,
`dougvoice`), so the Pi must be on the tailnet with `--accept-dns`, or
`DOUGLAS_HOST` / `VOICE_HOST` must be set to full names.

Those names resolve only while the Pi's `/etc/resolv.conf` is the one
Tailscale wrote, and on a Pi that is on Wi-Fi it is not always (see
[troubleshooting](../operations/troubleshooting.md)). `sudo ./pi/pin-fleet.sh`, run on the Pi, pins both names in
its hosts file at the addresses Tailscale gives, so the deck goes on finding
them whatever has happened to DNS. Nothing needs restarting, and `off` undoes
it. A machine that is removed from the tailnet and added again gets a new
address: run the script again and the pin follows it.

## In this section

- [Prompt caching and first-turn latency](prompt-caching.md)
- [The workstation's GPU as a fleet resource](workstation-gpu.md)
- Provisioning, models and every setting: [fleet/douglas.md](../fleet/douglas.md)
- Vision, drawing and editing models: [agent/vision.md](../agent/vision.md)
- Embeddings (EmbeddingGemma 300M, CPU): [memory/search-by-sense.md](../memory/search-by-sense.md)
