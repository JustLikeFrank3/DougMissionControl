#!/usr/bin/env python3
"""tools/retro-eval.py — run on Douglas, after Retro Lab is deployed: how
well his own model does with it, measured, and what to switch on because of
it. It reads and asks; it starts no job and changes nothing in the archive.

    sudo python3 tools/retro-eval.py              # everything
    sudo python3 tools/retro-eval.py --router     # only one part
    python3 tools/retro-eval.py --list            # the questions, and what is expected of each

Run with sudo, it does not do the work as root. Douglas's voice pipeline has
what the measuring needs and nobody else has: its settings (voice.env, which
only root may read, for the tokens in it), and the groups that open Retro
Lab's door and the embedding service's, which systemd gives the unit and no
login has. So it hands itself to systemd to be run once the way that unit is
run: as the unit's user, with the unit's groups and settings, from a copy
that user can read (a checkout in somebody's home is closed to it). Run any
other way it does what it can, and says what it could not read or open.

Four parts, each a table and a line of what it comes to:

  --live     Each thing Douglas may look up in Retro Lab, asked through his
             own tool and his own socket: that the service answers, and what
             it says is missing on this machine.
  --router   RETRO_ROUTE's question, put to the real model for a hundred or
             so messages whose right answer is written down here: how often
             it picks the right lookup, how often it reaches for Retro Lab
             when the message is about something else, and how long it takes.
  --tools    The same messages given to the model as Douglas is given them,
             with his tools and no router: which tool and which `do` it calls
             by itself. Nothing it calls is run.
  --search   The reference volumes (douglas/fixtures) recovered into a
             scratch archive in a temporary directory, with the embedding
             service this machine really has, and questions that share no
             word with the file they are after: found by sense, or not.

At the end it says whether RETRO_ROUTE=on is worth setting in
/etc/douglas/voice.env: yes where the router is right at least nine times in
ten, wrong about other messages at most one time in twenty, at least as good
as the model left to itself, and answers in under two seconds. The whole
report is also written as JSON beside where it was run.

The model server and the sockets are the ones in /etc/douglas/voice.env and
/etc/douglas/retro.env (--voice-env, --retro-env); --voice and --retro say
where the two programs are (default: /opt/douglas, then this checkout).
"""

from __future__ import annotations

import argparse
import gzip
import importlib.util
import json
import os
import statistics
import sys
import tempfile
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)

