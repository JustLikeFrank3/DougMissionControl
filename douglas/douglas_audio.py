#!/usr/bin/env python3
"""douglas_audio.py - who has the house's microphone, and what may be done
while they have it.

Loaded from beside douglas-voice.py, as douglas_capabilities.py is. There
is no I/O in it: no socket, no file, and no clock of its own (the time is
handed in). It is the table in docs/voice/secretary-wake-plan.md, the rules for
a wake word, the ring that is all that standby keeps, and where an
utterance ends, so that each can be tried without a microphone.

The pipeline's `state` (idle, listening, thinking, speaking) is not changed
by any of this. A mode is worked out from it, from whether the microphone
is muted, and from what douglas-secretary says of a recording:

    muted             nobody has the microphone, and what arrives is dropped
    standby           the wake word's detector has it, where one is switched
                      on; with none, this is the idle there always was
    listening         a turn has it
    thinking          nobody
    speaking          nobody; a wake word is counted and not acted on
    recording         a meeting has it (or a phone has its own)
    recording_paused  nobody

Those seven exclude one another. A meeting comes first: while one is being
recorded he neither listens nor speaks in the house, whatever else is so.
"""

from __future__ import annotations

import collections

MODES = ("muted", "standby", "listening", "thinking", "speaking", "recording", "recording_paused")

# What douglas-secretary's small file is trusted for: it is rewritten every
# five seconds, so one older than this is a service that has stopped, and a
# recording nobody is keeping is not one to be silent for.
FRESH_S = 20.0


def recording_of(told, now: float, fresh_s: float = FRESH_S) -> dict | None:
    """The recording under way, from what douglas-secretary last said, or
    None: none, or nothing said lately, or nothing that can be read as it."""
    if not isinstance(told, dict) or told.get("recording") is not True:
        return None
    try:
        ts = float(told.get("ts"))
    except (TypeError, ValueError):
        return None
    if not -5.0 <= now - ts <= fresh_s:
        return None
    state = told.get("state") if told.get("state") in ("recording", "paused") else "recording"
    scope = told.get("scope") if told.get("scope") in ("phone", "house") else "phone"
    out = {"state": state, "scope": scope, "id": str(told.get("id") or "")[:40]}
    for k in ("elapsed_s", "started"):
        if isinstance(told.get(k), (int, float)) and not isinstance(told.get(k), bool):
            out[k] = told[k]
    if isinstance(told.get("next"), int) and not isinstance(told.get("next"), bool):
        out["next"] = told["next"]
    return out


def mode(state: str, muted: bool = False, recording: dict | None = None) -> str:
    """Which of the seven it is."""
    if recording:
        return "recording_paused" if recording.get("state") == "paused" else "recording"
    if state in ("listening", "thinking", "speaking"):
        return state
    return "muted" if muted else "standby"


def holder(mode_: str, wake: bool = False, scope: str = "") -> str:
    """Who has the house's microphone: "turn", "session", "wake" or nobody
    (""). A meeting recorded by a phone has the phone's, not the house's."""
    if mode_ == "listening":
        return "turn"
    if mode_ == "recording":
        return "session" if scope == "house" else ""
    if mode_ == "standby":
        return "wake" if wake else ""
    return ""


def ptt_refused(mode_: str, action: str = "start") -> str:
    """Why push-to-talk may not begin, or "". Letting go and cancelling are
    never refused: a touch takes away. (That he is still thinking is the
    pipeline's own refusal, as it always was.)"""
    if action != "start":
        return ""
    if mode_ in ("recording", "recording_paused"):
        return "a meeting is being recorded"
    if mode_ == "muted":
        return "the microphone is muted"
    return ""


def heard_refused(mode_: str) -> str:
    """Why a turn spoken into a phone may not begin, or "". The phone's
    microphone is its own, so muting the house's does not stop it."""
    return "a meeting is being recorded" if mode_ in ("recording", "recording_paused") else ""


