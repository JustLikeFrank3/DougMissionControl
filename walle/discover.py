#!/usr/bin/env python3
"""WALL-E: read-only discovery of the robot's record at SharkNinja.

Run on the workstation by the owner. Nothing is installed anywhere and
nothing is written to SharkNinja: the service is asked with GET and with
nothing else, and the test breaks that on purpose to prove it is watched.

  signin   the owner signs in on SharkNinja's own page, in his own browser.
           The page hands back a one-time code; it is exchanged for the
           token file shark2mqtt reads (TOKENS below, 0600). No password
           passes through this program and none is asked for.
  read     households, robots, what each reports, the room list. A summary
           with serials masked is printed; the whole answer is kept beside
           the token file (0600) for the design work.
  signout  ends this sign-in at SharkNinja and removes the token file.
  handle   what the desktop runs when the browser hands the code back.

The HTTP client is aiohttp, the one shark2mqtt itself uses, saying what it
is. SharkNinja's login host turns Python's built-in client away (Cloudflare
error 1010, seen 2026-12-18); this is not dressed up as anything else.

See docs/fleet/walle.md.
"""

import asyncio
import base64
import contextlib
import hashlib
import json
import os
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
import termios
import time
import urllib.parse
import webbrowser
from pathlib import Path

# SharkNinja's US service, as shark2mqtt c1036799 has it (src/const.py). The
# client id and the API key are the SharkClean app's own.
AUTH = "https://login.sharkninja.com"
API = "https://stakra.slatra.thor.skegox.com"
CLIENT_ID = "wsguxrqm77mq4LtrTrwg8ZJUxmSrexGi"
API_KEY = "QQdbSrgicK2PxvACI1a2P5AN2xgO78Lw1VvnYczb"
SCHEME = "com.sharkninja.shark"
REDIRECT = f"{SCHEME}://login.sharkninja.com/ios/com.sharkninja.shark/callback"
SCOPES = "openid email profile offline_access"

HOME = Path(os.environ.get("WALLE_HOME") or Path.home() / ".config" / "walle")
TOKENS = "shark2mqtt_tokens.json"   # shark2mqtt's own name and format
WAIT_S = 600
HANDLER = "walle-signin.desktop"
MIME = f"x-scheme-handler/{SCHEME}"

# Shown by name and length only, never by value.
MASKED = ("serial", "dsn", "snd", "mac", "ssid", "ipaddr", "token", "key", "url",
          "household", "userid", "email", "deviceid", "floor")


def say(*words):
    print(*words, flush=True)


# --- the token file --------------------------------------------------------

def write_private(path, text):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(tmp)
        raise


def load_tokens():
    try:
        got = json.loads((HOME / TOKENS).read_text())
    except (OSError, ValueError):
        return None
    return got if isinstance(got, dict) else None


def save_tokens(answer, old=None):
    """Keep what the token endpoint answered, in shark2mqtt's TokenData form."""
    kept = {
        "auth0_refresh_token": answer.get("refresh_token") or (old or {}).get("auth0_refresh_token"),
        "auth0_id_token": answer.get("id_token"),
        "auth0_access_token": answer.get("access_token"),
        "ayla_access_token": None,
        "ayla_refresh_token": None,
        "ayla_token_expiry": None,
        "saved_at": time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime()),
    }
    write_private(HOME / TOKENS, json.dumps(kept, indent=2))
    return kept


def claims(jwt):
    """What a token says about itself. Read, not verified: it came straight
    from the endpoint over TLS and is only used to find the user id."""
    try:
        part = jwt.split(".")[1]
        got = json.loads(base64.urlsafe_b64decode(part + "=" * (-len(part) % 4)))
        return got if isinstance(got, dict) else {}
    except (AttributeError, IndexError, ValueError):
        return {}


# --- signing in ------------------------------------------------------------

def pkce():
    verifier = secrets.token_urlsafe(32)
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    return verifier, base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")


