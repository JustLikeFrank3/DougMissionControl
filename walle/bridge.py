#!/usr/bin/env python3
"""The bridge's launcher: runs shark2mqtt, as upstream wrote it, inside
Mission Control's rules.

shark2mqtt (CamSoper, MIT) is the program that talks to SharkNinja for
WALL-E and speaks MQTT to the broker on this machine. Its source is kept in
walle/upstream/ at one commit, unchanged, with a list of each file's SHA-256.
This launcher is everything Mission Control adds, so that upstream's files
stay comparable with upstream:

  1. It refuses to start unless every upstream file is the one that was
     read: the hashes must match, and there must be no file beside them.
  2. It fixes the settings that matter, whatever the environment says: no
     automated browser login, no account password (the two fields upstream
     insists on get words that are nobody's), the broker on loopback, no
     map picture.
  3. It hands the broker password over from systemd's LoadCredential, inside
     this process, never on a command line.
  4. It makes every connection to SharkNinja go through walle-egress, the
     allow-list proxy. The unit file also denies this service every address
     but loopback, so a connection that tried to go round would not leave.
  5. It takes the automated login out: upstream's function for it is
     replaced by one that only says the owner has to sign in again. The
     browser it would drive (patchright, Chromium) is not installed either.

The sign-in itself is a token file the owner made by signing in himself
(walle/discover.py signin), put in this service's state directory by
walle/setup.sh. Without it the bridge starts, says "login needed" on its
status topic, and Mission Control shows that.

Run by the unit as:  /opt/shark2mqtt/venv/bin/python -I /opt/shark2mqtt/bridge.py
"""
import hashlib
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PROXY = "http://127.0.0.1:9133"

# Not the unit's to change, not anyone's: set after the environment is read.
FIXED = {
    "BROWSER_LOGIN": "false",
    "AUTH_ONCE": "false",
    "MAP_IMAGE": "false",
    "AYLA_MERGE": "false",
    "SHARK_USERNAME": "nobody@walle.invalid",
    "SHARK_PASSWORD": "not-used-the-owner-signs-in-himself",
    "MQTT_HOST": "127.0.0.1",
    "MQTT_USERNAME": "shark2mqtt",
    "MQTT_TLS": "false",
    "MQTT_PREFIX": "shark2mqtt",
}
# What the unit may set, and nothing else is passed on from it.
MAY_SET = ("MQTT_PORT", "POLL_INTERVAL", "POLL_INTERVAL_ACTIVE", "PAUSE_OPERATING_MODE",
           "LOG_LEVEL", "SHARK_REGION", "SHARK_HOUSEHOLD_ID")


def log(msg):
    print(msg, file=sys.stderr, flush=True)


def verify(upstream):
    """Every upstream file is byte for byte the one listed, and nothing else
    that Python would load sits beside them. Returns the commit it is."""
    listed = {}
    with open(os.path.join(upstream, "SHA256SUMS"), encoding="utf-8") as f:
        for line in f:
            digest, _, name = line.strip().partition("  ")
            if digest and name:
                listed[name] = digest
    if not any(n.startswith("src/") for n in listed):
        raise SystemExit("bridge: the list of upstream files is empty")
    for name, digest in listed.items():
        path = os.path.join(upstream, *name.split("/"))
        try:
            with open(path, "rb") as f:
                got = hashlib.sha256(f.read()).hexdigest()
        except OSError:
            raise SystemExit(f"bridge: upstream file missing: {name}") from None
        if got != digest:
            raise SystemExit(f"bridge: upstream file is not the one that was read: {name}")
    for root, dirs, files in os.walk(os.path.join(upstream, "src")):
        dirs[:] = [d for d in dirs if d != "__pycache__"]
        for name in files:
            rel = os.path.relpath(os.path.join(root, name), upstream).replace(os.sep, "/")
            if rel not in listed:
                raise SystemExit(f"bridge: a file that is not upstream's is among upstream's: {rel}")
    commit = ""
    with open(os.path.join(upstream, "UPSTREAM"), encoding="utf-8") as f:
        for line in f:
            if line.startswith("commit:"):
                commit = line.split(":", 1)[1].strip()
    return commit


def settings(environ, password, state_dir):
    """The environment upstream's Settings will read: the few things the
    unit may choose, then what is fixed here, then the broker password."""
    out = {k: environ[k] for k in MAY_SET if environ.get(k)}
    out.update(FIXED)
    out["MQTT_PASSWORD"] = password
    out["TOKEN_DIR"] = state_dir
    return out


def fence(aiohttp, proxy=PROXY):
    """Every session upstream opens goes through the allow-list proxy, and
    no proxy setting from the environment is listened to."""
    plain = aiohttp.ClientSession.__init__

    def through_the_proxy(self, *args, **kwargs):
        kwargs["proxy"] = proxy
        kwargs["trust_env"] = False
        plain(self, *args, **kwargs)
    aiohttp.ClientSession.__init__ = through_the_proxy


def no_browser(shark_auth):
    """Upstream's automated login (a hidden browser clicking through
    SharkNinja's human check with the account password) cannot run here."""
    async def owner_signs_in_himself(self, *args, **kwargs):
        raise shark_auth.SharkAuthError(
            "Shark login needed: the sign-in has ended and the automated login is "
            "not used here. The owner signs in again (walle/discover.py signin).")
    shark_auth.SharkAuth._browser_authenticate = owner_signs_in_himself


def main():
    upstream = os.environ.get("WALLE_UPSTREAM", os.path.join(HERE, "upstream"))
    commit = verify(upstream)
    cred_dir = os.environ.get("CREDENTIALS_DIRECTORY", "")
    try:
        with open(os.path.join(cred_dir, "broker"), encoding="utf-8") as f:
            password = f.read().strip()
    except OSError:
        raise SystemExit("bridge: no broker password (systemd LoadCredential=broker:...)") from None
    if not password:
        raise SystemExit("bridge: the broker password is empty")
    state_dir = os.environ.get("STATE_DIRECTORY", "/var/lib/shark2mqtt")
    keep = settings(os.environ, password, state_dir)
    for name in list(os.environ):                 # upstream reads its settings from here: start clean
        if name.upper() in {*FIXED, *MAY_SET, "MQTT_PASSWORD", "TOKEN_DIR", "MQTT_CA_CERT",
                            "MQTT_TLS_INSECURE", "MAP_SHOW_SCAN", "MOP_ROBOTS", "NO_MOP_ROBOTS",
                            "OFFLINE", "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "NO_PROXY"}:
            del os.environ[name]
    os.environ.update(keep)
    os.chdir(state_dir)                           # upstream also reads ./.env: not from the code's folder
    if not os.path.exists(os.path.join(state_dir, "shark2mqtt_tokens.json")):
        log("bridge: no sign-in here yet: it will say 'login needed' until the owner's token is installed")
    proxy = f"http://127.0.0.1:{int(os.environ.get('WALLE_EGRESS_PORT', '9133'))}"
    sys.path.insert(0, upstream)
    import aiohttp
    fence(aiohttp, proxy)
    from src import shark_auth
    no_browser(shark_auth)
    from src.main import main as upstream_main
    log(f"bridge: shark2mqtt at {commit[:12]}, through {proxy}, no browser")
    sys.argv = ["shark2mqtt"]
    upstream_main()


if __name__ == "__main__":
    main()