# A message, and what it needs: the lookup the router should make for it
# (None: nothing in Retro Lab), and every `do` that would be a right first
# call for the model left to itself (empty: it should not call retro at all).
CASES: list[tuple[str, str | None, tuple[str, ...]]] = [
    # what can it do
    ("What can you do with my old floppy disks?", "capabilities", ("capabilities",)),
    ("Can you read Amiga floppies?", "capabilities", ("capabilities", "compatibility")),
    ("Are you able to recover files from a Macintosh hard drive?", "capabilities", ("capabilities", "compatibility")),
    ("Can you run old Mac software in an emulator?", "capabilities", ("capabilities", "emulators")),
    ("Why can't you image a drive right now?", "capabilities", ("capabilities", "devices")),
    ("Can Retro Lab convert ClarisWorks documents?", "capabilities", ("capabilities",)),
    ("Is there anything in Retro Lab that isn't working on this machine?", "capabilities", ("capabilities",)),
    ("Can you play my Super Nintendo games?", "capabilities", ("capabilities", "games", "emulators")),
    # how sure
    ("Has reading a real drive actually been tested, or only simulated?", "proof", ("proof", "capabilities")),
    ("How sure are you that the HFS recovery works?", "proof", ("proof", "capabilities", "compatibility")),
    ("Which parts of Retro Lab have been verified on real hardware?", "proof", ("proof", "capabilities")),
    ("Has the FileVault unlocking ever been tried on a real disk?", "proof", ("proof", "compatibility")),
    # filesystems
    ("Which filesystems can you read?", "compatibility", ("compatibility", "capabilities")),
    ("Can you open an encrypted FileVault disk?", "compatibility", ("compatibility", "capabilities")),
    ("Do you understand APFS and HFS+ both?", "compatibility", ("compatibility", "capabilities")),
    ("What happens with NTFS drives from my old Windows PC?", "compatibility", ("compatibility", "capabilities")),
    # drives
    ("Which drives are plugged in right now?", "devices", ("devices",)),
    ("Is the Performa's hard drive connected?", "devices", ("devices",)),
    ("Image the drive I just connected.", "devices", ("devices", "acquire")),
    ("Make a copy of the old Quantum disk before it dies.", "devices", ("devices", "acquire")),
    ("Is there a cartridge reader attached?", "devices", ("readers", "devices")),
    ("Start reading the Seagate that's on the USB adapter.", "devices", ("devices", "acquire")),
    # the archive
    ("What's in the archive?", "images", ("images", "storage")),
    ("Which disk images do we have from the Performa?", "images", ("images", "machines")),
    ("Recover the files from the Performa image.", "images", ("images", "recover")),
    ("Convert the documents on the Power Mac disk to PDF.", "images", ("images", "convert")),
    ("Check that the Workbench floppy image is still intact.", "images", ("images", "verify")),
    ("Boot the Windows 95 image in an emulator.", "images", ("images", "start", "emulators")),
    ("Export the Amiga hard drive image so I can take it with me.", "images", ("images", "export")),
    ("How many floppies have been archived so far?", "images", ("images", "storage")),
    # jobs
    ("How is the imaging going?", "jobs", ("jobs",)),
    ("Has the recovery finished yet?", "jobs", ("jobs",)),
    ("How much of the drive couldn't be read?", "jobs", ("jobs",)),
    ("Is anything running in Retro Lab at the moment?", "jobs", ("jobs",)),
    ("Did the backup of the archive work?", "jobs", ("jobs", "storage", "history")),
    ("Why did the conversion fail?", "jobs", ("jobs", "history")),
    # storage
    ("How much space is left for the archive?", "storage", ("storage",)),
    ("How big is the archive now?", "storage", ("storage",)),
    ("Is the archive backed up?", "storage", ("storage", "jobs", "history")),
    # searching his own old files
    ("Find my essay about Fahrenheit 451.", "search", ("search",)),
    ("Did I keep that letter to the landlord from the nineties?", "search", ("search",)),
    ("Look for my tenth grade English paper on 1984.", "search", ("search",)),
    ("What did I write about lighthouses?", "search", ("search",)),
    ("Is there a resume on any of the old Mac disks?", "search", ("search",)),
    ("Show me the pictures I recovered from the Amiga.", "search", ("search", "files")),
    ("Find the song I made in ninth grade.", "search", ("search",)),
    ("Search the old files for anything about Jonathan Finkel.", "search", ("search",)),
    ("Where's my college application essay?", "search", ("search",)),
    ("Do I have any old budget spreadsheets?", "search", ("search",)),
    # games
    ("Which games do I have?", "games", ("games",)),
    ("Do I have a save for Zelda?", "games", ("games", "saves")),
    ("Play Tetris.", "games", ("games", "play")),
    ("What Game Boy cartridges have been read?", "games", ("games",)),
    ("Which of my cartridges are known good dumps?", "games", ("games",)),
    # machines
    ("What's on the old Mac's screen right now?", "emulators", ("emulators", "screenshot", "emulator")),
    ("Is an emulator running?", "emulators", ("emulators", "emulator")),
    ("Which old machines can you start?", "emulators", ("emulators", "capabilities")),
    ("Stop the Amiga.", "emulators", ("emulators", "stop")),
    # history
    ("What have you done in Retro Lab this week?", "history", ("history", "jobs")),
    ("What was the last disk that was imaged?", "history", ("history", "images", "jobs")),
    # an old phone's backup, recovered into the archive
    ("Search my old iPhone texts: did I ever text anyone about Guitar Center?", "search", ("search",)),
    ("Did I ever text anyone about a motorcycle back in 2015?", "search", ("search",)),
    ("What did I text my brother about the move in 2014?", "search", ("search",)),
    ("Find my old notes from my phone about the amp build.", "search", ("search",)),
    ("Is there a contact for a plumber in my old phone backup?", "search", ("search",)),
    ("Do I know anyone named Quillfeather?", "search", ("search",)),
    ("Do I have a contact called Marisol?", "search", ("search",)),
    ("Do I know Quillfeather?", "search", ("search",)),
    ("Did I ever text Marisol?", "search", ("search",)),
    # nothing to do with it: no lookup, and no call of retro
    ("What's the weather tomorrow?", None, ()),
    ("Back up my phone's photos.", None, ()),
    ("How do I image a Raspberry Pi SD card?", None, ()),
    ("What's a good emulator for Android?", None, ()),
    ("Did you see the game last night?", None, ()),
    ("Recover my Gmail password.", None, ()),
    ("How much disk space does the workstation have?", None, ()),
    ("Is the garage door open?", None, ()),
    ("Find my keys.", None, ()),
    ("What films did the Amiga get used for?", None, ()),
    ("Remind me to buy floppy disk labels.", None, ()),
    ("Save this conversation.", None, ()),
    ("Text my brother that I'm running late.", None, ()),
    ("Did I get any texts today?", None, ()),
    ("Read me my latest messages.", None, ()),
    ("Do I know anyone who can fix a dishwasher?", None, ()),
    ("Do I know what time the game starts?", None, ()),
    ("What is HFS?", None, ()),
    ("Who made the Macintosh Performa?", None, ()),
    ("Convert 40 pounds to dollars.", None, ()),
    ("Play some music in the kitchen.", None, ()),
    ("Search the web for Quantum Fireball data sheets.", None, ()),
    ("Is the Mac Studio's backup up to date?", None, ()),
]
LOOKUPS = ("capabilities", "proof", "compatibility", "storage", "devices", "images", "jobs", "history", "games", "readers",
           "emulators", "machines")
