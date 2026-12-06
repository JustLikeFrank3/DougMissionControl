# Secretary synopsis coverage

## Incident

The first physical meeting produced a full timestamped transcript and a 13-page PDF. All six retained notes came from 44:06–45:13. A read-only aggregate query on Douglas located the loss before evidence verification.

| Stored extraction range | Transcript lines | Candidates | Retained |
| --- | ---: | ---: | ---: |
| 0–431 | 432 | 0 | 0 |
| 432–457 | 26 | 7 | 6 |

The old planner allowed up to 40,000 characters per request, using three characters per token and the reported slot context, with a fixed 1,500-token answer. The first request covered 94% of the lines. A parseable JSON object, including an empty object or one with missing arrays, counted as a successful extraction. Even an unreadable part incremented the completed count. The finalizer merged all readable parts in timestamp order and unconditionally marked the result done. Thus the first part supplied nothing to synthesis and raised no coverage warning. Input range ordering and accumulation were correct. Verification had zero early candidates to reject.

The old stream reader discarded usage, finish reason and truncation information. The old ledger cannot establish why the model proposed nothing in the first range, whether the server truncated anything, or whether recency affected the reply. The secretary called the local model directly with its own instructions and transcript. It did not load Douglas’s persona or retrieve conversational memories. A subsequent prose request saw only the retained notes. The existing per-part records and token limit explain the silent loss without attributing it to the model.

## Processing and evidence

1. Read transcript lines in timestamp, span and line order. Assign stable global line numbers and persist a contiguous plan. Close each window at 32 lines, three minutes, or a 3,200-byte input target. A smaller configured input cap applies. Check the local slot budget including instructions, chat framing and reserved output. An unusually long single line remains individually accountable.
2. The existing local model selects the evidence lines for each substantive finding. Each request receives just its window. Voice preemption suspends work. The worker records a response only against its original job generation. Completed windows survive a restart.
3. Validate the stream, response schema, line range and evidence. Findings use the source wording and timestamps. The verifier checks explicit assignment and deadlines, preserves hedges and classifies explicit statements of discovery, uncertainty, decisions, risk and suggested work. A window with no findings needs an explicit empty disposition. Clear substantive cues contradicting that disposition trigger review.
4. Retry an invalid, truncated or suspiciously empty window on smaller ranges. Persist each attempt and its reason. An unresolved range, exhausted model retries or a gap in transcription produces a **partial** synopsis. The owner can read the available notes, export the warning and request another synopsis. Opening a historical report also flags evidence of a missing range or an oversized empty extraction while preserving its stored notes.
5. Consolidate repeated source statements while retaining supporting times. Link an explicit reversal to an earlier decision when the named subject has one unambiguous match. Ambiguous changes stay in chronological order. The executive summary selects current cited statements across the meeting. The complete findings are grouped by applicable category on the meeting page and in the PDF. The full PDF also carries the transcript. Memory suggestions remain behind the existing approval and privacy controls.

The extractive executive summary avoids a second, potentially oversized free-prose request. It favors traceability over paraphrasing. Lexical checks and explicit speech cues cannot establish every implication in an ambiguous conversation. A completed range records a validated extraction or an accounted-for empty disposition. It is not proof that a human reviewer would have selected exactly the same findings.

## Operational evidence

The private meeting ledger stores each half-open line range, state and result. The owner summary exposes counts for expected and successfully processed chunks, candidates, retained and rejected findings, rejection reasons, deduplication and retries. It records transcript duration, the sum of per-window transcript token counts, configured and served model, slot context, reply budget, prompt and completion usage, and planning, inference, verification and assembly times. The tokenizer and streamed server usage supply counts where supported. Estimated counts and conservative byte-based budget checks are explicitly labeled. Failed or interrupted calls can have unavailable completion usage. Operational counters contain no transcript, prompts, replies or meeting titles and follow the meeting’s deletion and retention lifecycle.

## Reproduction and evaluation

The standalone fixture creates 460 synthetic timestamped lines spanning 46 minutes. Its answer key includes three decisions, three assigned actions, nine other substantive findings, an explicit reversal, a repeated MQTT demonstration and closing pleasantries. An adversarial extraction adapter additionally proposes an unsupported budget. The integration test also exercises truncation, a restart during subdivision, historical status, fabricated assignment metadata, and PDF export of a partial result.

| Evaluation | Original at e86a12a | Revised |
| --- | ---: | ---: |
| Scripted oversized-window fault, critical decisions and actions | 1/6 | 6/6 |
| Same fault, other substantive findings | 0/9 | 9/9 |
| Local model, same synthetic transcript, critical decisions and actions | 6/6 | 6/6 |
| Local model, other substantive findings | 9/9 | 9/9 |
| Local model, chunks | 2 | 16/16 verified |
| Local model, elapsed on Douglas | 213.6 s | 216.4 s |

