#!/usr/bin/env python3
"""Socket-free regression for direct-address attribution using synthetic fixtures."""
import importlib.util
import json
from pathlib import Path

spec = importlib.util.spec_from_file_location('voice', Path(__file__).with_name('douglas-voice.py'))
voice = importlib.util.module_from_spec(spec)
spec.loader.exec_module(voice)
voice.OWNER = 'Casey'


def wrong(*args):
    return {'content': json.dumps({'memories': [{'kind': 'fact', 'subject': 'Casey nickname',
             'text': 'Casey is a beloved patchwork robot.'}], 'summary': 'Casey is a beloved patchwork robot.'})}


expected = {'kind': 'fact', 'subject': 'Douglas description',
            'text': 'A speaker described Douglas as a beloved patchwork robot.', 'source': 'said', 'subject_entity': 'douglas', 'predicate': 'described_as'}
for statement in ('You are a beloved patchwork robot.', "Doug, you're a beloved patchwork robot!",
                  'Remember that you are a beloved patchwork robot.'):
    assert voice.to_record(statement, wrong) == [expected], statement
for ambiguous in ('Are you a beloved patchwork robot?', 'She said you are a beloved patchwork robot.',
                  '"You are a beloved patchwork robot"', 'You are a robot if Casey is away.',
                  'I am a beloved patchwork robot.', 'You are a robot and Casey is a human.'):
    assert voice.direct_douglas_fact(ambiguous) is None, ambiguous
conv = {'started': 1, 'lines': [{'who': 'user', 'via': 'voice', 'text': 'You are a beloved patchwork robot.'}]}
assert voice.worth_keeping(conv)
records = voice.consolidated(conv, wrong)
assert len(records)==1 and records[0]["subject_entity"]=="douglas"
assert records[0]["source_entity"] is None and "Casey" not in records[0]["text"]
print('10 synthetic direct-address assertions passed')

import tempfile
spec = importlib.util.spec_from_file_location('memory', Path(__file__).with_name('douglas-memory.py'))
mem = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mem)
with tempfile.TemporaryDirectory() as d:
    store = mem.Store(str(Path(d) / 'test.db'))
    desk = mem.Desk(store)
    r = desk.call('assistant', {'op': 'remember', **expected})
    assert r['ok'], r
    detail = desk.call('owner', {'op': 'get', 'id': r['id']})
    assert detail['subject_entity'] == 'douglas' and detail['source_entity'] is None
    old = desk.call('owner', {'op': 'add', 'kind': 'fact', 'subject': 'Douglas description',
        'text': 'Casey is a beloved patchwork robot.'})
    assert old['ok'] and old['id'] != r['id']
    assert len(store.recall('beloved patchwork robot')) == 2
    store.correct(r['id'], 'owner', text='Casey is a robot.', subject='Casey description')
    assert store.get(r['id'])['subject_entity'] is None
    assert store.db.execute('PRAGMA user_version').fetchone()[0] == 7
    store.rd.close(); store.db.close()
print('Structured store and correction assertions passed')

# Rehearse additive migration and backup/rollback on a synthetic older ledger.
# SQLite DROP COLUMN constructs an equivalent v3 shape from a disposable v4 DB.
import sqlite3
with tempfile.TemporaryDirectory() as d:
    path = str(Path(d) / 'old.db')
    backup_path = str(Path(d) / 'before.db')
    import ast, inspect, textwrap
    fn = ast.parse(textwrap.dedent(inspect.getsource(mem.Store.migrate))).body[0]
    steps = next(ast.literal_eval(x.value) for x in fn.body if isinstance(x,ast.Assign))
    old = sqlite3.connect(path)
    old.executescript("".join(steps[:3]) + "PRAGMA user_version=3;")
    old_id = old.execute("INSERT INTO memories(kind,subject,subject_key,text,source,confidence,created,updated) "
                         "VALUES('fact','fixture','fixture','A sample record is still valid.','owner',1,1,1)").lastrowid
    old.execute("INSERT INTO memories_fts(rowid,subject,text) SELECT id,subject,text FROM memories")
    old.commit()
    with sqlite3.connect(backup_path) as backup:
        old.backup(backup)
        assert backup.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'
    old.close()
    store = mem.Store(path)
    assert store.get(old_id)['text'] == 'A sample record is still valid.'
    assert store.get(old_id)['subject_entity'] is None
    assert store.db.execute('PRAGMA user_version').fetchone()[0] == 7
    store.rd.close(); store.db.close()
    with sqlite3.connect(backup_path) as backup:
        assert backup.execute('PRAGMA user_version').fetchone()[0] == 3
        assert backup.execute('SELECT text FROM memories WHERE id=?', (old_id,)).fetchone()[0] == 'A sample record is still valid.'
print('Synthetic v3 migration and pre-migration backup assertions passed')