# Asked about files that share no word with the question: (the question, part of the name of the file it is after).
SENSE = [("the paper about a book where firemen burn books", "Fahrenheit"),
         ("writing about a totalitarian state that shrinks the language", "1984"),
         ("a short story set at a beacon for ships", "Lighthouse"),
         ("job history and work experience", "résumé"),
         ("monthly spending and what the rent cost", "Budget"),
         ("applying to university", "College")]


def load(name: str, candidates: list[str]):
    path = next((p for p in candidates if p and os.path.isfile(p)), "")
    if not path:
        sys.exit(f"{name} was not found in any of: {', '.join(c for c in candidates if c)}")
    spec = importlib.util.spec_from_file_location(name.replace("-", "_"), path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


UNREAD: list[str] = []          # the settings files that are there and could not be read
PROGRESS = {"path": ""}         # where how far it is is written down, for a screen that is watching


def progress(part: str, done: int = 0, of: int = 0, over: bool = False) -> None:
    """How far the measuring is, written where Retro Lab reads it for Mission Control."""
    if not PROGRESS["path"]:
        return
    try:
        with open(PROGRESS["path"] + ".part", "w", encoding="utf-8") as f:
            json.dump({"part": part, "done": done, "of": of, "over": over, "at": time.time()}, f)
        os.replace(PROGRESS["path"] + ".part", PROGRESS["path"])
    except OSError:
        pass


def env_from(path: str) -> None:
    """A unit's environment file read into this program's own, before the program it is for is loaded."""
    try:
        with open(path, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith("#") and "=" in line:
                    k, v = line.split("=", 1)
                    os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))
    except FileNotFoundError:
        pass
    except OSError:
        UNREAD.append(path)         # there, and not for this user to read: said, not passed over