def authorize_url(state, challenge):
    return AUTH + "/authorize?" + urllib.parse.urlencode({
        "response_type": "code",
        "code_challenge_method": "S256",
        "code_challenge": challenge,
        "client_id": CLIENT_ID,
        "redirect_uri": REDIRECT,
        "scope": SCOPES,
        "state": state,
        "prompt": "login",
    })


def code_from(address, state):
    """The one-time code in what the browser was sent to, or a ValueError
    that says why not. An answer to somebody else's question (another
    state) is never taken."""
    if not isinstance(address, str) or not address.startswith(SCHEME + "://"):
        raise ValueError("that is not the address SharkNinja hands back")
    said = urllib.parse.parse_qs(urllib.parse.urlparse(address).query)
    if (said.get("state") or [""])[0] != state:
        raise ValueError("that answer belongs to another sign-in, not this one")
    if said.get("error"):
        why = (said.get("error_description") or said["error"])[0]
        raise ValueError(f"SharkNinja refused the sign-in: {why[:200]}")
    code = (said.get("code") or [""])[0]
    if not code:
        raise ValueError("no code in that address")
    return code


def sock_path():
    return Path(os.environ.get("XDG_RUNTIME_DIR") or HOME) / "walle-signin.sock"


def handle(address):
    """Run by the desktop with the address the browser was sent to. Passes
    it to the waiting sign-in and keeps nothing."""
    with socket.socket(socket.AF_UNIX) as s:
        s.settimeout(5)
        s.connect(str(sock_path()))
        s.sendall(address.encode()[:4096])
    return 0


class Handler:
    """For the length of one sign-in, the desktop sends the app's address
    scheme here. Put back exactly as it was afterwards."""

    def __init__(self):
        self.entry = Path.home() / ".local/share/applications" / HANDLER
        self.apps = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "mimeapps.list"
        self.cache = self.entry.parent / "mimeinfo.cache"
        self.before = None
        self.cache_before = None
        self.listed = False
        self.on = False

    def __enter__(self):
        if not shutil.which("xdg-mime"):
            return self
        self.before = self.apps.read_bytes() if self.apps.exists() else None
        self.entry.parent.mkdir(parents=True, exist_ok=True)
        self.cache_before = self.cache.read_bytes() if self.cache.exists() else None
        self.entry.write_text(
            "[Desktop Entry]\nType=Application\nName=WALL-E sign-in\n"
            f"Exec={sys.executable} {Path(__file__).resolve()} handle %u\n"
            f"MimeType={MIME};\n")
        # Chrome asks the desktop's own "open with" service, and that service
        # only offers a program listed for the address scheme. The list is
        # this cache: being the default is not enough (seen 19 December).
        tool = shutil.which("update-desktop-database")
        if tool:
            self.listed = subprocess.run(
                [tool, str(self.entry.parent)], capture_output=True).returncode == 0
        done = subprocess.run(["xdg-mime", "default", HANDLER, MIME], capture_output=True)
        self.on = done.returncode == 0
        return self

    def __exit__(self, *_):
        with contextlib.suppress(OSError):
            self.entry.unlink()
        if self.listed:
            try:
                if self.cache_before is None:
                    self.cache.unlink(missing_ok=True)
                else:
                    self.cache.write_bytes(self.cache_before)
            except OSError:
                say(f"Could not put {self.cache} back: run update-desktop-database on its folder.")
        if not self.on:
            return
        try:
            if self.before is None:
                self.apps.unlink()
            else:
                self.apps.write_bytes(self.before)
        except OSError:
            say(f"Could not put {self.apps} back: remove the line naming {HANDLER} from it.")


@contextlib.contextmanager
def quiet_terminal():
    """What is pasted while waiting is not shown on the screen."""
    try:
        fd = sys.stdin.fileno()
        was = termios.tcgetattr(fd)
    except (OSError, ValueError, termios.error):
        yield
        return
    now = termios.tcgetattr(fd)
    now[3] &= ~termios.ECHO
    termios.tcsetattr(fd, termios.TCSADRAIN, now)
    try:
        yield
    finally:
        termios.tcsetattr(fd, termios.TCSADRAIN, was)


