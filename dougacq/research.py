"""Public-source research for Douglas. No access to household records."""
from datetime import datetime, timezone
from html.parser import HTMLParser
import http.client
import ipaddress
import json
import os
from pathlib import Path
import re
import runpy
import signal
import socket
import sqlite3
import ssl
import time
import urllib.parse as url
import urllib.robotparser
from transport import serve

ROOT = Path(__file__).resolve().parent
VOICE = runpy.run_path(str(next(p for p in (ROOT / 'douglas-voice.py', ROOT.parent / 'douglas/douglas-voice.py') if p.exists())))
DB = Path(os.environ.get('STATE_DIRECTORY', '.')) / 'research.db'
AGENT = 'DougAcq/1.0'
TOOLS = {'search': ['query'], 'fetch': ['url', 'find'], 'research': ['query'],
         'products': ['query'], 'compare': ['urls'], 'compatible': ['urls', 'find'],
         'prices': ['url'], 'watch': ['url', 'currency', 'below'], 'watches': []}


def database():
    conn = sqlite3.connect(DB)
    conn.executescript("""
      CREATE TABLE IF NOT EXISTS prices(url, at, data);
      CREATE TABLE IF NOT EXISTS watches(url PRIMARY KEY, currency, below, checked, state);
      CREATE TABLE IF NOT EXISTS counts(kind PRIMARY KEY, n);
    """)
    return conn


def count(kind):
    with database() as db:
        db.execute('INSERT INTO counts VALUES (?,1) ON CONFLICT(kind) DO UPDATE SET n=n+1', (kind,))


def public_address(link):
    u = url.urlsplit(link)
    if (u.scheme not in ('http', 'https') or not u.hostname or u.username is not None
            or u.port not in (None, 80, 443) or '\\' in link or len(link) > 2048):
        raise PermissionError('address refused')
    ips = [ipaddress.ip_address(row[4][0]) for row in
           socket.getaddrinfo(u.hostname, u.port or 443, type=socket.SOCK_STREAM, family=socket.AF_INET)]
    if not ips or any(not ip.is_global or ip.is_multicast for ip in ips):
        raise PermissionError('address refused')
    return u, str(ips[0])


def page(link, robots=False, depth=0):
    if depth > 4:
        raise ValueError('redirect limit')
    u, ip = public_address(link)
    if not robots:
        rules = url.urlunsplit((u.scheme, u.netloc, '/robots.txt', '', ''))
        _, directives = page(rules, True)
        rp = urllib.robotparser.RobotFileParser()
        rp.parse(directives.splitlines())
        if not rp.can_fetch(AGENT, link):
            raise PermissionError('robots.txt')
    # Connect to the exact checked address. Keep the hostname for TLS and Host.
    port = u.port or (443 if u.scheme == 'https' else 80)
    conn = http.client.HTTPConnection(u.hostname, port, timeout=4)
    try:
        conn.sock = socket.create_connection((ip, port), timeout=4)
        if u.scheme == 'https':
            conn.sock = ssl.create_default_context().wrap_socket(conn.sock, server_hostname=u.hostname)
        conn.request('GET', url.urlunsplit(('', '', u.path or '/', u.query, '')),
                     headers={'Host': u.netloc, 'User-Agent': AGENT, 'Accept-Encoding': 'identity'})
        response = conn.getresponse()
        if response.status in (301, 302, 303, 307, 308):
            return page(url.urljoin(link, response.getheader('Location')), robots, depth + 1)
        if robots and response.status in (404, 410):
            return link, ''
        if response.status != 200:
            raise ValueError('HTTP %d' % response.status)
        kind = response.headers.get_content_type()
        if not kind.startswith('text/') and kind not in ('application/xhtml+xml', 'application/json'):
            raise ValueError('unsupported document')
        body = response.read(512000 if robots else 1500000)
        return link, body.decode(response.headers.get_content_charset() or 'utf8', 'replace')
    finally:
        conn.close()


class Listings(HTMLParser):
    def __init__(self):
        super().__init__()
        self.data, self.items = False, []

    def handle_starttag(self, tag, attrs):
        self.data = tag == 'script' and dict(attrs).get('type') == 'application/ld+json'

    def handle_endtag(self, tag):
        self.data = False

    def handle_data(self, data):
        if self.data:
            try:
                self.walk(json.loads(data))
            except (ValueError, RecursionError):
                pass

    def walk(self, obj):
        if isinstance(obj, list):
            for child in obj:
                self.walk(child)
        elif isinstance(obj, dict):
            if obj.get('@type') == 'Product':
                offers = obj.get('offers') or []
                for offer in offers if isinstance(offers, list) else [offers]:
                    if not isinstance(offer, dict):
                        continue
                    item = {k: str(obj[k])[:180] for k in ('name','gtin','gtin13','mpn','model','sku') if k in obj}
                    item.update({k: str(offer[k])[:200] for k in
                                 ('price','priceCurrency','availability','itemCondition','shippingDetails','seller') if k in offer})
                    self.items.append(item)
            for child in obj.values():
                self.walk(child)


def read(link, find=''):
    final, markup = page(link)
    parser = Listings()
    parser.feed(markup)
    text = VOICE['page_text'](markup)
    at = text.lower().find(find.lower()) if find else 0
    now = time.time()
    with database() as db:
        for item in parser.items[:6]:
            if 'price' in item:
                db.execute('INSERT INTO prices VALUES (?,?,?)', (link, now, json.dumps(item)))
    return dict(url=final, retrieved=now, offers=parser.items[:6], match=at >= 0,
                passage=text[max(0, at-300):max(0, at-300)+3400])


