"""Owner CLI on Douglas. Read JSON arguments on stdin so queries need not enter shell history."""
import http.client
import json
from pathlib import Path
import sys

if len(sys.argv) != 2:
    sys.exit('Specify search, fetch, research, products, compare, compatible, prices, watch or watches.')
args = json.load(sys.stdin) if sys.argv[1] != 'watches' else {}
token = Path('/etc/dougacq/client.env').read_text().strip().split('=',1)[1]
client = http.client.HTTPConnection('100.81.21.99',9136,timeout=26)
client.request('POST','/mcp',json.dumps(dict(jsonrpc='2.0',id=1,method='tools/call',
               params=dict(name=sys.argv[1],arguments=args))), {'Authorization':'Bearer '+token,
               'Content-Type':'application/json','Accept':'application/json, text/event-stream'})
reply = json.loads(client.getresponse().read(1_000_000))
if 'error' in reply:
    sys.exit(reply['error']['message'])
text = reply['result']['content'][0]['text']
try:
    print(json.dumps(json.loads(text),indent=2))
except ValueError:
    print(''.join(c for c in text if c.isprintable() or c in '\n\t'))
sys.exit(int(reply['result']['isError']))