async def wait_for_address(state, wait_s=WAIT_S):
    """The address the browser was sent to: from the desktop (handle), or
    pasted here. Wrong answers are said and waited past; time runs out."""
    loop = asyncio.get_running_loop()
    got = loop.create_future()

    def offer(address):
        try:
            code = code_from(address.strip(), state)
        except ValueError as e:
            say(f"  ({e}; still waiting)")
            return
        if not got.done():
            got.set_result(code)

    async def from_desktop(reader, writer):
        data = await reader.read(4096)
        writer.close()
        offer(data.decode(errors="replace"))

    path = sock_path()
    with contextlib.suppress(OSError):
        path.unlink()
    old = os.umask(0o177)
    try:
        server = await asyncio.start_unix_server(from_desktop, path=str(path))
    finally:
        os.umask(old)
    pasted = False

    def from_keyboard():
        line = sys.stdin.readline()
        if line:
            offer(line)
        else:                       # nobody at the keyboard: stop listening
            loop.remove_reader(sys.stdin)

    with contextlib.suppress(OSError, ValueError, NotImplementedError):
        loop.add_reader(sys.stdin, from_keyboard)
        pasted = True
    try:
        return await asyncio.wait_for(got, wait_s)
    finally:
        if pasted:
            with contextlib.suppress(OSError, ValueError):
                loop.remove_reader(sys.stdin)
        server.close()
        with contextlib.suppress(OSError):
            path.unlink()


async def token_call(session, body):
    """One question to the token endpoint. The answer, or a RuntimeError
    with SharkNinja's reason and nothing of ours in it."""
    async with session.post(AUTH + "/oauth/token", json=body) as r:
        try:
            answer = await r.json(content_type=None)
        except ValueError:
            answer = {}
        if r.status != 200 or not isinstance(answer, dict) or "id_token" not in answer:
            why = answer.get("error_description") or answer.get("error") if isinstance(answer, dict) else ""
            raise RuntimeError(f"SharkNinja's sign-in service said {r.status}: {str(why or 'no reason given')[:200]}")
        return answer


def new_window(url):
    """A window of its own, in front: a tab in a window on another desktop is not found."""
    return webbrowser.open(url, new=1)


async def signin(session, handler=True, opener=new_window, wait_s=WAIT_S):
    state = secrets.token_urlsafe(16)
    verifier, challenge = pkce()
    url = authorize_url(state, challenge)
    with (Handler() if handler else contextlib.nullcontext()) as h, quiet_terminal():
        say("Sign in to SharkClean in the browser window that opens.")
        say("It is SharkNinja's own page; your password goes to them and nowhere else.")
        say("If no window opens, open this address yourself:\n\n  " + url + "\n")
        if h is not None and h.on:
            say('When the browser asks to open "WALL-E sign-in" or "xdg-open", allow it:')
            say("that hands the code back here.")
        say("If the page then seems to do nothing, copy the address that begins")
        say(f"  {SCHEME}://  (browser console or network tab), paste it here and press Enter.")
        say(f"Waiting up to {wait_s // 60} minutes...")
        opener(url)
        try:
            code = await wait_for_address(state, wait_s)
        except asyncio.TimeoutError:
            say("Nothing came back. Nothing was changed.")
            return 1
    answer = await token_call(session, {
        "grant_type": "authorization_code", "client_id": CLIENT_ID,
        "code_verifier": verifier, "code": code, "redirect_uri": REDIRECT,
    })
    kept = save_tokens(answer)
    if not kept["auth0_refresh_token"]:
        say("Signed in, but SharkNinja gave no renewable token: the bridge could not keep this.")
    say(f"Signed in. Kept in {HOME / TOKENS} (only you can read it).")
    return 0


async def fresh_id_token(session):
    tokens = load_tokens()
    if not tokens:
        raise RuntimeError("not signed in yet: run `signin` first")
    idt = tokens.get("auth0_id_token")
    if idt and claims(idt).get("exp", 0) - time.time() > 300:
        return idt
    if not tokens.get("auth0_refresh_token"):
        raise RuntimeError("the sign-in has run out: run `signin` again")
    answer = await token_call(session, {
        "grant_type": "refresh_token", "client_id": CLIENT_ID,
        "refresh_token": tokens["auth0_refresh_token"],
    })
    return save_tokens(answer, tokens)["auth0_id_token"]   # kept before it is used