def search(query):
    count('searches')
    text = VOICE['tool_search'](query)
    if VOICE['outside_result'](text)['outcome'] == 'service_refused':
        count('refusals')
    return text


def run(tool, args):
    q = str(args.get('query', '')).strip()[:300]
    link = str(args.get('url', ''))
    find = str(args.get('find', ''))[:160]
    if tool in ('search', 'products', 'research') and not q:
        raise ValueError('query required')
    if tool == 'search':
        return search(q)
    if tool == 'fetch':
        r = read(link, find)
        offers = (' Listed offers ' + json.dumps(r['offers'][:2])[:650]) if r['offers'] else ''
        return 'Text of %s (retrieved %s)%s: %s' % (r['url'], datetime.now(timezone.utc).date(), offers, r['passage'])
    if tool in ('research', 'products', 'compare', 'compatible'):
        result = {'sources': [], 'open': [], 'retrieved': time.time(),
                  'confidence': 'source excerpts only, verify claims against the linked pages'}
        if tool in ('research', 'products'):
            queries = [q]
            if tool == 'research':
                queries.append((q[:270]+' official documentation').strip())
            result['search'] = [search(term) for term in queries]
            groups = [re.findall(r'(?m)^\d+\. .*?\) (https?://\S+)', text) for text in result['search']]
            links = list(dict.fromkeys(g[i] for i in range(6) for g in groups if i < len(g)))
        else:
            links = args['urls']
        if not isinstance(links, list) or not all(isinstance(x,str) for x in links):
            raise ValueError()
        for address in links[:3]:
            try:
                source = read(address, find)
                source['passage'] = source['passage'][:1100]
                result['sources'].append(source)
            except (OSError, ValueError, http.client.HTTPException) as exc:
                result['open'].append([address, type(exc).__name__])
        if tool == 'compatible':
            result['conclusion'] = ('Check quoted context and manufacturer' if find and any(
                s['match'] for s in result['sources']) else 'not found')
        return json.dumps(result)
    with database() as db:
        if tool == 'prices':
            return json.dumps([(at, json.loads(item)) for at, item in db.execute(
                'SELECT at,data FROM prices WHERE url=? ORDER BY at DESC LIMIT 30', (link,))])
        if tool == 'watch':
            public_address(link)
            below = float(args.get('below', 0))
            currency = str(args.get('currency', '')).upper()
            if below and (not re.fullmatch('[A-Z]{3}', currency) or not 0 < below < 1e9):
                raise ValueError()
            db.execute('INSERT OR REPLACE INTO watches VALUES (?,?,?,0,"pending")', (link, currency, below))
        return json.dumps(db.execute('SELECT * FROM watches ORDER BY checked DESC LIMIT 100').fetchall())


def refresh():
    with database() as db:
        todo = db.execute('SELECT url,currency,below FROM watches WHERE checked < ? ORDER BY checked LIMIT 10',
                          (time.time()-3600,)).fetchall()
    for link, currency, below in todo:
        try:
            offers = read(link)['offers']
            states = [float(o['price']) < below for o in offers if o.get('priceCurrency') == currency and 'price' in o] if below else [
                o['availability'].split('/')[-1] == 'InStock' for o in offers if 'availability' in o]
            state = 'unknown' if not states else 'matched' if any(states) else 'waiting'
        except Exception:
            state = 'unavailable'
        with database() as db:
            db.execute('UPDATE watches SET checked=?,state=? WHERE url=?', (time.time(), state, link))


def answer(msg):
    if 'id' not in msg:
        return None
    out = dict(jsonrpc='2.0', id=msg['id'])
    method, params = msg['method'], msg.get('params', {})
    if method == 'initialize':
        out['result'] = dict(protocolVersion='2025-03-26', capabilities={'tools': {}},
                             serverInfo={'name':'dougacq','version':'1'})
    elif method == 'ping':
        out['result'] = {}
    elif method == 'tools/list':
        out['result'] = {'tools': [dict(name=name, inputSchema=dict(type='object', properties={
            k: ({'type':'array','items':{'type':'string'}} if k == 'urls' else
                {'type':'number' if k == 'below' else 'string'}) for k in keys},
            required=[k for k in keys if k not in ('below','currency','find')]))
            for name, keys in TOOLS.items()]}
    elif method == 'tools/call' and params.get('name') in TOOLS:
        name = params['name']
        Path('/proc/self/comm').write_text('dougacq-researc')
        signal.alarm(8 if name in ('search','fetch') else 22)
        try:
            text = run(name, params.get('arguments', {}))
            failed = False
        except Exception as exc:
            count('refusals' if isinstance(exc, PermissionError) else 'failures')
            reason = str(exc) if re.fullmatch(r'HTTP [0-9]{3}|robots\.txt|address refused|unsupported document', str(exc)) else type(exc).__name__
            text, failed = 'Lookup unavailable (%s).' % reason, True
        finally:
            signal.alarm(0)
            Path('/proc/self/comm').write_text('python3')
        out['result'] = dict(content=[dict(type='text', text=text)], isError=failed)
    else:
        out['error'] = dict(code=-32601, message='Unknown method or tool')
    return out


def deadline(*_):
    raise TimeoutError()


if __name__ == '__main__':
    import sys
    signal.signal(signal.SIGALRM, deadline)
    if '--refresh' in sys.argv:
        Path('/proc/self/comm').write_text('dougacq-researc')
        refresh()
    else:
        serve('/mcp', 9136, answer)
