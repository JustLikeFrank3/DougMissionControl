#!/usr/bin/env python3
"""The kiosk's watchdog brings back a panel that has no page up.

pi/wallboard/flightdeck-kiosk.sh is run as it is, with stand-ins on PATH for
the programs it calls: chromium, curl, wlrctl, logger and sleep. Each of its
30 s checks is one line of a plan the test writes:

    up 1    deck-api answers, one page on the panel is listening
    up 0    deck-api answers, no page is
    up ?    deck-api answers, but cannot say (it has no /api/panel)
    down    deck-api does not answer

and what the script did is read back from a log, with the check it happened
at. No Pi, no browser and no waiting needed to run this."""
import os, pathlib, shutil, signal, subprocess, sys, tempfile, time

HERE = pathlib.Path(__file__).resolve().parent
SCRIPT = HERE.parent / "wallboard" / "flightdeck-kiosk.sh"
REAL_SLEEP = shutil.which("sleep")

STAND_INS = {
    # One check per "sleep 30"; the script's other pauses pass at once. When
    # the plan is used up it says so and holds the script where it is.
    "sleep": f"""[ "$1" = 30 ] || exit 0
n=$(($(cat "$T/tick") + 1)); echo "$n" > "$T/tick"
[ "$n" -le "$(wc -l < "$T/plan")" ] || {{ : > "$T/done"; exec {REAL_SLEEP} 600; }}
echo "check $n" >> "$T/log"
""",
    "curl": """url="${@: -1}"; n=$(cat "$T/tick")
if [ "$n" -eq 0 ]; then line="up 1"; else line=$(sed -n "${n}p" "$T/plan"); fi
case "$url" in
    */api/state) [ "${line%% *}" = up ] ;;
    */api/panel) [ "${line%% *}" = up ] || exit 7
                 [ "${line##* }" != "?" ] || exit 22
                 echo "{\\"streams\\": ${line##* }}" ;;
    *) echo "curl asked for $url" >> "$T/log"; exit 2 ;;
esac
""",
    "chromium": f"""echo "chromium started with ${{@: -1}}" >> "$T/starts"
exec {REAL_SLEEP} 600
""",
    "wlrctl": """[ "$1" = pointer ] || echo "wlrctl $*" >> "$T/log"
""",
    "logger": """shift 3; echo "said: $*" >> "$T/log"
""",
}

fails = []
def check(label, got, want):
    ok = got == want
    print(f"  {'PASS' if ok else 'FAIL'}  {label}: {got!r}" + ("" if ok else f" want {want!r}"))
    if not ok: fails.append(label)


def run(plan):
    """Run the script through `plan`. Returns (what it did, as (check, what)
    pairs; how many times it started chromium)."""
    with tempfile.TemporaryDirectory(prefix="kiosk-watch-") as tmp:
        t = pathlib.Path(tmp)
        (t / "bin").mkdir()
        for name, body in STAND_INS.items():
            f = t / "bin" / name
            f.write_text("#!/bin/bash\n" + body)
            f.chmod(0o755)
        (t / "plan").write_text("".join(line + "\n" for line in plan))
        (t / "tick").write_text("0\n")
        (t / "log").write_text("")
        env = dict(os.environ, T=str(t), PATH=f"{t / 'bin'}:{os.environ['PATH']}",
                   KIOSK_LOCK=str(t / "lock"), DECK_URL="http://deck.invalid")
        proc = subprocess.Popen(["bash", str(SCRIPT)], env=env, start_new_session=True,
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            end = time.time() + 30
            while not (t / "done").exists():
                if proc.poll() is not None or time.time() > end:
                    raise SystemExit(f"the script did not get through its plan: {plan}")
                time.sleep(0.02)
        finally:
            try: os.killpg(proc.pid, signal.SIGKILL)
            except ProcessLookupError: pass
            proc.wait()
        did, at = [], 0
        for line in (t / "log").read_text().splitlines():
            if line.startswith("check "):
                at = int(line.split()[1])
            elif line.startswith("wlrctl keyboard type r modifiers CTRL"):
                did.append((at, "reload"))
            elif "restarting chromium" in line:
                did.append((at, "restart"))
            elif line.startswith("curl asked"):
                did.append((at, line))
        starts = (t / "starts").read_text().splitlines() if (t / "starts").exists() else []
        if starts and set(starts) != {"chromium started with http://deck.invalid/"}:
            did.append((at, starts))
        return did, len(starts)


print("-- a panel with its page up is left alone --")
check("ten checks, nothing done", run(["up 1"] * 10), ([], 1))
check("more than one page listening is a page too", run(["up 2"] * 10), ([], 1))

print("\n-- chromium came up on an empty page (2026-12-30) --")
check("reloaded after three checks", run(["up 0"] * 3), ([(3, "reload")], 1))
check("left alone once the reload brought it back",
      run(["up 0"] * 3 + ["up 1"] * 10), ([(3, "reload")], 1))

print("\n-- a page that does not come back is tried less and less often --")
did, starts = run(["up 0"] * 70)
check("reload, reload, a new chromium, then every 24 checks",
      did, [(3, "reload"), (9, "reload"), (21, "restart"), (45, "reload"), (69, "reload")])
check("chromium was started twice", starts, 2)
check("and patience starts over once a page is seen",
      run(["up 0"] * 3 + ["up 1"] + ["up 0"] * 3), ([(3, "reload"), (7, "reload")], 1))

print("\n-- what must not reload a working panel --")
check("a deck-api that cannot say", run(["up ?"] * 12), ([], 1))
check("two checks without a page, then one with", run(["up 0", "up 0", "up 1"] * 4), ([], 1))
check("a miss that deck-api could not confirm does not end the count, or add to it",
      run(["up 0", "up ?", "up 0", "up ?", "up 0"]), ([(5, "reload")], 1))

print("\n-- deck-api down is still the old three strikes --")
did, starts = run(["down"] * 3 + ["up 1"] * 3)
check("a new chromium after three, and no reload", (did, starts), ([], 2))
check("the page is not asked after while deck-api is down",
      run(["down", "down", "up 1"] * 4), ([], 1))

print()
sys.exit(1 if fails else 0)
