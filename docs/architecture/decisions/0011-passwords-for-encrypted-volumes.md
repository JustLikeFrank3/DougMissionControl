# 0011: A password is given on the owner's screens, used once, kept nowhere

## Decision

Opening a volume FileVault has locked is built for FileVault 2 (Core
Storage, through libfvde) and FileVault on APFS (through libfsapfs): see
ADR 0021. The first FileVault's sparse bundles, LUKS and BitLocker are
identified and not opened. For every one of them:

- The password or recovery key is entered on the owner's screens and
  travels to the owner's door of `douglas-retro`. It is never an argument
  of Douglas's tool: he can say that a volume is encrypted and that
  unlocking it is done in Mission Control, and no more.
- It is held in the memory of the one job that needs it (`Lab.secrets`,
  taken out as the job starts) and handed to the helper down its standard
  input, never on a command line and never in the environment of anything
  else. The owner's screens send it as the `unlock` change, which the
  relays refuse as a question: a question travels in an address. It is in no row of the catalogue, no job's
  arguments, no log, no notice, and no relay's journal: the relays pass the
  field through and are tested for not writing it down, as the upload's
  pieces are.
- A job that fails for a wrong password says so and keeps nothing; trying
  again means entering it again.
- What is recovered from an encrypted volume is written to `recovered/`
  like anything else: the archive is the owner's own disk, and its
  protection is the machine's.

## Why

"Keep credentials out of logs, conversational memory and application
metadata." The surest way to keep a password out of Douglas's memory is
for it never to pass through a conversation.

## Cost

A long recovery interrupted by a restart needs the password again.
