#!/usr/bin/env python3
# boot-agent.py — tiny LAN control endpoint on :9108 (Linux), the mirror of
# windows/boot-agent.ps1: lets the Pi reboot this machine into Windows
# without depending on the ssh forced-command key.
#
#   GET /status                  -> 200 "linux"
#   GET /reboot?token=<token>    -> 200 "rebooting", then boot-to-windows
#   GET /shutdown?token=<token>  -> 200 "powering off", then systemctl poweroff
#   POST /save?token=<token>&name=<file>.md, the file base64 in the body
#                                -> 200 "<where it was saved>": a file for the
#                                   desktop user, into ~/Downloads (the Douglas
#                                   Papers' transcript, sent from the deck)
#
# Token: first line of /etc/flightsim/boot-agent.token (created by
# linux/setup.sh, mirrored into /etc/flightsim/boot.env on the Pi as
# LINUX_AGENT_TOKEN). A missing or empty token file refuses /reboot
# outright — a half-finished install must never leave an unauthenticated
# reboot endpoint listening on the LAN.
#
# Like the Windows agent, this is a hand-rolled listener on a LAN port:
# fine behind a home router, not something to expose to the internet.
import base64
import binascii
import hmac
import os
import pwd
import re
import subprocess
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlparse

PORT = int(os.environ.get("FLIGHTSIM_BOOT_PORT", "9108"))
# Overridable so tests can exercise the auth matrix without rebooting.
BOOT_CMD = os.environ.get("FLIGHTSIM_BOOT_CMD", "/usr/local/bin/boot-to-windows")
# Same override, same reason: a test must be able to exercise the auth matrix
# without taking the machine down.
POWEROFF_CMD = os.environ.get(
    "FLIGHTSIM_POWEROFF_CMD", "/usr/bin/systemctl poweroff -i").split()
TOKEN_FILE = os.environ.get("FLIGHTSIM_TOKEN_FILE", "/etc/flightsim/boot-agent.token")
# Whose Downloads /save writes to: set by linux/setup.sh to the user who ran it.
DESKTOP_USER = os.environ.get("FLIGHTSIM_DESKTOP_USER", "")
# For tests: a folder in place of the user's Downloads.
SAVE_DIR = os.environ.get("FLIGHTSIM_SAVE_DIR", "")
SAVE_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,79}\.md")
SAVE_MOST = 32 * 1024 * 1024          # base64 characters, not bytes of the file


def desktop_user():
    try:
        return pwd.getpwnam(DESKTOP_USER) if DESKTOP_USER else pwd.getpwuid(1000)
    except KeyError:
        return None


def save_download(name, data):
    """Write data as name in the desktop user's Downloads, owned by them,
    never over a file that is there already (name-2.md, name-3.md...).
    Returns the path."""
    user = pwd.getpwuid(os.getuid()) if SAVE_DIR else desktop_user()
    if user is None:
        raise LookupError("no desktop user")
    folder = SAVE_DIR or os.path.join(user.pw_dir, "Downloads")
    if not os.path.isdir(folder):
        os.makedirs(folder, mode=0o755)
        os.chown(folder, user.pw_uid, user.pw_gid)
    stem = name[:-3]
    for n in range(1, 100):
        path = os.path.join(folder, name if n == 1 else f"{stem}-{n}.md")
        try:
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o644)
        except FileExistsError:
            continue
        try:
            os.fchown(fd, user.pw_uid, user.pw_gid)
            os.write(fd, data)
        finally:
            os.close(fd)
        return path
    raise FileExistsError(name)


def read_token():
    """Re-read per request so a rotated token takes effect without a restart."""
    try:
        with open(TOKEN_FILE) as fh:
            return fh.readline().strip()
    except OSError:
        return ""


class BootHandler(BaseHTTPRequestHandler):
    server_version = "flightsim-boot-agent"

    def _respond(self, code, body):
        payload = (body + "\n").encode()
        self.send_response(code)
        self.send_header("Content-Type", "text/plain")
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(payload)

    def do_GET(self):
        parsed = urlparse(self.path)

        # "/" included: the Pi's liveness probe may hit the root path. Reads
        # only, so both stay unauthenticated.
        if parsed.path in ("/", "/status"):
            self._respond(200, "linux")
            return

        # /shutdown, not just /reboot. The panel could start this machine and
        # send it to the other OS but never stop it, so the desk was left with
        # a touchscreen that could only ever turn things ON.
        if parsed.path in ("/reboot", "/shutdown"):
            token = read_token()
            supplied = parse_qs(parsed.query).get("token", [""])[0]
            if not token or not hmac.compare_digest(supplied, token):
                self._respond(403, "forbidden")
                return
            off = parsed.path == "/shutdown"
            # Answer BEFORE acting: both commands can take the machine down
            # before a response written afterwards ever reaches the caller.
            self._respond(200, "powering off" if off else "rebooting")
            try:
                self.wfile.flush()
            except OSError:
                pass
            subprocess.Popen(
                POWEROFF_CMD if off else [BOOT_CMD],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
            )
            return

        self._respond(404, "not found")

    def do_POST(self):
        parsed = urlparse(self.path)
        if parsed.path != "/save":
            self._respond(404, "not found")
            return
        query = parse_qs(parsed.query)
        token = read_token()
        supplied = query.get("token", [""])[0]
        if not token or not hmac.compare_digest(supplied, token):
            self._respond(403, "forbidden")
            return
        name = query.get("name", [""])[0]
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = -1
        if not SAVE_NAME.fullmatch(name) or not 0 < length <= SAVE_MOST:
            self._respond(400, "bad request")
            return
        try:
            data = base64.b64decode(self.rfile.read(length), validate=True)
        except (binascii.Error, ValueError):
            self._respond(400, "bad request")
            return
        try:
            path = save_download(name, data)
        except (OSError, LookupError) as e:
            self._respond(500, "not saved: " + type(e).__name__)
            return
        self._respond(200, path)

    def log_message(self, fmt, *args):
        # Onto stderr -> journald. Rejected reboot attempts are worth seeing.
        print("boot-agent: %s - %s" % (self.address_string(), fmt % args), flush=True)


if __name__ == "__main__":
    HTTPServer(("0.0.0.0", PORT), BootHandler).serve_forever()
