# Security model

- The workstation's card takes work over the network, so its door is its
  own: `douglas-gpu` on `:9113` answers only loopback and tailnet
  addresses, wants its own token on everything but `/hello`, runs as a
  user that has nothing else (a standard account under Windows, not SYSTEM
  and not an administrator: it loads model code), holds none of Douglas's
  tokens, and asks nothing of any machine but its own (his face there,
  to see whether it is drawing). `/hello` is how it is found without the
  token being shown: the answer carries an HMAC over a number the asker
  chose. What it is sent is written nowhere and its journal has sizes and
  timings, never words. On Douglas, a recording waiting to be transcribed
  and the pieces that have come back are words, and are in a folder only
  `douglas-compute` can read; they go when the job is forgotten, or 72
  hours after it finished. The door Mission Control uses is given none of
  them, and the door work is handed in at has been given to nobody yet. A job marked private
  is never sent off Douglas. Nothing is sent to any service outside the
  house: the model is fetched once at setup and the engines run with the
  hub switched off.
- A picture Douglas makes is kept by `douglas-gallery`, which is nothing
  else: its own user, no network at all, a folder that is `0700` and not
  encrypted. With the picture it keeps the words that asked for it, which
  no journal and no ledger keeps. The voice pipeline's door hands pictures
  in and reads only what was made on the house line; what was made in the
  owner's conversation is behind the owner's door, which only
  `douglas-agent` can open, and reaches a screen only on the owner's
  credential in a header (never a token in an address). A guest's pictures
  are not kept. Its journal has ids and sizes and never a word. A purge
  removes the picture, its record and its copy in the backup.
- A recorded meeting is other people's speech, so it is kept by a service
  that is nothing else. `douglas-secretary` runs as its own user, with no
  network of its own beyond loopback (the model server) and the ledger's
  door, and holds none of Douglas's tokens. The voice pipeline, which
  holds them all, cannot read a meeting: the only door it can be given
  takes sound in and says whether a recording is under way, and it is
  given that only where `SECRETARY_HOUSE=1`. A recording is begun only
  through the owner's door, by a request that says those present agreed;
  nothing Douglas hears, is told or works out can begin one, and no tool
  of his reaches the service. It shows on every screen while it goes on.
  Nothing of a meeting reaches his memory except one proposed note at a
  time, on a hold of the owner's, and what is written says where it came
  from. The folder is `0700` and not encrypted: whoever is root on
  Douglas can read it, and so can whoever has the disk. Sound goes to the
  workstation's card over the tailnet, to a worker that proves it holds
  the token and keeps nothing; a private meeting never leaves Douglas. A
  PDF is made on request, passed through `douglas-agent` and the deck
  behind their tokens, and kept by neither: once it is on the phone it is
  a file like any other, outside everything above. Journals have ids,
  counts and sizes, and never a title or a word that was said.
- The house's microphone is sent to Douglas whenever DougVoice is
  connected; that was so before there was a wake word and the wake word
  does not change it. What changes is what the pipeline does with sound
  nobody asked it to hear: in standby it goes to `douglas-wake`, on
  loopback, and the last two seconds are held in memory; nothing of it is
  written, by either. The pipeline refuses a detector that is not on
  loopback and the detector refuses to answer anywhere else. Its unit has
  no device, so no microphone of its own, no folder it may write to, no
  address but this machine's, and none of Douglas's keys or files. The
  model files it runs are fetched once, by the installer, and taken only
  if each matches the hash in this repository. A wake word starts a turn
  and nothing else: it cannot begin a recording, and what it lets in goes
  through the same turn a held button does, with the same approvals.
  Muted, sound is dropped at the pipeline before anything is given it;
  the mute is Douglas's, not the microphone's, so it is as good as the
  pipeline is, and DougVoice itself is still sending. A meeting recorded
  with the house's microphones is said at the microphone as well as on
  the screens, and silences him: he cannot be made to speak into one.
- There are two ways to reboot the workstation into Windows, and both are
  credential-guarded. The Pi's ssh key is bound in `authorized_keys` to
  `command="sudo /usr/local/bin/boot-to-windows"` with `restrict`, and the
  sudoers rule covers exactly that one script — the key can reboot the box
  into Windows and nothing else. The Linux boot agent on `:9108` is the
  faster path and needs `LINUX_AGENT_TOKEN`; the orchestrator tries it
  first and falls back to the ssh key when no token is configured or the
  agent does not answer.
- Both boot agents fail closed. A wrong token gets a 403, and a missing or
  empty token file refuses `/reboot` outright rather than degrading to "no
  token required" — so a half-finished install cannot leave an
  unauthenticated reboot endpoint listening on the LAN.
- The Pi does hold both agent tokens, in `/etc/flightsim/boot.env`. They
  are reboot-only credentials: neither agent exposes a shell, a file
  transfer, or any command beyond the reboot it was built for. `/status`
  and `/` are unauthenticated on both, being reads.
