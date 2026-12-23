# 0025: Work is handed to a worker by the program, and the worker says how he stands

## Decision

A machine that does work for Douglas (the first is Old Man Doug, the
DougAcquisitions node, whose research worker is `douglas/shopping/`) is
reached by four rules, and a second worker is to follow the same four.

1. **The worker says who he is and how he stands.** He answers one question
   (`shopping_worker`): which machine, which service and version, what kinds
   of work, whether his search key is set, how many jobs are running and
   waiting, whether he takes more. Douglas's list of what he can do
   ([ADR 0005](0005-capabilities-are-probed.md)) is made from that answer, in
   the program that holds the tool, each minute. Nothing about the worker is
   written into his instructions by hand, and nothing is taken from memory.

2. **A request plainly made is handed over by the program, not left to the
   model.** When the owner asks for research ("find me the cheapest…", "have
   Old Man Doug compare…", "delegate…"), the program asks one question of
   the model, shown the owner's words and nothing else ("which product?"),
   and makes the call itself before he answers. He is handed the result as a
   lookup he made, with a note that says whose work it is. A message about
   the worker or about a job ("did you use him?", "is it done?") is answered
   the same way: the program reads the worker or the job first.

3. **A job is one job.** Each request carries a key made from the
   conversation, the turn and what was asked. The worker keeps the key with
   the job (a unique column) and answers a second request under it with the
   first job, marked `duplicate`. A lost answer is asked for once more under
   the same key. The worker begins a job again, once, if his service was
   restarted under it; Douglas keeps which jobs he handed over in a file of
   his own (id, key, conversation, state; never what it was about) and goes
   on asking after them when his own program is restarted. A request that
   asks for several things about one product (its price, its shipping,
   whether it can be collected, whether it fits) is still one job: the
   things asked go with it as parts from a fixed list, and the worker says
   of each whether he answered it.

4. **What is said about the work is the program's to say.** Under his reply
   the program adds, in its own words, which worker did it and under which
   job id, or why no job could be started. A job that outlasts the turn is
   acknowledged, watched, and told in the conversation it came from when it
   ends. He is told to report prices only with their source address and the
   time the worker retrieved them, to say which shops the worker tried and
   could not read, and to add none of his own; an address he leaves out is
   added under his reply. So is each part of the request that was not
   answered, or only in part, with why: in the program's words, chosen by
   the worker's one word from a fixed list.

Research is all a worker may be asked for. No operation buys, orders, pays
or signs in, on either side, and there is no setting that would add one.

## Why

On 2026-12-20 the owner asked Douglas to have Old Man Doug compare prices.
The worker had been running for three days and the tool for it was in
Douglas's hands. He said "He's not your price-comparison elf" and that he
could not hand work to Old Man Doug or to any other machine. Looked into:

- The worker was absent from his list. The list was made by the pipeline,
  which is not given the tool; the owner's conversation, which is, never
  made a list of its own and after fifteen minutes was told that the one it
  had read at start-up was stale.
- Nothing he was told joined the name "Old Man Doug" to the `shopping` tool.
  Asked who that was, he answered from summaries of old conversations with
  another participant, from before the worker was deployed.
- Whether to call the tool was his. Of four requests that afternoon he
  called it once (refused, correctly, for privacy), asked "want me to
  search?" once, used his own web search once, and refused once. Measured
  before on other tools: left to choose, the model picks the right one six
  to nine times in ten.

So the first three are fixes to grounding and to who acts, not a missing
endpoint. The key and the restart rules were added because a retry or a
restart would otherwise make a second job, or lose one, without anybody
being told.

## What is reused

The worker, its ledger, its transport (Streamable HTTP with a Bearer
credential over the tailnet) and its client are the ones that were there.
The capability list, the rule for what may leave the house
([ADR 0022](0022-what-may-leave-is-the-words.md)), the program-made lookup
(as the web search and the camera look are made), the owner's conversation
store and Mission Control's collector for the laptop are used as they were.
What is new is one tool on the worker, two columns in its ledger, one file
on Douglas, and a list of jobs in what the collector reports.

## Cost

A request the program hands over costs one short model question (about a
second) before the call, and the turn waits up to twelve seconds for the
job before going on without it. A change to the worker's state changes one
line of his instructions, and the model server reads them again from that
line (the same cost as any change to the list).

The program decides on the owner's words with fixed patterns. A request it
does not recognise is still his to make with the tool, as before; a message
it takes for a request when it was not one starts a research job that
nobody wanted, which costs a few public searches and is shown as a job.

## For the next worker

Answer "who are you and how do you stand" yourself. Take a key and keep it
unique. Say which machine did each job in the job. Then, on Douglas: one
entry in the list made from the worker's answer, a pattern for what is
plainly a request, a note for each kind of result, and a row in the ledger.
`douglas/douglas_shopping.py` is the pattern; `douglas/test_delegation.py`
holds it.
