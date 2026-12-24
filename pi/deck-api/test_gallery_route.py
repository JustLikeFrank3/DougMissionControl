"""The PhotoLab gallery in Mission Control: the owner's alone, by a credential in a header;
only the listed questions go to Douglas; a picture comes back as a picture."""
import base64
import importlib.util
import json
import threading
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
from pathlib import Path

spec = importlib.util.spec_from_file_location("deck", Path(__file__).with_name("deck_api.py"))
deck = importlib.util.module_from_spec(spec)
spec.loader.exec_module(deck)
deck.DECK_TOKEN = "synthetic-owner"
JPEG = b"\xff\xd8\xff\xe0" + b"a picture " * 50
ART = "g-0123456789abcdef"
relayed = []
answer = {"image": {"ok": True, "id": ART, "kind": "image/jpeg", "picture": base64.b64encode(JPEG).decode()}}


def relay(body, name="conversation"):
    relayed.append((name, body))
    return 200, answer.get(body.get("op"), {"ok": True, "total": 0, "items": []})


deck.relay_owner_chat = relay
web = ThreadingHTTPServer(("127.0.0.1", 0), deck.Handler)
threading.Thread(target=web.serve_forever, daemon=True).start()
owner = {"Authorization": "Bearer synthetic-owner"}
passed = 0


def check(what, got, want=True):
    global passed
    assert got == want, f"{what}: got {got!r}, wanted {want!r}"
    passed += 1


def ask(method, path, body=None, **headers):
    conn = HTTPConnection(f"127.0.0.1:{web.server_port}")
    try:
        data = json.dumps(body) if body is not None else None
        if data is not None:
            headers = {"Content-Type": "application/json", "Content-Length": str(len(data)), **headers}
        conn.request(method, path, data, headers)
        res = conn.getresponse()
        return res.status, dict(res.getheaders()), res.read()
    finally:
        conn.close()


