# His face

**Status:** Deployed on the workstation under Linux. The Windows path is
built. Hardware acceptance items are listed in the
[integration handoff](../roadmap/integration-handoff.md). See the
[status legend](../README.md#status-legend).

Douglas has an optional face: a portrait (later a robot likeness) animated by
the sound of his own synthesized voice. It is rendered on the workstation's
GPU and mirrored to the panel and the phone. It is presentation only. The
renderer holds no model, memory, tools or approvals, and with the workstation
off every screen behaves exactly as before.

```mermaid
flowchart LR
    V[douglas-voice<br/>Kokoro speech WAV] -->|what the house hears| A[douglas-avatar<br/>workstation GPU]
    A -->|frames| D[deck-api /api/avatar/*]
    D --> P[Phone: SHOW HIS FACE]
    D --> F[Flight Deck mirror]
```

**Renderer choice, measured on the RTX 5060 Ti (30 November 2026):** Ditto
(TensorRT, 6 diffusion steps, 512 px) sustained 26.6 fps with 0.26–0.35 s from
speech to first frame and about 2.7 GB of card memory. It kept the portrait's
identity through 12-second clips. SoulX-FlashHead Lite was faster (28.7 fps),
but its first frame took 0.84 s, it used 6.2 GB, and the face drifted within
6 seconds.

Expression follows operational state (idle, listening, thinking, speaking),
with separate signals for a pending approval, a recording meeting and the
microphone. The state table and palette are in
[Flight Deck design](../flight-deck/design.md#expressions-and-operational-signals).

<img src="../assets/douglas/face.gif" alt="Douglas's robot face animating: at rest it glances about and blinks behind a metal shutter while its antennas sway; it turns attentive when addressed, then shows listening, thinking and speaking poses, brief amused and curious expressions, and settles back to rest" width="300">

*Thirty-five seconds of the face as the panel draws it between words,
recorded on 8 December 2026 from node1's deployed `avatar-ambient.html`. That
page runs the panel's own `demeanor.js` and `robotface.js` (WebGL), with its
state set by hand: idle, addressed, listening, thinking, speaking, amused,
curious, idle again. The blinks, glances and antenna sway at rest are the
face's own, at real speed. The lips do not move in SPEAKING here, because
lip-sync comes from the workstation renderer working on his real speech, which
this page does not have.*

![The DOUGLAS surface on the real panel with the face set to ALWAYS: the robot portrait above HOLD TO TALK, and Retro Lab's JOBS in the middle with an archive backup, an APFS file recovery and a drive image running](../assets/douglas/panel-face.png)

*The face on the real panel (FACE · ALWAYS), captured from node1's own screen
on 8 December 2026 while Retro Lab ran three jobs. The drive's serial number
is covered.*

## Full documentation

The component manual stays with the code:
**[avatar/README.md](../../avatar/README.md)**, which covers the renderer bench,
Windows and Linux setup, Linux service benchmarks, the patches to Ditto, what
is kept (nothing) and how it fails safe. See also
[WINDOWS-ROBOT.md](../../avatar/WINDOWS-ROBOT.md).
