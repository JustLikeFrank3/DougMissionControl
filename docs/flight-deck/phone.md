# Mission Control on a phone

**Status:** Deployed (web page); the iOS app is built and side-loaded. See the [status legend](../README.md#status-legend).

**On a phone** — `http://node1:8088/m`, over the tailnet. The same deck in one
column: the workstation with its hold-to-arm boot tiles, Douglas (status,
meters, the last few turns, a box to type to him, push-to-talk, and a link
to its own chat page), what he remembers (a card that opens on a tap: read,
search, correct, delete, bring back, purge, and the record of what he did), now
playing, the fleet (each machine with what it reports) and the event log. When Douglas
has a vision model the ask box grows a camera button: take or pick a photo,
add a question or not, and he answers about what is in it. The photo is
scaled down on the phone before it is sent: to 1280 px on its long side, or
to the bigger size Douglas asks for when he is able to zoom into one (3072
px; see "The name was not in the picture" in [vision](../agent/vision.md)). Ask him to change it
instead (snow on the roof, the whole thing as a watercolour) and the edited
picture arrives a minute or two later as a line of its own. A picture he
draws or edits shows under his line, here and on the panel; a tap fills the
screen with it. Same SSE frame, same endpoints, same rules as the panel. Under Douglas's
meters are a line each for Old Man Doug (his acquisitions) and PhotoLab (the
workstation's card while it makes his pictures), opened by a tap: the same
readings as the panel's, here and in the app.

<img src="../assets/mobile/douglas-phone.png" alt="The phone page's DOUGLAS view: model and meters, a push waiting for a held approval with its commit and test result, a job under way in the workshop, the conversation, a field to ask with a camera button, and HOLD TO TALK" width="374">

*Rendered from the real UI against a made-up conversation and push (24
November 2026), not a live capture: the live page needs the deck token and
shows real conversations.*

A phone's link to node1 is not a wire: on the tailnet it can drop to a relay,
or go quiet for a minute or two at a time. So every request from the page has
a time limit, and SEND is never greyed out: a question that cannot go yet
waits, and goes by itself on the first poll that shows node1 is back and
Douglas is free. The line under the ask box says what it is waiting for and
counts the time, and the button reads STOP while a question is on its way.
Each question carries an id, so a copy that arrived with only its reply lost
is not asked twice. The page has to stay open for a waiting question to go.
On node1, `journalctl -u deck-api` has one line for each question (its size
and outcome, never its words) and one for a request that did not arrive
whole; `journalctl -u tailscaled` shows whether the phone was on a direct
path or a relay at the time, and `tailscale debug peer-endpoint-changes
<device>` has the detail.

A phone is not loopback, so it needs `DECK_TOKEN`: run
`sudo ./pi/mobile-link.sh` on node1 and open the link it prints (a QR code too
when `qrencode` is installed). The page keeps the token in that browser and
strips it from the address bar; "Add to Home Screen" makes it a full-screen app.
On an iPhone that app is a browser of its own and shares nothing with Safari,
so it asks for the token once: in Safari, tap COPY THIS PHONE'S TOKEN at the
bottom of the page, then paste it into the app's token screen (which also
takes the whole link).

HOLD TO TALK on the plain page borrows DougVoice's ears, exactly as the
panel's button does: a plain-HTTP page is not allowed the phone's own
microphone. The button says so, and when a press picks up nothing the line
under the ask box says that too ("DougVoice heard nothing in 3.5 s"), from the
length, level and word count the pipeline keeps of each listen (never the
words).

**Talking through the phone.** A browser lends a page its microphone only on
HTTPS. `sudo ./pi/mobile-https.sh`, run on node1, puts the phone page on
`https://<node1>.<tailnet>.ts.net/m` with `tailscale serve`: tailnet only, as
before. It needs HTTPS enabled for the tailnet, and issuing the certificate
records the machine's tailnet name in the public certificate log. Requests
that arrive that way reach deck-api from loopback, the address the panel is
trusted on, so deck-api asks anything a proxy forwarded for the token, and the
script takes the HTTPS front down again if a request without one gets in.
The plain page then offers TALK THROUGH THIS PHONE, a link that takes the
phone's token along. On the HTTPS page HOLD TO TALK records through the
phone's own microphone (16 kHz, up to 20 s), sends the recording through the
same waiting queue as a typed question, and plays Douglas's reply through the
phone; nothing is played in the house. An iPhone that has just lent a page
its microphone treats the page's sound as a telephone call, out of the
earpiece at call volume, so the recording has an audio context of its own
that is closed when the button is let go, and the reply is played by an
ordinary media element with the page's audio session set to playback. `sudo ./pi/mobile-https.sh off` undoes
it.

**As an app.** `phone/` is the same deck as an iOS app, built with Expo on a
Mac and installed straight onto the phone ([phone/README.md](../../phone/README.md)).
It is a second client of the same routes, with the token in the Keychain and
sent in an `Authorization` header. It talks through the phone's own
microphone and speaker with no HTTPS page in between, takes a photo, a link
or text from any other app's share sheet ("Ask Douglas"), and is told about a
notice, a waiting yes or a page from Douglas when it is closed: deck-api
sends those through Apple's push service once `sudo ./pi/push-setup.sh` has
given it a key. A tap on one about a change opens that change, on a page of
its own where it is read and answered; the number on the app's icon is how
many are waiting. `/m` stays as the fallback from any browser.
