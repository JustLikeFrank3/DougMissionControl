# The owner's records (jobContext)

**Status:** Deployed. See the [status legend](../README.md#status-legend).

**The owner's own records.** With `JOBCONTEXT_URL` and `JOBCONTEXT_TOKEN` set,
he has one more tool: the owner's records on their own jobContext server (an
MCP server: the stories they have told about themselves and samples of how
they write, and, for someone looking for work, a whole job search:
applications, interviews, contacts, documents). `JOBCONTEXT_AREAS` names the
parts he may reach, `stories` for the stories and writing samples alone:
that is context about the person he talks to, and a job search is not
something everyone wants a house assistant bringing up. The pipeline asks the
server what it offers at start and puts the areas he may reach into his
instructions; the others he is not told about and cannot call. The key it is
given can do anything its owner can, so what he may do with it is decided by
the pipeline, not by the model:

- An action on the pipeline's own list of reads (`JC_READS`) is carried out
  when he asks for it.
- Every other action is taken to change something, a new one on the server
  included until someone lists it as a read. It is not sent. The turn ends
  there, and the reply is the pipeline reading the change back, field by
  field, from the very arguments it would send. It goes to the server only
  if the person's next message, from the same device and within three
  minutes, is a plain yes. "No" drops it, and so does anything else; either
  way he says so. Out of a microphone an "okay" is not a yes, nor is a yes
  from a recording with no sound in it: a speech recogniser handed room noise
  writes those by itself. What the server answered is passed on as it came:
  saved, turned down, or not known because it did not answer.
- Deleting is never offered (nor is anything a later version of the server
  names as a removal), and a web address is never put forward by voice,
  where it cannot be checked.
- Some of the server's answers run to a hundred pages (the list of every
  application, or every contact), and the model reads a few. Handed the first
  of them unmarked, it counted what it could see and called that the total.
  So a long answer comes back either as the entries that mention what he
  asked to `find` (a name, a word), or as its beginning under a notice that
  it is only the beginning and is not to be counted or summed up as the
  whole.
- He is told to look before he answers anything about the records, and the
  pipeline checks, because told is not enough: in testing he answered a
  second question about an application from thin air, interviewer's name and
  all. A question that uses the words of an area he can reach, or any
  question once the records are part of the conversation, that he answers
  without a single lookup is put to him again with an instruction to look.
  If he still does not, and the answer names names or numbers, it goes out
  ending "I did not look that up in your records."
- Once the records have been read in a conversation, `read_page` is off until
  the conversation ends (five quiet minutes, or "new conversation"). The
  records are private, and some of what is in them, a job advert or a
  recruiter's message, was written by strangers; text like that can ask a
  model to carry what it has read elsewhere, and fetching an address is how
  it would. A search he makes himself is off as well, of the web or of
  Reddit: it goes to a fixed service, but what is searched for goes with it,
  and a search in words of his own could carry words from the records there.
  The searches this program makes are in the person's own words and go on,
  and he is told to say that his own will work again in a new conversation.
  His own lookups of the weather, the news and Wikipedia stay on: they too
  take a few words to a fixed service, and whether to hold those back as
  well is the owner's call.

The journal names each action and its arguments, never their values. What he
reads out of the records does end up in his replies, so in the transcript,
on the panel and out of the speaker: `JOBCONTEXT_VIA=phone` keeps the records
to the phone page.
