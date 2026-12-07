"""Rehearse an upgrade to schema 7 and the immediate rollback to 5 on a private SQLite backup,
leaving the input read-only. The backup may be the schema of the last release (5) or of main's
earlier service (3): the rollback only removes what schema 7 added, so it lands on 5 either way,
and the backup itself is the way back to 3."""
import argparse
import hashlib
import importlib.util
import os
from pathlib import Path
import sqlite3
import tempfile

ADDITIONS=("knowledge_receipts","entity_redirects","memory_links","import_drafts")
PREVIOUS,CURRENT=5,7    # what douglas_knowledge.switch_extensions moves a database between

def revert_empty(connection):
    """The immediate release rollback is atomic. Abort if any new data would be lost."""
    connection.execute("BEGIN IMMEDIATE")
    try:
        if connection.execute("PRAGMA user_version").fetchone()!=(CURRENT,):
            raise ValueError(f"Expected schema {CURRENT}.")
        if any(connection.execute("SELECT 1 FROM "+t+" LIMIT 1").fetchone() for t in ADDITIONS):
            raise ValueError("Post-migration records exist. Preserve them before a downgrade.")
        for table in ADDITIONS:connection.execute("DROP TABLE "+table)
        connection.execute(f"PRAGMA user_version={PREVIOUS}")
        connection.commit()
    except BaseException:
        connection.rollback()
        raise

def fingerprint(connection):
    # SQLite's dump includes authoritative rows, audit, FTS internals and embedding bytes.
    h=hashlib.sha256()
    for line in connection.iterdump():
        h.update(line.encode())
        h.update(b"\n")
    return h.hexdigest()

def rehearse(source):
    with tempfile.TemporaryDirectory() as tmp:
        path=Path(tmp)/"rehearsal.db"
        with sqlite3.connect(source.resolve().as_uri()+"?mode=ro",uri=True) as original,sqlite3.connect(path) as db:
            original.backup(db)
            start=db.execute("PRAGMA user_version").fetchone()[0]
            assert start<=PREVIOUS,f"Expected a backup from before schema {CURRENT}, found schema {start}."
            before=fingerprint(db)
        # Test the actual migration implementation, without provisioning new directory entries.
        old=os.environ.pop("MEMORY_ENTITIES",None)
        try:
            spec=importlib.util.spec_from_file_location("migration_store",Path(__file__).with_name("douglas-memory.py"))
            m=importlib.util.module_from_spec(spec)
            spec.loader.exec_module(m)
            store=m.Store(str(path))
            store.rd.close()
            store.db.close()
        finally:
            if old is not None:os.environ["MEMORY_ENTITIES"]=old
        with sqlite3.connect(path) as db:
            assert db.execute("PRAGMA user_version").fetchone()==(CURRENT,)
            assert db.execute("PRAGMA integrity_check").fetchone()==("ok",)
            assert not db.execute("PRAGMA foreign_key_check").fetchall()
            # What a clean rollback leaves, for a backup too old to be restored by it exactly.
            with sqlite3.connect(Path(tmp)/"expected.db") as twin:
                db.backup(twin)
                revert_empty(twin)
                expected=fingerprint(twin)
            # Verify a rollback with a pending draft, then resume on the identical v7 data.
            db.execute("INSERT INTO import_drafts VALUES(?,?,?,?)",("fixture-check","fixture-document",1,"{}"))
            db.commit()
            m.knowledge.switch_extensions(db,restore=False)
            assert db.execute("SELECT count(*) FROM v7_parked_import_drafts").fetchone()[0]==1
            m.knowledge.switch_extensions(db,restore=True)
            # ALTER TABLE may quote table names in sqlite_master without changing the schema.
            assert db.execute("SELECT item_key FROM import_drafts").fetchone()==("fixture-check",)
            assert db.execute("PRAGMA foreign_key_check").fetchall()==[]
            db.execute("DELETE FROM import_drafts WHERE item_key='fixture-check'")
            db.commit()
            revert_empty(db)
            assert db.execute("PRAGMA integrity_check").fetchone()==("ok",)
            assert db.execute("PRAGMA user_version").fetchone()==(PREVIOUS,)
            assert fingerprint(db)==expected
            if start==PREVIOUS:assert expected==before    # only a backup already at 5 comes back byte for byte
    return True

if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("backup",type=Path)
    rehearse(parser.parse_args().backup)
    print("Forward migration, empty-table rollback, foreign keys and full logical fingerprint passed.")
