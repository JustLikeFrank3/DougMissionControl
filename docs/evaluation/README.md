# Evaluation

How this project knows what works, and how it says so when it doesn't know.

## Three kinds of evidence

| Kind | What it shows | Where |
|---|---|---|
| **Software tests** | The code does what it says, against stand-ins for hardware, models and services (a scripted GPU, a fake `/proc`, a stand-in GitHub, a recogniser that makes words up) | [test suites](test-suites.md) |
| **Behavioural measurements** | The real model, on Douglas, makes the routing and wording decisions the program relies on | each feature's page; the tools below |
| **Hardware acceptance** | It works on the real machine, drive, phone or room | called out per page; open items in the [integration handoff](../roadmap/integration-handoff.md) |

No page should claim a level of evidence it doesn't have. Retro Lab
formalises this: each part reports `proof` as tests, stand-in, real programs
or real hardware, and the last is recorded only on the owner's word
([ADR 0009](../architecture/decisions/0009-what-is-proven.md)).

## Software tests

About 90 Python suites (`douglas/`, `pi/deck-api/`, `dougring/`, `dougbeacon/`,
`dougvoice/`, `gpu/`, `avatar/`, `walle/`, `tools/peer-health/`), 14 shell suites in `tests/` (which also drive the node
tests for the panel and a .NET build of the sim agent), and Jest for the iOS
app. Each runs standalone, with no hardware:

```bash
for t in tests/test_*.sh; do bash "$t" || echo "FAILED $t"; done
for t in $(git ls-files '*test_*.py' | grep -v '^tests/'); do python3 "$t" || echo "FAILED $t"; done
(cd phone && npm test)
```

**Mutation checks.** For each safety-relevant subsystem, every safeguard was
removed on purpose in a copy, one at a time, and the suite had to notice.
Recorded results: memory 40/40 (100 with earlier ones), notices 81/81, MCP
43/43, approvals and switches 39/39, the workshop 38 plus 10 for read-only
jobs. Where a first run found safeguards no test would catch (9 for notices,
2 for switches), tests were added.

**The suites are weighted toward real failures**, not toward coverage: a
trail drawn across a teleport, a sparkline carrying a value through an
outage, a flap command sent as a detent index instead of a 0–16383 position
(which sent every flap command to UP), a missing reading drawn as zero.

### Last full run

Run for this documentation on 2026-12-24, on the Linux workstation, against
main as it stood (`b3429fae`):

| | Result |
|---|---|
| Suites run | 106: 92 Python, 14 shell |
| Failures | 0 |
| Checks passed | about 5,850 scripted checks (4,947 printed as `PASS`, 907 as `ok`), plus 283 `unittest` cases |
| Skipped whole | `avatar/test_douglas_avatar.py`, `avatar/test_frames.py`, `avatar/test_robot.py` (no numpy/OpenCV here); `tests/test_sim_agent.sh` (no .NET SDK) |
| Skipped in part | `douglas/test_douglas_retro.py`: the sections needing lzfse, libfsapfs, The Sleuth Kit, the emulators, LibreOffice and the converters (CI's `retro-real` job installs them and runs those sections); `douglas/test_douglas_svg.py`: drawing with `rsvg-convert`; `tests/test_wake_setup.sh`: the model fetch |
| Not run | the iOS app's Jest suite (`phone/`); CI's `phone` job runs it |

Counts come from the suites' own output. A suite that skips says so and exits 0.

## Behavioural evaluation

| Tool | What it measures |
|---|---|
| `tools/douglas-eval.py` | Does he know himself? Fresh conversations on each line, asked what he can do and what he remembers, with answers held against the capability record (`--bench` anywhere, `--live` on Douglas) |
| `tools/retro-eval.py` | 78 Retro Lab questions through the router and the model alone; decides whether `RETRO_ROUTE` is switched on ([benchmarks](benchmarks/README.md)) |
| `douglas/embed-eval.py` | Memory recall by meaning versus words ([search by sense](../memory/search-by-sense.md)) |
| `douglas/test_secretary_coverage.py --live` | Meeting-synopsis coverage on a synthetic 46-minute transcript ([synopsis](../voice/secretary-synopsis.md)) |
| `tools/gpu-bench.py` | The workstation card's thresholds, measured not guessed ([GPU](../inference/workstation-gpu.md)) |
| `avatar/bench/` | Renderer frame rate, latency and identity drift ([avatar](../../avatar/README.md)) |

**Routing decisions measured on the real model** (details on each page):

| Decision | Result |
|---|---|
| Does this message need a web search? | 143 messages × 2, all correct |
| What does this message ask of the workshop? | 358 / 360 |
| Does it ask something of his memory? | 72 / 72 that do; 27 / 32 that don't |
| Which fleet reading does it need? | 126 / 132 |
| Does it need another look at the picture? | 84 messages × 2, all correct |
| Is a change to the picture being asked for? | 24 / 24 |
| Dry run: picture-edit turns ending in an edit | 30 / 30, and 0 of 9 that only asked about a photo |
| Dry run: whole search turns, real model and service | 24 / 24 searched; 0 of 39 claimed a lookup that wasn't made |

**Longitudinal behaviour** (identity, continuity, attribution, confabulation)
is studied in [the Douglas Papers](../research/README.md).

## In this section

- [Test suites](test-suites.md): every suite and what it covers
- [Benchmarks](benchmarks/README.md): Retro Lab model benchmarks, 30 Nov 2026
- [Workshop context RCA](workshop-context-rca.md): a root-cause analysis
- The boot chain's manual test matrix: [boot](../boot/README.md#test-matrix)