def may_voice(mode_: str) -> bool:
    """May he be heard in the house? Not while a meeting is being recorded:
    what he has to say then is on the screens, in words."""
    return mode_ not in ("recording", "recording_paused")


def may_record(state: str, fresh: bool = True) -> str:
    """Why a recording may not begin now, or "". Somebody who is being
    listened to is not cut off by one; anything else it silences."""
    return "Douglas is listening to someone: try again in a moment" if fresh and state == "listening" else ""


class Wake:
    """What is done with a wake word that was heard. Every one is counted,
    under what became of it; nothing else about it is kept."""

    REASONS = ("accepted", "off", "muted", "recording", "busy", "speaking", "cooldown", "outvoiced")

    def __init__(self, cooldown_s: float = 1.5, tail_s: float = 1.5) -> None:
        self.cooldown_s, self.tail_s = cooldown_s, tail_s
        self.rested = -1e9          # when a listen that a wake word began last ended
        self.spoke = -1e9           # when he was last heard in the house
        self.counts = {k: 0 for k in ("heard",) + self.REASONS}

    def verdict(self, mode_: str, now: float, on: bool = True) -> str:
        """ "accepted", or why not. """
        if not on:
            why = "off"
        elif mode_ == "muted":
            why = "muted"
        elif mode_ in ("recording", "recording_paused"):
            why = "recording"
        elif mode_ in ("listening", "thinking"):
            why = "busy"
        elif mode_ == "speaking" or now - self.spoke < self.tail_s:
            why = "speaking"            # his own voice, or the end of it in the room
        elif now - self.rested < self.cooldown_s:
            why = "cooldown"
        else:
            why = "accepted"
        self.counts["heard"] += 1
        self.counts[why] += 1
        return why

    def spoken(self, now: float) -> None:
        self.spoke = now

    def over(self, now: float) -> None:
        """A listen that a wake word began has ended, whatever came of it."""
        self.rested = now

    def lost(self, n: int = 1) -> None:
        """Detections of the same words by microphones that were not the
        nearest: counted, and told nothing."""
        self.counts["heard"] += n
        self.counts["outvoiced"] += n


class Arbiter:
    """One wake word heard by several microphones is one wake word. Those
    inside `window_s` of the first are together, and the one that heard it
    loudest answers. With every known microphone heard from there is nothing
    to wait for, so with one there is no wait at all."""

    def __init__(self, window_s: float = 0.5, known: int = 1) -> None:
        self.window_s, self.known = window_s, max(1, known)
        self.opened = 0.0
        self.offers: dict[str, tuple[float, float]] = {}

    def offer(self, who: str, at: float, level: float) -> None:
        """`who` heard it at `at`, this loud (dBFS of what led up to it)."""
        if self.offers and at - self.opened > self.window_s:
            return                              # of another utterance: the first is settled first
        if not self.offers:
            self.opened = at
        if who not in self.offers or level > self.offers[who][1]:
            self.offers[who] = (at, level)

    def due(self, now: float) -> tuple[str, list[str]] | None:
        """(the one that answers, the others), once it can be said."""
        if not self.offers:
            return None
        if len(self.offers) < self.known and now - self.opened < self.window_s:
            return None
        # The loudest; between equals, the first to hear it.
        best = min(self.offers, key=lambda w: (-self.offers[w][1], self.offers[w][0], w))
        rest = sorted(w for w in self.offers if w != best)
        self.offers = {}
        return best, rest


