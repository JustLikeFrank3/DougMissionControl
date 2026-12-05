# What was changed in Ditto

His face runs from a checkout of `antgroup/ditto-talkinghead` with three
small changes, in two files, made by hand on the workstation under Windows
(`avatar/README.md`, "Setting it up"). They are written down here so that
they are in the repository and not only on that disk, and so that Linux
applies the same ones.

- `ditto-windows.patch`: the changes, as `git diff` gave them on the
  workstation. Written by `avatar/export-ditto-patch.ps1`; not edited by
  hand.
- `ditto-upstream.txt`: where that checkout came from and the commit it is
  on (`c3e47ee`), which is the commit the patch applies to.

What the patch does:

- `core/utils/blend/__init__.py`: upstream compiles `blend.pyx` with
  `pyximport`, which wants a C compiler. The same blend is done in numpy.
- `core/utils/tensorrt_utils.py`: `cuda-python` 13 moved its bindings, so
  the old import is tried and then the new one; and `nvrtc`, which is only
  used to put a name to an error, may be missing.

Nothing in it is Windows' own: neither change names a path, a DLL or the
system. Under Linux the same patch is applied whole, so that both systems
run the same code (`avatar/setup-linux.sh`). The installer takes a Ditto
checkout that differs from that commit by exactly this patch, or by
nothing, and no other.

Checked where this was written, with no card: the patch applies to
upstream at `c3e47ee`, both files still parse, and a checkout it has been
applied to is recognised as having it. That the patched code runs against
the card under Linux is the workstation's to show.

The TensorRT engines are not carried over: they are built for one card
under one driver, and are built again under Linux with
`avatar/bench/ditto_build_trt.py`.
