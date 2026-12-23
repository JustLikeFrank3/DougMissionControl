#!/usr/bin/env python3
"""Tests for what walle/setup.sh puts on node1: the broker's topic lists, the
fence, the units, and helper.py (the checks setup.sh runs at install).

Nothing is installed here. The real broker (Debian's mosquitto) is not on
this machine, so the install-time check is run against a small stand-in
that keeps the *real* topic-list file the way mosquitto does (a message the
list does not grant is acknowledged and dropped). That proves the check can
tell a right list from a wrong one; that mosquitto itself keeps the list is
proved on node1, by that same check, each time setup.sh runs.

Run:  python3 walle/test_install.py
"""
import io
import json
import os
import re
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import helper  # noqa: E402
import walle  # noqa: E402

FAILED = []


def check(name, ok):
    print(("ok   " if ok else "FAIL ") + name)
    if not ok:
        FAILED.append(name)


def matches(pattern, topic):
    """An MQTT topic filter against a topic."""
    p, t = pattern.split("/"), topic.split("/")
    for i, part in enumerate(p):
        if part == "#":
            return True
        if i >= len(t) or (part != "+" and part != t[i]):
            return False
    return len(p) == len(t)


def read_acl(text):
    """{user: {"read": [...], "write": [...]}} from a mosquitto ACL file."""
    out, user = {}, None
    for line in text.splitlines():
        parts = line.split()
        if not parts or parts[0].startswith("#"):
            continue
        if parts[0] == "user":
            user = parts[1]
            out.setdefault(user, {"read": [], "write": []})
        elif parts[0] == "topic" and user:
            kind = parts[1] if len(parts) == 3 else "readwrite"
            for k in ("read", "write"):
                if kind in (k, "readwrite"):
                    out[user][k].append(parts[-1])
    return out


class Broker:
    """As much of a broker as the check needs: accounts, a topic list kept
    the way mosquitto keeps one, messages handed on to whoever may read them."""

    def __init__(self, accounts, acl, anonymous=False):
        self.accounts, self.acl, self.anonymous = accounts, acl, anonymous
        self.subs, self.lock = [], threading.Lock()
        self.srv = socket.socket()
        self.srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.srv.bind(("127.0.0.1", 0))
        self.srv.listen(16)
        self.port = self.srv.getsockname()[1]
        threading.Thread(target=self._accept, daemon=True).start()

    def _accept(self):
        while True:
            try:
                conn, _ = self.srv.accept()
            except OSError:
                return
            threading.Thread(target=self._serve, args=(conn,), daemon=True).start()

    def _serve(self, conn):
        f = conn.makefile("rb")

        def nxt():
            head = f.read(1)
            if not head:
                raise ConnectionError
            n, shift = 0, 0
            while True:
                b = f.read(1)[0]
                n |= (b & 0x7F) << shift
                shift += 7
                if not b & 0x80:
                    break
            return head[0], f.read(n)

        def text(buf, at):
            n = struct.unpack(">H", buf[at:at + 2])[0]
            return buf[at + 2:at + 2 + n].decode(), at + 2 + n
        try:
            _, body = nxt()
            _, at = text(body, 0)
            flags = body[at + 1]
            _, at = text(body, at + 4)
            user, at = text(body, at) if flags & 0x80 else ("", at)
            pw, at = text(body, at) if flags & 0x40 else ("", at)
            known = user in self.accounts and self.accounts[user] == pw
            if not known and not (self.anonymous and not user):
                conn.sendall(b"\x20\x02\x00\x05")
                return
            conn.sendall(b"\x20\x02\x00\x00")
            may = self.acl.get(user, {"read": [], "write": []})
            while True:
                head, body = nxt()
                kind = head >> 4
                if kind == 8:
                    with self.lock:
                        self.subs.append((conn, may["read"]))
                    conn.sendall(b"\x90\x03" + body[:2] + b"\x00")
                elif kind == 3:
                    topic, at = text(body, 0)
                    conn.sendall(b"\x40\x02" + body[at:at + 2])          # acknowledged either way, as mosquitto does
                    if any(matches(p, topic) for p in may["write"]):
                        payload = body[at + 2:]
                        packet = struct.pack(">H", len(topic)) + topic.encode() + payload
                        with self.lock:
                            for other, reads in self.subs:
                                if any(matches(p, topic) for p in reads):
                                    try:
                                        other.sendall(b"\x30" + walle._varint(len(packet)) + packet)
                                    except OSError:
                                        pass
                elif kind == 12:
                    conn.sendall(b"\xd0\x00")
        except (ConnectionError, OSError, IndexError, struct.error):
            pass
        finally:
            conn.close()