class Ring:
    """The last few seconds of what a microphone sent: in memory, written
    over as more arrives, and nowhere else. It is what leads up to a wake
    word, so that the turn it begins has its first words."""

    def __init__(self, seconds: float = 2.0) -> None:
        self.seconds = seconds
        self.fmt = (16000, 2, 1)
        self._chunks: collections.deque[bytes] = collections.deque()
        self._size = 0

    def _limit(self) -> int:
        rate, width, channels = self.fmt
        return int(self.seconds * rate) * width * channels

    def add(self, pcm: bytes, fmt: tuple[int, int, int]) -> None:
        if tuple(fmt) != self.fmt:              # another kind of sound: what is held is not of it
            self.clear()
            self.fmt = tuple(fmt)
        if not pcm:
            return
        self._chunks.append(bytes(pcm))
        self._size += len(pcm)
        limit = self._limit()
        while self._chunks and self._size - len(self._chunks[0]) >= limit:
            self._size -= len(self._chunks.popleft())

    def held(self) -> float:
        rate, width, channels = self.fmt
        return min(self._size, self._limit()) / (rate * width * channels)

    def take(self) -> bytes:
        """What is held, oldest first, and it is held no longer."""
        rate, width, channels = self.fmt
        data = b"".join(self._chunks)
        self.clear()
        over = len(data) - self._limit()
        if over > 0:
            data = data[over + (-over) % (width * channels):]
        return data[:len(data) - len(data) % (width * channels)]

    def clear(self) -> None:
        self._chunks.clear()
        self._size = 0


class Level:
    """Is this speech? By how loud it is and nothing else: louder, by a
    margin, than the room has lately been. It is what there is without a
    model that knows a voice from a door; a detector that says when a voice
    starts and stops is believed instead where there is one."""

    def __init__(self, margin_db: float = 10.0, least_db: float = -50.0, rise_db_s: float = 2.0) -> None:
        self.margin_db, self.least_db, self.rise_db_s = margin_db, least_db, rise_db_s
        self.floor: float | None = None         # how loud the room is with nobody speaking

    def speech(self, level_db: float, seconds: float) -> bool:
        if self.floor is None or level_db < self.floor:
            self.floor = level_db               # quieter than it was thought to be: it is that quiet
        else:
            self.floor = min(level_db, self.floor + self.rise_db_s * seconds)   # and slowly, as loud as it stays
        return level_db > max(self.floor + self.margin_db, self.least_db)


class Endpoint:
    """Where what somebody says after a wake word ends: `quiet_s` of quiet
    after speech ("end"), `none_s` with no speech at all ("nothing"), and
    `most_s` whatever is being said ("long"). Until then, "".

    Less than `brief_s` of speech does not end it at the first pause: it
    may be a cough, or the last of the word itself, and whoever said the
    word may only be drawing breath. It is waited on for `none_s` like
    silence, and then taken for what was said, since it may also have been
    "stop"."""

    def __init__(self, quiet_s: float = 0.8, none_s: float = 5.0, most_s: float = 20.0,
                 least_s: float = 0.15, brief_s: float = 0.25) -> None:
        self.quiet_s, self.none_s, self.most_s, self.least_s, self.brief_s = quiet_s, none_s, most_s, least_s, brief_s
        self.total = self.voiced = self.quiet = 0.0

    def feed(self, seconds: float, speech: bool) -> str:
        self.total += seconds
        if speech:
            self.voiced += seconds
            self.quiet = 0.0
        else:
            self.quiet += seconds
        near = 1e-6                             # tenths of a second do not add up to a whole one exactly
        said = self.voiced >= self.least_s - near
        waited = self.total >= self.none_s - near
        if said and self.quiet >= self.quiet_s - near and (self.voiced >= self.brief_s - near or waited):
            return "end"
        if not said and waited:
            return "nothing"
        if self.total >= self.most_s - near:
            return "long"
        return ""


def shown(mode_: str, *, muted: bool, wake: bool, scope: str = "", recording: dict | None = None,
          counts: dict | None = None) -> dict:
    """What the screens are told, in a fixed shape: the mode, who has the
    microphone, and counts. Never a word that was said, and of a meeting
    only that there is one."""
    out = {"mode": mode_ if mode_ in MODES else "standby", "mic": holder(mode_, wake, scope),
           "muted": bool(muted), "wake": bool(wake)}
    if recording:
        out["session"] = {"scope": recording.get("scope") or "", "state": recording.get("state") or "recording"}
    if counts:
        out["counts"] = {k: int(v) for k, v in counts.items() if isinstance(v, int) and not isinstance(v, bool)}
    return out
