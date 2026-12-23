#!/usr/bin/env python3
"""Tests for walle/discover.py against a stand-in SharkNinja.

No real service is touched and no browser is opened: the stand-in answers
the token endpoint and the device service on loopback, and "the browser" is
a function that hands the address back the way the desktop would.

Run: python3 walle/test_discover.py
"""

import asyncio
import base64
import hashlib
import importlib.util
import json
import os
import stat
import sys
import tempfile
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

try:
    import aiohttp
except ImportError:
    print("skip: aiohttp is not on this machine (apt install python3-aiohttp), and discover.py needs it")
    sys.exit(0)

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("discover", HERE / "discover.py")
discover = importlib.util.module_from_spec(spec)
spec.loader.exec_module(discover)

FAILED = []
SERIAL = "S0MESERIAL123456789"
MAC = "30:ec:7c:02:6c:ec"


def check(name, ok, detail=""):
    print(("ok   " if ok else "FAIL ") + name + (f"  [{detail}]" if detail and not ok else ""))
    if not ok:
        FAILED.append(name)


def jwt(sub="auth0|user123", exp=None, salt=""):
    body = {"sub": sub, "exp": int(exp if exp is not None else time.time() + 3600), "salt": salt}
    part = lambda d: base64.urlsafe_b64encode(json.dumps(d).encode()).rstrip(b"=").decode()
    return f"{part({'alg': 'none'})}.{part(body)}.sig{salt}"


class Shark:
    """What the stand-in remembers and checks."""

    def __init__(self):
        self.challenge = None
        self.refresh = "REFRESH-ONE-secret"
        self.code = "THE-ONE-TIME-CODE"
        self.seen = []            # (method, path, had bearer)
        self.revoked = []
        self.token_calls = []
        self.fail_reads = False