try:
    # Asking: the owner's credential in a header, and nothing else.
    for op in deck.GALLERY_OPS:
        body, before = {"op": op, "id": ART}, len(relayed)
        check(f"{op}: nobody", ask("POST", "/api/douglas/gallery", body)[0], 403)
        check(f"{op}: somebody else", ask("POST", "/api/douglas/gallery", body, Authorization="Bearer someone-else")[0], 403)
        check(f"{op}: the token in the address is not the owner's credential",
              ask("POST", "/api/douglas/gallery?token=synthetic-owner", body)[0], 403)
        check(f"{op}: nothing reached Douglas", len(relayed), before)
        code, _h, out = ask("POST", "/api/douglas/gallery", body, **owner)
        check(f"{op}: the owner", (code, json.loads(out)["ok"], relayed[-1]), (200, True, ("gallery", body)))
    before = len(relayed)
    for op in ("register", "image", "find", "fetch", "backup", "", None):
        check(f"{op!r} is not asked this way", ask("POST", "/api/douglas/gallery", {"op": op}, **owner)[0], 400)
    check("a list is not a question", ask("POST", "/api/douglas/gallery", ["list"], **owner)[0], 400)
    check("too much is refused", ask("POST", "/api/douglas/gallery", {"op": "list", "q": "x" * 20000}, **owner)[0], 413)
    check("and none of that reached Douglas", len(relayed), before)

    # A picture.
    path = f"/api/douglas/gallery/image?id={ART}&size=thumb"
    check("a picture: nobody", ask("GET", path)[0], 403)
    check("a picture: the token in the address", ask("GET", path + "&token=synthetic-owner")[0], 403)
    check("nothing reached Douglas", len(relayed), before)
    code, head, out = ask("GET", path, **owner)
    check("a picture: the owner", (code, out, head["Content-Type"]), (200, JPEG, "image/jpeg"))
    check("asked for as the small one", relayed[-1], ("gallery", {"op": "image", "id": ART, "size": "thumb"}))
    check("not kept by anything on the way", head["Cache-Control"], "no-store")
    check("and not offered as a download", "Content-Disposition" in head, False)
    code, head, out = ask("GET", f"/api/douglas/gallery/image?id={ART}&size=anything&download=1", **owner)
    check("a download has a name", head.get("Content-Disposition"), f'attachment; filename="photolab-{ART}.jpg"')
    check("and is the full picture", relayed[-1][1]["size"], "full")
    before = len(relayed)
    for bad in ("p-0123456789ab", "../../etc/passwd", "", "g-0123456789abcdef%0d%0aX-Injected:1"):
        check(f"{bad!r} is not an artwork", ask("GET", f"/api/douglas/gallery/image?id={bad}", **owner)[0], 400)
    check("and Douglas is not asked", len(relayed), before)
    answer["image"] = {"ok": True, "kind": "image/jpeg", "picture": base64.b64encode(b"<html>not a picture").decode()}
    check("what is not a picture is not passed on as one", ask("GET", path, **owner)[0], 502)
    answer["image"] = {"ok": True, "kind": "text/html", "picture": base64.b64encode(JPEG).decode()}
    check("whatever it is called", ask("GET", path, **owner)[0], 502)

    # A vector artwork: its source, only ever as a file to save, and a 4K PNG.
    SVG = '<?xml version="1.0"?><svg xmlns="http://www.w3.org/2000/svg" width="3840" height="2160"/>'.encode()
    PNG = b"\x89PNG\r\n\x1a\n" + b"a picture " * 50
    answer["image"] = {"ok": True, "kind": "image/svg+xml", "picture": base64.b64encode(SVG).decode()}
    code, head, out = ask("GET", f"/api/douglas/gallery/image?id={ART}&size=svg", **owner)
    check("the source: the owner", (code, out, head["Content-Type"]), (200, SVG, "image/svg+xml"))
    check("asked for as the source", relayed[-1][1], {"op": "image", "id": ART, "size": "svg"})
    check("a file to save even when a download was not asked for",
          head.get("Content-Disposition"), f'attachment; filename="photolab-{ART}.svg"')
    check("never shown as a page", head.get("Content-Security-Policy"), "sandbox; default-src 'none'")
    check("and not sniffed as anything else", head.get("X-Content-Type-Options"), "nosniff")
    check("the source: nobody", ask("GET", f"/api/douglas/gallery/image?id={ART}&size=svg")[0], 403)
    for bad in (b"<html><script>alert(1)</script></html>", b"\xff\xfe<\x00s\x00v\x00g\x00", JPEG):
        answer["image"] = {"ok": True, "kind": "image/svg+xml", "picture": base64.b64encode(bad).decode()}
        check(f"{bad[:12]!r} is not passed on as SVG",
              ask("GET", f"/api/douglas/gallery/image?id={ART}&size=svg", **owner)[0], 502)
    answer["image"] = {"ok": True, "kind": "image/png", "picture": base64.b64encode(SVG).decode()}
    check("nor is SVG text called a PNG", ask("GET", f"/api/douglas/gallery/image?id={ART}&size=svg", **owner)[0], 502)
    answer["image"] = {"ok": True, "kind": "image/svg+xml", "picture": base64.b64encode(SVG).decode()}
    check("nor is SVG passed on as the full picture", ask("GET", f"/api/douglas/gallery/image?id={ART}&size=full", **owner)[0], 502)
    answer["image"] = {"ok": True, "kind": "image/png", "picture": base64.b64encode(PNG).decode()}
    code, head, out = ask("GET", f"/api/douglas/gallery/image?id={ART}&size=4k&download=1", **owner)
    check("the 4K picture", (code, out, head["Content-Type"]), (200, PNG, "image/png"))
    check("asked for as the 4K one", relayed[-1][1], {"op": "image", "id": ART, "size": "4k"})
    check("and named for it", head.get("Content-Disposition"), f'attachment; filename="photolab-{ART}-4k.png"')
    check("a picture has no sandbox to need", "Content-Security-Policy" in head, False)
    ask("GET", f"/api/douglas/gallery/image?id={ART}&size=SVG", **owner)
    check("a size it does not know is still the full one", relayed[-1][1]["size"], "full")
    answer["image"] = {"ok": False, "text": "That artwork has no SVG source."}
    code, _h, out = ask("GET", f"/api/douglas/gallery/image?id={ART}&size=svg", **owner)
    check("one that is not vector", (code, json.loads(out)["text"]), (404, "That artwork has no SVG source."))
    answer["image"] = {"ok": False, "text": "There is no artwork by that id."}
    code, _h, out = ask("GET", path, **owner)
    check("one that is not there", (code, json.loads(out)["text"]), (404, "There is no artwork by that id."))
finally:
    web.shutdown()
    web.server_close()
print(f"gallery route: {passed} checks passed")