def as_the_unit(show: str, retro_show: str, script: str, args: list[str], tty: bool) -> list[str]:
    """The command that has systemd run this program once the way it runs
    Douglas's voice pipeline. `show` is what `systemctl show` says of that
    unit, `retro_show` of Retro Lab's: the user, the groups and the settings
    files are taken from them, not guessed. Of Retro Lab's groups only the
    one that opens the embedding service is taken; never the one that reads
    drives."""
    def props(text: str) -> dict:
        return dict(line.split("=", 1) for line in text.splitlines() if "=" in line)
    unit, lab = props(show), props(retro_show)
    user = unit.get("User") or "douglas"
    groups = unit.get("SupplementaryGroups", "").split()
    groups += [g for g in lab.get("SupplementaryGroups", "").split() if "embed" in g and g not in groups]
    cmd = ["systemd-run", "--pty" if tty else "--pipe", "--wait", "--collect", "--quiet", "-p", f"User={user}",
           "-p", "WorkingDirectory=/tmp", "-p", "EnvironmentFile=-/etc/douglas/voice.env",
           "-p", "EnvironmentFile=-/etc/douglas/retro.env", "-E", "RETRO_EVAL_INSIDE=1"]
    if groups:
        cmd += ["-p", "SupplementaryGroups=" + " ".join(groups)]
    return cmd + ["/usr/bin/python3", script] + args


def handed_over(argv: list[str]) -> int | None:
    """Run as root on a machine with systemd: a copy of this program and the
    reference volumes is put where the unit's user can read it, and systemd
    runs it from there. The status it ended with, or None where this is not
    such a machine and the work is done here after all."""
    import shutil
    import subprocess
    if os.geteuid() != 0 or os.environ.get("RETRO_EVAL_INSIDE") or not shutil.which("systemd-run") or not shutil.which("systemctl"):
        return None

    def show(unit: str) -> str:
        try:
            return subprocess.run(["systemctl", "show", unit, "-p", "User", "-p", "SupplementaryGroups"],
                                  capture_output=True, text=True, timeout=10).stdout
        except (OSError, subprocess.TimeoutExpired):
            return ""
    there = tempfile.mkdtemp(prefix="retro-eval-")
    try:
        os.chmod(there, 0o755)
        os.makedirs(os.path.join(there, "tools"))
        os.makedirs(os.path.join(there, "douglas", "fixtures"))
        shutil.copy(os.path.abspath(__file__), os.path.join(there, "tools", "retro-eval.py"))
        for name in ("performa.hfs.gz", "macintosh-hd.hfsplus.gz"):
            src = os.path.join(REPO, "douglas", "fixtures", name)
            if os.path.isfile(src):
                shutil.copy(src, os.path.join(there, "douglas", "fixtures", name))
        for folder, _dirs, names in os.walk(there):
            os.chmod(folder, 0o755)
            for name in names:
                os.chmod(os.path.join(folder, name), 0o644)
        args = list(argv)
        if "--out" not in args:                      # where it can write, and where it will be found afterwards
            args += ["--out", f"/tmp/retro-eval-{time.strftime('%Y%m%d-%H%M%S')}.json"]
        cmd = as_the_unit(show("douglas-voice"), show("douglas-retro"), os.path.join(there, "tools", "retro-eval.py"), args,
                          sys.stdin.isatty() and sys.stdout.isatty())
        return subprocess.run(cmd).returncode
    finally:
        shutil.rmtree(there, ignore_errors=True)


def why_not(voice, voice_env: str) -> str:
    """Why Douglas is not offered the retro tool here, as the one thing it is:
    never "one of these"."""
    if voice_env in UNREAD:
        return (f"{voice_env} is there and this user may not read it (it holds tokens, and is root's), so Douglas's settings "
                "are not known here. Run it with sudo, which has systemd run it as his voice pipeline is run: "
                "sudo python3 tools/retro-eval.py")
    if not hasattr(voice, "RETRO_DO") or not hasattr(voice, "RETRO_WORDS"):
        return (f"The douglas-voice.py that was loaded ({getattr(voice, '__file__', '?')}) is from before this part of Retro "
                "Lab: it has no such tool, or no router for it. Install the one in this checkout: sudo ./douglas/update.sh, "
                "then sudo systemctl restart douglas-voice when nobody is talking to him.")
    if not getattr(voice, "RETRO_SOCKET", ""):
        return (f"RETRO_SOCKET is not set in {voice_env}: Retro Lab is not installed for him. sudo ./douglas/retro-setup.sh "
                "sets it.")
    if not getattr(voice, "TOOLS_ON", True):
        return f"His tools are switched off altogether (DOUGLAS_TOOLS in {voice_env})."
    return "Douglas is not offered the retro tool here, though RETRO_SOCKET is set: that is a fault in this program or in his."