The scripted failure reproduces the incident mechanism deterministically. The original model run recovered the planted content on this synthetic conversation. The real incident’s loss is independently established by its stored aggregate counts. The accepted live run used Douglas’s existing model alias and a 65,536-token slot. It measured 7,313 transcript tokens. The server reported 16,662 total prompt tokens and 889 output tokens for the final windows. All 15 findings carried valid source times. Each category, all three explicit owners and deadlines, the superseded decision, both timestamps for the repeated demonstration, and the 12-page PDF passed their checks. The deterministic verifier rejected the deliberately unsupported budget. No customer content entered the fixture or the model evaluation.

Run the deterministic test and existing secretary suite from the repository root:

```sh
python3 douglas/test_secretary_coverage.py
python3 douglas/test_douglas_secretary.py
```

The optional model evaluation runs on Douglas with the existing local inference configuration. It creates a disposable ledger, synthesizes transcript rows in memory and uses no recording device. Run the same fixture against the original service directory to obtain the baseline.

```sh
python3 douglas/test_secretary_coverage.py --live
python3 douglas/test_secretary_coverage.py --live --baseline --service-dir /path/to/original/douglas
```

## Writing the meeting report

The previous executive view picked one extract from each quarter of the notes. Extraction labels became section headings, allowing fragments and misclassified questions into the PDF. The writer now constructs a separate report after extraction. Each digest uses numbered, verified source lines. A read-only editorial view removes obvious filler, normalizes technical spellings in context and suppresses adjacent verbatim repeats from one speaker. The appendix uses the stored original transcript.

An editor combines related evidence, and a coverage pass looks for consequential omissions. For longer records, independent selection preserves specific mechanisms, tradeoffs and proposed investigations. A separate verifier receives each proposed sentence and its original cited speech. It must affirm the entire claim and return valid source lines. Deterministic checks also constrain identifiers, numbers, commitments, attributions and deadlines. For a substantive meeting, the publication pass reads the eligible original passages in order. It builds a meeting-specific outline and retrieves original passages for the main objective, obstacles, mechanisms, alternatives, proposals, and next questions when applicable. Both opening and late turns are eligible. A separate source check must approve the finished wording. A failed sentence can be narrowed and checked once more. Long records use bounded source windows followed by consolidation of cited takeaways. Local servers supporting JSON schemas enforce bounded topic and citation lists during decoding. The final review preserves the approved core, restores distinct operational mechanisms and checks applicable follow-up questions against original speech. A participant’s spoken question or explicit uncertainty can provide evidence when transcription omitted a question mark. A documented gap in use of a named capability is checked in its original context. Suggested inquiries require a verified factual basis and separate validation of their presuppositions. The final editor groups related facts in reading order. A change in wording must pass both a meaning-preservation check against the approved findings and a fresh grounding check against the original speech. Uncovered facts retain their citations and wording. A final pass checks observations about uptake, upkeep and validation against original speech before grouping them. It links related suggested investigations only after checking their premises and scope. Other questions retain their own citations. The PDF separates supporting times from the prose. Missing or malformed results produce a visible warning. Machine judgments can still overlook evidence or misinterpret ambiguous speech.

The owner summary response retains the extracted items and adds a versioned report with nonempty sections, claims, source line IDs and timestamps. The deck, mobile view and PDF use that report. Older records retain their original presentation. The owner socket accepts `report_only: true` on `summarize` for a completed verified extraction. This reuses the evidence and preserves decisions on memory proposals. Adding `edit_verified: true` starts from the last published inventory when editing an already verified report. Adding `review_publication: true` to an `edit_verified` rerun reuses the completed, source-validated core and applies the same publication checks used for new meetings. A completed reconciliation is reused when auditing the remaining follow-up questions. Synthesis checkpoints live in the meeting's summary row, survive voice interruptions, and disappear with that row on deletion. On publication, the final report replaces the temporary checkpoint.

Operational counts include stage and call latency, input and output token counts, worker process peak RSS in KiB, and end-to-end generation time. RSS includes the Secretary process lifetime. The model server runs in a separate process. For a report-only rerun the generation timer starts with the rerun. Source text and paraphrases stay out of metrics and journals.

Run `python3 douglas/test_douglas_report.py` alongside the extraction, Secretary integration, installer, PDF and deck tests. The public fixtures contain invented meetings. Private meeting evaluation uses the owner's on-host rubric, a pinned transcript fingerprint, and the locally configured model.
