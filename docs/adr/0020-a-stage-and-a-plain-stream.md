# 0020: An emulator that draws gets a stage, and its screen travels as plain pictures

## Decision

FS-UAE (Amiga), RetroArch (consoles), Basilisk II (68k Macintosh) and
SheepShaver (Mac OS 8.5 to 9.0.4) each draw in a window and listen to a
keyboard. Each is given a *stage* by douglas-retro:

- a screen that exists only in memory (Xvfb, `-nolisten tcp`);
- a sound card that plays to nobody (a private PulseAudio with one null
  sink, reached over a socket in the machine's own directory);
- a keyboard, mouse and controller worked by `xdotool` on that screen only.

FFmpeg reads the screen as a run of JPEGs and the sound card's monitor as
16-bit samples, unbuffered. douglas-retro keeps the newest picture and the
last ten seconds of sound in memory and hands them over at the owner's
door (`frame`, `sound`). douglas-agent turns those into two long answers,
`/retro/screen` (`multipart/x-mixed-replace`) and `/retro/sound` (plain
samples, or an endless WAV), and deck-api passes each on as it comes. A
key, a button or a pointer goes the other way as one small POST (`press`,
`pointer`), sent one after another so that down and up arrive in order.

QEMU machines (ADR 0017) stay as they are; the same routes carry their
screen, asked for a few times a second.

## What was weighed

| | what it needs | why not, or why |
|---|---|---|
| WebRTC | a signalling route, ICE, DTLS-SRTP, an encoder (H.264/VP8, Opus): `aiortc` or GStreamer's `webrtcbin` | Lowest latency over a bad link, and the only one of these with congestion control. But every service here is one file of standard-library Python (ADR 0001); this would bring a media stack and its native libraries into the service that holds the archive, to cross one switch on a home network and a tailnet. Peer-to-peer would also go round deck-api, which is the one door the owner's screens use. |
| VNC over a WebSocket (x11vnc + noVNC) | a VNC server per stage, a WebSocket proxy in two services, a JavaScript client of some thousands of lines | Works, with no sound: sound would still need its own route. A second protocol to carry what an `<img>` shows by itself. |
| HLS / MPEG-DASH | a segmenter | Seconds behind by design. Not for anything played. |
| MJPEG and PCM over HTTP (chosen) | FFmpeg, which is here already for conversion | A browser shows the picture with an `<img>` and no code; the sound is forty lines of Web Audio; both pass through the two proxies that exist, with the token that exists. Costs bandwidth: about 0.2 to 1.5 Mbit/s for a console's screen at 20 pictures a second, 0.35 Mbit/s for sound. |

## Measured here

In this development container (software rendering, no GPU), a hand-made
NES cartridge in RetroArch: from a controller's button going down to a
picture that shows it,

- at the owner's door: 110 to 170 ms (of which about 60 ms is the test
  decoding each JPEG to look at it);
- through agent and deck-api into headless Chromium, from a key on the
  page's keyboard: about 280 ms; from the on-screen button: about 320 ms
  (the page was polled every 40 ms to see it).

Before FFmpeg was told not to buffer (`-fflags nobuffer`,
`-flush_packets 1`) the first figure was 260 ms: the pipe, not the
transport, was the delay.

That is enough for a turn-based game, an adventure, a platformer played
gently, and for looking round an old desktop. It is not enough for a
game that wants a frame-perfect jump. If Douglas, on a real network,
turns out worse than this, the measured cause comes first (picture rate,
the proxy hop, Wi-Fi), and WebRTC is the next step only if the transport
is what is slow.

## Input

- Keyboard: the page's keys go to the machine while "KEYBOARD: THE
  MACHINE'S" is on, by `KeyboardEvent.code` so that Shift and layouts do
  not change which key it is.
- Mouse: a click or a touch on the picture lands where it would on the
  machine's screen; the pointer follows a mouse a few times a second.
- Controller: the browser's Gamepad API, standard layout, looked at 60
  times a second; only changes are sent.
- Fingers: a controller drawn under the picture (web and the Expo app),
  each button down for as long as it is touched.

RetroArch takes its first player's pad from fixed keys (`x`, `z`, arrows,
Enter, right Shift...) and FS-UAE a joystick from the cursor keys and
right Ctrl, so a controller is sent as keys and no virtual joystick
device (`uinput`) is needed: the service keeps `DevicePolicy=closed`.

A button held (`press`) is at the owner's door only. Douglas has `play`,
`keys` and `pointer`: he can start a game for someone and tap a key (held
70 ms so that a game sees it), not hold a button down.

## The Expo app

React Native's image view does not show `multipart/x-mixed-replace`. The
app asks `/retro/screen?one=1` for the newest picture as soon as the last
has been shown. Its sound is the endless WAV handed to `expo-audio`; that
has not been heard on a phone yet.

## What is not known

- Basilisk II was started here against a stand-in only: it needs a
  Macintosh ROM, which is the owner's to supply (`firmware/Macintosh.rom`).
- SheepShaver is not packaged for Ubuntu; the adapter is used when a
  `SheepShaver` is on the PATH and `firmware/PowerMac.rom` exists. It has
  not been run.
- FS-UAE comes up to the Workbench screen of the Kickstart replacement it
  has built in (AROS). A Commodore Kickstart (`firmware/kick*.rom`) is
  used when there is one; none has been tried.
- None of this has run under the systemd unit's sandbox
  (`PrivateTmp`, `PrivateNetwork`, `DevicePolicy=closed`): the first start
  on Douglas is the test of that.