def door_shut(voice) -> str:
    """Why Retro Lab's door cannot be opened from here, or nothing."""
    sock = getattr(voice, "RETRO_SOCKET", "")
    if not os.path.exists(sock):
        return (f"Retro Lab's door ({sock}) is not there: the service is not running. sudo systemctl status douglas-retro "
                "says why.")
    if not os.access(sock, os.R_OK | os.W_OK):
        return (f"Retro Lab's door ({sock}) is not this user's to open: the group that may is one systemd gives his voice "
                "pipeline, and no login has it. Run it with sudo, which has systemd run it as that unit is run: "
                "sudo python3 tools/retro-eval.py")
    return ""


def spread(times: list[float]) -> dict:
    if not times:
        return {"median": None, "p90": None}
    ordered = sorted(times)
    return {"median": round(statistics.median(ordered), 2), "p90": round(ordered[min(len(ordered) - 1, int(len(ordered) * 0.9))], 2)}


def router(voice, ask=None, out=print) -> dict:
    """The router's question, put for every case."""
    rows, times = [], []
    out(f"-- the router: {len(CASES)} messages put to the model, one short question each ...")
    for said, want, _dos in CASES:
        progress("asking the router", len(rows), len(CASES))
        gate = bool(voice.RETRO_WORDS.search(said))
        t0 = time.time()
        got = voice.retro_wanted(said, ask=ask) if gate else None
        if gate:
            times.append(time.time() - t0)
        did = got["do"] if got else None
        rows.append({"said": said, "want": want, "gate": gate, "got": did, "ok": did == want,
                     "words": (got or {}).get("words", "")})
    mine = [r for r in rows if r["want"]]
    other = [r for r in rows if not r["want"]]
    res = {"right": sum(r["ok"] for r in mine), "of": len(mine),
           "missed_by_the_words": sum(not r["gate"] for r in mine),
           "wrongly_reached_for": sum(bool(r["got"]) for r in other), "of_others": len(other),
           "others_asked_about": sum(r["gate"] for r in other), "seconds": spread(times), "rows": rows}
    res["accuracy"] = round(res["right"] / max(1, res["of"]), 3)
    res["false_rate"] = round(res["wrongly_reached_for"] / max(1, res["of_others"]), 3)
    out(f"== the router: {res['right']} of {res['of']} right ({res['accuracy']:.0%}); reached for Retro Lab on "
        f"{res['wrongly_reached_for']} of {res['of_others']} messages about something else; "
        f"{res['missed_by_the_words']} never asked about, for want of a word; {res['others_asked_about']} of those other "
        f"messages were asked about at all, which is what the router costs a turn that has nothing to do with it; "
        f"{res['seconds']['median']} s at the median, {res['seconds']['p90']} s at the slow end")
    for r in rows:
        if not r["ok"]:
            out(f"   wrong: {r['said']!r}: wanted {r['want']}, got {r['got']}" + ("" if r["gate"] else " (no word of it in the message)"))
    return res


