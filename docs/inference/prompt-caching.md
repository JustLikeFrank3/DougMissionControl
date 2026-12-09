# Prompt caching and first-turn latency

**Status:** Deployed. See the [status legend](../README.md#status-legend).

**Why a first answer could take a minute.** Asked the date, he took 45 seconds to a minute to
answer, and the next question a few seconds. The time went before he had a word to say: the model
server was reading his instructions, his tools and the conversation over again from the first
word, some thousands of tokens of them. It keeps what it read last, and gpt-oss attends through a
sliding window, of which llama-server by default keeps only the last few hundred tokens: so it can
go on from where it stopped, or from one of the few places it marked on the way (near the end,
and where a message began; which, depends on how new the build is), and from nowhere else. A turn
that differs from the last thing it read before any such place is read whole. That is what the
house's first turn could be after another line had had one (the chat page, the editor, ChatGPT),
after midnight (the model's own preamble carries the date), after the list of what he can do or
an instruction file changed, and after the server gave the slot to something else. Two things are
done about it. `llama-server` is started with
`--swa-full`, which keeps all of what was read, so that only the part that differs is read again:
`provision.sh` sets it on a new machine, and on one set up before, it is added to `LLAMA_ARGS` in
`/etc/douglas/llama.env` by hand, followed by `sudo systemctl restart llama-server` (about a
gigabyte more memory at `-c 32768`). And the pipeline hands the server what the next turn of the
house's begins with, the conversation included, once nobody has been answered for five minutes and
every five minutes after (`VOICE_WARM_EVERY_S`; `0`: only at start and on a change, as before): where the server still has it that
is a token or two, and where it has not, the reading is done while nobody waits. A turn that
arrives while such a reading is under way waits for it and goes on from it, where before it began a
second reading beside the first. When one took more than five seconds the journal says how long
(`journalctl -u douglas-voice | grep 'read his instructions'`), and what the server itself read for
any request is in its own: `journalctl -u llama-server | grep 'prompt eval time'`, where a first
answer that was slow shows as thousands of tokens and one that was not as a few dozen.

**Why his instructions never change.** A turn used to begin with six seconds
of nothing. The model server keeps what it has already read and starts again
at the first word that differs, and the instructions ended with the time of
day; in the model's chat template the tools follow the instructions, so every
turn in a new minute read the tools and the whole conversation again, about a
thousand tokens. Now the instructions are the same text on every turn, for
every device, spoken or typed, and what belongs to one turn (the time, the
device, how the reply will be delivered) closes the person's own message in
square brackets. The same pair of questions a minute apart went from 6.8
seconds each to 2.6.
