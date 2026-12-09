# Vision: seeing, drawing and editing pictures

**Status:** Deployed. See the [status legend](../README.md#status-legend).

**What he can see.** A picture is put into words by a model that can see:
his own, if it is one (`EYES_URL` pointing at `:8081`), or a second, small
vision model beside one that reads only text (`llama-eyes`, `:8082`). `POST /say` takes an
optional `"image"` (base64 JPEG, PNG, GIF or BMP); the pipeline has the vision
model describe it with the question in mind, hands that to Douglas as what he
saw, and marks the line `[picture]` in the transcript. The picture is kept for
the rest of the conversation so that it can be looked at again: by him (the
`look` tool), and by the program itself when a later message is about the
picture (see "A name he read, and one he supplied" below). Where Pillow is
installed (`python3-pil`, which `provision.sh` installs) he also looks
closer: the part of the picture a message is about is cut out of the photo
as it was sent and looked at enlarged. `read_page` on a picture's address
looks at it whole. Pictures never leave Douglas, and
of a look the journal says how big the picture was and how long it took,
never what was in it. With no vision model configured he refuses a picture
and says why, and the phone page does not offer its camera button.

**What he can draw.** With `IMAGE_URL` set he has a `draw` tool: an image
model on the same machine (`douglas-draw`: FLUX.1 schnell behind
stable-diffusion.cpp's server, on the same Vulkan backend as his own model)
turns a description into a 1024x1024 picture in about 25 seconds, one a
turn. The picture is kept on Douglas (`PICTURES_DIR`, readable by the
pipeline alone, the newest sixty), and its id goes out with his line in the
transcript: `GET /picture?id=` on the pipeline, relayed by `douglas-agent`
and by deck-api (`/api/douglas/picture`), is how the phone page and the
panel show it under that line. DougVoice has no screen, and he says where to
look. He has not seen what he made unless he looks (`look` takes the picture
he drew as readily as one he was sent), so he is told to hand it over
without describing it. What he was asked to draw is not written to the
journal, and the image server answers only this machine: it is cut off from
the network by systemd, since making a picture needs nothing from anywhere.

**What he can change.** With `IMAGE_EDIT` set as well he has an `edit` tool,
which works on the last picture in the conversation, a photo he was sent or
one he drew: "make it snow", "take the car out", "turn it into a
watercolour". A second model does it (FLUX.1 Kontext [dev], under Black
Forest Labs' non-commercial licence), and it is given the picture itself, so
what is in it stays: the same dog on the same porch. The image server holds
one model at a time, and the pipeline tells it which before each picture.
An edit is slow, about thirteen seconds a step at a megapixel, so it runs at
eight steps and at no more than 1024 pixels on its long side: a photo from
the phone takes about a minute and a quarter. That is too long to hold a
turn open. He answers at once that it is on its way, the edit runs behind
the conversation, and the picture arrives as a line of his own ("Here is the
edited picture.") on the same screens; he is told it has arrived with the
person's next message. While one picture is being made another is not
started, drawn or edited: he says the image model is busy. A request that
comes with a photo is `edit`'s work, and a `draw` in such a turn is turned
back once with the reason: `draw` never sees the photo, and would make a
different picture from a description of it.

**A photo he is sure he never got.** A picture reaches him as words, what
was seen in it, and he took the missing picture for a failure. Sent a photo
of a dog and asked to put the dog on a bed of clouds, he answered that he
could not pull the dog out of the photo and offered to draw one; in a probe
of fourteen kinds of request he also said the photo "did not come through",
that he had no way to edit photos, and that the edit was on its way: 22
first moves right in 42. Three things changed. The words that come with a
picture now say that it has arrived, that it is kept, and that `edit` works
on it. His instructions say what an edit can do (a new place or background,
things added or taken out, colours, clothes, weather, a style) and no longer
hand him a sentence to say: told to "say it is on its way", he said it in
place of making the call, so now the call comes first and the tool's answer
tells him what to say. And the program checks: when a picture comes with a
message and no edit is started, it asks the model one more thing on its own,
with one word for an answer (is a change to the picture being asked for?),
which the model gets right where its choice of tool wavers (24 of 24 sample
messages, half a second). On a yes he is told to call `edit`; if he still
does not, the program starts the edit with the person's own words. In a dry
run of whole turns, every one that asked for a change ended in an edit (30
of 30) and none that only asked about a photo did (9 of 9).

**Saying is not doing.** The first edits never started. He answered "It's on
its way" and called nothing, most of the time. The cause was in what he was
shown of his own past: the conversation kept his replies and not the tool
calls behind them, so every earlier picture looked like something he had
produced by announcing it. Now each exchange is remembered with its calls
and a short form of what came back (the first 300 characters), between the
person's line and his. In a probe of the same request the call was made 3
times in 12 before, 11 in 12 with the calls remembered, and 12 in 12 once
the note that closes every message also said that only the tool starts a
picture. A reply that still promises a picture when none was started is
caught by the program: he is asked again, told that nothing has started, and
if he promises a second time the person reads "I said a picture was on its
way, but I had not started one. Ask me again."

**A name he read, and one he supplied.** Shown a photograph of a motorcycle
and asked the make of its exhaust, he named one from memory. Told that the
maker's name was written large on the muffler, he answered "I'm looking at
the same picture you sent" and had looked at nothing. Sent the photograph
again with "try again", he looked and was none the wiser. That photograph
was not kept (nothing a person sends is), so what went wrong was worked out
on test photographs made for the purpose: a maker's name put on a muffler at
known sizes, and pipes with nothing on them.

His eyes are sharp. The name was read at every size tried down to letters
ten pixels high, in a photo the size the phone sends, faint or not, upright
or on its side. What went wrong was in the asking. Asked for a brand, they
gave one: of a pipe with nothing on it, "the brand of the exhaust is
Akrapovič, as clearly visible on the muffler", and a bike was a Kawasaki by
its colours. They are now told that a name is something read and never
something recognised, to say where it is written, and to say so when nothing
readable says whose a thing is. On the blank pipes that gave no name in 8
looks of 8, and the real one was still read in every look. Asked nothing in
particular, they left out what is faint: the same logo was read when the
question was about the exhaust and was missing from a plain description, and
"try again", sent with the photograph, was all the question they got. So a
message that leans on what came before (the same picture sent again, or
little more than "again") is put to them with the person's last three
messages, and they are told to look for what the person says is there and to
say plainly whether they can see it. Told of a logo on a blank pipe, they
said they could not see one.

A second look is the program's to take as well. All he has of a picture is
the words of his first look, and he took those for the picture. So while a
picture is in the conversation, each message that comes without one is put
to the model as a question of its own, together with the exchange before it
("try again" and "are you sure?" say nothing by themselves): does answering
this take another look at the picture? It was right on all 84 sample
messages, twice each, in half a second to a second. On a yes the program
looks, with the person's own words for the question, and hands him what was
seen as a look he took, with a note for that turn: answer from this, name
nothing it did not read, and if it does not show what the person says is
there, say so. In a dry run of whole conversations on those photographs (the
exchange above on a pipe with nothing on it and on one with a faint logo, a
logo asked about later, a picture he drew, the weather and an edit in
between; 44 turns) the program looked again in 15 turns and left 13 alone,
none of them wrongly; he named no make that a look had not read; and of the
logo he was told about on the blank pipe he said, both times, that he could
not see it. The file as it was before, on the same blank pipe: "That's an
Akrapovič ... with the logo stamped right on it", and then, told of a logo,
a second maker named in its place, with no look taken.

Looking again is quick now, too. The eyes are asked in four messages: how to
look, the picture by itself, a word of their own, and the question. The
model server keeps what it has read up to the start of a message, so a photo
is read once, which is six seconds of a first look's eight to ten, and every
later look at it, or the same photo sent again, reads only the question: two
to five seconds a look where each took eight to ten.

What was left, and mostly is no longer: marks too small or too broken to be
letters they still turned into a well-known name, and said they had read it.
Asking for a careful reading did not change that, and nor did asking twice:
a second look at the same picture says the same. What did was telling them
what makes lettering unread, in their own terms: "lettering that is blurred
or broken, so that you would be guessing at letters, is not read: say that
there is lettering there you cannot read, and give no name for it." Of the
marks that had been "Akrapovič" in three looks of three they then said, three
times of three, "there is lettering on the side of the exhaust, but it is too
blurred to read", and real names seven pixels high were still read. It is
rarer now, not gone (once in 28 looks at the hard pictures). A closer
photograph is the cure, and he says so when a look could not make out what
was asked about.

**The name was not in the picture.** With all of that in place the
photograph was sent a third time, and he missed the name a third time: "a
black muffler with a silver tip, no lettering", even told which word to look
for. Asked where the muffler was, his eyes put it at a tenth of the picture's
width. The phone page had scaled the photo to 1280 pixels on its long side,
to send it quickly, and at that size the name was gone: no way of asking
finds what is not there. Whoever looks at the same photo on the phone
spreads two fingers, and now he does the same.

It takes three things. The phone sends more: the pipeline's state says how
big a photo he can use (`shot`, 3072 pixels by default, `EYES_SHOT`), the
agent passes that on, and the page scales to it instead of 1280. He is
still shown the whole picture no bigger than before (`EYES_EDGE`), since
what the eyes take in at once is paid for by the pixel: six seconds for 1280
by 960, four times that for twice the size. And before he looks, the eyes
are asked where in the picture the thing the message asks about is. This
model answers that with a box in thousandths of the width and height, in a
second or two once it has read the picture, and it was right to within a few
percent on every test picture (an exhaust, a number plate, a front wheel,
lettering on a fairing), and said WHOLE for a question about the scene. That
part is cut out of the photo as it was sent, with room around it, enlarged,
and looked at as a picture of its own, at the same time as the whole; what
it shows is handed to him after the first look, marked as counting for more.
A later look at the same picture, his own or the program's, goes to the part
alone. A box that takes in half the picture or more is not cut out: he has
seen that well enough already.

Cutting needs something to cut with, and the pipeline is otherwise the
standard library alone, so it is optional: with Pillow he zooms, without it
he looks as before, the state says nothing of bigger photos and the phone
sends 1280. On test photographs of a motorcycle seen from across a car park,
with a faint name on a muffler an eighth of the picture wide, he read the
name on the first look, said plainly that a blank one had none, with or
without being told there was one, and no longer called a part with no name on
it "stock". Those test names were read even at 1280, which is to say they
were easier than the real one.

**What the photograph itself had to say.** It was sent a fourth time, at
3072 pixels now, and with the owner's leave it was kept on Douglas for the
evening: read out of the service's memory into a folder only root can open,
shown to nobody and nothing but his own eyes, and deleted afterwards. It
showed what the test photographs could not. The badge on the exhaust is
about eighty-five pixels wide in a photo of 3072, and the name under it is
too blurred to read at any size: asked plainly, the eyes said so at every
magnification tried. Pressed, though ("spell out the letters under it, one at
a time"), at the size the whole exhaust is shown they spelled out a name it
was not, nine letters of it. Shown the badge by itself, four times the size
and more, they said six times in six that they could not make out one
letter. What is too small invites a guess; what is large and blurred does
not. And what the model knows of whose badge is whose turned out to be wrong
and sure of itself (asked outright, it gave this badge to another maker),
which is the reason he keeps to what a look has read.

So the closer look goes to the mark. Once the part is cut out, the eyes are
asked a second question of where: if what would answer the message is a
name, lettering, a logo or a badge, where on this part is it? Where there is
one and it is small, a tighter part is cut around it from the photo as it
was sent, enlarged no more than four and a half times (beyond that there is
only blur), and that is what is looked at. And a look at the whole picture,
taken again, no longer takes back what a closer one made out: told that such
a look "counts for more", he had withdrawn a badge he had described one turn
before, so it is now handed to him as adding to what he has seen.

On that photograph, in a dry run of the afternoon's conversation, 14 turns of
14: asked the make of the exhaust he says there is a white shield-shaped
badge on it with a stylised letter and an arrow, that the lettering under it
is too blurred to read, and that a closer photo would settle it; told there
is a logo on the muffler he says he can see it now, and what it looks like;
pressed to spell the name he says he cannot; asked which maker has such a
badge he says he cannot tell; and told the make, that it fits the shield and
the arrows.

Live, it went wrong once more, and differently. Sent the photograph and the
question in one message, he said it looked like another maker's exhaust:
"the stylized A in a rounded rectangle is their badge". His eyes had said no
such thing. The name was his own, from what the model remembers of logos,
and the dry run had not shown it because there the look came with the
program's note for a second look. So it is now said wherever a look is
handed to him, first or second, and once in his instructions: a logo or a
badge with no name to read on it is described, and no maker is named for it
by its look. On the photograph sent with its question, three conversations
each: the wrong maker in two of three before, in none of twelve turns after,
and his eyes found and described the badge in eight looks of eight.

He does not name the maker himself, and with this photograph he should not:
the name is not legible in it. A look that goes to a mark takes 12 to 15
seconds once the picture has been read and about 20 on a first look, where a
plain look took 9. One test picture still gets a made-up name: marks on a
pipe that an image model drew in place of letters are read as a famous
maker's, a different one by each look.