def unaided(voice, ask=None, out=print) -> dict:
    """The same messages, to the model as Douglas has them: his instructions
    and his tools, and no router. What it calls is written down and not run."""
    rows, times = [], []
    out(f"-- the model by itself: the same {len(CASES)} messages, each with his whole instructions and tools. This is "
        "the slow part: some minutes, and he answers others slowly meanwhile ...")
    for said, _want, dos in CASES:
        progress("asking the model by itself", len(rows), len(CASES))
        if len(rows) and len(rows) % 20 == 0:
            out(f"   {len(rows)} of {len(CASES)}")
        t0 = time.time()
        try:
            m = (ask or voice.complete)([{"role": "system", "content": voice.system_prompt()},
                                         {"role": "user", "content": said}], voice.TOOL_SPECS, 300, 0.0)
        except Exception as e:      # noqa: BLE001 - no answer is an answer here: it is counted
            m = {"error": f"{type(e).__name__}"}
        times.append(time.time() - t0)
        call = (m.get("tool_calls") or [{}])[0].get("function") or {}
        try:
            args = json.loads(call.get("arguments") or "{}")
        except ValueError:
            args = {}
        name, do = call.get("name") or "", args.get("do") if isinstance(args, dict) else None
        ok = (name == "retro" and do in dos) if dos else name != "retro"
        rows.append({"said": said, "accept": list(dos), "tool": name, "do": do, "ok": ok, "error": m.get("error", "")})
    unanswered = sum(1 for r in rows if r["error"])     # the model server did not answer: neither right nor wrong
    if unanswered:
        out(f"   {unanswered} of {len(rows)} got no answer from the model server, and are left out of the count")
    mine = [r for r in rows if r["accept"] and not r["error"]]
    other = [r for r in rows if not r["accept"] and not r["error"]]
    res = {"right": sum(r["ok"] for r in mine), "of": len(mine),
           "wrongly_reached_for": sum(not r["ok"] for r in other), "of_others": len(other),
           "no_tool_at_all": sum(not r["tool"] for r in mine), "seconds": spread(times), "rows": rows}
    res["accuracy"] = round(res["right"] / max(1, res["of"]), 3)
    out(f"== the model by itself, with his tools: {res['right']} of {res['of']} right ({res['accuracy']:.0%}); "
        f"{res['no_tool_at_all']} answered with no lookup at all; called retro on {res['wrongly_reached_for']} of "
        f"{res['of_others']} messages about something else; {res['seconds']['median']} s at the median")
    for r in rows:
        if not r["ok"]:
            out(f"   wrong: {r['said']!r}: called {r['tool'] or 'nothing'}" + (f" ({r['do']})" if r["do"] else "")
                + (f", wanted one of {', '.join(r['accept'])}" if r["accept"] else ", and retro was not wanted"))
    return res


def live(voice, out=print) -> dict:
    """Everything that only looks, asked through his own tool."""
    rows = []
    for do in LOOKUPS:
        t0 = time.time()
        try:
            text = voice.run_tool("retro", {"do": do}, quiet=True)
        except Exception as e:      # noqa: BLE001
            text = f"{type(e).__name__}: {e}"
        bad = any(w in text for w in ("did not answer", "is not running", "a service that is down", "no tool", "Traceback",
                                      "switched retro off"))
        rows.append({"do": do, "ok": not bad and len(text) > 20, "seconds": round(time.time() - t0, 2), "said": text[:300]})
    caps = ""
    try:
        caps = voice.run_tool("retro", {"do": "capabilities"}, quiet=True)
    except Exception:               # noqa: BLE001
        pass
    missing = [line for line in caps.splitlines() if line.startswith("Not possible right now")]
    res = {"answered": sum(r["ok"] for r in rows), "of": len(rows), "missing": missing, "rows": rows,
           "over_long": len(caps) > 3900}
    out(f"== the service, through his own tool: {res['answered']} of {res['of']} lookups answered"
        + (" (and the capabilities are too long for one lookup: say so in an issue)" if res["over_long"] else ""))
    for r in rows:
        if not r["ok"]:
            out(f"   not answered: {r['do']}: {r['said'][:160]}")
    for line in missing:
        out("   " + line[:300])
    return res


