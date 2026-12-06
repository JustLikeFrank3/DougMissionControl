#!/usr/bin/env python3
"""Exercise a long import in the kiosk's fixed-height layout using synthetic records."""
import importlib.util
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import threading

ROOT = Path(__file__).resolve().parents[2]
UI = ROOT / "pi/deck-ui"
chrome = next((shutil.which(name) for name in ("google-chrome", "chromium", "chromium-browser") if shutil.which(name)), None)
if not chrome:
    print("No Chromium installed; skipping touchscreen browser test.")
    raise SystemExit(0)
spec = importlib.util.spec_from_file_location("memory", ROOT / "douglas/douglas-memory.py")
memory = importlib.util.module_from_spec(spec)
spec.loader.exec_module(memory)
PAGE = r"""<!doctype html><link rel="stylesheet" href="/deck.css"><link rel="stylesheet" href="/memory-review.css">
<main class="dgl-convo" style="width:min(1100px,100vw);height:min(530px,85vh)">
<div id="mem" class="dgl-mem memv"></div></main><output id="result"></output>
<script type="module">
import {reviewPanel} from '/js/memory-import.js';
const result = document.querySelector('#result'), host = document.querySelector('#mem');
const commits = [];
async function post(_, body) {
  if (body.op === 'import_commit') commits.push(body);
  const response = await fetch('/memory', {method:'POST', body:JSON.stringify(body)});
  return response.json();
}
const panel = reviewPanel(post, () => {});
host.append(panel); panel.open = true;
function button(label, within=panel) {
  const b = [...within.querySelectorAll('button')].find(b => b.textContent === label);
  if (!b) throw Error('Missing ' + label);
  return b;
}
function check(ok, why) { if (!ok) throw Error(why); }
function reachable(b) {
  const r=b.getBoundingClientRect();
  return r.height>=44 && r.width>=44 && b.contains(document.elementFromPoint(r.x+r.width/2,r.y+r.height/2));
}
try {
  const inputs = new DataTransfer();
  const lines = ['# Sample'];
  for (let i=0; i<335; i++) {
    if (i%24===0) lines.push('## ' + (i===0 ? 'Career' : 'Chapter '+i));
    lines.push('- Quartz' + i + ' kestrel' + i + '.');
  }
  inputs.items.add(new File([lines.join('\n')], 'sample.md'));
  panel.querySelector('[type=file]').files=inputs.files;
  await button('Preview selected file').onclick();
  const approve=button('Approve batch'), chapters=panel.querySelectorAll('.import-groups section');
  check(chapters.length===14 && !commits.length,'preview unexpectedly committed');
  const last=chapters[chapters.length-1];
  last.querySelector('details').open=true;
  last.querySelector('fieldset:last-child').scrollIntoView({block:'end'});
  const lastControl=button('Compare with memory',last.querySelector('fieldset:last-child'));
  check(reachable(lastControl) && reachable(approve) && host.scrollTop>0,'clipped last row or batch action');
  await button('Select category',chapters[0]).onclick();
  check(panel.querySelector('.import-toolbar').textContent.includes('24 / 335 selected'),'category selection');
  await button('Select unrestricted only').onclick();
  check(panel.querySelector('.import-toolbar').textContent.includes('311 / 335 selected'),'restricted selection');
  await button('Select all').onclick();
  await approve.onclick();
  check(!commits.length && panel.querySelector('.import-feedback').textContent.includes('subject'),'missing subject');
  const select = panel.querySelector('.import-bulk select');
  select.value='douglas';
  await button('Apply to unassigned').onclick();
  const cancelled = approve.onclick();
  let dialog = panel.querySelector('dialog[open]');
  check(dialog && button('Confirm batch',dialog).disabled && dialog.textContent.includes('24 flagged restricted'),'separate consent');
  button('Cancel',dialog).click();
  await cancelled;
  check(!commits.length,'cancel changed memories');
  const saving = approve.onclick();
  dialog = panel.querySelector('dialog[open]');
  dialog.querySelector('input').click();
  check(reachable(button('Confirm batch',dialog)),'confirmation touch target');
  button('Confirm batch',dialog).click();
  await saving;
  check(commits.length===1 && commits[0].choices.length===335,'one transaction for entire selection');
  check(commits[0].choices.filter(c=>c.approve_restricted).length===24,'consent confined to flagged entries');
  check(panel.querySelector('.import-feedback').textContent.includes('Added 335'),'committed result');
  window.confirm=()=>true;
  await button('Roll back batch').onclick();
  check(panel.querySelector('.import-feedback').textContent.includes('Removed 335'),'rollback');
  result.textContent='touchscreen passed';
} catch (error) { result.textContent='FAILED '+error.message; }
await fetch('/finished', {method:'POST',body:result.textContent});
</script>"""

with tempfile.TemporaryDirectory() as tmp:
    store = memory.Store(str(Path(tmp)/"memory.db"))
    desk = memory.Desk(store)
    done=threading.Event()
    outcome=[]
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def reply(self, body, content_type):
            self.send_response(200)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if self.path == "/":
                self.reply(PAGE.encode(), "text/html")
            elif self.path in ("/deck.css", "/memory-review.css", "/js/memory-import.js"):
                self.reply((UI / self.path[1:]).read_bytes(), "application/javascript" if self.path.endswith(".js") else "text/css")
            else:
                self.send_error(404)

        def do_POST(self):
            if self.path == "/finished":
                outcome.append(self.rfile.read(int(self.headers["Content-Length"])).decode())
                self.reply(b"ok","text/plain")
                done.set()
                return
            assert self.path == "/memory"
            req = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            self.reply(json.dumps(desk.call("owner", req)).encode(), "application/json")

    with ThreadingHTTPServer(("127.0.0.1",0), Handler) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            with subprocess.Popen([chrome, "--headless", "--disable-gpu", "--disable-background-networking",
                    "--disable-extensions", "--window-size=2560,720", "--user-data-dir="+tmp+"/chrome",
                    f"http://127.0.0.1:{server.server_port}/"],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL) as proc:
                try:
                    assert done.wait(60), "Browser did not finish the import workflow."
                    assert outcome==["touchscreen passed"], outcome
                finally:
                    proc.terminate()
            assert store.stats()["active"] == 0
        finally:
            server.shutdown()
print("Touchscreen import: 335 entries, reachable batch action, restricted consent, SQLite commit and rollback passed.")