def stand_in(shark):
    class H(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def answer(self, status, body):
            data = json.dumps(body).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def note(self):
            shark.seen.append((self.command, self.path, bool(self.headers.get("Authorization"))))

        def body(self):
            raw = self.rfile.read(int(self.headers.get("Content-Length") or 0))
            try:
                return json.loads(raw or b"{}")
            except ValueError:
                return {}

        def do_POST(self):
            self.note()
            said = self.body()
            if self.path == "/oauth/token":
                shark.token_calls.append(said.get("grant_type"))
                if said.get("client_id") != discover.CLIENT_ID:
                    return self.answer(401, {"error": "invalid_client"})
                if said.get("grant_type") == "authorization_code":
                    made = base64.urlsafe_b64encode(
                        hashlib.sha256(str(said.get("code_verifier")).encode()).digest()).rstrip(b"=").decode()
                    if said.get("code") != shark.code or made != shark.challenge \
                            or said.get("redirect_uri") != discover.REDIRECT:
                        return self.answer(403, {"error": "invalid_grant", "error_description": "bad code"})
                    return self.answer(200, {"id_token": jwt(salt="A"), "access_token": "ACCESS-A-secret",
                                             "refresh_token": shark.refresh})
                if said.get("grant_type") == "refresh_token":
                    if said.get("refresh_token") != shark.refresh:
                        return self.answer(403, {"error": "invalid_grant", "error_description": "Unknown or invalid refresh token."})
                    shark.refresh = "REFRESH-TWO-secret"          # rotated on every use
                    return self.answer(200, {"id_token": jwt(salt="B"), "access_token": "ACCESS-B-secret",
                                             "refresh_token": shark.refresh})
                return self.answer(400, {"error": "unsupported_grant_type"})
            if self.path == "/oauth/revoke":
                shark.revoked.append(said.get("token"))
                return self.answer(200, {})
            return self.answer(405, {"message": "writes are not allowed here"})

        do_PATCH = do_PUT = do_DELETE = do_POST

        def do_GET(self):
            self.note()
            path, _, query = self.path.partition("?")
            if path == "/file/rooms":
                return self.answer(200, {"floor_id": "FLOOR1", "areas": [
                    {"area_meta_data": "UserRoom:1", "robot_room_name": "AZ_1", "user_room_name": "Kitchen"},
                    {"area_meta_data": "UserRoom:2", "robot_room_name": "Hall", "user_room_name": ""},
                    {"area_meta_data": "NoGo:1", "robot_room_name": "Stairs"}]})
            ok = (self.headers.get("Authorization", "").startswith("Bearer ")
                  and self.headers.get("x-api-key") == discover.API_KEY)
            if not ok:
                return self.answer(403, {"message": "Forbidden"})
            if shark.fail_reads:
                return self.answer(500, {"message": "broken"})
            if path == "/householdsEndUser":
                return self.answer(200, {"households": ["HH1"] if query == "userId=user123" else []})
            if path == "/devicesEndUserController/HH1/users/user123":
                return self.answer(200, {"items": [{"deviceId": "SND1"}]})
            if path == "/devicesEndUserController/HH1/devices/SND1":
                return self.answer(200, {
                    "deviceId": "SND1",
                    "metadata": {"deviceName": "WALL-E"},
                    "registry": {"Device_Model_Number": "UR26503CUS", "FW_VERSION": "V1.2.3",
                                 "Device_Serial_Num": SERIAL, "MAC_Address": MAC,
                                 "Battery_Serial_Num": "DSNX-SND1", "description": "a robot"},
                    "telemetry": {"Battery_Capacity": 87, "RSSI": 54},
                    "connectivityStatus": {"connected": True, "lastDisconnectedAt": "2026-12-18T10:00:00Z"},
                    "shadow": {"properties": {"reported": {
                        "Operating_Mode": {"value": 3}, "Power_Mode": {"value": 1},
                        "Charging_Status": {"value": 1}, "Robot_Room_List": {"value": "FLOOR1:Kitchen:Hall"}}}},
                })
            if path == "/devicesEndUserController/HH1/devices/SND1/property-files":
                return self.answer(200, {"count": 1, "files": [{"presignedUrl": discover.API + "/file/rooms"}]})
            return self.answer(404, {"message": "no such thing"})

    server = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def a_browser(shark, state_to_send=None, first=None):
    """Stands for the owner signing in: notes the challenge, then has the
    desktop hand the address back (optionally a wrong one first)."""
    def opener(url):
        asked = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
        shark.challenge = asked["code_challenge"][0]
        state = state_to_send or asked["state"][0]

        def later():
            time.sleep(0.3)
            if first:
                discover.handle(first)
                time.sleep(0.2)
            discover.handle(f"{discover.REDIRECT}?code={shark.code}&state={state}")
        threading.Thread(target=later, daemon=True).start()
        return True
    return opener


async def main():
    tmp = Path(tempfile.mkdtemp(prefix="walle-test-"))
    os.environ["XDG_RUNTIME_DIR"] = str(tmp / "run")
    (tmp / "run").mkdir()
    shark = Shark()
    server = stand_in(shark)
    base = f"http://127.0.0.1:{server.server_address[1]}"
    discover.AUTH = discover.API = base
    discover.HOME = tmp / "home"
    out = []
    discover.say = lambda *words: out.append(" ".join(str(w) for w in words))
    printed = lambda: "\n".join(out)
    token_file = discover.HOME / discover.TOKENS

    # --- the pieces ---
    verifier, challenge = discover.pkce()
    check("challenge is the hash of the verifier",
          challenge == base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode())
    url = discover.authorize_url("STATE", challenge)
    asked = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
    check("the sign-in address asks for a code with PKCE and a fresh login",
          asked["response_type"] == ["code"] and asked["code_challenge_method"] == ["S256"]
          and asked["redirect_uri"] == [discover.REDIRECT] and asked["prompt"] == ["login"]
          and asked["state"] == ["STATE"] and "password" not in url.lower())
    good = f"{discover.REDIRECT}?code=C&state=STATE"
    check("a good answer gives its code", discover.code_from(good, "STATE") == "C")
    for name, address in (
            ("another scheme", "https://evil.example/?code=C&state=STATE"),
            ("another sign-in's state", f"{discover.REDIRECT}?code=C&state=OTHER"),
            ("no state at all", f"{discover.REDIRECT}?code=C"),
            ("a refusal", f"{discover.REDIRECT}?error=access_denied&state=STATE"),
            ("no code", f"{discover.REDIRECT}?state=STATE"),
            ("not text", None)):
        try:
            discover.code_from(address, "STATE")
            check(f"refused: {name}", False)
        except ValueError:
            check(f"refused: {name}", True)

    shown = discover.masked("", {"Device_Serial_Num": SERIAL, "lan_ip": "192.168.68.67", "description": "a robot",
                                 "connected": True, "MAC_Address": MAC, "deep": {"household_id": "HH-123456789"}})
    check("serials, addresses and ids are masked, plain words are not",
          SERIAL not in json.dumps(shown) and "192.168.68.67" not in json.dumps(shown)
          and "HH-123456789" not in json.dumps(shown) and MAC not in json.dumps(shown)
          and shown["description"] == "a robot" and shown["connected"] is True, json.dumps(shown))
    check("a masked value still shows its last four", shown["MAC_Address"].endswith("6c:ec>") or "c:ec" in shown["MAC_Address"])

    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=10)) as session:
        # --- not signed in ---
        try:
            await discover.read(session)
            check("a read before signing in is refused", False)
        except RuntimeError as e:
            check("a read before signing in is refused", "signin" in str(e))

        # --- nothing comes back ---
        out.clear()
        rc = await discover.signin(session, handler=False, opener=lambda u: True, wait_s=1)
        check("a sign-in nobody finishes changes nothing", rc == 1 and not token_file.exists()
              and "authorization_code" not in shark.token_calls)

        # --- signing in, with a stray answer first ---
        out.clear()
        stray = f"{discover.REDIRECT}?code=STOLEN&state=somebody-elses"
        rc = await discover.signin(session, handler=False, opener=a_browser(shark, first=stray), wait_s=10)
        kept = json.loads(token_file.read_text()) if token_file.exists() else {}
        check("signed in through the stand-in", rc == 0 and kept.get("auth0_refresh_token") == "REFRESH-ONE-secret")
        check("the token file is shark2mqtt's shape",
              set(kept) == {"auth0_refresh_token", "auth0_id_token", "auth0_access_token", "ayla_access_token",
                            "ayla_refresh_token", "ayla_token_expiry", "saved_at"})
        check("only the owner can read it",
              stat.S_IMODE(token_file.stat().st_mode) == 0o600 and stat.S_IMODE(discover.HOME.stat().st_mode) == 0o700)
        check("the stray answer was said and passed over", "another sign-in" in printed())
        check("no token and no code on the screen",
              not any(s in printed() for s in ("REFRESH-ONE", "ACCESS-A", shark.code, "STOLEN", kept.get("auth0_id_token", "x"))))
        check("the socket is gone afterwards", not discover.sock_path().exists())

        # --- reading ---
        out.clear()
        shark.seen.clear()
        rc = await discover.read(session)
        text = printed()
        api_calls = [s for s in shark.seen if not s[1].startswith("/oauth/")]
        check("the read finds WALL-E", rc == 0 and "WALL-E" in text and "UR26503CUS" in text and "V1.2.3" in text)
        check("rooms come from the room file, by the owner's names", "Kitchen, Hall" in text and "Stairs" not in text)
        check("what he reports is shown", "Power_Mode: 1" in text and "Battery_Capacity: 87" in text)
        check("the service was only ever asked with GET",
              bool(api_calls) and all(method == "GET" for method, _, _ in api_calls), str(api_calls))
        check("no token went to where the room file is kept",
              [had for method, path, had in shark.seen if path == "/file/rooms"] == [False])
        check("serial and MAC are not on the screen in full", SERIAL not in text and MAC not in text and "HH1" not in text)
        check("no token on the screen", "secret" not in text and kept["auth0_id_token"] not in text)
        saved = sorted(discover.HOME.glob("discovery-*.json"))
        check("the whole answer is kept, for the owner only",
              len(saved) == 1 and stat.S_IMODE(saved[0].stat().st_mode) == 0o600
              and SERIAL in saved[0].read_text() and "secret" not in saved[0].read_text())
        check("a token that is still good is not renewed", shark.token_calls.count("refresh_token") == 0)

        # --- the watcher is real: a write is noticed ---
        class Writes(discover.ReadOnly):
            async def get(self, path):
                async with self.session.patch(discover.API + path, headers=self.headers(), json={}) as r:
                    raise RuntimeError(f"answered {r.status}")
        shark.seen.clear()
        try:
            await Writes(session, kept["auth0_id_token"]).get("/devicesEndUserController/HH1/devices/SND1")
        except RuntimeError:
            pass
        check("broken on purpose: a write to the service would be seen by this test",
              any(method != "GET" for method, _, _ in shark.seen))

        # --- an old token is renewed, and the new one kept ---
        stale = dict(kept, auth0_id_token=jwt(exp=time.time() - 10, salt="old"))
        discover.write_private(token_file, json.dumps(stale))
        out.clear()
        rc = await discover.read(session)
        now = json.loads(token_file.read_text())
        check("a token that has run out is renewed and the new sign-in kept",
              rc == 0 and now["auth0_refresh_token"] == "REFRESH-TWO-secret"
              and now["auth0_id_token"] != stale["auth0_id_token"] and "secret" not in printed())

        # --- the service failing is said, without ids ---
        shark.fail_reads = True
        try:
            await discover.read(session)
            check("a failing service stops the read", False)
        except RuntimeError as e:
            check("a failing service stops the read, naming no id", "500" in str(e) and "user123" not in str(e) and "HH1" not in str(e))
        shark.fail_reads = False

        # --- a sign-in SharkNinja has ended ---
        dead = dict(now, auth0_refresh_token="REVOKED", auth0_id_token=jwt(exp=time.time() - 10))
        discover.write_private(token_file, json.dumps(dead))
        try:
            await discover.read(session)
            check("an ended sign-in is said plainly", False)
        except RuntimeError as e:
            check("an ended sign-in is said plainly", "403" in str(e) and "REVOKED" not in str(e))

        # --- signing out ---
        discover.write_private(token_file, json.dumps(now))
        out.clear()
        rc = await discover.signout(session)
        check("signing out ends it at SharkNinja and removes the file",
              rc == 0 and shark.revoked == ["REFRESH-TWO-secret"] and not token_file.exists()
              and "secret" not in printed())

    # --- the desktop's handler is put back exactly ---
    home = tmp / "desk"
    (home / ".config").mkdir(parents=True)
    (home / "bin").mkdir()
    apps = home / ".config" / "mimeapps.list"
    apps.write_bytes(b"[Default Applications]\ntext/html=firefox.desktop\n")
    fake = home / "bin" / "xdg-mime"
    fake.write_text('#!/bin/sh\nprintf "%s=%s\\n" "$3" "$2" >> "$XDG_CONFIG_HOME/mimeapps.list"\n')
    fake.chmod(0o755)
    # Chrome's route (the desktop's "open with" service) wants the helper
    # listed for the scheme, not only the default: the list is this cache.
    lister = home / "bin" / "update-desktop-database"
    lister.write_text('#!/bin/sh\ngrep -h "^MimeType=" "$1"/*.desktop > "$1/mimeinfo.cache"\n')
    lister.chmod(0o755)
    cache = home / ".local/share/applications" / "mimeinfo.cache"
    cache.parent.mkdir(parents=True)
    cache.write_bytes(b"[MIME Cache]\nold=1\n")
    before_env = {k: os.environ.get(k) for k in ("HOME", "PATH", "XDG_CONFIG_HOME")}
    os.environ.update(HOME=str(home), PATH=f"{home / 'bin'}:{before_env['PATH']}", XDG_CONFIG_HOME=str(home / ".config"))
    try:
        with discover.Handler() as h:
            entry = home / ".local/share/applications" / discover.HANDLER
            during = apps.read_text()
            wrote = entry.read_text() if entry.exists() else ""
            listed = cache.read_text()
        check("while signing in, the app's scheme comes here",
              h.on and discover.MIME in during and " handle %u" in wrote and discover.MIME in wrote)
        check("and the helper is listed for it, not hidden, as the desktop's own opener needs",
              h.listed and discover.MIME in listed and "NoDisplay" not in wrote)
        check("afterwards the desktop is exactly as it was",
              apps.read_bytes() == b"[Default Applications]\ntext/html=firefox.desktop\n" and not entry.exists()
              and cache.read_bytes() == b"[MIME Cache]\nold=1\n")
        apps.unlink()
        cache.unlink()
        with discover.Handler():
            pass
        check("and a settings file or a list that was not there is not left behind",
              not apps.exists() and not cache.exists())
    finally:
        for k, v in before_env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v

    with discover.quiet_terminal():
        pass
    check("no terminal, no trouble", True)
    server.shutdown()


if __name__ == "__main__":
    asyncio.run(main())
    print(f"\n{len(FAILED)} failed" if FAILED else "\nall passed")
    sys.exit(1 if FAILED else 0)
