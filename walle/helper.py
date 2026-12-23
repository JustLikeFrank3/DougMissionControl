#!/usr/bin/env python3
"""Small jobs walle/setup.sh has done on node1, kept out of the shell so that
no secret is ever on a command line.

  helper.py broker-check   as root, with the bridge stopped: prove on the
                           real broker that each account can do what its
                           topic list says and nothing else, and that a wrong
                           password and no password are refused. Sends only
                           the word "check" for a robot that does not exist.
  helper.py fence-check P  as root: prove the fence by trying, as each of
                           the four users, a door that is not listed for it
                           (one of this check's own, on IPv4 and IPv6),
                           Mission Control on port P if it is up, and the
                           doors that are listed.
  helper.py reach H P      as whoever runs it: "open" or "closed" for a TCP
                           connection to H:P.
  helper.py switches       which of the owner's switches are on.
  helper.py token          as root: read the owner's sign-in (the token file
                           walle/discover.py made) from standard input and
                           put it where the bridge keeps it.
  helper.py resolvers      the addresses this machine looks names up at that
                           are on a private network, one a line.

Standard library only; run with python3 -I.
"""
import ipaddress
import json
import os
import pwd
import socket
import sys
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

ROBOT = "walle-check-0000"        # no such robot: the bridge would ignore it, and it is stopped anyway
TOKEN_KEYS = ("auth0_refresh_token", "auth0_id_token")


def secret(name):
    with open(f"/etc/walle/{name}", encoding="utf-8") as f:
        return f.read().strip()


def broker_check(host="127.0.0.1", port=1883, others=None, secret=secret):
    import walle
    port = int(port)
    heard, links = [], {}

    def client(user, password, name):
        b = walle.Broker(host, port, user, password,
                         (lambda t, p: heard.append((t, p))) if name == "bridge" else (lambda t, p: None),
                         lambda up: links.__setitem__(name, up))
        threading.Thread(target=b.run, daemon=True).start()
        return b

    def until(cond, s=6):
        end = time.time() + s
        while time.time() < end:
            if cond():
                return True
            time.sleep(0.05)
        return False

    ok = True

    def say(name, good):
        nonlocal ok
        print(("ok   " if good else "FAIL ") + name)
        ok = ok and good

    bridge = client("shark2mqtt", secret("broker-shark2mqtt"), "bridge")
    gateway = client("walle", secret("broker-walle"), "gateway")
    say("both accounts are let in with their passwords",
        until(lambda: links.get("bridge") and links.get("gateway")))
    time.sleep(0.5)                                   # whatever was retained has arrived
    heard.clear()
    p = walle.PREFIX
    gateway.publish(f"{p}/{ROBOT}/command", "check")
    gateway.publish(f"{p}/{ROBOT}/send_command", "check")
    say("the gateway's two topics are delivered",
        until(lambda: {t for t, _ in heard} >= {f"{p}/{ROBOT}/command", f"{p}/{ROBOT}/send_command"}))
    heard.clear()
    for topic in (f"{p}/{ROBOT}/set_fan_speed", f"{p}/{ROBOT}/set_water_flow", f"{p}/{ROBOT}/clean_mode",
                  f"{p}/{ROBOT}/clean_room", f"{p}/{ROBOT}/state", f"{p}/{ROBOT}/attributes", f"{p}/status",
                  f"{p}/{ROBOT}/command/extra"):
        gateway.publish(topic, "check")
    gateway.publish(f"{p}/{ROBOT}/command", "check-last")      # a marker: everything before it has been handled
    until(lambda: any(pl == b"check-last" for _, pl in heard))
    refused = [t for t, pl in heard if pl != b"check-last"]
    say("the gateway's account can write nothing else: the broker dropped the rest", refused == [])
    for b in (bridge, gateway):
        b.stopping = True

    def let_in(user, password):
        seen = []
        b = walle.Broker(host, port, user, password, lambda t, p: None, seen.append)

        def once():
            try:
                b._session()
            except (OSError, ConnectionError):
                pass
        t = threading.Thread(target=once, daemon=True)
        t.start()
        end = time.time() + 3
        while time.time() < end and True not in seen and t.is_alive():
            time.sleep(0.05)
        b.stopping = True
        if b.sock is not None:
            try:
                b.sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
        return True in seen
    say("a wrong password is refused", not let_in("walle", "not-the-password"))
    say("nobody is let in without an account", not let_in("", ""))
    if others is None:
        others = own_addresses()

    def answers(address):
        try:
            socket.create_connection((address, port), timeout=2).close()
            return True
        except OSError:
            return False
    say("the broker answers on loopback only", not any(answers(a) for a in others))
    return 0 if ok else 1


def own_addresses():
    """This machine's addresses on its networks. No packet is sent: a UDP
    socket is only asked which address it would send from."""
    out = set()
    for far in ("192.0.2.1", "100.100.100.100"):
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            s.connect((far, 9))
            out.add(s.getsockname()[0])
        except OSError:
            pass
        finally:
            s.close()
    return sorted(a for a in out if not a.startswith("127."))


def reach(host, port):
    try:
        socket.create_connection((host, int(port)), timeout=3).close()
        print("open")
    except OSError:
        print("closed")
    return 0


