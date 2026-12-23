#!/usr/bin/env python3
"""Tests for bridge.py, the launcher that runs upstream's shark2mqtt inside
Mission Control's rules, and for what is kept of upstream in walle/upstream/.

Upstream itself is not run here (its packages are not on this machine, and
running it would mean talking to SharkNinja). What is tested is everything
the launcher adds, with stand-ins for the two things it reaches into
(aiohttp's session and upstream's sign-in class), and that the copy of
upstream in this repository is the one its hash list describes.

Run:  python3 walle/test_bridge.py
"""
import asyncio
import hashlib
import os
import shutil
import sys
import tempfile
import types
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import bridge  # noqa: E402

FAILED = []


def check(name, ok):
    print(("ok   " if ok else "FAIL ") + name)
    if not ok:
        FAILED.append(name)


def stops(fn, *a):
    """The words it stopped with, or None if it went on."""
    try:
        fn(*a)
    except SystemExit as e:
        return str(e)
    return None


def main():
    up = HERE / "upstream"

    # --- what is kept of upstream ---
    commit = bridge.verify(str(up))
    check("the copy of upstream in this repository is the one its hash list describes",
          commit == "c10367997bd041a4fa9cb58e2722c143410f8e03")
    listed = [line.split("  ", 1)[1].strip() for line in (up / "SHA256SUMS").read_text().splitlines() if line.strip()]
    check("the list covers every file of upstream's source and its licence",
          "LICENSE" in listed and sorted(n for n in listed if n.startswith("src/"))
          == sorted(f"src/{p.name}" for p in (up / "src").glob("*.py")) and len(listed) == 15)
    lock = (up / "requirements.lock").read_text()
    pins = [line for line in lock.splitlines() if "==" in line and not line.startswith("#")]
    check("every package is pinned to one version and one file's hash",
          len(pins) == 19 and lock.count("--hash=sha256:") == 19
          and all(line.rstrip().endswith("\\") for line in pins))
    for name, version in (("aiohttp", "3.14.5"), ("aiomqtt", "2.5.1"), ("pydantic", "2.14.4"),
                          ("pydantic-settings", "2.16.4"), ("tenacity", "9.2.1")):
        check(f"{name} is upstream's version", f"\n{name}=={version} \\" in lock)
    check("the automated browser is not among them",
          not any(w in line.lower() for line in pins for w in ("patchright", "playwright", "selenium", "chromium")))

    with tempfile.TemporaryDirectory() as d:
        copy = Path(d) / "upstream"
        shutil.copytree(up, copy)
        check("an exact copy starts", stops(bridge.verify, str(copy)) is None)
        (copy / "src" / "commands.py").write_text((copy / "src" / "commands.py").read_text() + "\n# one more command\n")
        check("one changed line in upstream's source: it does not start",
              "not the one that was read: src/commands.py" in (stops(bridge.verify, str(copy)) or ""))
        shutil.copy(up / "src" / "commands.py", copy / "src" / "commands.py")
        (copy / "src" / "sitecustomize.py").write_text("print('hello')\n")
        check("a file that is not upstream's among upstream's: it does not start",
              "not upstream's" in (stops(bridge.verify, str(copy)) or ""))
        (copy / "src" / "sitecustomize.py").unlink()
        (copy / "src" / "exc.py").unlink()
        check("a file of upstream's missing: it does not start", "missing: src/exc.py" in (stops(bridge.verify, str(copy)) or ""))
        shutil.copy(up / "src" / "exc.py", copy / "src" / "exc.py")
        (copy / "SHA256SUMS").write_text("")
        check("an empty hash list proves nothing: it does not start", "empty" in (stops(bridge.verify, str(copy)) or ""))

    # --- the settings ---
    env = {"BROWSER_LOGIN": "true", "SHARK_PASSWORD": "a-real-password", "SHARK_USERNAME": "owner@example.com",
           "MQTT_HOST": "broker.example.com", "MQTT_USERNAME": "admin", "AUTH_ONCE": "true", "MAP_IMAGE": "true",
           "MQTT_PREFIX": "homeassistant", "TOKEN_DIR": "/tmp", "MQTT_PASSWORD": "from-the-environment",
           "PAUSE_OPERATING_MODE": "0", "POLL_INTERVAL": "600", "PATH": "/usr/bin", "MOP_ROBOTS": "WALL-E"}
    got = bridge.settings(env, "broker-secret", "/var/lib/shark2mqtt")
    check("whatever the environment says: no browser login, no password of the owner's, the broker on loopback",
          got["BROWSER_LOGIN"] == "false" and got["AUTH_ONCE"] == "false" and got["MAP_IMAGE"] == "false"
          and got["MQTT_HOST"] == "127.0.0.1" and got["MQTT_USERNAME"] == "shark2mqtt" and got["MQTT_PREFIX"] == "shark2mqtt"
          and "a-real-password" not in got.values() and "owner@example.com" not in got.values()
          and got["SHARK_USERNAME"].endswith(".invalid"))
    check("the broker password is the credential's, and the sign-in lives in the service's own directory",
          got["MQTT_PASSWORD"] == "broker-secret" and got["TOKEN_DIR"] == "/var/lib/shark2mqtt")
    check("the unit may choose the pause value and how often to ask, and nothing unlisted is passed on",
          got["PAUSE_OPERATING_MODE"] == "0" and got["POLL_INTERVAL"] == "600" and "PATH" not in got and "MOP_ROBOTS" not in got)

    # --- every session goes through the proxy ---
    made = []

    class Session:
        def __init__(self, *args, **kwargs):
            made.append(kwargs)
    fake_aiohttp = types.SimpleNamespace(ClientSession=Session)
    bridge.fence(fake_aiohttp, "http://127.0.0.1:9133")
    Session()
    Session(trust_env=True, proxy="http://elsewhere.example:8080", timeout=5)
    check("a session opened plainly goes through the proxy", made[0] == {"proxy": "http://127.0.0.1:9133", "trust_env": False})
    check("and so does one that asks for another proxy or for the environment's",
          made[1] == {"proxy": "http://127.0.0.1:9133", "trust_env": False, "timeout": 5})
    src = (up / "src")
    opened = sum(p.read_text().count("ClientSession(") for p in src.glob("*.py"))
    other = [p.name for p in src.glob("*.py") for w in ("urllib.request", "import requests", "httpx", "websockets", "socket.create_connection")
             if w in p.read_text()]
    check("upstream reaches the network through aiohttp's session and nothing else", opened == 4 and other == [])

    # --- the automated login cannot run ---
    class SharkAuthError(Exception):
        pass

    class SharkAuth:
        async def _browser_authenticate(self):
            return "a browser was driven"
    fake_auth = types.SimpleNamespace(SharkAuth=SharkAuth, SharkAuthError=SharkAuthError)
    bridge.no_browser(fake_auth)
    try:
        asyncio.run(SharkAuth()._browser_authenticate())
        said = None
    except SharkAuthError as e:
        said = str(e)
    check("upstream's automated login is replaced by words for the owner",
          said is not None and said.startswith("Shark login needed") and "signs in again" in said)
    auth_src = (src / "shark_auth.py").read_text()
    check("and those words are ones upstream's status knows as 'login needed'",
          'msg.startswith("Shark login needed")' in (src / "main.py").read_text()
          and "async def _browser_authenticate" in auth_src and "class SharkAuth:" in auth_src
          and "class SharkAuthError" in (src / "exc.py").read_text())

    # --- starting ---
    with tempfile.TemporaryDirectory() as d:
        was = dict(os.environ)
        os.environ.update(WALLE_UPSTREAM=str(up), CREDENTIALS_DIRECTORY=d, STATE_DIRECTORY=d)
        try:
            check("no broker password: it does not start", "no broker password" in (stops(bridge.main) or ""))
            (Path(d) / "broker").write_text("\n")
            check("an empty broker password: it does not start", "empty" in (stops(bridge.main) or ""))
        finally:
            os.environ.clear()
            os.environ.update(was)

    text = Path(bridge.__file__).read_text()
    check("the launcher's own source has no secret, no topic to publish on, and prints no password",
          "MQTT_PASSWORD\"] =" in text and "log(password" not in text and "print(password" not in text
          and hashlib.sha256(b"").hexdigest() not in text)

    print()
    if FAILED:
        print(f"{len(FAILED)} failed:")
        for name in FAILED:
            print("  " + name)
        sys.exit(1)
    print("all passed")


if __name__ == "__main__":
    main()