async def signout(session):
    tokens = load_tokens()
    if not tokens:
        say("Not signed in.")
        return 0
    if tokens.get("auth0_refresh_token"):
        async with session.post(AUTH + "/oauth/revoke", json={
                "client_id": CLIENT_ID, "token": tokens["auth0_refresh_token"]}) as r:
            say("Ended at SharkNinja." if r.status == 200
                else f"SharkNinja answered {r.status}: the sign-in may still stand there.")
    (HOME / TOKENS).unlink(missing_ok=True)
    say("Token file removed.")
    return 0


# --- reading ---------------------------------------------------------------

class ReadOnly:
    """SharkNinja's service, asked with GET and nothing else. There is no
    other verb in this class and nothing else in this file talks to it."""

    def __init__(self, session, id_token):
        self.session = session
        self.id_token = id_token

    def headers(self):
        # As shark2mqtt sends them (src/skegox_api.py): the service wants
        # these headers present and, by upstream's account, checks only the
        # bearer token and the API key.
        now = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
        return {
            "Authorization": f"Bearer {self.id_token}",
            "content-type": "application/json",
            "x-api-key": API_KEY,
            "x-iotn-request-signature": (
                f"SN-HMAC-SHA256 Credential=x/{now}/*/end-user-api/sn_request, "
                f"SignedHeaders=host;x-sn-date;x-sn-nonce, Signature={secrets.token_hex(32)}"),
            "x-iotn-caller": "ENDUSER_MOBILEAPP",
            "x-sn-nonce": secrets.token_hex(16),
            "x-sn-date": now,
        }

    async def get(self, path):
        async with self.session.get(API + path, headers=self.headers()) as r:
            if r.status >= 300:
                first = path.strip("/").split("/")[0].split("?")[0]
                raise RuntimeError(f"SharkNinja answered {r.status} to a read under /{first}")
            return await r.json(content_type=None)

    async def fetch(self, url):
        """A file SharkNinja pointed to (the room file), with no token sent
        to wherever it is kept."""
        if not isinstance(url, str) or not url.startswith(("https://", API)):
            return None, ""
        async with self.session.get(url) as r:
            host = urllib.parse.urlparse(url).hostname or ""
            if r.status >= 300:
                return None, host
            return await r.content.read(4 * 1024 * 1024), host


def masked(key, value):
    plain = key.lower().replace("_", "")
    named = any(word in plain for word in MASKED) or key.lower() in ("ip", "lan_ip") or key.lower().endswith("_ip")
    if named and isinstance(value, (str, int)) and not isinstance(value, bool):
        text = str(value)
        return f"<{len(text)} characters, ends {text[-4:]}>" if len(text) > 6 else "<masked>"
    if isinstance(value, dict):
        return {k: masked(k, v) for k, v in value.items()}
    if isinstance(value, list):
        return [masked(key, v) for v in value[:20]]
    if isinstance(value, str) and len(value) > 120:
        return value[:117] + "..."
    return value


def reported(device):
    props = ((device.get("shadow") or {}).get("properties") or {}).get("reported") or {}
    return {k: (v.get("value", v) if isinstance(v, dict) else v) for k, v in props.items()}


def rooms_from(room_file):
    """Room names as SharkClean shows them, from the room file (shark2mqtt's
    parse_mard): the name the owner gave, else the robot's own."""
    try:
        parsed = json.loads(room_file.decode("utf-8"))
    except (AttributeError, UnicodeDecodeError, ValueError):
        return []
    rooms = []
    for area in parsed.get("areas", []) if isinstance(parsed, dict) else []:
        if not isinstance(area, dict) or not str(area.get("area_meta_data", "")).startswith("UserRoom:"):
            continue
        name = area.get("user_room_name") or area.get("robot_room_name")
        if name:
            rooms.append(str(name)[:64])
    return rooms


