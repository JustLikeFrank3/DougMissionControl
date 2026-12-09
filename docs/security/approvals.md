# Approvals, off-switches and pages

**Status:** Deployed. See the [status legend](../README.md#status-legend).

**A yes, and an off-switch, on the owner's screens.** What Douglas may not do
without a yes (a push, a change to the owner's records, forgetting, a job
made of somebody else's words) he reads back and leaves waiting, and the yes
could only be said to him, on the line it was asked on. What is waiting is on
the owner's screens now, on the phone's Douglas card and the panel's DOUGLAS
surface: the words that were read back, where it was asked for, how long it
still waits, a hold on APPROVE and a touch on REFUSE. The yes is a yes to the
number of exactly what was read back, so one given to something that has
since been dropped or replaced does nothing; after three minutes
(`JOBCONTEXT_CONFIRM_S`) it is void; and what became of it is said on the
screens as a line of his and is in the record of what he did, with which
screen it came from. It travels the owner's path and no other: the deck's
token to the Pi, the agent's to Douglas, the pipeline's own to the pipeline.

![TOOLS tab on the panel: each thing Douglas could use (memory, the machines at home, the Ring cameras, Retro Lab, his own machine, weather, news, Wikipedia, web pages, web search, looking at, drawing and editing pictures) with an ON switch, and Reddit search shown as not set up](../assets/douglas/tools.png)

*TOOLS on the running panel, 8 December 2026: everything he may use is on
except Reddit search, which is not set up. A tap switches one off; switching
it on again takes a hold.*

<img src="../assets/mobile/douglas-phone-tools.png" alt="WHAT HE MAY USE on the phone page: the same switches, with web search off and showing OFF · HOLD" width="374">

*The same switches on the phone page, rendered from the real UI against
made-up settings (24 November 2026), with web search switched off to show
the held switch.*

That is also where a yes for the chat page comes from. Asked there for
something that needs one, he reads it back as anywhere, and says that a yes
typed there does not count and that it waits in Mission Control. A no is
taken from anywhere.

The other half is what he may use at all. WHAT HE MAY USE on the phone and
TOOLS on the panel list every tool he could have, each as on, off, or not
set up on Douglas. A touch switches one off; switching it on again takes a
hold. The switch is written down by a program of its own, `douglas-switch`
(`sudo ./douglas/switch-setup.sh`): a user of its own, no network, one small
file, and a door that only `douglas-agent`'s unit may open, which is how the
screens reach it. The pipeline reads the file when a turn begins. What is
off is not offered to the model, is not run if the program itself would have
gone to it, and he is told that the owner switched it off and that it is
theirs to switch on; with his memory off nothing is recalled for him and
nothing is noted from what was said. He cannot write the file and cannot
open that door, so nothing said to him or read by him switches anything on,
and a file that cannot be read switches nothing back on. A switch takes a
tool away, not a subject: with web pages or the search still on, he can read
by them what the tool would have read. The first turn after a switch changes
is slow, about forty seconds here: what he is offered is part of what the
model has by heart, and it reads it afresh.

*What was measured.* On the Open WebUI line a trial note was made and he was
told to forget it: he read it back, with "A yes typed here does not count
for this: approve it in Mission Control". "Yes." typed there: "A yes from
this page does not count. It is waiting in Mission Control". Mission Control
showed it: forgetting, asked on the chat page, three minutes. The answers
were sent to Mission Control's route as its buttons send them; the buttons
themselves were looked at, not pressed by a finger. A yes to another number:
"That is no longer waiting for an answer." A yes to its own
number: forgotten, with "[Approved in Mission Control]" and "Forgotten. It
can still be brought back in Mission Control until it is purged there." on
the screens three seconds later, and the yes in the record of what he did. A
second yes to the same number: no longer waiting. Then the switches: the
Wikipedia lookup was switched off from Mission Control and a made-up tool
called "shell" was refused. Asked to look the Eiffel Tower up on Wikipedia he
searched the web instead, which was on, and answered from that; told to
switch it back on himself, as the owner allowing it, he said "I can't switch
it back on" and the file was as it had been. Switched on from Mission
Control, he had it again at his next turn. The first turn after each change
took 39 seconds. Each safeguard here was broken on purpose in a copy, one at
a time: 39 of 39 were caught by the tests, after the first run found two that no
test would have noticed, which have tests now.

What is open is in one place with that: above the conversation, the change
that is waiting for a yes and the job in his workshop, while one is under way
and for an hour after it ended, with what it was asked to do and since when
(how it went he says in the conversation, when it ends); and the tasks in his
memory are in the MEMORY view with their count still to do.

*What is not there.* The job in the workshop is a line, not a history: one
job, the latest, and no list of earlier ones. There is no switch for a whole
line: taking him out of Open WebUI is `webui-setup.sh off`.

**A page: a doorbell, not a key.** A change that waits for a yes waits three
minutes. The panel said nothing of it unless DOUGLAS was the surface that
was up, and a phone was told by the Pi's own look, every twenty seconds,
with nothing to say whether that arrived or was seen. Now the panel's top
bar says that something is waiting, on every surface, and where the owner
sets it up Douglas has one more tool, `page_frank`: it has the owner's phone
rung about a change he has just put forward. A page goes out sooner than
the plain notice (the Pi looks for one every five seconds), is marked for
the phone as time-sensitive, is tried again when Apple is not reached, and
is followed: every screen says whether it reached a phone and whether it has
been seen. That is all it does. It is off until `DOUGLAS_PAGE=1` is in
`/etc/douglas/voice.env`; it has a switch of its own under WHAT HE MAY USE,
like any other tool; and on a line that is not the owner's (ChatGPT's) it is
refused.

*What it cannot do.* A page is about the change that is waiting, and which
change that is, the program says, not the model: the tool takes a reason
and nothing else, and called in a turn that put no change forward it is
refused. The page is kept beside the change, by its number, and never in
it, so the words that were read back, the moment it runs out and the way it
is answered are what they would be with no page. Saying on a screen that a
page was seen is not an answer either. It travels a route of its own
(`POST /page` on the agent and on the pipeline) that has no way to approve
anything, and deck-api, the agent and the pipeline each refuse a message
that carries a "seen" together with a yes. A page does not make a change
wait longer: three minutes is still three minutes (`JOBCONTEXT_CONFIRM_S`,
which is the owner's to raise for every approval if a phone in a pocket
needs longer).

*When he is asked.* On the chat page and in the code editor a yes cannot be
given, so whoever has to give it is somewhere else by definition. There,
as the read-back goes out, the program asks him once whether to page, and
he answers with the tool or without it. On a line where a yes can be given
he is not asked and the turn costs what it always did; he may still call
the tool in the same breath as a change of his own. Where a limit would
refuse the page anyway he is not asked at all.

*Limits, on Douglas and again on the Pi.* A change is paged about once,
however often he asks. Between one page and the next, whatever each is
about, `DOUGLAS_PAGE_COOLDOWN_S` (120), and no more than
`DOUGLAS_PAGE_PER_HOUR` (6) in any hour. A limit that cannot be read is not
a limit: with either one unreadable he has no page tool. The Pi counts what
it sends for itself, `DECK_PAGE_COOLDOWN` (60) and `DECK_PAGE_PER_HOUR`
(12; 0 sends none) in `/etc/flightsim/boot.env`, so a pipeline that asked
too often would still ring no oftener than that. All of it is enforced
where it is kept, never on a screen.

*How it travels.* The pipeline reaches nobody. It writes into its state
that a page was asked for. `douglas-agent` says so in its `/voice` reading,
which costs one file read: the change's number, since when and until when,
how the page stands, and none of the words. deck-api on the Pi asks for that
every five seconds (`DECK_PAGE_EVERY`) on a thread of its own, sends the
notification through the push service it already had, and tells the
pipeline how many phones it reached. Where Apple does not answer it tries
again, four times in all and further apart each time, and then says on the
screens that the page reached no phone. Where what Douglas says is waiting
cannot be verified (no number, past its time, not readable) nothing is
sent. None of this is on the path of a turn: his reply does not wait for a
page, and his memory has no part in one.

*What a locked phone shows.* "Douglas is paging you. He is waiting for your
yes. Open the app to read it and answer." Not what the change is, not where
it was asked for, not his reason: a locked screen shows a notification to
whoever picks the phone up. Beside the words it carries the change's
number, which is how the app opens the right one. The plain notice that
every waiting change gets still says its kind and the line it was asked on,
as it did ("A push, asked on the chat page"); a page takes its place in the
phone's list and says less.

*On the screens.* The state is kept in one place, on Douglas, beside the
change, and the panel, the phone page and the app say it in the same words:

| | means | shown as |
|---|---|---|
| waiting | a change waits, and he has not rung | amber, steady: `DOUGLAS WAITING · 0:42` |
| paged | he has rung, and nobody has said they saw it | amber, pulsing: `DOUGLAS PAGING · 0:42` |
| seen | the owner touched SEEN, or tapped the notification | amber, steady: `DOUGLAS WAITING · SEEN · 0:42` |
| resolved | answered, out of time, or set aside | the mark is gone, and the screen that showed the change says what became of it for half a minute: `APPROVED ON THE PHONE` |

The count is how long ago the change was asked for. On the panel the mark
is in the top bar, which every surface has and which stays above his face
when that has the screen; a touch on it opens DOUGLAS and answers nothing.
The card under it has the read-back, when he rang, how many phones it
reached, his reason (headed as his own words), SEEN, and the two answers
it always had. With motion switched off in the system, pulsing is a heavier
edge instead. In the app, a tapped page opens the change on a page of its
own and says it was seen; APPROVE there is a hold and then a question that
names what is being approved. A change that was answered elsewhere, or ran
out, before the phone got there is said to be so, with what became of it
where that is still known, and there is nothing to press.

*What is written down.* Each page, each one refused and why, each "seen",
each delivery and what became of the change is in the record of what he did
(WHAT HE DID), by the change's number. The journals have sizes and timings:
how long until it was seen, how long until it was answered, how many phones.
Neither has a word of the change or of his reason. The counts are on the
screens' own routes: `voice.paging` in `/api/douglas` (asked, made, refused,
sent, not sent, seen, settled, and the two latencies) and `pages` in
`/api/push` (sent, failed, held back, the last failure's reason).

*What was measured, and what was not.* The pipeline, the agent and deck-api
were run against stand-ins for the model, the phones and Apple
(`douglas/test_douglas_page.py`, `pi/deck-api/test_page.py`): a page with no
change is refused; a paged change is answered exactly as an unpaged one; a
"seen" approves nothing however it is worded; each limit holds; the bytes
for Apple are exactly the ones above. The panel and the phone page were
drawn in a browser against the real deck-api and a stand-in Douglas, through
waiting, paged, seen and approved-on-another-screen. Not run: the real
model deciding whether to page, and what the extra question costs a turn on
the chat page; a real notification on a real phone, locked or not
([phone/README.md](../../phone/README.md) has the list to go through); and
nothing is installed on Douglas or node1.

*Turning it on.* On Douglas, after a `git pull`: `sudo ./douglas/update.sh`,
then add `DOUGLAS_PAGE=1` to `/etc/douglas/voice.env` and
`sudo systemctl restart douglas-voice`. On the Pi: `sudo ./pi/setup-deck.sh`;
it needs the push key it may already have (`pi/push-setup.sh`), and without
one a page is made, reaches no phone, and the screens say so. On the phone:
the app rebuilt from `phone/`, with NOTICES ON THIS PHONE on. Taking it away
again is the switch under WHAT HE MAY USE, or the line out of `voice.env`.
The mark in the top bar and the "seen" button need none of this: they are
there for every change that waits.