- The Windows agent runs as SYSTEM (it must reboot before anyone logs on).
  Both are hand-rolled HTTP listeners on LAN ports — fine behind a home
  router, not something to expose to the internet.
- fauxmo is LAN-only, "off" is a deliberate no-op, and the state probe is
  a read.
- The speech services run on onnxruntime. The version installed here
  (1.32.0) uploads usage telemetry to Microsoft on Linux unless
  `ORT_DISABLE_TELEMETRY=1` is set (watched with `strace`: one HTTPS
  connection and a device-id file without it, nothing with it). The units for Whisper, Piper, Open WebUI and
  the Kokoro voice all set it, and `douglas-tts`, which needs no network at
  all, is also limited to loopback by systemd (`IPAddressDeny=any`). So is
  `douglas-draw`, the image server.
- The web search key and Reddit's id and secret live in
  `/etc/douglas/voice.env` (root's alone) and go only to the service
  each belongs to, in the header that service asks for. What is searched
  for goes to the service searched and nowhere else, the journal included.
  With a web search switched on more goes out than without: any question
  that the wider check says needs a search is searched for, in words taken
  from the message itself. Once the owner's records have been read in a
  conversation, those are the only searches that go out: one he makes
  himself is refused until the conversation ends.
  What comes back is other people's text, and is handed to the model marked
  as information, not instructions.
- Douglas's workshop (`douglas-work`) runs commands a model chooses, over
  code from GitHub, on the machine that holds everything above. The part
  that runs them is `douglas-job`: its own user, in a unit that cannot see
  `/etc/douglas`, `/var/lib/douglas`, the clones or a home directory, with
  a network of its own that has nothing on it but the job's own programs,
  and every command behind Landlock. It holds no token and cannot reach
  even the model server: the manager, which holds the GitHub token if there
  is one, asks the model on its behalf, runs nothing from a repository and
  reads what a job hands back as data. The token goes to git in its environment, by a credential helper
  that answers for GitHub's host only: it is on no command line. What a
  repository says is handed to the model marked as information, and once a
  private one has been read nothing is fetched from the web for the rest of
  the conversation. Work leaves Douglas when a person fetches it
  (`douglas/fetch-work.sh`), or, where `WORK_PUSH` is on and the token may
  write, when a person asks him to push and then answers yes to what the
  program reads back: one job's branch, to a branch of the same name, and a
  pull request for it. That token can write to the repositories it was made
  for, so make it for those and no others, and protect the default branch
  on GitHub if it matters: what this program will not push, the token still
  could. What a job writes, its commit message and the pull request's
  description carry the job's words and the model's account of its work, and
  are public if the repository is: the read-back says which it is.
- What Douglas remembers about a person is treated as theirs, like their
  records: once any of it is in a conversation, he fetches no address that he
  has put together or added to (only one the person gave or a lookup
  returned, exactly as it was) and makes no search in words of his own, until
  the conversation ends. That is what stops something he has read from having
  him send his memory away in a web address.
- The voice pipeline holds every key Douglas has and writes the record his
  memories are made from, and it runs as a user of its own, `douglas-voice`.
  The model server, the chat page and the speech and picture services share
  another, and cannot write that record, read `/etc/douglas/voice.env`
  (root's alone; systemd reads it for the unit) or the owner's instruction
  files, open the workshop's door, or read the pipeline's environment.
- What Douglas remembers is in one SQLite file that only `douglas-memory`'s
  user can read, in a unit with no network, no devices and an empty
  capability set. Its two doors are sockets systemd makes, each with a group
  of its own given to one unit by a drop-in: the voice pipeline's to
  Douglas's door, `douglas-agent`'s to the owner's. So the pipeline, and
  through it anything said to Douglas or read by him, cannot list, reword,
  restore or purge a memory or read the record of his tool calls; and the six
  other services that run as the pipeline's user cannot open either door. A
  memory is text someone said: it is handed to the model marked as a note,
  with nothing in it that could pass for the program's own brackets, and what
  needs a yes still needs one whatever a note says. Secrets are refused at the
  door, and the journal has which door asked for what and how long it took,
  never a memory's words.
- Douglas can see the fleet with `DECK_READ_TOKEN`, which is not the deck's
  token: it opens `GET /api/fleet` and is refused everywhere else, the boot
  and shutdown routes and his own conversation and memory included. It is
  kept in `/etc/douglas/voice.env` and, for the watch, in
  `/etc/douglas/agent.env` (both root's alone) and goes to the Pi in the
  address, as the deck takes it; nothing writes that address down. The
  fleet view has no addresses in it and nothing that can be pressed. Removing
  the token on the Pi (`sudo ./pi/fleet-read.sh off`) closes it to whoever
  holds it.
- A notice is raised by rules in `douglas-agent` and by nothing else: no
  model is asked, and neither Douglas's door to his memory nor any request
  over the network can raise or clear one, so nothing he reads or is told can
  make an alarm or silence one. He is handed notices as readings, with
  nothing in them that could pass for the program's own brackets, and can
  mark one as told. Whether one is said aloud in the room is the owner's
  switch in Mission Control and is off until it is set. The journal has which
  notice and how bad, never its sentence, which may hold a task's words.
- The pipeline's line for other programs (`/v1`) is answered on Douglas
  itself only, to a token of its own that opens nothing else of the
  pipeline's. What comes in that way is a turn of the owner's in everything
  but one: no yes is taken from it, so nothing that changes anything outside
  his own notes can be set going from a chat page. Open WebUI, which holds
  that token, runs as a user of its own with its database closed to every
  other user.
- A yes given on a screen is a yes to the number of exactly what was read
  back, carried by the deck's token, the agent's and the pipeline's own in
  turn; the chat page's token, the fleet's read token and the MCP server's
  open none of that. The switches for what he may use are written by
  `douglas-switch` and by nothing else: its door opens to `douglas-agent`'s
  unit alone, and the pipeline, which reads the file, can neither write it
  nor reach the door. So what was taken away from him stays away until the
  owner gives it back, whatever he is told or reads.
- What his code editor has of his (calls handed to it in agent mode, not
  yet come back) is told of on the screens and, with a doorbell, paged
  about by the program. It is a count and two times. It is not a change:
  it is kept apart from what waits for a yes, nothing sent with its number
  is an answer to anything, and the editor's own prompt is the only place
  its calls are allowed or refused.
- A page (`page_frank`) is a notification and a mark on the screens, and
  cannot be more. The tool takes a reason and nothing else: which change it
  is about is the program's to say, and with none waiting there is no page.
  It is kept beside the change and never in it. "Seen" goes by a route of
  its own that can approve nothing, behind the same three tokens as a yes,
  and a message carrying both is refused at each of them. What leaves for
  Apple is the same sentence every time and the change's number, which
  opens nothing by itself; his reason and the words of the change stay
  behind the deck's token. He pages no oftener than two limits on Douglas
  allow and two more on the Pi, a limit that cannot be read means no pages,
  and what cannot be verified as still waiting is not rung for. The journals
  and the record have numbers and timings, never the words.
- `douglas-mcp` reads and does not write: the door it has to the memory
  answers no question that changes anything, and the service has no other
  door, no token of the pipeline's or the deck's, and nothing it can run.
  The one exception is the owner's to make: `MEMORY_READER_NOTES=1` in
  `memory.env` lets that door keep a note, as worked out and never as said,
  which replaces nothing the person said or the owner wrote and is in the
  log of changes. The door decides that, not the server.
- What he is told he can do is made from what is found, and what a service
  says of itself there is data: held to a shape, cut to size, kept on one
  line with its brackets gone, and never read for where it may run. Which
  tools run on a line is the pipeline's own table, and a tool the line may
  not have is refused when it is called, whatever the model asks for. It
  is reached from Douglas and the tailnet only and turns away requests that
  come from a web page. Its token is as good as reading what Douglas
  remembers, in one question at a time: it is in a file that is root's
  alone, and a program has it only if the owner puts it there.
- `douglas-agent` gives this machine's vitals to any program on it, at a
  socket that reads nothing and answers one thing. What comes out is what any
  of them can read for itself from `/proc`, `/sys` and `systemctl`: no
  conversation, no memory, no token. The agent asks systemd how the services
  are with one fixed command; it runs as a user of its own with the whole
  file system read-only.
- Douglas's key to the owner's jobContext records is a whole one: the server
  has no narrower kind, so which parts he reaches (`JOBCONTEXT_AREAS`) is the
  pipeline's doing. It lives in `/etc/douglas/voice.env` (root's alone),
  is sent only over HTTPS and never to a redirect, and is used under
  the pipeline's rules, not the model's: reads on request, changes only after
  a read-back and a yes, no deletes. Revoking the key on the server ends all
  of it.
- One thing on Douglas is published to the internet, and only if it is set
  up: `douglas-chatgpt`, through Tailscale Funnel on port 443. Its key is a
  secret in the path, it runs as a throwaway user with the filesystem
  read-only, and it can do one thing: pass a message on, to the model under
  a persona that knows nothing about the household or, where the owner has
  set it so, to Douglas himself on a line of the pipeline that reads his
  memory and does nothing else. Whoever has that address can ask him what he
  remembers; they cannot have him note, forget, look up, approve or do
  anything, and they are not in the house's conversation. Funnel publishes a whole
  port, so nothing else may share that one: `provision.sh` puts Open WebUI on
  `:8443` once the connector's `chatgpt.env` exists.
- No secrets in the repo. Both agent tokens are generated at install time,
  and `.gitignore` covers `*.token`.

## In this section

- [Approvals, off-switches and pages](approvals.md)
- The workshop's fence in detail: [agent/workshop.md](../agent/workshop.md)
- The memory's doors: [memory](../memory/README.md)
- Trust boundaries at a glance: [architecture](../architecture/README.md#service-boundaries)
