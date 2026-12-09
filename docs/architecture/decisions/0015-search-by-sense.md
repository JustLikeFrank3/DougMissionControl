# 0015: Files are found by their sense with the memory's own model

## Decision

Where `douglas-embed` is installed, `douglas-retro` asks it for a vector of
each recovered file that has words (its name and the beginning of its
text), in the background, and of each question. What the words find and
what the sense finds are put together by reciprocal rank fusion, as
`douglas-memory` does it. A file found only by its sense has to be close
enough (`RETRO_EMBED_MIN`) and says that is how it was found. Vectors are
kept in the catalogue with what made them, and made again when that
changes or the file's text does.

## Why

The model, its service, its socket and the way of asking it exist. "Find
what I wrote about censorship" should find the Fahrenheit 451 essay, which
has no such word in it.

## Cost

Every vector is compared with the question in Python: a few seconds at a
hundred thousand files, which is the point to move them to an index. The
threshold is the memory's default and has not been measured for old
documents with the real model (`douglas/embed-eval.py` is the way).