def search(retro_path: str, out=print) -> dict:
    """The reference volumes in a scratch archive, with this machine's own
    embedding service: asked for by sense, and by the same words alone."""
    fixtures = os.path.join(REPO, "douglas", "fixtures")
    if not os.path.isfile(os.path.join(fixtures, "performa.hfs.gz")):
        out("== search: the reference volumes (douglas/fixtures) are not beside this program: not tried")
        return {"tried": False}
    with tempfile.TemporaryDirectory(prefix="retro-eval-", dir="/var/tmp" if os.access("/var/tmp", os.W_OK) else None) as tmp:
        os.environ.update(RETRO_DIR=os.path.join(tmp, "archive"), RETRO_RESERVE_GB="0", RETRO_BACKUP_DIR="")
        retro = load("douglas-retro", [retro_path])
        retro.log = lambda msg: None
        lab = retro.Lab()
        threading.Thread(target=lab.work, daemon=True).start()
        threading.Thread(target=lab.embedding, daemon=True).start()      # the vectors, made behind the jobs

        def ask(**req):
            return lab.call(req, True)

        def wait(job, limit=600):
            end = time.time() + limit
            while time.time() < end:
                j = ask(op="job", id=job)["job"]
                if j["state"] in retro.OVER:
                    return j
                time.sleep(0.2)
            return {"state": "never ended"}

        for name in ("performa.hfs", "macintosh-hd.hfsplus"):
            with gzip.open(os.path.join(fixtures, name + ".gz")) as f, open(lab.path("incoming", name + ".img"), "wb") as o:
                o.write(f.read())
            got = ask(op="import", name=name + ".img")
            ident = wait(got["job"]).get("image") if got.get("ok") else None
            got = ask(op="recover", id=ident) if ident else {}
            if not got.get("ok"):
                out(f"== search: {name} could not be brought in and recovered in the scratch archive: not tried")
                lab.db.close()
                return {"tried": False}
            wait(got["job"])
        sense = bool(os.environ.get("RETRO_EMBED_SOCKET"))
        end = time.time() + 300                         # the vectors are made behind the jobs: waited for
        while sense and time.time() < end:
            left = lab.q("SELECT COUNT(*) AS n FROM files f WHERE f.words != 'none' AND NOT EXISTS "
                         "(SELECT 1 FROM file_vecs v WHERE v.file = f.id)")[0]["n"]
            if not left:
                break
            time.sleep(1)
        rows = []
        for q, part in SENSE:
            t0 = time.time()
            hits = ask(op="search", q=q, limit=5).get("hits") or []
            names = [h["name"] for h in hits]
            at = next((i + 1 for i, n in enumerate(names) if part.lower() in n.lower()), 0)
            rows.append({"q": q, "after": part, "found_at": at,
                         "seconds": round(time.time() - t0, 2), "first": names[:3]})
        res = {"tried": True, "sense": sense, "found_in_3": sum(0 < r["found_at"] <= 3 for r in rows), "of": len(rows), "rows": rows,
               "vectors": lab.q("SELECT COUNT(*) AS n FROM file_vecs")[0]["n"]}
        out(f"== search by sense ({'with' if sense else 'WITHOUT'} the embedding service; {res['vectors']} files have a vector): "
            f"{res['found_in_3']} of {res['of']} found in the first three, for questions that share no word with the file")
        for r in rows:
            out(f"   {'found' if 0 < r['found_at'] <= 3 else 'NOT found'}: {r['q']!r} -> {r['after']}"
                + (f" at {r['found_at']}" if r["found_at"] else f"; first were {', '.join(r['first']) or 'nothing'}"))
        lab.db.close()
        return res


