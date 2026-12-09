# 0005: What Retro Lab can do is probed, never written down

## Decision

`capabilities` is computed when asked. Each capability is one of:

- `ready`: it works here, now.
- `no_software`: the program it needs is not installed, and which package
  brings it.
- `no_hardware`: nothing is connected that it could work with.
- `no_permission`: the service may not read what it would need to.
- `not_built`: Retro Lab does not have this part yet, and which milestone
  brings it. With it: which of the programs it will use are already on
  the machine.

Douglas's system prompt says only that the tool exists and that this
report is what he knows of it.

## Why

The brief asks that he tell apart a limit of the model, a missing tool,
missing hardware, a missing dependency, a permission and a pending yes,
and never say the machine cannot do something because his tools do not
expose it. Those are the states above, said by the program that knows.
A description written into a prompt goes stale the day a package is
installed.

## Cost

A handful of `which` lookups and one `lsblk` a question.
