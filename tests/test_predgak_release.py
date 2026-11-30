import hashlib
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest

from deploy.patch_predgak_overlay import apply_overlay, replace_function
from deploy.predgak_release_seed import seed_predgak


class ReleaseTests(unittest.TestCase):
    def test_backup_and_repeatable_import_preserve_existing_data(self):
        with tempfile.TemporaryDirectory() as tmp:
            db=Path(tmp)/'existing.sqlite3'
            with sqlite3.connect(db) as conn:
                conn.execute('CREATE TABLE sessions(id INTEGER PRIMARY KEY,data TEXT)')
                conn.execute("INSERT INTO sessions VALUES (42,'ongoing exam')")
            first=seed_predgak(db)
            backup=db.with_name(db.name+'.before-predgak-20261130')
            digest=hashlib.sha256(backup.read_bytes()).hexdigest()
            second=seed_predgak(db)
            self.assertEqual(first,{'inserted':586,'review':11})
            self.assertEqual(second,{'unchanged':586,'review':11})
            self.assertEqual(hashlib.sha256(backup.read_bytes()).hexdigest(),digest)
            with sqlite3.connect(db) as conn:
                self.assertEqual(conn.execute('SELECT * FROM sessions').fetchall(),[(42,'ongoing exam')])
                plan=conn.execute('EXPLAIN QUERY PLAN SELECT id FROM questions WHERE subject=?',('predgak_pediatrics',)).fetchall()
                self.assertTrue(any('idx_predgak_subject_lookup' in row[-1] for row in plan))
            with sqlite3.connect(backup) as conn:
                self.assertEqual(conn.execute('SELECT * FROM sessions').fetchall(),[(42,'ongoing exam')])
                self.assertEqual(conn.execute("SELECT COUNT(*) FROM sqlite_master WHERE name='predgak_sources'").fetchone()[0],0)

    def test_overlay_validates_every_baseline_before_writing(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);(root/'first.py').write_text('x=1\n');(root/'second.py').write_text('x=2\n')
            payload={'web':{
                'first.py':{'sha256':hashlib.sha256(b'x=1\n').hexdigest(),'replacements':[{'old':'x=1','new':'x=3'}]},
                'second.py':{'sha256':'wrong'},
            }}
            with self.assertRaises(ValueError): apply_overlay('web',root,payload)
            self.assertEqual((root/'first.py').read_text(),'x=1\n')

    def test_function_patch_preserves_decorators_and_surrounding_code(self):
        text='x=1\n@handler\ndef target():\n    return 1\n\ndef other():\n    return 2\n'
        patched=replace_function(text,'target','def target():\n    return 3\n')
        self.assertEqual(patched,text.replace('return 1','return 3'))

    def test_release_payload_has_only_expected_scope(self):
        root=Path(__file__).resolve().parents[1]
        payload=json.loads((root/'deploy/predgak_overlay_snippets.json').read_text())
        self.assertEqual(set(payload['bot']),{'faculty_catalog.py','main.py','webapp_server.py','init_db.py','static/app.js','static/index.html'})
        self.assertEqual(set(payload['web']),{'faculty_catalog.py','webapp_server.py','webapp_catalog.py','web_static/app.js','web_main.py','web_static/index.html'})


if __name__=='__main__': unittest.main()