async def read(session):
    api = ReadOnly(session, await fresh_id_token(session))
    sub = str(claims(api.id_token).get("sub", ""))
    user = sub.split("|", 1)[1] if "|" in sub else sub
    if not user:
        raise RuntimeError("the sign-in does not say who it is for")
    found = {"read_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "robots": []}
    user = urllib.parse.quote(user, safe="")
    households = (await api.get(f"/householdsEndUser?userId={user}")).get("households") or []
    found["households"] = len(households)
    if not households:
        say("This account has no household on SharkNinja's current service.")
        say("It may still be on the older (Ayla) one, which this script does not read.")
        return 2
    household = households[0]
    listed = await api.get(f"/devicesEndUserController/{household}/users/{user}")
    items = listed.get("items", listed) if isinstance(listed, dict) else listed
    for item in items if isinstance(items, list) else [items]:
        ident = (item or {}).get("deviceId") or (item or {}).get("snd")
        if not ident:
            continue
        device = await api.get(f"/devicesEndUserController/{household}/devices/{ident}")
        robot = {"record": device, "rooms": [], "room_file_host": ""}
        try:
            wrapper = await api.get(
                f"/devicesEndUserController/{household}/devices/{ident}/property-files?properties=MARD")
            files = wrapper.get("files") if isinstance(wrapper, dict) else None
            if files:
                body, robot["room_file_host"] = await api.fetch(files[0].get("presignedUrl"))
                robot["rooms"] = rooms_from(body)
        except RuntimeError as e:
            robot["room_file_error"] = str(e)
        found["robots"].append(robot)

    kept = HOME / time.strftime("discovery-%Y%m%d-%H%M%S.json", time.gmtime())
    write_private(kept, json.dumps(found, indent=1))
    say(f"{len(households)} household(s), {len(found['robots'])} robot(s). Whole answer kept in {kept} (only you can read it).\n")
    for robot in found["robots"]:
        device = robot["record"]
        meta, registry = device.get("metadata") or {}, device.get("registry") or {}
        seen, live = reported(device), device.get("telemetry") or {}
        say(f"== {meta.get('deviceName', '(no name)')}  model {registry.get('Device_Model_Number', '?')}"
            f"  firmware {registry.get('FW_VERSION', '?')}")
        say("   connectivity:", json.dumps(masked("", device.get("connectivityStatus") or {})))
        for name in ("Battery_Capacity", "Charging_Status", "DockedStatus", "Operating_Mode",
                     "Power_Mode", "Error_Code", "RSSI"):
            if name in live or name in seen:
                say(f"   {name}: {live.get(name, seen.get(name))!r}")
        say("   rooms:", ", ".join(robot["rooms"]) or "(none in the room file)",
            "| Robot_Room_List present:", "Robot_Room_List" in seen,
            "| AreasToClean_V3 present:", "AreasToClean_V3" in seen)
        say("   room file kept at host:", robot["room_file_host"] or "(not fetched)")
        say("   registry:", json.dumps(masked("", registry)))
        say("   telemetry:", json.dumps(masked("", live)))
        say("   reports:", ", ".join(sorted(seen)))
        say("   top level:", ", ".join(sorted(device)), "\n")
    return 0


# --- command line ----------------------------------------------------------

async def run(argv):
    import aiohttp   # here, so `handle` (run by the desktop) needs nothing
    what = argv[0] if argv else ""
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=30)) as session:
        if what == "signin":
            return await signin(session, handler="--no-handler" not in argv)
        if what == "read":
            return await read(session)
        if what == "signout":
            return await signout(session)
    say(__doc__)
    return 2


def main(argv):
    if argv[:1] == ["handle"] and len(argv) == 2:
        return handle(argv[1])
    try:
        return asyncio.run(run(argv))
    except RuntimeError as e:
        say(f"Stopped: {e}")
        return 1
    except KeyboardInterrupt:
        say("\nStopped. Nothing was changed.")
        return 130


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
