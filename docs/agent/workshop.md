# The workshop: repositories, jobs and the fence

**Status:** Deployed; pushing enabled, awaiting first real push. See the [status legend](../README.md#status-legend).

**A workshop.** Douglas can clone a repository from GitHub onto his own
machine, answer questions from its code, read its issue tracker, and have a
job done on it: "clone my kettle repo", "how does the boil timer work?",
"trace how a reading gets from the sensor to the screen", "make it stop at
ninety degrees and add a test", "what issues are open?", "fix issue 12",
"address the review comments", "did the checks pass?". It is a service of
its own, `douglas-work`
(`sudo ./douglas/work-setup.sh` on Douglas, which `provision.sh` runs), and
the voice pipeline only asks it things, through a Unix socket that nobody
but the pipeline's user may open.

*What a message asks for is settled before he speaks.* Asked "Can you clone
a repo locally and work on it?", he used to say that he could not, which was
true. With the tool in his hands the old trouble would be the other one:
left to pick a tool from everything he is told, this model picks the right
one six to nine times in ten. So a message that speaks of repositories or of
pushing, or comes while one is in the conversation or a job is under way or
not an hour over, is first put
to a question of its own (`REPO_ASKED`: clone, list, the issues, one issue,
fix an issue, work, more work on a job's branch, status, changes, checks,
a study of the code at length, stop, push, about, a file, find, or none of
these; one line for an answer).
The program then does that, and he is handed what came of it as a call he
made. On 180 messages of every kind, twice each, 358 answers of 360 were
right, in half a second ("Push the meeting to Friday" is none of these, and
neither are "Don't push it yet" and "I have an issue with my knee"). The two
that were not are one message, "Fix the bug where the tone profile comes
back empty", taken for an issue of that name: the workshop finds no such
issue and makes a job of the person's words, which is what was wanted. A
change asked for within the hour after a job ("also add a test for that")
is put to one more question, whether it is more of that job's work or a
change of its own: more of it goes on from that job's branch, where the work
is. A message that points back ("clone it") is
first said again with the one before it, so that it stands alone; "push it"
is the exception, and is asked about as it stands, because it points at a
job's work and not at what was last said. Said again after a question about
the weather it came out as a push of the weather, and he answered that he
did not know what was meant.

*Reading.* A clone is bare: git's objects and no files laid out, so nothing
in it can be run by accident. "What is it?" gets the README in its own words
(badges and markup taken off) and the layout. A question about the code is
searched for as it was said and as code would spell it ("tone profile" is
`tone_profile` and `ToneProfile` too), and the best two matches are shown in
their place, the code that defines a thing first, then the code that uses
it, what is written about it, its tests, and last the changelog. One lookup
a turn, cut to what he can be handed; where it does not answer, he says what
is missing. On a repository of 757 files such a turn takes 9 to 15 seconds,
most of it the model reading what was found.

*Looking into the code at length.* One lookup shows a little, and some
questions want the code followed: "trace how an interview debrief is saved:
start at the MCP tool, follow the calls to storage, cite the file and
function at each hop, and find a test that covers it". Asked that, with one
lookup to go on, he said what the README says, and then, asked how to give
him hands, that somebody should install the repo tool, which was installed.
Such a question is now a job that only reads: the same loop that makes a
change, with the tools that look (list, read, search, run) and none that
write, for up to 60 steps or half an hour, handing back a report and
nothing else. No commit, no branch; whatever its commands leave in its copy
goes with the copy. He says at once that he is looking into it, and the
report comes to the screens when it is done, as his own reading of the code.

What the report cites is checked by the runner before it is handed over,
against the code itself: every file it names has to be in the repository,
every name of a function or a class has to occur in the code somewhere, and
a name said to be at certain lines of a file has to be there. What does not
hold goes back to the worker, twice at most for a file or a name that is
not there and once for a line that is off; where it cannot find what
something is called, it is told to say so and name nothing. The verdict
goes out with the report. The same request, on the real repository: the
first time, before this check, the report had one function in it that is in
no file and one line range that was another function's; with the check, 3
to 10 minutes, 11 to 34 steps, and every one of 30 to 57 citations in the
code, each hop read against the source by hand afterwards. The check is of
what is cited, not of what is said about it: that a function exists at a
line is checked, that it does what the report says is still his reading.

Asked what he can do with a repository, he is handed, with what is cloned,
a list of it in this program's words to answer from, and his instructions
say that the tool is there and is never to be called missing.

*A job.* "Fix", "add", "rename", "write a test": the person's own words
become a job. The manager packs the code up and a second service,
`douglas-job`, unpacks it into a work tree and puts the model to work on it
with seven tools (list, read, search, replace, write, run, done), a step at
a time, for at most 100 steps or an hour. He answers at once that it has
started; when it ends, a line of his appears on the screens saying what
changed, with the counts taken from git and his own account of the work
marked as that. While anyone is talking to him a job stands aside (the
model server is one machine): it drops the answer it was waiting for and
asks again afterwards. "How is it going?", "what did you change?" and "stop
that" work at any time. One job at a time.

*A job that points back.* "Then create a new branch off main and execute
those improvements." Those words used to go to the workshop as they stood,
and a worker handed that sentence and a repository made up what it meant
(see [docs/WORKSHOP-CONTEXT-RCA.md](../evaluation/workshop-context-rca.md): job
875c0c1f). The worker is a conversation of its own and knows nothing of
this one; he does. So a job whose words point back ("those improvements",
"what you suggested", "go ahead with all of them", "what we discussed") is
written out by him before it starts. One question settles whether the
words stand by themselves ("Apply this fix: make greet return Hi" does, and
is the job as before). If they do not, he is shown the conversation as he
had it (what the person said, what he answered, what he looked up in the
repository) and the last look's report as the workshop has it on record
(`findings`; not older than `WORK_ADVICE_S`, two days), and writes the job
for someone who was not there: each change by number, with what will be
true when it is done. That goes to the workshop with the person's words,
whole (they used to be cut at 600 characters), and the job as it was handed
over appears on the person's screens as it starts, in the program's own
line. "Stop" stops it.

Two things are kept out. A turn in which the owner's records were read is
no part of what he writes a job from: a job's words end up in a commit and
a pull request. And in a repository that is not the owner's own
(`WORK_OWNER`), the workshop does not start such a job: it reads it back,
requirement by requirement, and starts on a yes to exactly that list, given
where a yes counts. Where he cannot tell which changes are meant he says
what he needs to know, no job starts, and he asks. What the person said
before goes with a job only from the turns that were about the repository.

*A branch by a name.* Every job has always gone on a new branch made from
the branch work goes to (`main`, or `WORK_BASE`), named from the job's first
words. "On a branch called tone-fix" now names it: `douglas/tone-fix`. The
`douglas/` in front stays, because it is what marks a branch as a job's own
and the only kind that is ever pushed; a name that is taken is refused, with
the way to go on with that job's work instead.

*What a job is handed, and what it says became of it.* The worker's first
message now says where the work goes (the repository, the branch and commit
it stands on, the branch its one commit lands on, that it makes and pushes
no branch of its own and that the owner reads the change first), what the
job points back at and where that was taken from, and the requirements by
number, each with its "Done when". When it calls `done` it says of each
requirement whether it is done, outstanding or blocked. One it says nothing
of sends it back once to say; one it calls outstanding, with steps left,
sends it back once to do it. The second look is shown the requirements and
what the worker said of each. The manager keeps all of it with the job:
which requirements are done is the worker's word and is marked as that, one
it said nothing of is outstanding, and so is one called done by a job that
handed over no change. A job with a requirement left is not said to have
finished: its record is `partial` or `unmet`, the line on the screens says
"has ended, and not all of what was asked for is done" and names what is
left, the pull request says so, and what he keeps of it in
memory says part was done. "Do the rest" starts a job that goes on from
that branch with the requirements that were left.

"How is it going?" and "what became of it?" answer with all of that, and
so do the owner's screens: the job line in Mission Control and on the phone
counts the requirements (`1 OF 3 DONE · 1 OUTSTANDING · 1 BLOCKED`), and a
tap opens what the job was asked, what was handed over with it, each
requirement with its state and the worker's note, the files, the runner's
checks and the commands run after the last change with how each ended, and
the worker's own account, marked as unchecked.

*What a job is held to.* Before its first step the worker is handed what the
repository says to whoever works on it: `AGENTS.md`, `CLAUDE.md`,
`.github/copilot-instructions.md` or `CONTRIBUTING.md`, the first of them it
has, as it stands on the branch the job starts from. When the worker says it
is done, the runner looks for itself, behind the same fence as any command:
every file that was changed has to parse (Python, JSON, shell; one that did
not parse before the job is not held against it), and a failure sends the
worker back to it, twice at most. Then the change is read over. The model is
asked once more, with no tools and nothing in front of it but the job, the
repository's notes, the worker's account and the diff, what is wrong with
the change; an answer other than OK goes back to the worker as somebody's
reading of it, to act on where it is right, and the second time the worker
says done the job is over. What was run on the result (the runner's checks,
the commands the worker ran after its last change and how each ended, what
the second look came to) is the runner's own record, and is told beside the
worker's account, which stays marked as unchecked. A long job makes room in
its conversation by cutting the oldest lookups down to a note of what they
were.

*An issue.* "What issues are open?" and "what does issue 37 say?" are read
from the repository's tracker on GitHub and handed to him as something read:
information, and no instruction. "Fix issue 37", or "fix the tenant leakage
issue" (words of the title will do), starts a job whose task is the issue as
GitHub has it: its title, its text, what its owner said on it, and what the
person said in asking. What a reader of the page would not see is taken out
first: comments hidden in the markup, characters that do not show. Whose
words they are is the whole question. The owner's own issue is the owner's
asking, and the job starts. Anybody else's is somebody else's text, and on
a public repository anybody may open an issue: no job starts, the program
reads back whose it is, and only a yes starts one, on the issue as it stood
when it was read back. Comments by anyone but the owner and the issue's
author are left out, and counted. The branch is named for the issue, and so
is the pull request, which says `Fixes #37` where it goes into the default
branch and says that merging it closes nothing where it goes anywhere else.

*More work, from what is said on the pull request.* "Address the review
comments", "fix the failing checks", "also add a test for that": a job that
goes on from the branch an earlier job left and adds commits to it. What is
written on the pull request is handed to it when the person points there
("the review comments", "what I said on the PR"), and what GitHub's checks
printed when they speak of checks that failed; "also add a test" is the
person's own words and nothing more. Of what is written there since the
last time, the owner's own comments go to the job as they stand: on a line,
with the line; on the whole of it; in the conversation. The rest is
somebody else's text, and waits for a yes like a stranger's issue: the
comment that an answer of the owner's was to, what a reviewer or a bot
wrote where the owner wrote nothing, and what a failed check printed (its
own words, its annotations, the end of its log where the token may read
that). The read-back says whose it is and how much. Where the owner has added to the branch on
GitHub (a suggestion taken), the job goes on from that; where the two have
gone different ways, or the pull request is closed or merged, no job
starts. The new commits are pushed like any others, on a yes, to the same
branch, and the pull request that is open has them: a second is not opened.
"Did the checks pass?" is answered from GitHub's check runs for the commit
it has.

*Any pull request, read with gh.* "Read PR 6", "which pull requests are
there?": the manager runs `gh`, GitHub's own command line, on the
repository, and he answers from what it prints. Any pull request of a
repository cloned here, open or merged, a job's or not; and he may run gh
himself for the rest of what it reads (`pr list`, `view`, `diff`, `checks`,
`status`; `issue list`, `view`, `status`; `run list`, `view`; `release
list`, `view`). The manager says which repository, and what gh prints is
handed over as somebody's text. `work-setup.sh` installs it (`apt install
gh`); it uses the token in `work.env`, which for a private repository needs
"Pull requests: Read-only" at least. A job still has no gh and no network.

*Running out of room.* "Room" here is the model's memory of one
conversation, not the disk: llama-server is started with `-c 32768
--parallel 2`, which is 16,384 tokens for each of two conversations, and a
job that reads file after file fills that in a few minutes on a large
repository. A job now sizes itself to what the model holds: each answer of
a tool is cut to a tenth of it and said to be cut, fewer of the last answers
are kept whole, and older ones are cut down sooner. One that is still cut
short (out of room, of time, of steps) is asked once more, with no tools,
for what it had found or done by then, and that is its report, marked as cut
short: a look no longer ends with "I have no report to give". Why it
stopped says which it was, and that room means the model's memory. More
room is a setting: a larger `-c` in `/etc/douglas/llama.env`, as far as the
machine's memory allows, and `sudo systemctl restart llama-server`.

*Running out of time.* A job that only reads had half an hour, whatever
`WORK_SECONDS` said. On a large repository a step takes about a minute, so
a look was ended with most of its sixty steps unused (job f307f1d4: 34
steps in 2,292 seconds). It has an hour now, and the time is a setting of
its own: `WORK_LOOK_SECONDS` in `work.env`, beside `WORK_LOOK_STEPS`.

*A gh that is too old.* Ubuntu 24.04's own gh (2.45) cannot print a pull
request or an issue any more: it asks GitHub for a field that GitHub has
taken away, and `gh pr view` answers "GraphQL: Projects (classic) is being
deprecated ..." and nothing else. That reads like a notice and is a failure.
So `work-setup.sh` now installs gh from GitHub's own package source
(`cli.github.com`) wherever the one installed is missing or older than its
floor, and says which version it left. And where an old one is all there
is, the manager asks it for the pull request field by field, which that gh
can still answer, and sets it out in plain lines, comments and reviews
included when they are asked for; if that fails too, he is told that it is
a failure and what puts it right.

*Writing to GitHub with gh, on a yes.* "Merge PR 6", "close issue 3",
"comment on PR 6 that it looks good": `pr merge`, `close`, `reopen`,
`comment`, `review`, `ready`; `issue create`, `comment`, `close`, `reopen`;
`run rerun`. Only with `WORK_PUSH=1` and a token that may write, and never
at once: the command is read back as it would be run, with the repository
and whether it is public, and that is the whole of the turn's reply. Only
if the next message is a plain yes, from the same device and within three
minutes, is it run, by the program: that command, on that repository. A
merge with no way named is a merge commit. `--admin`, a body from a file
and another repository are not passed on. The token then needs "Pull
requests: Read and write", and "Issues" and "Actions" likewise for issues
and for running a check again.

*Where the work goes.* Onto a branch of its own, `douglas/<a few
words>-<id>`, in his clone, committed under the name Douglas, and there it
stays. `douglas/fetch-work.sh`, run in a checkout on another machine, brings
the newest job's branch (or a named one) over ssh as a git bundle, into a
branch of the same name, unmerged, for a person to read and do with as they
like. That needs nothing of GitHub's on Douglas, and is all there is unless
pushing is switched on.

*Pushing, on a yes.* With `WORK_PUSH=1` and a token that may write, "push
it" or "open a pull request for that" gets a job's branch onto GitHub. Not
at once: the program reads back what would go (which branch, to which
repository and whether that one is public, how many commits, which files),
and that is the whole of the turn's reply, word for word, with the model not
asked. Only if the next message is a plain yes, from the same device and
within three minutes, is it pushed, by the program: that job's branch, as it
stood when it was read back, to a branch of the same name, never forced,
and then a pull request against the branch the repository's work goes to,
whose description says whose work it is, what was run on it, and marks his
account of it as his own. That branch is the default one unless `WORK_BASE`
names another for the repository (one whose rule is "branch, pull request,
qa, main" wants `owner/name=qa`): the code is then read from that branch,
jobs start from it, and work made from any other is not offered. Anything
else for
an answer and nothing is pushed. No other branch can be pushed, the default
one least of all; a push he thinks of himself, after reading a page or a
repository, is refused before it is offered. The token should be a
fine-grained one, limited to the repositories he may push to, with
"Contents" and "Pull requests" set to read and write and nothing else: it is
the manager's, in `work.env`, and the part that runs a job's commands never
sees it.

*The fence.* A job runs commands the model chooses, over code somebody else
may have written, on the machine that holds the owner's keys, chat log and
pictures. So the part that runs them holds nothing:

- `douglas-work`, the manager, has the network and, if given one, the GitHub
  token. It runs nothing a repository brings: git, on bare clones, with
  hooks off. What comes back from a job it reads as data: a report that is a
  link is not followed, and a result is taken only if it is a git bundle of
  the job's own branch, built on the code that was handed over. A job is
  what the manager wrote down for itself when it started one: a directory
  that turns up among the shared ones is no job. It is also the only way a
  job has to the model: what the runner would ask, it writes down, and the
  manager asks, with the list of tools its own and the conversation rebuilt
  from its parts, words only (a model that sees would go and fetch a
  picture's address). A job's time is the manager's to keep as well: past
  it the job is told to stop, and one that does not is ended.
- `douglas-job`, the runner, is another user in a unit with nothing of the
  owner's in it: an empty `/var`, `/run`, `/srv` and `/opt` but for its own
  work trees and the one directory the two share, `/etc/douglas` and the
  home directories shut, the system read-only, and a network of its own with
  nothing on it. There is a loopback that only the job's own programs are
  on, so a test can start a server and talk to it; there is no other
  machine, and nothing of this one, the model server included. It has no
  home, its Python reads nothing from one (`-I`), its shared memory is its
  own, and its work trees are in a private `/var/tmp` that systemd removes
  each time the unit ends.
- Every command a job runs is started through Landlock
  (`douglas-work.py fence`): it may write the work tree, a home and a
  temporary directory of the job's own, and not the directory those are in,
  so the tree cannot be moved aside and a link put in its place. No signal
  to anything outside, and, wherever the network is not the job's own, no
  TCP at all. A command cannot take that off, nor can what it starts.
- The file tools the model is given go by a handle on the work tree taken
  before any command has run, and open every path under it with
  `openat2(RESOLVE_BENEATH)`: a link planted in the tree leads nowhere
  outside it.
- One job a run. When it is over the runner exits and systemd, ending the
  unit, kills whatever a command left running, at once.
- A job is started, a repository cloned and a push offered only when the
  person asks for it in their own message and this program has seen that. A
  call he thinks up himself is refused: what he has just read on a web page
  or in a repository may be telling him to.

Tried from inside the unit on Douglas, as its user: the settings, the chat
log, the pictures, the clones, the journal and the home directories could
not be read, and nothing connected: not the model server, not this
machine's other services, not the home network, not the internet. A server
started inside a job could be reached from inside it and from nowhere else.
The kernel has to be able to do this (Landlock 6, Linux 6.12): on one that
cannot, or in a unit that did not get a network of its own, the runner runs
no job. (It can be told to run on a shared network all the same, for trying
it out, with Landlock refusing TCP to a job's commands. That is not a fence
to rely on: an MPTCP socket gets past Landlock's rule.)

An independent review of all this, done after it was built, found a way
past the inner fence, which the tests now hold shut: a command could move
the work tree aside and put a link in its place, and the file tools, which
opened the tree by name, would then have written wherever the link led,
into the runner's own home, where Python would have run it at the next
start. It could not have reached the owner's files or the network from
there, but it would have stayed. The tree is opened once now, the
directory it is in is not a command's to write, and the runner has no
home.

The part that reads issues and pull requests was read by somebody else in
the same way, and what was found there is closed too. The worst of it: the
owner's answer to a comment was handed to a job with the comment it
answered, whoever had written that one, so a stranger's comment rode in on
the owner's "ok", and could be edited afterwards. Somebody else's text is
now one thing wherever it comes from: an issue the owner did not open, a
comment the owner answered, comments where the owner wrote none, what a
failed check printed. A job is given none of it until the owner has been
told whose it is and has said yes, and the yes is to that text to the
letter: a mark of it goes back with the yes, and a word changed since is
another text. A comment changed after the owner answered it is left out
altogether. Every author is named in the read-back, or no yes is asked for.
What goes into a pull request or a commit from an issue's title or the
worker's own account is set down as text: a number in it refers to nothing,
a name calls nobody, `closes` closes nothing. A push names the commit that
was read back, not the branch. The runner's checks and the second look count
a job's changes from the code it was given, so a worker that commits its own
work is checked all the same, and they see the whole of a long diff, which
they did not: a command's output is cut to its ends, and git's was a
command's. And a job hands over one commit, made by the runner under the one
name: commits the worker makes by itself are folded into it, so that no
message of its own wording and no author of its own naming goes to GitHub,
and the manager takes no other kind. 38 of these safeguards, each broken on
purpose, were caught by the tests, and ten more for the job that only reads
and the check of what its report cites.

*What it cannot do.* Nothing can be installed in a job: there is no network
to fetch it with. How much disk a job may take is watched, every ten
seconds while a command runs, not walled off: a job that goes over is
stopped and what it made thrown away, a little after the fact. A job runs the tests that run with what the machine has
(Python's own `unittest` does, and so does a test that starts a server on
the machine and talks to it; a suite that needs pytest or a project's
dependencies does not), and says so when it could not check its work. The
worker is the same model that talks, on a small loop of tools. It changed a
default and wrote a module with nine passing tests in one to two minutes
each, and it fixed a real bug in this repository's `deck_api.py` (a refused
POST leaving its body on the connection) in nine minutes and 25 steps, the
suite's 51 checks passing when run elsewhere: the same job, on the same
model, that took Codex CLI nine minutes. Given as issues, two bugs that were
once in the owner's own repository of 757 files (each put back by starting
from the commit before its fix, and scored with the tests that came with the
real fix, which fail on the unfixed code): a hostname check that took
look-alike domains for the real one (4 minutes, 23 steps), and a parser that
merged C# with C++ and missed skills written in parentheses (12 minutes, 30
steps). Both fixes pass every test in their files, 106 and 85, and each is
in substance the change that was made at the time. The tests he wrote for
them are another matter: the first's ten cases pass, and one of the second's
two fails, wrong about what the function wants around its input. He had no
way to find that out, with no pytest on the machine: a job writes tests it
cannot run. Nothing larger than a bug of that size has been tried, and the
issues open in that repository are all larger. Private
repositories need the token, which only the owner can create; what is
cloned with it is treated as the owner's own, like their records: once he
has read such code in a conversation he fetches nothing from the web, and
makes no search of his own, until it ends. The token has met GitHub: it
signs in, the tracker, the review comments and the check runs of a real
repository are read with it, and a dry run of a push was accepted. No push
and no pull request has been made with it yet: those were built to GitHub's
documentation and tried against a stand-in, and the first real one is the
owner's to ask for. The log of a failed check needs "Actions: Read" on the
token, which the one in use does not have; without it a job is given the
check's own summary and annotations. Issues of a private repository need
"Issues: Read". Whose a comment is goes by the account GitHub names for it:
what another program posts with the owner's own account, or an issue of the
owner's that a collaborator has edited, is taken for the owner's.