def quiet(fn, *a, **kw):
    """Run it with what it prints kept out of this test's output."""
    was, sys.stdout = sys.stdout, io.StringIO()
    try:
        return fn(*a, **kw), sys.stdout.getvalue()
    finally:
        sys.stdout = was


def main():
    acl_text = (HERE / "mosquitto-walle.acl").read_text()
    acl = read_acl(acl_text)
    P = walle.PREFIX

    # --- the topic list against the gateway's table ---
    check("two accounts and no more", sorted(acl) == ["shark2mqtt", "walle"])
    check("the gateway's account may write two topic shapes and no more",
          acl["walle"]["write"] == [f"{P}/+/command", f"{P}/+/send_command"])
    sends = [walle.message("clean", "ROBOT1"), walle.message("clean", "ROBOT1", ["A", "B"], 2),
             walle.message("pause", "ROBOT1"), walle.message("dock", "ROBOT1")]
    check("everything the gateway's table can send is on those two",
          all(any(matches(p, t) for p in acl["walle"]["write"]) for t, _ in sends))
    src = (HERE / "upstream" / "src" / "mqtt_client.py").read_text()
    upstream_topics = sorted(set(re.findall(r'f"\{[a-z_.]+\}/\{[a-z_.]+\}/([a-z_]+)"', src))
                             | set(re.findall(r'/\{dsn\}/([a-z_]+)', src)))
    commands = [t for t in upstream_topics if t in ("command", "set_fan_speed", "set_water_flow", "send_command",
                                                    "clean_room", "clean_mode")]
    closed = [t for t in commands if not any(matches(p, f"{P}/R/{t}") for p in acl["walle"]["write"])]
    check("of the bridge's six command topics, the list leaves the gateway two",
          len(commands) == 6 and sorted(closed) == ["clean_mode", "clean_room", "set_fan_speed", "set_water_flow"])
    check("nobody may write outside the bridge's tree (no Home Assistant announcements, no wildcards at the top)",
          all(p.startswith(P + "/") for u in acl.values() for k in u.values() for p in k))
    conf = (HERE / "mosquitto-walle.conf").read_text()
    check("the broker listens on loopback, lets nobody in without an account, and uses this list",
          "listener 1883 127.0.0.1" in conf and "allow_anonymous false" in conf
          and "acl_file /etc/mosquitto/walle.acl" in conf and "password_file /etc/mosquitto/walle.passwd" in conf
          and not re.search(r"^listener (?!1883 127\.0\.0\.1$)", conf, re.M))

    # --- the install-time check can tell right from wrong ---
    pw = {"shark2mqtt": "bridge-pw-for-tests", "walle": "gateway-pw-for-tests"}
    names = {"broker-shark2mqtt": pw["shark2mqtt"], "broker-walle": pw["walle"]}

    def run(broker, others=()):
        rc, said = quiet(helper.broker_check, "127.0.0.1", broker.port, list(others), names.__getitem__)
        return rc, said
    rc, said = run(Broker(pw, acl))
    check("the real list, kept: the check passes", rc == 0 and "FAIL" not in said and said.count("ok ") == 6)
    for what, broken, others, line in (
        ("the gateway may write anything under the tree", read_acl(acl_text + "\ntopic write shark2mqtt/#\n"), (), "can write nothing else"),
        ("the gateway may set the suction", read_acl(acl_text + "\ntopic write shark2mqtt/+/set_fan_speed\n"), (), "can write nothing else"),
        ("the gateway has lost one of its two topics", read_acl(acl_text.replace("topic write shark2mqtt/+/send_command\n", "")), (), "two topics are delivered"),
    ):
        rc, said = run(Broker(pw, broken), others)
        check(f"{what}: the check fails, on that line",
              rc == 1 and [ln for ln in said.splitlines() if ln.startswith("FAIL")] != []
              and all(line in ln for ln in said.splitlines() if ln.startswith("FAIL")))
    rc, said = run(Broker({"shark2mqtt": pw["shark2mqtt"], "walle": "not-the-password"}, acl))
    check("an account whose password is not the one on file: the check fails", rc == 1 and "FAIL both accounts" in said)
    rc, said = run(Broker(pw, acl, anonymous=True))
    check("a broker that lets anybody in: the check fails", rc == 1 and "FAIL nobody is let in without an account" in said)
    b = Broker(pw, acl)
    rc, said = run(b, others=["127.0.0.1"])
    check("a broker answering on another of this machine's addresses: the check fails",
          rc == 1 and "FAIL the broker answers on loopback only" in said)

    # --- the sign-in, put in place ---
    me = __import__("pwd").getpwuid(os.getuid()).pw_name
    good = json.dumps({"auth0_refresh_token": "r" * 40, "auth0_id_token": "i" * 40, "auth0_access_token": "a" * 40})
    with tempfile.TemporaryDirectory() as d:
        state = os.path.join(d, "state")
        os.makedirs(state)
        Path(state, "shark2mqtt_authstate.json").write_text('{"consecutive_failures": 9}')
        rc, said = quiet(helper.token, state, me, io.StringIO(good))
        path = Path(state, "shark2mqtt_tokens.json")
        check("the sign-in lands in the bridge's directory, 0600, and nothing of it is printed",
              rc == 0 and json.loads(path.read_text())["auth0_refresh_token"] == "r" * 40
              and oct(path.stat().st_mode & 0o777) == "0o600" and "rrrr" not in said and "iiii" not in said
              and oct(os.stat(state).st_mode & 0o777) == "0o700")
        check("the bridge's count of failed sign-ins starts again with it",
              not Path(state, "shark2mqtt_authstate.json").exists())
        was = path.read_text()
        err, sys.stderr = sys.stderr, io.StringIO()
        try:
            bad = [quiet(helper.token, state, me, io.StringIO(x))[0]
                   for x in ("", "not json", "[]", json.dumps({"auth0_refresh_token": "r"}),
                             json.dumps({"auth0_refresh_token": "", "auth0_id_token": "i"}))]
        finally:
            sys.stderr = err
        check("anything that is not the token file is refused, and what was there stays",
              bad == [1] * 5 and path.read_text() == was)

        # The directory is the bridge's own, and this runs as root: a link planted in it is never followed.
        victim = Path(d, "somebody-elses-file")
        victim.write_text("not the bridge's to touch\n")
        os.chmod(victim, 0o644)
        path.unlink()
        os.symlink(victim, str(path) + ".new")
        rc, _ = quiet(helper.token, state, me, io.StringIO(good))
        check("a link planted where the new file is written: the other file is untouched, and the sign-in is a file of its own",
              rc == 0 and victim.read_text() == "not the bridge's to touch\n" and not path.is_symlink()
              and json.loads(path.read_text())["auth0_id_token"] == "i" * 40 and oct(path.stat().st_mode & 0o777) == "0o600"
              and not os.path.lexists(str(path) + ".new"))
        path.unlink()
        os.symlink(victim, path)
        rc, _ = quiet(helper.token, state, me, io.StringIO(good))
        check("a link planted where the sign-in itself goes: replaced by the file, the other file untouched",
              rc == 0 and victim.read_text() == "not the bridge's to touch\n" and not path.is_symlink()
              and "rrrr" in path.read_text())
        was = path.read_text()
        os.mkdir(str(path) + ".new")
        err, sys.stderr = sys.stderr, io.StringIO()
        try:
            rc, _ = quiet(helper.token, state, me, io.StringIO(good.replace("r" * 40, "x" * 40)))
        finally:
            sys.stderr = err
        check("something in the way that cannot be cleared: it says so and changes nothing",
              rc == 1 and path.read_text() == was)
        os.rmdir(str(path) + ".new")
        link = Path(d, "state-link")
        os.symlink(state, link)
        err, sys.stderr = sys.stderr, io.StringIO()
        try:
            rc, _ = quiet(helper.token, str(link), me, io.StringIO(good))
        finally:
            sys.stderr = err
        check("the bridge's directory being a link itself: refused", rc == 1)

    # --- the fence, proved by trying as each user ---
    def world(**wrong):
        """What each user can open, as the fence has it; `wrong` breaks one thing."""
        def try_as(user, port, host="127.0.0.1"):
            port = int(port)
            if (user, port) in wrong.get("opens", ()):
                return True
            if (user, port) in wrong.get("shut", ()):
                return False
            if wrong.get("spare") == user and port not in (1883, 9133, 8088):
                return True
            return port in helper.FENCE[user]
        return try_as
    up = lambda port, host="127.0.0.1": True                                   # noqa: E731
    rc, said = quiet(helper.fence_check, "8088", world(), up)
    check("the fence as written, holding: the check passes, and Mission Control is among what was tried",
          rc == 0 and "FAIL" not in said and said.count("cannot reach Mission Control") == 4
          and said.count("cannot open a door that is not listed") == 4)
    for what, broken, line in (
        ("the bridge can reach Mission Control", {"opens": [("shark2mqtt", 8088)]}, "shark2mqtt cannot reach Mission Control"),
        ("the proxy can open any door on this machine", {"spare": "walle-egress"}, "walle-egress cannot open a door that is not listed"),
        ("the broker can reach the proxy", {"opens": [("mosquitto", 9133)]}, "mosquitto cannot open the proxy"),
        ("the gateway can reach the proxy", {"opens": [("walle", 9133)]}, "walle cannot open the proxy"),
        ("the bridge cannot reach the broker", {"shut": [("shark2mqtt", 1883)]}, "shark2mqtt can open the broker"),
    ):
        rc, said = quiet(helper.fence_check, "8088", world(**broken), up)
        fails = [ln for ln in said.splitlines() if ln.startswith("FAIL")]
        check(f"{what}: the check fails, on that line", rc == 1 and len(fails) == 1 and line in fails[0])
    rc, said = quiet(helper.fence_check, "8088", world(), lambda port, host="127.0.0.1": int(port) != 8088)
    check("with Mission Control down the fence is still proved, by the check's own door",
          rc == 0 and "not answering" in said and said.count("cannot open a door that is not listed") == 4)
    rc, said = quiet(helper.fence_check, "8088", world(spare="shark2mqtt"), lambda port, host="127.0.0.1": int(port) != 8088)
    check("and a fence that is not there is still noticed then", rc == 1)

    # --- what the script says of the switches is what is so ---
    with tempfile.TemporaryDirectory() as d:
        got = []
        helper.switches(os.path.join(d, "none.json"), got.append)
        Path(d, "state.json").write_text(json.dumps({"switches": {"on": True, "clean": True, "word": False}}))
        helper.switches(os.path.join(d, "state.json"), got.append)
        check("a first install says every switch is off; a later one names the ones the owner left on",
              got[0].startswith("Every command switch is off") and "clean, on" in got[1] and "changed none" in got[1])

    # --- which resolvers the proxy is let through to ---
    with tempfile.TemporaryDirectory() as d:
        rc_file = Path(d, "resolv.conf")
        rc_file.write_text("# made by hand\nnameserver 192.168.68.1\nnameserver 100.100.100.100\nnameserver 127.0.0.53\n"
                           "nameserver 1.1.1.1\nnameserver fe80::1%eth0\nnameserver nonsense\nsearch home.arpa\n")
        got = []
        helper.resolvers(str(rc_file), got.append)
        check("only resolvers on a private network are named (loopback and public ones need no leave)",
              got == ["192.168.68.1", "100.100.100.100", "fe80::1"])

    # --- the units ---
    units = {n: (HERE / f"{n}.service").read_text() for n in ("walle", "walle-egress", "shark2mqtt", "walle-fence")}
    for n in ("walle", "shark2mqtt"):
        check(f"{n}: loopback and nothing else", "IPAddressDeny=any" in units[n] and "IPAddressAllow=localhost" in units[n])
    for n in ("walle", "shark2mqtt", "walle-egress"):
        check(f"{n}: does not start without the fence, looks for it in the kernel itself, and stops if it goes",
              "Requires=walle-fence.service" in units[n] and "BindsTo=walle-fence.service" in units[n]
              and "walle-fence.service" in units[n].split("After=")[1].splitlines()[0]
              and "ExecStartPre=+/bin/sh -c '/usr/sbin/nft list table inet walle | cmp -s - /run/walle-fence/loaded'" in units[n]
              and units[n].index("ExecStartPre=+") < units[n].index("ExecStart="))
    check("the proxy: the home network, the tailnet, link-local and all of IPv6 are closed to it",
          all(net in units["walle-egress"] for net in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "100.64.0.0/10",
                                                       "169.254.0.0/16", "::/0")))
    check("none of them can open another program's socket on this machine: tailscale's, k3s's, the containers'",
          all(pth in units[n] for n in ("walle", "shark2mqtt", "walle-egress")
              for pth in ("-/run/tailscale", "-/run/k3s", "-/run/containerd")))
    hosts = re.search(r"WALLE_EGRESS_HOSTS=(\S+)", units["walle-egress"]).group(1).split(",")
    check("the proxy's list is three names",
          len(hosts) == 3 and hosts[:2] == ["login.sharkninja.com", "stakra.slatra.thor.skegox.com"]
          and hosts[2].endswith(".s3.us-east-2.amazonaws.com") and not any("*" in h for h in hosts))
    used = set(re.findall(r'https://([a-z0-9.-]+)', "".join(
        p.read_text() for p in (HERE / "upstream" / "src").glob("*.py"))))
    check("every name on it is one the bridge or WALL-E's record uses, and none is a whole provider",
          set(hosts[:2]) <= used and "amazonaws.com" not in hosts and "sharkninja.com" not in hosts)
    for n in ("walle", "walle-egress", "shark2mqtt"):
        u = units[n]
        check(f"{n}: its own user, no new privileges, no capabilities, the system read-only, other services' secrets out of sight",
              f"User={n}" in u and "NoNewPrivileges=yes" in u and "CapabilityBoundingSet=\n" in u
              and "ProtectSystem=strict" in u and "ProtectHome=yes" in u and "python" in u and " -I " in u
              and all(p in u for p in ("-/etc/flightsim", "-/etc/rancher", "-/etc/douglas", "-/etc/dougring")))
    check("the gateway cannot read the sign-in, and the bridge cannot read the gateway's journal or password",
          "/var/lib/shark2mqtt" in units["walle"].split("InaccessiblePaths=")[1].splitlines()[0]
          and all(p in units["shark2mqtt"].split("InaccessiblePaths=")[1].splitlines()[0]
                  for p in ("-/etc/walle", "-/var/lib/walle", "-/run/walle")))
    check("secrets reach the services as credentials, never in a unit or its environment",
          "LoadCredential=broker:/etc/walle/broker-walle" in units["walle"]
          and "LoadCredential=broker:/etc/walle/broker-shark2mqtt" in units["shark2mqtt"]
          and not any(re.search(r"(PASSWORD|TOKEN|SECRET)=", u) for u in units.values()))
    check("the bridge runs the launcher from its own locked environment, never upstream directly",
          "ExecStart=/opt/shark2mqtt/venv/bin/python -I /opt/shark2mqtt/bridge.py" in units["shark2mqtt"]
          and "src.main" not in units["shark2mqtt"])

    # --- the fence ---
    fence = (HERE / "fence.nft").read_text()
    rules = [ln.strip() for ln in fence.splitlines() if ln.strip().startswith("meta skuid")]
    check("each of the four users ends in a refusal, after what it is let through to",
          rules == ['meta skuid "shark2mqtt" tcp dport { 1883, 9133 } accept', 'meta skuid "shark2mqtt" reject',
                    'meta skuid "walle" tcp dport 1883 accept', 'meta skuid "walle" reject',
                    'meta skuid "walle-egress" meta l4proto { tcp, udp } th dport 53 accept',
                    'meta skuid "walle-egress" reject', 'meta skuid "mosquitto" reject'])
    fu = units["walle-fence"]
    setup = (HERE / "setup.sh").read_text()
    check("it is loaded as one piece before anything starts, and a copy is kept of it as the kernel has it",
          "delete table inet walle" in fence and "ExecStartPre=/usr/sbin/nft -f /etc/walle/fence.nft" in fu
          and "ExecStartPre=/bin/sh -c '/usr/sbin/nft list table inet walle > /run/walle-fence/loaded'" in fu
          and fu.index("ExecStartPre=/usr/sbin/nft -f") < fu.index("ExecStartPre=/bin/sh -c '/usr/sbin/nft list") < fu.index("ExecStart=")
          and "RuntimeDirectory=walle-fence" in fu
          and "Before=mosquitto.service walle.service walle-egress.service shark2mqtt.service" in fu)
    check("it is watched rule for rule, put back if gone or changed, and the unit fails if it cannot be",
          "while sleep 20; do /usr/sbin/nft list table inet walle 2>/dev/null | cmp -s - /run/walle-fence/loaded ||" in fu
          and "/usr/sbin/nft -f /etc/walle/fence.nft && /usr/sbin/nft list table inet walle | cmp -s - /run/walle-fence/loaded || exit 1" in fu
          and "Restart=on-failure" in fu)
    check("it is never taken away by the unit stopping or failing: only by `setup.sh off`, after the services",
          "ExecStop" not in fu and "nft delete" not in fu
          and setup.index("systemctl disable --now shark2mqtt walle walle-egress mosquitto walle-fence")
          < setup.index("nft delete table inet walle 2>/dev/null || true"))
    check("back after a failure, it starts again the services that are installed to run, and only those",
          "systemctl is-enabled -q $$u 2>/dev/null && systemctl --no-block start $$u" in fu)
    check("connections already made go on; nothing else gets past the users' rules by not being tracked",
          "ct state established,related accept" in fence and "!= new" not in fence)
    loop = fu.split("ExecStart=/bin/sh -c '")[1].split("'\n")[0]
    check("the watching line is a line a shell takes", subprocess.run(["sh", "-n", "-c", loop]).returncode == 0)
    nft = shutil.which("nft") or "/usr/sbin/nft"
    numeric = fence
    for i, user in enumerate(("walle-egress", "shark2mqtt", "mosquitto", "walle")):
        numeric = numeric.replace(f'meta skuid "{user}"', f"meta skuid {61001 + i}")
    with tempfile.TemporaryDirectory() as d:
        Path(d, "fence.nft").write_text(numeric)
        try:
            if not os.path.exists(nft) or subprocess.run(["unshare", "-rn", "true"], capture_output=True, timeout=20).returncode:
                raise OSError("no nft, or no private network namespace")
            r = subprocess.run(["unshare", "-rn", nft, "-f", str(Path(d, "fence.nft"))], capture_output=True, timeout=20)
            r2 = subprocess.run(["unshare", "-rn", "sh", "-c", f'{nft} -f "$1" && {nft} -f "$1" && {nft} list table inet walle',
                                 "sh", str(Path(d, "fence.nft"))], capture_output=True, timeout=20)
            could = True
        except (OSError, subprocess.TimeoutExpired):
            could = False
        if could and b"Operation not permitted" not in r.stderr + r2.stderr:
            check("the kernel takes the fence as written (in a network of its own, with numbers for the users), twice over",
                  r.returncode == 0 and r2.returncode == 0 and r2.stdout.count(b"reject") == 4)
            # The watch's own comparison, on the kernel's real table: the same
            # one step of the unit's loop, with this file and this copy.
            step = loop.split("do ", 1)[1].rsplit("; done", 1)[0] \
                .replace("/etc/walle/fence.nft", '"$1"').replace("/run/walle-fence/loaded", '"$2"').replace("/usr/sbin/nft", nft)
            script = (f'{nft} -f "$1" && {nft} list table inet walle > "$2" || exit 9\n'
                      f'( {step} ); echo "still:$?"\n'
                      f'{nft} flush chain inet walle out; ( {step} ); echo "emptied:$?"\n'
                      f'{nft} list table inet walle | cmp -s - "$2"; echo "after:$?"\n'
                      f'{nft} delete table inet walle; ( {step} ); echo "gone:$?"\n'
                      f'{nft} list table inet walle | cmp -s - "$2"; echo "after:$?"\n'
                      f'{nft} insert rule inet walle out accept; ( {step} ); echo "opened:$?"\n'
                      f'{nft} list table inet walle | cmp -s - "$2"; echo "after:$?"\n'
                      f'{nft} delete table inet walle; ( {step.replace('"$1"', "/nonexistent")} ); echo "cannot:$?"\n')
            r3 = subprocess.run(["unshare", "-rn", "sh", "-c", script, "sh", str(Path(d, "fence.nft")), str(Path(d, "loaded"))],
                                capture_output=True, text=True, timeout=30)
            said = r3.stdout.splitlines()
            check("the watch, on the kernel's own table: untouched it does nothing; emptied, removed or opened up it puts "
                  "the fence back as it was; and when it cannot, it fails",
                  [ln for ln in said if ":" in ln and "fence" not in ln]
                  == ["still:0", "emptied:0", "after:0", "gone:0", "after:0", "opened:0", "after:0", "cannot:1"]
                  and said.count("the fence was gone or changed: putting it back") == 4)
        else:
            print("skip the kernel's own reading of the fence: no nft or no private network namespace on this machine")

    # --- the scripts ---
    check("setup.sh parses", subprocess.run(["bash", "-n", str(HERE / "setup.sh")]).returncode == 0
          and subprocess.run(["bash", "-n", str(HERE.parent / "pi" / "walle-token.sh")]).returncode == 0)
    check("packages are taken only by hash, and nothing is built on the machine",
          "--require-hashes --only-binary=:all: --no-deps" in setup and "pip install" in setup
          and setup.count("pip install") == 1 and "curl" not in setup and "wget" not in setup and "git clone" not in setup)
    check("no secret is an argument: passwords are made and hashed inside files",
          "mosquitto_passwd -U" in setup and "mosquitto_passwd -b" not in setup and "token_urlsafe" in setup
          and not re.search(r"echo .*(password|token)=", setup, re.I))
    failed = setup.split("if ! check; then")[1].split("\nfi\n")[0]
    check("the topic lists and the fence are proved by trying before the bridge is started",
          setup.index("if ! check; then") < setup.rindex("systemctl restart shark2mqtt")
          and "helper broker-check || bad=1" in setup and 'helper fence-check "$deck_port" || bad=1' in setup)
    check("on a second run too: what was installed to start by itself is taken back before the fence is touched",
          setup.index("systemctl disable shark2mqtt walle walle-egress >/dev/null") < setup.index("systemctl restart walle-fence")
          < setup.index("if ! check; then"))
    check("nothing is installed to start by itself until that proof has passed, and a failed proof leaves it stopped for good",
          setup.count("systemctl enable") == 1 and setup.index("if ! check; then") < setup.index("systemctl enable $units")
          and "systemctl disable --now shark2mqtt walle walle-egress" in failed and "exit 1" in failed)
    check("the broker, too, is bound to the fence",
          "BindsTo=walle-fence.service" in setup.split("mosquitto.service.d/walle.conf <<'UNIT'")[1].split("UNIT")[0])
    check("what it says of the switches at the end is read, not assumed",
          setup.rstrip().endswith("helper switches") and "Every command switch is off" not in setup.split("case")[1])
    check("the sign-in is put in place with the bridge stopped",
          setup.index("systemctl stop shark2mqtt 2>/dev/null || true\n    helper token") > 0)
    check("setup.sh sends WALL-E nothing and switches nothing on",
          not re.search(r"/(clean|pause|dock|switch|yes)\b", setup) and "api.sock" not in setup and "mosquitto_pub" not in setup)
    tok = (HERE / "install-token.py").read_text()
    check("the sign-in travels on standard input, and is a move",
          'input=body' in tok and "os.unlink(src)" in tok and tok.index("the sign-in is in place") < tok.index("os.unlink(src)")
          and "sys.argv" in tok and "body.decode" not in tok and "print(body" not in tok)

    print()
    if FAILED:
        print(f"{len(FAILED)} failed:")
        for name in FAILED:
            print("  " + name)
        sys.exit(1)
    print("all passed")


if __name__ == "__main__":
    main()
