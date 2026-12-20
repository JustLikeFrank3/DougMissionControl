#!/usr/bin/env python3
"""Tests for egress.py, the bridge's only way out.

The proxy runs for real on loopback. Looking a name up and reaching the far
side are stood in for: the lookup answers what the test tells it, and the
"far side" is a small server on loopback that says its name back. So the
rules are the real ones (the list, the port, the method, which addresses
count as public) and nothing here leaves the machine.

Run:  python3 walle/test_egress.py
"""
import asyncio
import contextlib
import io
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import egress  # noqa: E402

FAILED = []
HOSTS = ["login.sharkninja.com", "stakra.slatra.thor.skegox.com", "files.example-storage.com"]
PUBLIC = "93.184.216.34"


def check(name, ok):
    print(("ok   " if ok else "FAIL ") + name)
    if not ok:
        FAILED.append(name)


class World:
    """What the proxy sees outside itself: answers to lookups, and one far side."""

    def __init__(self):
        self.answers = {h: [PUBLIC] for h in HOSTS}
        self.looked_up, self.dialled = [], []
        self.far_port = None

    async def lookup(self, name):
        self.looked_up.append(name)
        if name not in self.answers:
            raise OSError("no such name")
        return self.answers[name]

    async def dial(self, address, port):
        self.dialled.append((address, port))
        return await asyncio.open_connection("127.0.0.1", self.far_port)

    async def far(self, reader, writer):
        try:
            while True:
                data = await reader.read(1024)
                if not data:
                    break
                writer.write(b"far heard: " + data)
                await writer.drain()
        finally:
            writer.close()


async def ask(port, request, then=b"", wait=2.0):
    """Send a request; return (status line, whatever came after the blank line)."""
    reader, writer = await asyncio.open_connection("127.0.0.1", port)
    try:
        writer.write(request)
        await writer.drain()
        try:
            head = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), wait)
        except (asyncio.IncompleteReadError, asyncio.TimeoutError, ConnectionError):
            return "", b""
        status = head.split(b"\r\n")[0].decode()
        back = b""
        if then:
            writer.write(then)
            await writer.drain()
            with contextlib.suppress(asyncio.TimeoutError):
                back = await asyncio.wait_for(reader.read(1024), wait)
        return status, back
    finally:
        writer.close()


def connect(target):
    return f"CONNECT {target} HTTP/1.1\r\nHost: {target}\r\n\r\n".encode()


