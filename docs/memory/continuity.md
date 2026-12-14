# Continuity across lines, participants and models

**Status:** Built and tested (`douglas/test_memory_continuity.py`); live check on Douglas pending. See the [status legend](../README.md#status-legend).

> Douglas's autobiographical continuity is independent of interface, participant, and inference model. Authorization governs access to memory, not the fragmentation of Douglas's identity.

## What went wrong

Douglas named the 2012 Mac Pro that is to become the storage server "The Silent Partner" in conversations on his external connector line, with ChatGPT and with Claude. Asked later from his own phone app, he said he remembered nothing of it. He was right: it was not in his memory.

The five concerns this touches were handled by one mechanism:

| Concern | What it should decide | What it did before |
| --- | --- | --- |
| Identity | Who Douglas is, on every line | Correct: the same identity on every line |
| Attribution | Who said each thing | Every caller on the connector was "ChatGPT" |
| Provenance | Where a record came from | Kept only in the Douglas Papers |
| Authorization | Who may read a record | Enforced by keeping nothing at all |
| Retrieval | What his lines find | Never looked at the Papers |

### The lifecycle, step by step

1. **Kept on record.** Each exchange on the external line is written word for word to the Douglas Papers (`exchanges.jsonl`, mode 0600, `douglas-voice` only). This worked.
2. **Kept in the house transcript.** Not, by design: the line is `APART` (`douglas-voice.py`), its turns are the caller's own conversation.
3. **Extracted into memory.** Not, by design: the line is in `NOT_THE_OWNER`, so consolidation skips every line of it, and Douglas's own replies are never evidence anywhere. The docs said so plainly: "nothing ChatGPT says goes into his memory" (lines.md), "Nothing ChatGPT says is written to his memory" (research), "The ChatGPT connector ... ha[s] no memory" (memory README).
4. **Journal.** His journal entries about the line are put in front of him on the external line and no other.
5. **Retrieval from the phone.** The native app's typed turn goes deck-api `/api/douglas/conversation` → `douglas-agent` → the owner runtime (`douglas_private_chat`) → the owner door's `conversation_memory` recall. That reads `memories` and `memories_fts` only. No path from any native line reads the Papers or the journal.
6. **Not the model.** The inference model was asked for what was not in front of it. Changing models would not have changed the answer.

So a rule meant to stop an external AI from writing facts about the owner ("nothing it says becomes the owner's word") was implemented as "nothing that happens on that line becomes part of Douglas's life". His own words and decisions there were lost to him everywhere else.

### A second defect: attribution

The connector had one secret address. Claude, added as a custom connector at the same address, was recorded, prompted and journalled as ChatGPT, and with no conversation id the two could carry on each other's conversation (`CHATGPT_CARRY_ON_S`). That is what the reproduction shows: the Papers record the naming as a ChatGPT exchange whichever AI it was.

### Evidence still to gather on Douglas

The code path above is certain. Which exchanges hold the name, and whether either was answered by Claude, has to be read on Douglas itself:

```
sudo python3 ~/dougmissioncontrol/douglas/continuity-trace.py "Silent Partner"
```

It reads, and changes nothing in, the Papers, the house transcript, saved chats and the memory database (read-only), and says where the words are and where they are not.

## What changed

The smallest change that keeps every boundary:

1. **Episodes.** `douglas-memory` has a new operation on the assistant door, `episodes`. Each exchange from the Papers is kept as one record of his own life:
   - `kind` `summary`, `predicate` `external_exchange`, `object_entity` the participant, `subject_entity` and `source_entity` empty: it is about neither Douglas nor the owner, and nobody's statement of fact.
   - Text: *On 5 December 2026, in a conversation with ChatGPT on its external connector line, ChatGPT said: "…" Douglas answered: "…"* Short enough to be put with a message; the whole exchange is the narrative and his answer the evidence, both owner-only by the existing projection, and both indexed for search.
   - `audience` `owner`, `sensitivity` `unreviewed`: the existing read view hides it from the household, from external lines and from external programs until the owner publishes it through memory review, like any other record.
   - Provenance: line, participant, conversation, time, model and the Papers as the source.
   - One key per exchange (`conversations` table), so handing one in twice keeps it once, and one the owner deleted or purged is never brought back. Secret-looking exchanges are withheld and stay withheld.
   - The reader door, external turns (`external=True`) and the owner door cannot call it.
2. **The live pass.** `douglas-voice`'s Papers loop hands new exchanges in as they are recorded, from a cursor kept in the memory service. Its first run starts from now; it never backfills by itself. It stops while memory is switched off and catches up after.
3. **Backfill.** The owner runs it, once, on purpose: `douglas_papers.py remember` (with `--dry-run` first). It reads the Papers and never changes them.
4. **Per-participant addresses.** `douglas-chatgpt` takes an optional second secret, `CLAUDE_SECRET`. The address a client used decides who it is; `clientInfo` and anything in the message decide nothing. Each participant's conversations, sessions and carry-on are its own. The pipeline names the participant in the line's instructions and in the refusal to note anything down. Old Papers rows with no participant read as ChatGPT, which is what they were recorded as.
5. **What did not change.** No external participant can write a memory, a rule or a fact; the external line still reads only published records; consolidation still skips the line; the journal is unchanged; owner authentication, research-mode restrictions, egress, retention and deletion are as they were. No namespace was merged and no fact was inserted.

`consolidate()`'s check for a deletion in a conversation's time now leaves episodes out, so that deleting an episode does not stop the house's own conversation of that time from being gone through.

## How the change is shown to work

`douglas/test_memory_continuity.py`, with synthetic records and real sockets:

| Requirement | Test |
| --- | --- |
| External conversation → phone recall (Silent Partner) | `test_silent_partner_external_to_native_recall`, with the before and after trace |
| His own words survive extraction | `test_his_own_words_survive_and_are_found_by_any_of_them` |
| Frank, Douglas, Claude and ChatGPT kept apart | `test_frank_douglas_claude_and_chatgpt_are_kept_apart`, `test_a_participant_is_who_the_connector_says_never_who_a_row_claims` |
| Unauthorized access denied | `test_private_until_the_owner_says_otherwise` |
| Native → authorized cross-interface recall | `test_native_memory_reaches_an_authorized_interface_only_when_published` |
| Model independence and restarts | `test_continuity_survives_model_changes_and_restarts` |
| Backfill and dedupe | `test_backfill_is_idempotent_and_does_not_touch_the_papers` |
| Deletion and purge | `test_deleted_and_purged_episodes_are_not_brought_back` |
| Retention and secrets | `test_retention_secrets_and_room` |
| Prompt injection through shared memory | `test_prompt_injection_through_shared_memory` |
| Live pass, line wording, no extraction | `Pipeline` tests |
| Per-participant connector addresses | `Connector` tests |

Before and after, the owner door asked *What is the Silent Partner, and how did it get its name?*:

```
Before: {"recall": [], "memory_search": [], "result": "no_matches"}
After:  {"recall": ["On 11 December 2026, in a conversation with Claude on its external connector line, Claude …"],
         "memory_search": ["… Claude …", "On 5 December 2026, in a conversation with ChatGPT on its external connector line, ChatGPT …"]}
```

## On Douglas: deploy, recover, check

1. Deploy: `sudo ./douglas/update.sh` (installs the memory service, the pipeline, the Papers module and, where it is set up, the connector).
2. Optional, for Claude: add `CLAUDE_SECRET=<24 or more URL-safe characters, not the ChatGPT one>` to `/etc/douglas/chatgpt.env`, `sudo systemctl restart douglas-chatgpt`, and give Claude `https://<funnel host>/<CLAUDE_SECRET>/mcp` in place of the ChatGPT address.
3. See what the backfill would keep: `sudo -u douglas-voice -g douglas-memory-assistant python3 /opt/douglas/douglas_papers.py remember --dry-run`
4. Keep it: the same without `--dry-run`. Running it again keeps nothing twice.
5. Trace again: `sudo python3 ~/dougmissioncontrol/douglas/continuity-trace.py "Silent Partner"` should show the episodes active, owner-only, and in the index.
6. Live check: in a new conversation in the phone app, signed in as the owner, ask *What is the Silent Partner, and how did it get its name?* and give no hint. The household voice and the shared phone page will not find it until the owner publishes the episode, and that is correct.

Historical exchanges that were attributed to ChatGPT but were Claude's stay as recorded: the Papers are never rewritten, and no record is relabelled on a guess. The owner can correct a record in memory review where they know better.
