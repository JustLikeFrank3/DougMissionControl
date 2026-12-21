"""Single-process asynchronous job store and watch scheduler."""
import base64
import json
import os
import socket
import sqlite3
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from pathlib import Path

from datetime import datetime, timezone

from .contract import MODES, PARTS, PROVIDERS, TOOLS, Budget, Invalid, Request, label, public_url, validate
from .policy import HOUSE
from .research import conclude
from .sources import image_type

ACTIVE = ("queued", "running")
DEADLINE = 75
MAX_ACTIVE = 12
MAX_WATCHES = 24
HISTORY = 100
VERSION = "1.2.0"


class Cancelled(Exception):
    pass


def iso(at):
    return datetime.fromtimestamp(at, timezone.utc).isoformat(timespec="seconds")


class Store:
    """Two kinds of thing are kept, apart. A job is this worker's own record: what was asked, how it
    went, what the pages that were read gave. What a shop's API answered is that shop's, kept under
    its terms: in a table of its own, for as long as the API's adapter says its terms allow and no
    longer, and put together with the job only when the job is read."""

    def __init__(self, directory, research, facts=None):
        # What this worker was started with (a search key, a vision endpoint): said when it is asked
        # what it can do, never the settings themselves.
        self.facts = dict(facts or {})
        self.node = socket.gethostname().split(".")[0][:40]
        self.began = time.time()
        path = Path(directory)
        path.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.guard = threading.RLock()
        self.db = sqlite3.connect(path / "shopping.sqlite3", check_same_thread=False)
        os.chmod(path / "shopping.sqlite3", 0o600)
        self.db.row_factory = sqlite3.Row
        # What is removed is overwritten in the file, not only unlisted: an answer that has passed
        # its time is gone from the disk as well.
        self.db.execute("PRAGMA secure_delete=ON")
        self.now = time.time                # the clock expiry goes by
        self.research = research
        self.pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="shopping")
        self.stopping = threading.Event()
        self.running = {}
        self.futures = {}
        with self.db:
            self.db.executescript("""
                CREATE TABLE IF NOT EXISTS jobs (
                    id TEXT PRIMARY KEY, state TEXT, stage TEXT, request TEXT,
                    created REAL, started REAL, ended REAL, attempts TEXT DEFAULT '[]',
                    result TEXT, error TEXT, watch TEXT
                );
                CREATE TABLE IF NOT EXISTS watches (
                    id TEXT PRIMARY KEY, product TEXT, region TEXT, currency TEXT,
                    target REAL, interval_hours INTEGER, state TEXT, next_check REAL,
                    last_job TEXT, last_result TEXT
                );
                CREATE TABLE IF NOT EXISTS provider_data (
                    job TEXT NOT NULL, provider TEXT NOT NULL, retrieved REAL NOT NULL,
                    expires REAL NOT NULL, content TEXT, offers INTEGER NOT NULL DEFAULT 0, removed REAL,
                    PRIMARY KEY (job, provider)
                );
            """)
            have = {row[1] for row in self.db.execute("PRAGMA table_info(jobs)")}
            for column, kind in (("key", "TEXT"), ("resumed", "INTEGER DEFAULT 0")):
                if column not in have:
                    self.db.execute(f"ALTER TABLE jobs ADD COLUMN {column} {kind}")
            self.db.execute("CREATE UNIQUE INDEX IF NOT EXISTS jobs_key ON jobs(key) WHERE key IS NOT NULL")
            # A job that was waiting or under way when the worker stopped is run again, once, from
            # the request that was kept: whoever delegated it still holds its id. Not one that has
            # been through this before (a job that takes the worker down is not tried for ever), and
            # not one that was only a picture, which was never kept.
            again = []
            for row in self.db.execute("""SELECT id, request, resumed FROM jobs
                                          WHERE state IN ('queued','running') ORDER BY created""").fetchall():
                request = json.loads(row["request"])
                if not row["resumed"] and (request.get("product") or request.get("url")):
                    again.append((row["id"], request))
            marks = ",".join("?" * len(again))
            self.db.execute(f"""UPDATE jobs SET state='interrupted', stage='interrupted', ended=?,
                                error='worker_restarted' WHERE state IN ('queued','running')
                                AND id NOT IN ({marks})""", (time.time(), *(ident for ident, _ in again)))
            self.db.executemany("""UPDATE jobs SET state='queued', stage='queued', started=NULL, resumed=1,
                                   attempts='[]' WHERE id=?""", [(ident,) for ident, _ in again])
        with self.guard:
            for ident, request in again:
                signal = self.running[ident] = threading.Event()
                self.futures[ident] = self.pool.submit(self.work, ident, Request(**request), b"", signal)
        self.expire()               # whatever passed its time while the worker was stopped
        self.clock = threading.Thread(target=self.schedule, daemon=True, name="shopping-watches")
        self.clock.start()

    def shelf(self):
        """Each API this worker asks, by name: how long its answers may be kept is the adapter's to say."""
        return {api.name: api for api in getattr(self.research, "apis", ()) if api.name in PROVIDERS}

    def keep_apart(self, ident, held):
        """What the shops' APIs answered for a job, each under its own time limit. An answer whose API
        states no limit, or is not one this worker knows, is not kept at all."""
        shelf, at = self.shelf(), self.now()
        for name, data in (held or {}).items():
            api = shelf.get(name)
            if not api or not api.keep_s > 0:
                continue
            content = {"offers": data.get("offers") or [], "compared": data.get("compared") or []}
            self.db.execute("INSERT OR REPLACE INTO provider_data(job,provider,retrieved,expires,content,offers) "
                            "VALUES(?,?,?,?,?,?)", (ident, name, at, at + api.keep_s, json.dumps(content),
                                                    len(content["offers"])))

    def expire(self):
        """Remove every API answer that has passed the time its terms allow. The row stays, emptied:
        that there was an answer, from whom, when it came and when it went is this worker's own record."""
        with self.guard, self.db:
            at = self.now()
            return self.db.execute("UPDATE provider_data SET content=NULL, removed=? "
                                   "WHERE content IS NOT NULL AND expires<=?", (at, at)).rowcount

    def with_providers(self, ident, result):
        """A job's findings as they are read: the pages' own, and with them whatever API answers are
        still within their time. One that is past it is not read, whether or not it has been removed yet."""
        rows = self.db.execute("SELECT * FROM provider_data WHERE job=? ORDER BY provider", (ident,)).fetchall()
        if not rows:
            return result
        self.expire()
        at = self.now()
        live = [json.loads(row["content"]) for row in rows if row["content"] is not None and row["expires"] > at]
        result = conclude(result, [o for data in live for o in data["offers"]],
                          [o for data in live for o in data["compared"]])
        result["providers"] = [{"provider": row["provider"], "retrieved_at": iso(row["retrieved"]),
                                "kept_until": iso(row["expires"]), "offers": row["offers"],
                                "removed": not (row["content"] is not None and row["expires"] > at)} for row in rows]
        return result

    def close(self):
        self.stopping.set()
        self.clock.join()
        with self.guard:
            for signal in self.running.values():
                signal.set()
        self.pool.shutdown(wait=True)
        self.db.close()

    def job(self, row, detailed=False):
        request = json.loads(row["request"])
        return {key: row[key] for key in ("id", "state", "stage", "created", "started", "ended", "error", "watch")} | {
            "mode": request["mode"], "product": request["product"], "compare_to": request["compare_to"],
            "elapsed_ms": round(((row["ended"] or time.time()) - row["created"]) * 1000),
            # Which machine did the work, and whether it was begun again after a restart.
            "worker": self.node, "resumed": bool(row["resumed"]),
            "attempts": json.loads(row["attempts"]),
            **({"result": self.read(row)} if detailed else {}),
        }

    def read(self, row):
        result = json.loads(row["result"] or "null")
        return self.with_providers(row["id"], result) if result else result

    def row(self, ident):
        return self.db.execute("SELECT * FROM jobs WHERE id=?", (ident,)).fetchone()

    def active_count(self):
        return self.db.execute("SELECT count(*) FROM jobs WHERE state IN ('queued','running')").fetchone()[0]

    def describe(self):
        """Which machine this is, what it was set up to do and whether it can take a job now."""
        with self.guard:
            counts = dict(self.db.execute("""SELECT state, count(*) FROM jobs
                                             WHERE state IN ('queued','running') GROUP BY state""").fetchall())
        running, queued = counts.get("running", 0), counts.get("queued", 0)
        return {"ok": True, "worker": {
            "node": self.node, "service": "doug-shopping", "version": VERSION,
            "modes": list(MODES), "parts": list(PARTS), "tools": list(TOOLS),
            # Which shops' own APIs are set up beside the pages he reads: by name, never a key.
            "apis": list(self.shelf())[:8],
            # The adapters that are written and held back by the access policy, and how sources whose
            # terms nobody has read are treated: read where their robots.txt allows, or never.
            "held": sorted(getattr(self.research, "policy", HOUSE).held())[:8],
            "unreviewed": getattr(self.research, "policy", HOUSE).unreviewed,
            # The approved registry, as numbers: how many sources of each kind may be read, which
            # approved ones still wait for a condition of theirs, and how many local archives the
            # owner named. Never an archive's name or where it is, and never the contact.
            "approved": {kind: len(rows) for kind, rows in getattr(self.research, "policy", HOUSE).approved().items()},
            "waiting": sorted(getattr(self.research, "policy", HOUSE).waiting())[:16],
            "archives": len(getattr(self.research, "policy", HOUSE).archives),
            # Whether a ZIP code was set, for asking a shop about its stores nearby: never the code.
            "place": bool(self.facts.get("place")),
            "search": bool(self.facts.get("search")), "vision": bool(self.facts.get("vision")),
            "running": running, "queued": queued, "capacity": MAX_ACTIVE, "deadline_s": DEADLINE,
            "accepting": running + queued < MAX_ACTIVE and not self.stopping.is_set(),
            "started": self.began}}

    def enqueue(self, request, raw=b"", watch=None, next_check=None, key=None):
        with self.guard:
            if key:
                # Asked a second time with the same key (the first answer was lost on the way):
                # the job that was queued then, and no second one.
                same = self.db.execute("SELECT * FROM jobs WHERE key=?", (key,)).fetchone()
                if same:
                    return {"ok": True, "duplicate": True, "job": self.job(same)}
            if self.active_count() >= MAX_ACTIVE:
                return {"ok": False, "error": "queue_full"}
            ident = uuid.uuid4().hex
            with self.db:
                self.db.execute("INSERT INTO jobs(id,state,stage,request,created,watch,key) VALUES(?,?,?,?,?,?,?)",
                                (ident, "queued", "queued", json.dumps(asdict(request)), time.time(), watch, key))
                if watch:
                    self.db.execute("UPDATE watches SET last_job=?, next_check=? WHERE id=?", (ident, next_check, watch))
                self.prune()
            signal = self.running[ident] = threading.Event()
            self.futures[ident] = self.pool.submit(self.work, ident, request, raw, signal)
            return {"ok": True, "job": self.job(self.row(ident))}

    def prune(self):
        self.db.execute("""DELETE FROM jobs WHERE id IN (
            SELECT id FROM jobs WHERE state NOT IN ('queued','running') AND id NOT IN (
                SELECT last_job FROM watches WHERE last_job IS NOT NULL)
            ORDER BY created DESC LIMIT -1 OFFSET ?)""", (HISTORY,))
        self.db.execute("""DELETE FROM watches WHERE id IN (
            SELECT id FROM watches WHERE state='cancelled' ORDER BY next_check DESC LIMIT -1 OFFSET ?)""",
                        (MAX_WATCHES,))
        self.db.execute("DELETE FROM provider_data WHERE job NOT IN (SELECT id FROM jobs)")

    def work(self, ident, request, raw, signal):
        try:
            with self.guard, self.db:
                if signal.is_set():
                    return
                self.db.execute("UPDATE jobs SET state='running',stage='planning',started=? WHERE id=?",
                                (time.time(), ident))
            deadline = time.monotonic() + DEADLINE

            def checkpoint():
                if signal.is_set() or self.stopping.is_set():
                    raise Cancelled()
                if time.monotonic() >= deadline:
                    raise Budget()

            def progress(stage, attempts):
                checkpoint()
                with self.guard, self.db:
                    self.db.execute("UPDATE jobs SET stage=?,attempts=? WHERE id=? AND state='running'",
                                    (stage, json.dumps(attempts), ident))

            held = None
            try:
                # A price watch looks again and again and keeps what it saw: a shop's API is not asked for it.
                # (Read with the guard held, as everything that touches the one connection is: this
                # thread and the one answering a status call must not be in it at once.)
                with self.guard:
                    watched = bool(self.row(ident)["watch"])
                result = self.research.run(request, raw, progress, checkpoint, not watched)
                state, error = "completed", None
                # What the APIs answered is taken out of the findings before anything is written: the
                # job keeps what the pages gave, and the rest goes where its time limit is kept.
                held = result.pop("provider_data", None)
                if held:
                    result = conclude(result)
                if result.get("timed_out"):
                    state, error = "incomplete", "time_budget_exhausted"
            except Cancelled:
                result, state, error = None, "cancelled", None
            except Budget:
                result, state, error = None, "incomplete", "time_budget_exhausted"
            except Exception as exc:
                # Keep provider strings and request data out of logs.
                print(f"doug-shopping worker failure ({type(exc).__name__})", flush=True)
                result, state, error = None, "failed", "tool_execution_failure"
            with self.guard, self.db:
                if self.row(ident)["state"] != "running":
                    return
                if signal.is_set():
                    result, state, error, held = None, "cancelled", None, None
                self.db.execute("UPDATE jobs SET state=?,stage=?,ended=?,result=?,error=?,attempts=COALESCE(?,attempts) WHERE id=?",
                                (state, state, time.time(), json.dumps(result) if result else None, error,
                                 json.dumps(result["attempts"]) if result else None, ident))
                if result:
                    self.keep_apart(ident, held)
                self.record_watch(ident, state, result)
        finally:
            with self.guard:
                self.running.pop(ident, None)
                self.futures.pop(ident, None)

    def record_watch(self, ident, state, result):
        watch = self.db.execute("SELECT * FROM watches WHERE last_job=? AND state='active'", (ident,)).fetchone()
        if not watch:
            return
        usable = [o for o in (result or {}).get("offers", []) if o["kind"] == "asking" and o.get("origin") != "api"
                  and o["currency"] == watch["currency"] and o["availability"] in ("InStock", "LimitedAvailability")]
        models = {offer["model"] for offer in usable if offer["model"]}
        exact = [offer for offer in usable if offer["model"]] if len(models) == 1 else []
        best = min(exact, key=lambda o: o["price"], default=None)
        coverage = "ambiguous_model" if usable and not exact else (result or {}).get("coverage", state)
        latest = {"job": ident, "at": time.time(), "coverage": coverage,
                  "offer": best, "matched": bool(best and best["price"] <= watch["target"])}
        self.db.execute("UPDATE watches SET last_result=? WHERE id=?", (json.dumps(latest), watch["id"]))

    def cancel_job(self, ident):
        row = self.row(ident)
        if not row:
            return {"ok": False, "error": "job_not_found"}
        if row["state"] in ACTIVE:
            if ident in self.running:
                self.running[ident].set()
                if self.futures[ident].cancel():
                    self.futures.pop(ident)
                    self.running.pop(ident)
            self.db.execute("UPDATE jobs SET state='cancelled',stage='cancelled',ended=? WHERE id=?", (time.time(), ident))
        return {"ok": True, "job": self.job(self.row(ident))}

    def watch_rows(self):
        rows = self.db.execute("SELECT * FROM watches ORDER BY state, next_check LIMIT ?", (2 * MAX_WATCHES,))
        return [dict(row) | {"last_result": json.loads(row["last_result"] or "null")} for row in rows]

    def schedule(self):
        ticks = 0
        while not self.stopping.wait(2):
            ticks += 1
            if ticks % 30 == 0:
                self.expire()               # each minute: an answer does not outstay its time by more
            with self.guard:
                # Watches share the worker, with room left for owner requests.
                if self.active_count() >= 2:
                    continue
                row = self.db.execute("""SELECT * FROM watches
                    WHERE state='active' AND next_check<=? AND (last_job IS NULL OR NOT EXISTS (
                        SELECT 1 FROM jobs WHERE id=last_job AND state IN ('queued','running')))
                    ORDER BY next_check LIMIT 1""", (time.time(),)).fetchone()
                if not row:
                    continue
                self.enqueue(Request(mode="availability", product=row["product"], region=row["region"],
                                     currency=row["currency"]), watch=row["id"],
                             next_check=time.time() + row["interval_hours"] * 3600)

    def dispatch(self, name, args):
        if not isinstance(name, str) or name not in TOOLS:
            raise Invalid("Unknown shopping tool.")
        validate(args, TOOLS[name][1])
        if name == "shopping_worker":
            return self.describe()
        if name == "shopping_research":
            fields = dict(args)
            asked_as = fields.pop("request_key", None)
            for key in ("product", "compare_to", "url"):
                if key in fields:
                    fields[key] = (public_url if key == "url" else label)(fields[key])
            try:
                raw = base64.b64decode(fields.pop("image", ""), validate=True)
            except ValueError:
                raise Invalid("Invalid base64 image.") from None
            if raw:
                image_type(raw)
            if not any(fields.get(key) for key in ("product", "url", "visual_hint")) and not raw:
                raise Invalid("Supply a product, public URL or image.")
            if fields.get("mode") == "compare" and not fields.get("compare_to"):
                raise Invalid("Provide both products for a comparison.")
            if "parts" in fields:
                # Each part once, in the list's own order: the same request is the same request.
                fields["parts"] = ",".join(part for part in PARTS if part in fields["parts"].split(","))
            return self.enqueue(Request(**fields), raw, key=asked_as)
        with self.guard, self.db:
            if name == "shopping_research_status":
                if "id" in args:
                    row = self.row(args["id"])
                    return {"ok": True, "job": self.job(row, True)} if row else {"ok": False, "error": "job_not_found"}
                rows = self.db.execute("""SELECT * FROM jobs ORDER BY
                    CASE WHEN state IN ('queued','running') THEN 0 ELSE 1 END, created DESC LIMIT 24""")
                return {"ok": True, "jobs": [self.job(row) for row in rows]}
            if name == "shopping_cancel_research":
                return self.cancel_job(args["id"])
            if name == "shopping_list_watches":
                return {"ok": True, "watches": self.watch_rows()}
            if name == "shopping_cancel_watch":
                row = self.db.execute("SELECT last_job FROM watches WHERE id=?", (args["id"],)).fetchone()
                if not row:
                    return {"ok": False, "error": "watch_not_found"}
                self.db.execute("UPDATE watches SET state='cancelled',next_check=? WHERE id=?",
                                (time.time(), args["id"]))
                if row["last_job"]:
                    self.cancel_job(row["last_job"])
                return {"ok": True, "id": args["id"]}
            product = label(args["product"])
            region, currency, target = (args[key] for key in ("region", "currency", "target"))
            interval = args.get("interval_hours", 24)
            same = self.db.execute("""SELECT id FROM watches WHERE state='active' AND product=? COLLATE NOCASE
                                    AND region=? AND currency=? AND target=? AND interval_hours=?""",
                                   (product, region, currency, target, interval)).fetchone()
            if same:
                return {"ok": True, "id": same["id"]}
            if self.db.execute("SELECT count(*) FROM watches WHERE state='active'").fetchone()[0] >= MAX_WATCHES:
                return {"ok": False, "error": "watch_limit"}
            ident = uuid.uuid4().hex
            self.db.execute("INSERT INTO watches VALUES(?,?,?,?,?,?,?,?,NULL,NULL)",
                            (ident, product, region, currency, target, interval, "active", time.time()))
            self.prune()
            return {"ok": True, "id": ident}
