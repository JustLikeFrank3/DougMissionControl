"""Small authenticated JSON transport exclusively between two Tailscale nodes."""
import hmac
import json
import os
import socket
from http.server import BaseHTTPRequestHandler, HTTPServer


class Server(HTTPServer):
    def server_bind(self):
        self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_BINDTODEVICE, b'tailscale0\0')
        super().server_bind()

    def verify_request(self, request, address):
        request.settimeout(15)
        return address[0] == os.environ['PEER']


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass  # no addresses, paths or queries in the journal

    def do_POST(self):
        try:
            key = os.environ['ACCESS_TOKEN']
            if len(key) < 40 or not hmac.compare_digest(self.headers.get('Authorization', ''), 'Bearer ' + key):
                return self.send_error(403)
            if self.path != self.server.route or self.headers.get('Origin'):
                return self.send_error(404)
            n = int(self.headers.get('Content-Length', 0))
            if not 0 < n <= self.server.limit:
                return self.send_error(413)
            reply = self.server.call(json.loads(self.rfile.read(n)))
            body = json.dumps(reply).encode() if reply is not None else b''
        except Exception as exc:
            print('request failed:', type(exc).__name__, flush=True)
            return self.send_error(400)
        self.send_response(200 if body else 202)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def serve(route, port, call, limit=16384):
    with Server((os.environ['BIND'], port), Handler) as server:
        server.call, server.route, server.limit = call, route, limit
        server.serve_forever()
