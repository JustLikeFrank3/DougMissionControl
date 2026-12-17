# External research: lookups and search

**Status:** Deployed (web search); Reddit search built, awaiting API approval. See the [status legend](../README.md#status-legend).

**What he can look up.** A model on a box with an Ethernet cable still has no
internet: it can only use what the program around it hands over. So
`douglas-voice` gives it four read-only tools and runs them when the model
asks: `weather` (Open-Meteo: current conditions and seven named days, for
`DOUGLAS_HOME` when no place is given), `news` (the top stories from
`DOUGLAS_NEWS_FEEDS`, or a news search for a topic, each headline dated),
`wikipedia` (the best article's introduction, its address and the other
matches) and `read_page` (the text of a public web page, optionally from a
phrase onward). He is told to look up anything about the present every time
rather than recall it, to add nothing the lookup did not return, and to say so
when a lookup fails. Two more need a key and are offered only with one: a
search of the web and a search of Reddit (below). Without them there is no
general web search, only the headlines of a news search standing in for one:
search engines answer an automated client with a bot challenge, which this
does not try to get past. `read_page` fetches public addresses
only (loopback, LAN and tailnet addresses are refused, redirects included), and
whatever a lookup returns is handed to the model marked as information, not
instructions. Lookups are the one thing that leaves the house: the words of
the question go to the service asked. `DOUGLAS_TOOLS=0` turns them off, and he
then says he has no internet.

**The weather and the news are looked up before he speaks.** Told to look
things up, he mostly does. On the first message of a conversation he often
did not: asked whether it would rain today, he gave a forecast with numbers
in it that he had made up, or said he had no way to check, as often as four
times in ten. No wording cured it, a lower temperature did not, and the model
server cannot be made to call a tool (it accepts `tool_choice` and ignores
it). So the program looks. A message that uses a weather or news word is put
to the model as a question of its own, with a word or two for an answer: is
this asking for the weather, and where? for the news, and about what? That
it answers reliably, in about half a second. On anything but a no, the
program calls the tool and hands him the result as a call he made, and he
answers from it. It is also the quicker way round, one pass of the model
where his own lookup takes two: in a dry run every one of 30 weather
questions and 12 about the news was answered from a lookup, in about two
seconds where it had been four to seven. A message that only uses the word
("do you like rainy days?") gets a no and goes to him as it is, and one that
points at a place named earlier ("is it raining there?") is left to him,
since he knows where "there" is.

**A search of the web, and of Reddit.** Asked what the reviews say of a
thing, he had nothing to look with: he said he had "not seen any reviews", or
named a model from memory. Both searches go through the service's own API,
each with a key the owner gets from that service, and neither is offered
without one. `search` (`SEARCH_KEY`, a Brave Search API key; the service
charges by the search, about half a cent each at the time of writing) asks for
passages from the best few pages, the form of answer that service offers to
assistants, and falls back to its ordinary result list on a plan that has
none; he gets each page's title, site, date and address and what it says, in
plain words, and is told to say which site a claim comes from. `reddit` (`REDDIT_CLIENT_ID`,
`REDDIT_CLIENT_SECRET`, `REDDIT_USER`) reads Reddit as an app with no user
behind it: the best threads for a query from the last year, with the top
comments of the first two, or more of one thread's comments. Nobody's name
comes back with a comment, nothing marked as adult, nothing deleted, and
what he gets is labelled as the opinion of anonymous users. Reddit approves
each use of its API before it gives access (its Responsible Builder Policy,
November 2025), and wants the app and its owner's Reddit name in every
request, which is what `REDDIT_USER` is for.

As with the weather, the program does the looking. In a dry run he reached
for the web search on his own in 13 of 24 questions about reviews, prices
and what to buy; with the question put to the model first ("does this need a
web search, and for what words?") and the program searching before he
answers, 24 of 24, and 12 of 12 for Reddit, with plain questions left alone.
With one search switched on and not the other, the one that is there stands
in: a question about Reddit becomes a web search with the word reddit in it,
and a question about reviews goes to Reddit. A message in the words of the
owner's own records ("which of my stories is best?") is never taken to a
search: the records come first.

With a real web search switched on, a question need not use a word like
"review" or "price" to want it. Left to himself he answered seven of eight
such questions from what he knew two years ago ("Apple hasn't announced an
iPhone 17 yet"), and once added "I looked it up" in a turn that had looked
nothing up. So whatever asks (a question mark, or a sentence that opens like
a question) is put to a wider question: does answering this take a web
search, for an assistant whose knowledge ends two years ago? A named product
or service, who holds an office, anything latest or current: yes. Small talk,
the time, the person's own things, knowledge that does not change: no. The
answer is the words to search for, taken from the message with no year or
name added from memory; asked without that it searched for "iPhone 16" and
for "Emmanuel Macron". Tried on 143 messages, twice each, it was right on all
of them. It is put to the model as instructions, with the message as the
message: the model server keeps what it has read only up to where a message
starts, so the question in one piece was read again for every message (1.4
seconds for a no) and this way is read once and kept (half a second).

A question that points back ("And how much is the regular one?") names
nothing and got a no; he then said he had not checked, or gave a two-year-old
price as "according to the same lookup". Such a message is first said again
so that it stands alone, with what the person said just before to go by ("And
how much is the regular PlayStation 5?"), and that is what is asked about: 27
of 30 pairs came out right, "What time is it?" after a question about a
console among them. Only the person's own words go into this, never his
replies or what a lookup returned: a rewriting with a word in it that the
person did not say is thrown away, and in a conversation that has read the
owner's records, or after a question about the weather or the news, nothing
said earlier is used at all. It is a step of its own, a second on a
follow-up, because the one question would not take the job on: three
wordings that gave it the earlier message each broke something else.

After a search the program made, that search is all the looking up the turn
has, and he is told so with the results: answer from them in two or three
sentences, the few things that bear on the question with the site that says
each, nothing that is not there, and if they do not answer it, say what is
missing, so that the person can have him search again. Left his allowance, in
one such turn in six he read pages, searched again or looked into the owner's
records, and with this model the server reads the whole turn again for every
further round of lookups, twenty seconds and more, and once again in the turn
after: one spoken answer took 54 seconds. He is still shown his tools in that
turn (left out, the server would read his instructions over again), and a
call he makes all the same is not run. And his standing instructions now say
only what the search is for: "search first, then answer from what the pages
say" is what he had recited as done.
In a dry run of whole turns on the real model and the real search, the program
searched for all 24 questions that wanted it (reviews, prices, what to buy,
"who runs Intel these days", "what is new in the latest iPhone", three that
pointed back, two that named Reddit), one lookup each, and they were answered
in 8 to 16 seconds, most of that the writing; 12 that wanted none were left
alone, with the question costing them about half a second, a question in the
records' words went to the records, and in none of 39 turns did he say he had
looked when he had not.

With neither search, the news stands in. The news search needs no key, and
searched for a product it finds what news and review sites have run about it:
reviews, round-ups and deals, each headline with its outlet and its date. So a
question about reviews, a price or what to buy is taken there with the words
it comes to, and he is told in that turn what he has been handed: headlines,
not the reviews under them, to be passed on in a few sentences with the outlet
named for each, nothing added, and a plain word that headlines are all he can
see without a search key. Often the headline carries the verdict, the score or
the price; a round-up's headline does not name its winner, and he says that
too. In a dry run on the real model and the real news search, 23 such
questions (reviews, prices, what to buy, comparisons, "search the web for"),
each asked twice, were all taken to the news, and read against the headlines
they were handed the answers kept to them; they take about ten seconds, most
of it the writing. A question that names Reddit is not taken to the news,
since no headline says what people there think, and one the news has nothing
on is not answered from the day's top stories: for both he is told to say that
he cannot look it up, where before he might answer "I can't find that model"
as if he had tried. A headline older than half a year carries its year, so
that last year's review does not read as this month's. What to do with
headlines is said to him only in the turn that has them: told in his standing
instructions to call the news tool first, he took to saying "I looked this up"
in turns that had looked nothing up. With a search key the news steps aside by
itself.

A turn has an allowance of looking (until December 2026; see below): four lookups, nine thousand characters
of results, and twenty seconds (`DOUGLAS_TURN_LOOKUP_S`), after which he has
to answer from what he has and is told so. A search that comes back poor is
otherwise searched again in other words for most of a minute. A tool call he
writes out as words when he has no lookups left is not part of his reply.
What was searched for is never written to the journal, only that a search
was made and how much came back.

The web search has met the real service (November 2026); the Reddit search
has not, and is still as written to Reddit's documentation and tested against
a stand-in. The field names were as documented and an answer takes half a
second to a second. Four things were not as the code had them, and the
stand-in now answers in the service's own words for each. The passages are
Markdown, a heading to a line, the page's own headline first, then lists,
bold and tables, and a video arrives as JSON (its name, and the comments under
it); cut to size as they came, up to a third of a page's share went on the
headline said a second time and on the marks. He now gets the words: the
headline is dropped where the title has it, a heading ends in a colon, a
table's row is its cells, data is read out a part at a time, and on a Reddit
page the lesser headings, which are the names of those who wrote, are dropped
as they are in the Reddit search. The service's status does not say which no
it was: a key it does not know gets 422 (`SUBSCRIPTION_TOKEN_INVALID`), and so
does a request it cannot make sense of (`VALIDATION`), while an address the
key's plan leaves out gets 400 (`OPTION_NOT_IN_PLAN`); the word in the body
does, so he is told which it was, the journal carries that word, and only a
refused key or a spent allowance stops the ordinary results from being asked
for. And in those ordinary results the date comes twice, in words ("August
14, 2026") and as a date: the code took the first and cut it to ten
characters, "August 14,". Last, real titles and addresses are long: six
pages at full length ran past what one lookup may hand over and the sixth was
cut off mid-word, so a page now gets its share while there is room, a smaller
one in what is left, and is left out when that is too little to say anything
in.

**Why research failed in December 2026, and what changed.** Every web search
Douglas made between 20 November and 8 December worked (fifteen, six results
each, half a second to a second). The failures were searches never made:

- Asked on the deck about a photochromic visor for an AGV K6 S, he said the
  search found nothing, then the same for the corrected model name, then the
  same for a RevZilla link the owner pasted, which was never opened. A
  research request naming other words to try was refused three times: owner
  chat let a lookup go only if every word of it was in the owner's last
  message, letter for letter ("photochromatic" was asked, "photochromic"
  searched for).
- Asked "Who's" and a name on the phone, he said "I don't know" without
  searching: the web question said no to a named person.
- Memory is consulted on nearly every turn, and after a memory no search of
  his own went: from 24 November none of his own ran.
- After the program's search he had one round, no page was read, and the
  twenty-second allowance counted from the turn's start, while the model took
  70 to 87 seconds to read a long conversation's prompt.
- Owner chat silenced the journal, so none of it showed.

So, in order (`claude/search-baseline`): every decision about a lookup is
written down as JSON; the failed conversations became
`douglas/test_search_baseline.py`; the letter-for-letter rule and "no search
after a memory" gave way to one check on what would leave
([ADR 0022](../architecture/decisions/0022-what-may-leave-is-the-words.md));
a pasted address is read before he answers; a research request (investigate,
compare, other words, prices, fits) gets the turn's rounds after the
program's search; a message just after a search ("sorry, I meant the K6 S")
is put to the web question whatever its shape; and the turn's time is three
allowances. Three independent reviews were run on the check before it was
deployed, and each changed it. What is not done yet: widening the web
question to named people and plain facts, which has to be measured on the
real model against the question sets above before it is switched on.