async def run():
    world = World()
    far = await asyncio.start_server(world.far, "127.0.0.1", 0)
    world.far_port = far.sockets[0].getsockname()[1]
    eg = egress.Egress(HOSTS, lookup=world.lookup, dial=world.dial)
    server = await asyncio.start_server(eg.handle, "127.0.0.1", 0, limit=egress.MAX_HEAD)
    port = server.sockets[0].getsockname()[1]
    logged = io.StringIO()

    with contextlib.redirect_stderr(logged):
        status, back = await ask(port, connect("login.sharkninja.com:443"), b"hello")
        await asyncio.sleep(0.1)
    check("a listed name on 443 is let through, and bytes pass both ways",
          status == "HTTP/1.1 200 Connection established" and back == b"far heard: hello"
          and world.dialled == [(PUBLIC, 443)])
    check("and the journal names it", "login.sharkninja.com closed" in logged.getvalue())

    with contextlib.redirect_stderr(logged):
        status, _ = await ask(port, connect("LOGIN.SharkNinja.com:443"), b"x")
    check("capitals in the name make no difference", status.startswith("HTTP/1.1 200"))

    world.dialled.clear()
    world.looked_up.clear()
    not_listed = ["example.com:443", "login.sharkninja.com:80", "login.sharkninja.com:8443",
                  "login.sharkninja.com", "login.sharkninja.com.:443", "login.sharkninja.com.evil.com:443",
                  "evil.com/login.sharkninja.com:443", "user@login.sharkninja.com:443",
                  "login.sharkninja.com:443:443", "192.168.1.20:443", "127.0.0.1:443", "[::1]:443",
                  "localhost:443", ":443", "login.sharkninja.com:0443", " login.sharkninja.com:443",
                  "sharkninja.com:443", "xlogin.sharkninja.com:443", "node1:443", "192.168.1.10:8088"]
    with contextlib.redirect_stderr(logged):
        got = [(await ask(port, connect(t)))[0] for t in not_listed]
    check("any other name, any other port, any trick with the name: refused, never looked up, never dialled",
          all(g.startswith("HTTP/1.1 403") or g.startswith("HTTP/1.1 405") or g == "" for g in got)
          and sum(g.startswith("HTTP/1.1 403") for g in got) >= len(not_listed) - 2
          and world.looked_up == [] and world.dialled == [])

    others = [b"GET http://login.sharkninja.com/ HTTP/1.1\r\nHost: login.sharkninja.com\r\n\r\n",
              b"GET / HTTP/1.1\r\nHost: login.sharkninja.com\r\n\r\n",
              b"POST http://login.sharkninja.com:443/oauth/token HTTP/1.1\r\n\r\n",
              b"connect login.sharkninja.com:443 HTTP/1.1\r\n\r\n",
              b"CONNECT login.sharkninja.com:443 HTTP/2\r\n\r\n",
              b"CONNECT login.sharkninja.com:443\r\n\r\n",
              b"\x16\x03\x01\x02\x00\x01\x00\r\n\r\n"]
    with contextlib.redirect_stderr(logged):
        got = [(await ask(port, r))[0] for r in others]
    check("anything that is not exactly a CONNECT is refused",
          all(g.startswith("HTTP/1.1 405") for g in got) and world.dialled == [])

    with contextlib.redirect_stderr(logged):
        long_one = await ask(port, b"CONNECT login.sharkninja.com:443 HTTP/1.1\r\nX: " + b"a" * 8000 + b"\r\n\r\n")
        was = egress.HEAD_S
        egress.HEAD_S = 0.2
        slow_one = await ask(port, b"CONNECT login.sharkninja.com:443 HTTP/1.1\r\n", wait=1.5)
        egress.HEAD_S = was
    check("a request that is too long, or never finishes, is refused",
          long_one[0].startswith("HTTP/1.1 400") and slow_one[0].startswith("HTTP/1.1 400") and world.dialled == [])

    inside = ["127.0.0.1", "10.1.2.3", "192.168.1.20", "192.168.1.10", "172.16.5.5", "169.254.169.254",
              "100.64.0.9", "0.0.0.0", "::1", "fe80::1", "fd7a:115c:a1e0::1", "::ffff:192.168.1.10",
              "224.0.0.251", "not an address"]
    check("this machine, the home network, the tailnet and the like are not public addresses",
          egress.public(inside) == [] and egress.public(["8.8.8.8", "::ffff:8.8.8.8"]) == ["8.8.8.8", "8.8.8.8"])
    check("nor is any IPv6 address: not one that carries a home address inside it, not a public one",
          egress.public(["64:ff9b::7f00:1", "64:ff9b::c0a8:4401", "2002:c0a8:4401::1", "2001:0:4136:e378:8000:63bf:3fff:fdd2",
                         "2606:4700:4700::1111", "2a00:1450:4001:81b::200e"]) == [])
    world.answers["login.sharkninja.com"] = ["192.168.1.10", "127.0.0.1", "100.64.0.9"]
    with contextlib.redirect_stderr(logged):
        status, _ = await ask(port, connect("login.sharkninja.com:443"))
    check("a listed name that points inside the house is refused and never dialled",
          status.startswith("HTTP/1.1 502") and world.dialled == [] and "no public address" in logged.getvalue())
    world.answers["login.sharkninja.com"] = ["10.0.0.5", PUBLIC]
    with contextlib.redirect_stderr(logged):
        status, _ = await ask(port, connect("login.sharkninja.com:443"), b"x")
    check("of several addresses only a public one is dialled",
          status.startswith("HTTP/1.1 200") and world.dialled == [(PUBLIC, 443)])
    world.dialled.clear()
    del world.answers["stakra.slatra.thor.skegox.com"]
    with contextlib.redirect_stderr(logged):
        status, _ = await ask(port, connect("stakra.slatra.thor.skegox.com:443"))
    check("a listed name that does not resolve is said so", status.startswith("HTTP/1.1 502") and world.dialled == [])

    eg.open = egress.MAX_OPEN
    with contextlib.redirect_stderr(logged):
        status, _ = await ask(port, connect("files.example-storage.com:443"))
    eg.open = 0
    check("past its limit of connections it refuses more", status.startswith("HTTP/1.1 503") and world.dialled == [])
    check("nothing a caller sent reaches the journal raw",
          "\x16" not in logged.getvalue() and "user@" not in logged.getvalue() and "/" not in logged.getvalue())

    # --- break a rule on purpose ---
    was = egress.wanted
    egress.wanted = lambda target, hosts: target.rpartition(":")[0]
    world.answers["example.com"] = [PUBLIC]
    with contextlib.redirect_stderr(logged):
        status, _ = await ask(port, connect("example.com:443"), b"x")
    egress.wanted = was
    check("were the list not asked, the test above would see another name get out",
          status.startswith("HTTP/1.1 200") and world.dialled == [(PUBLIC, 443)])

    for bad in ("", "login.sharkninja.com, http://x/", "*.sharkninja.com", "a b/c"):
        os.environ["WALLE_EGRESS_HOSTS"] = bad
        try:
            egress.main()
            refused = False
        except SystemExit:
            refused = True
        check(f"it does not start with a list like {bad!r}", refused)
    os.environ["WALLE_EGRESS_HOSTS"] = "login.sharkninja.com"
    os.environ["WALLE_EGRESS_HOST"] = "0.0.0.0"
    try:
        egress.main()
        refused = False
    except SystemExit:
        refused = True
    check("it does not start on anything but loopback", refused)

    server.close()
    far.close()


def main():
    asyncio.run(run())
    print()
    if FAILED:
        print(f"{len(FAILED)} failed:")
        for name in FAILED:
            print("  " + name)
        sys.exit(1)
    print("all passed")


if __name__ == "__main__":
    main()
