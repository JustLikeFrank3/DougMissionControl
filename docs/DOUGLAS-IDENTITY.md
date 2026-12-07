# Identity, memory and the external conversation display

Douglas has a short, stable description of himself in the conversation runtime. The owner, household and external paths use it, including the compact pass that answers from retrieved evidence. The speaker and the authorized audience are separate inputs.

| Information | Who can use it | Who can disclose it |
| --- | --- | --- |
| Foundational identity | Every conversation | Every conversation |
| Reviewed release biography | Every conversation through the scoped ledger | Readers of the approved wording |
| Private facts about Douglas or other people | Authenticated owner | Authenticated owner destination |
| Published household records | Authorized household setting | Its participating audience |
| Individual preferences published to a member | The enrolled member and the owner | Their authorized destinations |
| Connector dialogue | That connector session and the authorized observer | The participant and the unlocked owner display |

Run `douglas-memory.py backup FILE` under the memory service account before provisioning. Run `douglas-memory.py install-identity` once against the configured database. Use the optional `--robot-avatar` and `--signature-voice` flags only when the selected renderer and voice preset have been verified for that installation. This transaction indexes four reviewed release facts in the existing ledger. Each has a subject, evidence, confidence and a source. The release marker survives correction and deletion. Source selection is deliberate. An existing private record about Douglas cannot be published by installing the release. These are historical release facts. They do not attest that the voice or avatar is running now.

Inventory counts describe the caller's visible records. Search results report their scope. The restricted connector has read access to approved wording and has no owner credential. The database projection protects private conversation identifiers, provenance, use counts and speaker metadata. The reviewed source title for a release fact can accompany that fact. Corrections to published content return to owner review.

The conversation display observes the existing transcript through an authenticated server-sent event stream. An incoming ChatGPT message and its completed reply appear separately. The model endpoint delivers a whole verified answer. The observer receives the same answer when it is ready. Each event has a timestamp and replay ID. Reconnect resumes within the retained transcript tail. Observation carries no permission to send or to resume a connector session. A PIN lock closes the observer, and household status and pagination exclude connector lines. The native phone's request state is independent of observation.

For rollback, retain the pre-release code and database backup. Restore the prior service files together. To withdraw the release biography while keeping subsequent user writes, run `douglas-memory.py withdraw-identity` before restoring the prior service files. It marks untouched release facts deleted in a transaction. Owner corrections and later writes survive. The installation marker prevents reseeding. Replacing a live database with an older snapshot would discard later activity and requires a separate recovery decision.