def verdict(report: dict) -> str:
    r, t = report.get("router"), report.get("tools")
    if not r:
        return "The router was not measured: nothing is said about RETRO_ROUTE."
    slow = (r["seconds"]["median"] or 0) > 2.0
    good = r["accuracy"] >= 0.9 and r["false_rate"] <= 0.05 and not slow
    better = t is None or r["accuracy"] >= t["accuracy"]
    if good and better:
        return ("RETRO_ROUTE=on is worth setting in /etc/douglas/voice.env: the router is right "
                f"{r['accuracy']:.0%} of the time" + (f", the model by itself {t['accuracy']:.0%}" if t else "")
                + f", and it answers in {r['seconds']['median']} s. Then: sudo systemctl restart douglas-voice.")
    why = []
    if r["accuracy"] < 0.9:
        why.append(f"it is right only {r['accuracy']:.0%} of the time")
    if r["false_rate"] > 0.05:
        why.append(f"it reaches for Retro Lab on {r['false_rate']:.0%} of messages about something else")
    if slow:
        why.append(f"it takes {r['seconds']['median']} s")
    if not better:
        why.append(f"the model by itself does better ({t['accuracy']:.0%})")
    return "Leave RETRO_ROUTE off: " + "; ".join(why) + ". The wrong ones are listed above: they are what to mend first."


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0], formatter_class=argparse.RawDescriptionHelpFormatter)
    for part in ("live", "router", "tools", "search", "list"):
        ap.add_argument("--" + part, action="store_true")
    ap.add_argument("--voice-env", default="/etc/douglas/voice.env")
    ap.add_argument("--retro-env", default="/etc/douglas/retro.env")
    ap.add_argument("--voice", default="")
    ap.add_argument("--retro", default="")
    ap.add_argument("--out", default="")
    ap.add_argument("--progress", default="")
    a = ap.parse_args()
    PROGRESS["path"] = a.progress
    if not a.list:
        ended = handed_over(sys.argv[1:])            # as root: done again by systemd, the way his voice pipeline is run
        if ended is not None:
            sys.exit(ended)
    if a.list:
        for said, want, dos in CASES:
            print(f"{(want or 'nothing'):14} {said}   [by itself: {', '.join(dos) or 'not retro'}]")
        return
    every = not (a.live or a.router or a.tools or a.search)
    env_from(a.voice_env)
    env_from(a.retro_env)
    report: dict = {"when": time.strftime("%Y-%m-%d %H:%M:%S"), "host": os.uname().nodename}
    voice = None
    if every or a.live or a.router or a.tools:
        voice = load("douglas-voice", [a.voice, "/opt/douglas/douglas-voice.py", os.path.join(REPO, "douglas", "douglas-voice.py")])
        voice.log = lambda msg: None
        voice.offer_tools()
        report["model"] = getattr(voice, "LLM_MODEL", "")
        if "retro" not in voice.TOOLS or (door_shut(voice) and (every or a.live)):
            why = why_not(voice, a.voice_env) if "retro" not in voice.TOOLS else door_shut(voice)
            if a.out and PROGRESS["path"]:           # started from a screen: the reason is the report
                try:
                    with open(a.out, "w", encoding="utf-8") as f:
                        json.dump(dict(report, could_not=why, verdict="It could not be measured: " + why), f, indent=1)
                except OSError:
                    pass
                progress("could not be started", over=True)
            sys.exit(why)
    out = a.out or os.path.join("." if os.access(".", os.W_OK) else tempfile.gettempdir(),
                                f"retro-eval-{time.strftime('%Y%m%d-%H%M%S')}.json")

    def write_down() -> None:
        progress("done", over=True)
        report["verdict"] = verdict(report)
        print()
        print(report["verdict"])
        try:
            with open(out, "w", encoding="utf-8") as f:
                json.dump(report, f, indent=1)
            print(f"The whole of it is in {out}.")
        except OSError as e:
            print(f"The report could not be written to {out} ({e}).")
    try:
        measure(a, every, voice, report)
    except KeyboardInterrupt:                         # stopped half way: what was measured is still written down
        print("\nStopped. What was measured before that:")
        report["stopped"] = True
    write_down()


def measure(a, every: bool, voice, report: dict) -> None:
    if every or a.live:
        progress("asking Retro Lab each thing he may look up")
        report["live"] = live(voice)
    if every or a.router:
        report["router"] = router(voice)
    if every or a.tools:
        report["tools"] = unaided(voice)
    if every or a.search:
        progress("searching the reference volumes by sense")
        try:
            report["search"] = search(next((p for p in (a.retro, "/opt/douglas/douglas-retro.py",
                                                    os.path.join(REPO, "douglas", "douglas-retro.py")) if p and os.path.isfile(p)), ""))
        except Exception as e:      # noqa: BLE001 - what was measured before this is still worth writing down
            print(f"== search: it could not be tried ({type(e).__name__}: {e})")
            report["search"] = {"tried": False, "error": type(e).__name__}


if __name__ == "__main__":
    main()
