#!/usr/bin/env python3
"""walle-egress — the bridge's only way out of this machine.

The bridge to SharkNinja (shark2mqtt) holds the owner's SharkClean sign-in.
It may open connections on this machine's loopback and nowhere else; to
reach SharkNinja it has to ask here. This program answers one kind of
request, on loopback:

    CONNECT <name>:443 HTTP/1.1

where <name> is, letter for letter, one of a short list (the unit file sets
it: SharkNinja's sign-in host, its service, and the one storage host WALL-E's
room file comes from). For that it looks the name up itself, refuses any
address that is not a public one (so a name can never be pointed at the home
network, the tailnet or this machine), connects to the address it checked,
and passes bytes both ways. It cannot see inside: the bridge's TLS runs end
to end through it, to a certificate for that name.

Anything else is refused and closed: another name, another port, another
method, a plain http request, a request that is too long or too slow.

One line per connection goes to the journal: the name, and how it ended.

Standard library only; run with python3 -I.
"""
import asyncio
import ipaddress
import os
import socket
import sys

PORT = 443
MAX_HEAD = 4096               # a CONNECT request is a few dozen bytes
HEAD_S = 10                   # and arrives at once
DIAL_S = 15
IDLE_S = 900                  # the bridge asks at least every five minutes
MAX_OPEN = 16


def log(msg):
    print(msg, file=sys.stderr, flush=True)


def shown(text):
    """Something a caller sent, fit for a log line."""
    return "".join(c if c.isalnum() or c in ".-:_" else "?" for c in str(text)[:80])


def wanted(target, hosts):
    """The name, if the request is for <a listed name>:443 and nothing else."""
    name, sep, port = target.rpartition(":")
    if not sep or port != str(PORT):
        return None
    name = name.lower()
    return name if name in hosts else None


def public(addresses):
    """Only addresses out on the internet: not this machine, not the home
    network, not the tailnet, not link-local, not anything reserved. And
    only IPv4: the three names all have it, and it leaves no IPv6 address
    that carries another one inside it (NAT64, 6to4) or that is a machine at
    home with a public address of its own."""
    out = []
    for a in addresses:
        try:
            ip = ipaddress.ip_address(a)
        except ValueError:
            continue
        if ip.version == 6 and ip.ipv4_mapped is not None:
            ip = ip.ipv4_mapped
        if ip.version == 4 and ip.is_global and not ip.is_multicast:
            out.append(str(ip))
    return out


async def lookup(name):
    infos = await asyncio.get_running_loop().getaddrinfo(name, PORT, family=socket.AF_INET, type=socket.SOCK_STREAM)
    return [i[4][0] for i in infos]


async def dial(address, port):
    return await asyncio.open_connection(address, port)


class Egress:
    def __init__(self, hosts, lookup=lookup, dial=dial):
        self.hosts = frozenset(h.strip().lower() for h in hosts if h.strip())
        self.lookup, self.dial = lookup, dial
        self.open = 0

    async def _refuse(self, writer, status, why, what=""):
        log(f"egress: refused {shown(what)} ({why})" if what else f"egress: refused ({why})")
        try:
            writer.write(f"HTTP/1.1 {status}\r\nConnection: close\r\nContent-Length: 0\r\n\r\n".encode())
            await writer.drain()
        except OSError:
            pass

    async def handle(self, reader, writer):
        if self.open >= MAX_OPEN:
            await self._refuse(writer, "503 Busy", "too many connections")
            writer.close()
            return
        self.open += 1
        far = None
        try:
            try:
                head = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), HEAD_S)
            except (asyncio.IncompleteReadError, asyncio.LimitOverrunError, asyncio.TimeoutError,
                    ConnectionError):
                return await self._refuse(writer, "400 Bad Request", "no request in time")
            parts = head.split(b"\r\n", 1)[0].decode("latin-1").split(" ")
            if len(parts) != 3 or parts[0] != "CONNECT" or parts[2] not in ("HTTP/1.1", "HTTP/1.0"):
                return await self._refuse(writer, "405 Method Not Allowed", "not a CONNECT", parts[0])
            name = wanted(parts[1], self.hosts)
            if name is None:
                return await self._refuse(writer, "403 Forbidden", "not on the list", parts[1])
            try:
                addresses = public(await asyncio.wait_for(self.lookup(name), DIAL_S))
            except (OSError, asyncio.TimeoutError):
                return await self._refuse(writer, "502 Bad Gateway", "the name did not resolve", name)
            if not addresses:
                return await self._refuse(writer, "502 Bad Gateway", "no public address", name)
            for address in addresses[:4]:
                try:
                    far = await asyncio.wait_for(self.dial(address, PORT), DIAL_S)
                    break
                except (OSError, asyncio.TimeoutError):
                    continue
            if far is None:
                return await self._refuse(writer, "502 Bad Gateway", "could not be reached", name)
            writer.write(b"HTTP/1.1 200 Connection established\r\n\r\n")
            await writer.drain()
            up, down = await asyncio.gather(self._pass(reader, far[1]), self._pass(far[0], writer))
            log(f"egress: {name} closed, {up} bytes out, {down} back")
        except Exception as e:                    # one caller's trouble is one line
            log(f"egress: {type(e).__name__}")
        finally:
            self.open -= 1
            for w in (writer, far[1] if far else None):
                if w is not None:
                    try:
                        w.close()
                    except OSError:
                        pass

    @staticmethod
    async def _pass(reader, writer):
        """Bytes one way until that side ends or goes quiet. Returns how many."""
        n = 0
        try:
            while True:
                chunk = await asyncio.wait_for(reader.read(65536), IDLE_S)
                if not chunk:
                    break
                writer.write(chunk)
                await writer.drain()
                n += len(chunk)
        except (OSError, asyncio.TimeoutError):
            pass
        try:
            writer.close()                        # so the other direction ends too
        except OSError:
            pass
        return n


async def serve(hosts, host, port):
    eg = Egress(hosts)
    server = await asyncio.start_server(eg.handle, host, port, limit=MAX_HEAD)
    log(f"walle-egress: on {host}:{port}, to {len(eg.hosts)} names: {', '.join(sorted(eg.hosts))}")
    async with server:
        await server.serve_forever()


def main():
    hosts = [h for h in os.environ.get("WALLE_EGRESS_HOSTS", "").replace(",", " ").split() if h]
    if not hosts:
        raise SystemExit("walle-egress: no names to allow (WALLE_EGRESS_HOSTS)")
    bad = [h for h in hosts if not all(c.isalnum() or c in ".-" for c in h) or "." not in h]
    if bad:
        raise SystemExit(f"walle-egress: not a host name: {shown(bad[0])}")
    host = os.environ.get("WALLE_EGRESS_HOST", "127.0.0.1")
    if host not in ("127.0.0.1", "::1", "localhost"):
        raise SystemExit("walle-egress: listens on loopback only")
    asyncio.run(serve(hosts, host, int(os.environ.get("WALLE_EGRESS_PORT", "9133"))))


if __name__ == "__main__":
    main()
