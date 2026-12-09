# 0013: A converter is handed a copy, in the workshop's fence

## Decision

Old documents are converted by LibreOffice, headless, one document at a
time: to a PDF under `converted/<image>/`, and to text, which takes the
place of the salvaged words in the search index. The file a converter is
given is a copy in a directory made for the job
(`working/convert-<job>/`), with the Finder information beside it, since
libmwaw goes by a file's type and creator.

Where `douglas-work.py` is installed and the kernel has Landlock 6, the
converter is started through that program's `fence`: it can read the
system's programs, write its own directory, and nothing else. It cannot
read a master, the catalogue, or any other recovered file; the test tries.
Without the fence it still gets a copy, a time limit, a size limit, a
session of its own that is killed with it, and no network (the unit has
none), and the job says which of the two it was.

A conversion is kept only if what was read is writing. LibreOffice opens
anything, as text if as nothing else, and makes a PDF of the noise; such a
result is thrown away and the file says a conversion was tried.

## Why

A converter parses a file somebody made thirty years ago with a program
that trusted its own files, on the machine that holds the archive. The
fence already existed for exactly this shape of problem (a program run on
somebody else's input), is tested against escape, and is one command.
Nothing new was built to isolate.

LibreOffice because it is one program for Word, RTF, WordPerfect, and
(through libmwaw) ClarisWorks, MacWrite, WriteNow and Word for the
Macintosh. Pandoc reads none of the old binary formats.

## What was found on the way

- `--outdir` has to come after `--convert-to`. Before it, LibreOffice does
  nothing and says nothing.
- Its shared extensions directory is a link into `/var`, which the fence
  does not open; it is pointed at an empty directory of the job's own
  (`UNO_SHARED_PACKAGES_CACHE`) rather than the fence being widened.
- It keeps a socket in `/tmp`, so a job's directory must not be under
  `/tmp` when fenced (the archive is not).

## Cost

Two starts of LibreOffice a document, about a second each. No Macintosh
word processor's file has been through it yet: that waits for the first
drive, and what LibreOffice cannot read goes to the emulator.
