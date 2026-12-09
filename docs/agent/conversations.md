# Conversations

**Status:** Deployed. See the [status legend](../README.md#status-legend).

**Conversations** — more than one, kept, and come back to. He used to have
a single conversation, in memory: gone after five minutes of quiet, gone at
a restart, and the same one whichever screen spoke. Now a conversation goes
on until a new one is begun ("new conversation", or NEW CONVERSATION on a
screen), and each is written down as it stands (`VOICE_CHATS_DIR`, beside
the transcript; the owner's alone). CHATS on the panel and CONVERSATIONS on
the phone list them, the one last spoken in first, each named after what was
first said in it: a touch opens one, NAME names it, a hold deletes it. After
a restart the one last spoken in is in front of him again.

![CHATS tab on the panel: NEW CONVERSATION, and one kept conversation named after its first line, "What is 2 plus 3? Please reply with the number only.", with 13 exchanges from the phone and buttons to bring it in front of him, name it, or hold to delete it](../assets/douglas/chats.png)

*CHATS on the running panel, 8 December 2026.*

What belongs to a conversation stays with it: the repository it is about,
and that the owner's records were read in it, which closes the web for that
conversation and no other. A job reports to the conversation it was asked
in, and its news waits there if another is up when it ends. The lines on the
screens are those of the conversation in front of him (each line of the
record says which it is of), and scrolling up asks for that one's earlier
lines.

Each chat on the Open WebUI chat page is a conversation of its own, kept
with the others. The page sends the whole chat with every message and no
name for it, so a chat is known again by how it began (the first message
and his first reply); two chats that begin word for word alike, with the
same reply, would be taken for one. A yes typed there still does not count.

A conversation can outgrow what the model holds (about 16,000 tokens:
`-c 32768` over `--parallel 2`). Then its oldest exchanges go out of his
sight, not out of the record: they are summed up by the model, the summary
is kept with the conversation and stands at the top of what he is shown, and
the next part to go is added to it. What ChatGPT says to him is not a
conversation of his and is not kept.

**How long a message may be.** A typed turn was 2,000 characters, and a
longer one was cut there without a word, at five places on the way: the
phone's box, the panel's keyboard, the deck, the agent and the pipeline. It
is 60,000 now at each (`VOICE_MAX_SAY_CHARS`), and one longer than that is
turned away and said to be, not cut. Of a message that starts a job, 20,000
characters are the job. His reply may run to 4,096 tokens (`LLM_MAX_TOKENS`,
which `update.sh` raises from the older 400 or 1,500), and a line of the
record is shown on a screen up to 20,000 characters where it was cut at
2,000. What a screen is handed at once is the newest of the record that
fits what the deck reads; the earlier lines come as it scrolls up.