def token(state_dir="/var/lib/shark2mqtt", user="shark2mqtt", source=None):
    raw = (source or sys.stdin).read(64 * 1024)
    try:
        doc = json.loads(raw)
    except ValueError:
        print("that is not the token file (not JSON)", file=sys.stderr)
        return 1
    if not isinstance(doc, dict) or not all(isinstance(doc.get(k), str) and doc.get(k) for k in TOKEN_KEYS):
        print("that is not the token file walle/discover.py makes", file=sys.stderr)
        return 1
    who = pwd.getpwnam(user)
    # This runs as root inside a directory that belongs to the bridge, whose
    # code is not ours. So nothing in that directory is trusted: every name
    # is used relative to the directory itself, a link is never followed,
    # and the file is made new or not at all.
    final, new = "shark2mqtt_tokens.json", "shark2mqtt_tokens.json.new"
    try:
        os.makedirs(state_dir, mode=0o700, exist_ok=True)
        d = os.open(state_dir, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    except OSError as e:
        print(f"the bridge's directory cannot be used ({type(e).__name__})", file=sys.stderr)
        return 1
    try:
        os.fchown(d, who.pw_uid, who.pw_gid)
        os.fchmod(d, 0o700)
        try:
            os.unlink(new, dir_fd=d)
        except FileNotFoundError:
            pass
        fd = os.open(new, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=d)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            os.fchown(f.fileno(), who.pw_uid, who.pw_gid)
            json.dump(doc, f)
            f.flush()
            os.fsync(f.fileno())
        os.replace(new, final, src_dir_fd=d, dst_dir_fd=d)     # takes the place of whatever was there, link or file
        # The bridge keeps its own count of failed sign-ins; a fresh token starts clean.
        try:
            os.unlink("shark2mqtt_authstate.json", dir_fd=d)
        except OSError:
            pass
    except OSError as e:
        print(f"the sign-in was not put in place ({type(e).__name__}): something is in its way in the "
              "bridge's directory", file=sys.stderr)
        return 1
    finally:
        os.close(d)
    print("the sign-in is in place")
    return 0


# What each service's user may open on this machine's own loopback, as
# fence.nft has it. Everything else there is closed to them, Mission
# Control above all: to deck-api, loopback is the owner.
FENCE = {"shark2mqtt": (1883, 9133), "walle": (1883,), "walle-egress": (), "mosquitto": ()}
DOORS = {1883: "the broker", 9133: "the proxy"}


def opens(port, host="127.0.0.1"):
    try:
        socket.create_connection((host, int(port)), timeout=3).close()
        return True
    except OSError:
        return False


def opens_as(user, port, host="127.0.0.1"):
    """Whether a process of this user can open that door, by trying as that
    user in a process of its own."""
    who = pwd.getpwnam(user)
    pid = os.fork()
    if pid == 0:
        try:
            os.setgroups([])
            os.setgid(who.pw_gid)
            os.setuid(who.pw_uid)
            os._exit(0 if opens(port, host) else 1)
        except BaseException:
            os._exit(2)
    status = os.waitstatus_to_exitcode(os.waitpid(pid, 0)[1])
    if status not in (0, 1):                    # could not become that user, or died trying: that is not "closed"
        raise RuntimeError(f"could not try as {user}")
    return status == 0


def fence_check(deck_port="8088", try_as=opens_as, try_own=opens):
    """As root: prove the fence by trying as each user. A door of our own is
    opened on a port no rule mentions, on IPv4 and on IPv6, so the proof
    does not hang on Mission Control happening to be up."""
    ok = True

    def say(name, good):
        nonlocal ok
        print(("ok   " if good else "FAIL ") + name)
        ok = ok and good

    spare = []
    for family, host in ((socket.AF_INET, "127.0.0.1"), (socket.AF_INET6, "::1")):
        try:
            s = socket.socket(family)
            s.bind((host, 0))
            s.listen(16)
            spare.append((s, host, s.getsockname()[1]))
        except OSError:
            pass
    try:
        say("a door of this check's own is open, to root", bool(spare) and all(try_own(port, host) for _, host, port in spare))
        deck = try_own(deck_port)
        if not deck:
            print(f"     (Mission Control is not answering on {deck_port}: shown with the spare door alone)")
        for user, may in FENCE.items():
            say(f"{user} cannot open a door that is not listed for it" + (", on IPv4 or IPv6" if len(spare) > 1 else ""),
                not any(try_as(user, port, host) for _, host, port in spare))
            if deck:
                say(f"{user} cannot reach Mission Control", not try_as(user, deck_port))
            for port, name in DOORS.items():
                want = port in may
                say(f"{user} {'can' if want else 'cannot'} open {name}", try_as(user, port) is want)
    finally:
        for s, _, _ in spare:
            s.close()
    return 0 if ok else 1


def switches(path="/var/lib/walle/state.json", out=print):
    """What the owner has switched on, for setup.sh to say truthfully."""
    try:
        with open(path, encoding="utf-8") as f:
            on = sorted(k for k, v in (json.load(f).get("switches") or {}).items() if v is True)
    except (OSError, ValueError, AttributeError):
        on = []
    out("Every command switch is off. WALL-E does nothing until the owner switches it on in Mission Control."
        if not on else
        f"Switched on, as the owner left them: {', '.join(on)}. This script changed none of them.")
    return 0


def resolvers(path="/etc/resolv.conf", out=print):
    try:
        with open(path, encoding="utf-8") as f:
            lines = f.read().splitlines()
    except OSError:
        return 0
    for line in lines:
        parts = line.split()
        if len(parts) >= 2 and parts[0] == "nameserver":
            try:
                ip = ipaddress.ip_address(parts[1].split("%")[0])
            except ValueError:
                continue
            if not ip.is_loopback and not ip.is_global:
                out(str(ip))
    return 0


def main():
    jobs = {"broker-check": broker_check, "fence-check": fence_check, "reach": reach, "token": token,
            "resolvers": resolvers, "switches": switches}
    if len(sys.argv) < 2 or sys.argv[1] not in jobs:
        print(__doc__.strip(), file=sys.stderr)
        return 2
    return jobs[sys.argv[1]](*sys.argv[2:])


if __name__ == "__main__":
    sys.exit(main())
