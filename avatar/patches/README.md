# What was changed in Ditto

His face runs from a checkout of `antgroup/ditto-talkinghead` with a few
changes made by hand on the workstation, under Windows (`avatar/README.md`,
"Setting it up"). Until they are written down here they exist on that disk
and nowhere else.

`avatar/export-ditto-patch.ps1`, run on the workstation, writes two files
into this folder:

- `ditto-windows.patch`: the changes, as `git diff` gives them;
- `ditto-upstream.txt`: where the checkout came from and which commit it is
  on.

Neither is here yet: the script has not been run. Setting the face up under
Linux (a piece of work of its own, `docs/SECRETARY-WAKE-PLAN.md`) starts from
them. The TensorRT engines are not carried over: they are built for one card
under one driver, and are built again under Linux with
`avatar/bench/ditto_build_trt.py`.
