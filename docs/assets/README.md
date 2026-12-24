# Visual assets

Every picture the documentation shows, where it came from, and what was
covered before it was published. Pictures live in one folder per feature and
are referenced by relative path from the page that explains them.

## How they are made

- **Live**: captured from the running system. The panel was opened over an
  SSH tunnel to node1's `deck-api` in a headless Chrome at the panel's true
  2560×720, with every request other than a read blocked, so taking the
  pictures changed nothing on the panel or on Douglas. Before each capture a
  solid box was drawn over every IP address, tailnet name, drive serial
  number, and personal name on screen. The boxes are part of
  the image, so nothing hides under them.
- **Real service**: captured from the real pages against a real service on a
  test machine, with reference data in it rather than the household's.
- **Rendered**: the real UI code rendered against made-up data, either by
  `tools/screenshots.mjs` (NAV, SIM, AUDIO, which only show something while
  the simulator flies or music plays) or by hand on 24 November 2026 (the
  owner-only views). Every caption under one of these says so, and none of
  them contains real personal data.
- **Panel screen**: the owner-only views, captured with `grim` from node1's
  own display after the owner unlocked the panel with the PIN, then covered
  with solid boxes before the image left the scratch folder. Frames of any
  view not meant for publication were deleted unused.

Nothing here shows an archive's contents, a memory, a meeting, a camera image
or a conversation beyond the few neutral turns visible on the DOUGLAS surface.

## Catalogue

| File | Kind | Taken | Covered | Shown in |
|---|---|---|---|---|
| `douglas/panel.png` | live | 2026-12-08 | a personal name | [README](../../README.md), [surfaces](../flight-deck/surfaces.md) |
| `douglas/face.gif` | live, state set by hand | 2026-12-08 | none | [README](../../README.md), [avatar](../avatar/README.md) |
| `douglas/tools.png` | live | 2026-12-08 | none | [approvals](../security/approvals.md) |
| `douglas/panel-face.png` | live, node1's own screen | 2026-12-08 | a drive serial | [README](../../README.md), [avatar](../avatar/README.md) |
| `douglas/chats.png` | live | 2026-12-08 | none | [conversations](../agent/conversations.md) |
| `flight-deck/deck.png` | live | 2026-12-08 | IP addresses | [README](../../README.md), [surfaces](../flight-deck/surfaces.md) |
| `flight-deck/idle.png` | live | 2026-12-08 | none | [surfaces](../flight-deck/surfaces.md) |
| `flight-deck/screens.png` | live | 2026-12-08 | none | [surfaces](../flight-deck/surfaces.md) |
| `flight-deck/nav.png` | rendered (`tools/screenshots.mjs`) | 2026-11-20 | made-up flight | [surfaces](../flight-deck/surfaces.md) |
| `flight-deck/sim.png` | rendered (`tools/screenshots.mjs`) | 2026-11-20 | made-up aircraft state | [surfaces](../flight-deck/surfaces.md) |
| `flight-deck/audio.png` | rendered (`tools/screenshots.mjs`) | 2026-11-20 | made-up track | [surfaces](../flight-deck/surfaces.md) |
| `recovery/retro-lab-overview.png` | live | 2026-12-08 | none | [recovery](../recovery/README.md) |
| `recovery/retro-lab-hardware.png` | live | 2026-12-08 | drive serials | [recovery](../recovery/README.md) |
| `recovery/retro-lab-jobs.png` | live | 2026-12-08 | a drive serial | [README](../../README.md), [recovery](../recovery/README.md) |
| `recovery/retro-lab-archive.png` | live | 2026-12-08 | none (metadata only) | [recovery](../recovery/README.md) |
| `recovery/retro-lab-machines.png` | live | 2026-12-08 | none | [recovery](../recovery/README.md) |
| `recovery/retro-lab-amiga.png` | real service, test machine | 2026-11-30 | none | [recovery](../recovery/README.md) |
| `recovery/retro-lab-phone.png` | real service, test machine | 2026-11-30 | none | [recovery](../recovery/README.md) |
| `recovery/retro-lab-unlock.png` | real service, test machine | 2026-11-30 | none (reference image) | [recovery](../recovery/README.md) |
| `memory/memory.png` | live, owner signed in, node1's own screen | 2026-12-08 | a personal record and its reporter | [memory](../memory/README.md) |
| `memory/douglas-phone-memory.png` | rendered | 2026-11-24 | made-up memories | [memory](../memory/README.md) |
| `operations/notices.png` | live, owner signed in, node1's own screen | 2026-12-08 | the owner's name | [observability](../operations/observability.md) |
| `research/papers.png` | live, owner signed in, node1's own screen | 2026-12-08 | cropped above the journal entries and the conversation | [research](../research/README.md) |
| `operations/douglas-phone-notices.png` | rendered | 2026-11-24 | made-up notices | [observability](../operations/observability.md) |
| `mobile/douglas-phone.png` | rendered | 2026-11-24 | made-up conversation | [phone](../flight-deck/phone.md) |
| `mobile/douglas-phone-tools.png` | rendered | 2026-11-24 | made-up settings | [approvals](../security/approvals.md) |

The robot portrait the face is drawn from is `avatar/assets/douglas-canonical.jpeg`,
kept with the code that uses it.

## Not pictured yet

| What | Why |
|---|---|
| Live WHAT HE DID, the phone page | WHAT HE DID is pushed off the panel's edge by a tab-row bug while the owner is signed in; the phone page needs the deck token, which the capture tooling never handles. Rendered versions stand in until then. |
| The Douglas Papers' journal entries | Unredacted conversation material; only the panel and its counts are shown. |
| NAV, SIM, AUDIO, live | Need the workstation booted into Windows with the simulator flying, or music playing. |
| jobContext | The frame shows a third-party Grafana wallboard that is not part of this repo. |
| MEETINGS | Private: the list names people and work outside this project. Not published, even with the titles covered. |
| CAMERAS | It would show the inside and outside of a home. |
| DougAcquisitions | No capture taken yet. The research worker runs; the recovery station is planned. |
| The iOS app | Needs the Mac it is built on. |

## Adding a picture

Put it in the folder of the feature it shows, add a row above, give it alt
text that says what is on screen (not just the tab name), and give it a
caption that says whether it is live and what was covered. Before committing,
look at the whole image for addresses, tailnet names, serial numbers, tokens,
names, and the contents of memories, meetings, archives and conversations.
