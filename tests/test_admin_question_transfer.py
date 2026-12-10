import json
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import webapp_server


class AdminQuestionTransferTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "questions.db"
        faculty_catalog = SimpleNamespace(FACULTIES={
            "lech": {
                "name": "🏥 Лечебное дело",
                "subjects": {2: [
                    {"key": "histology", "name": "🔬 Гистология"},
                    {"key": "biochemistry", "name": "⚗️ Биохимия"},
                ]},
            }
        })
        patch.dict(sys.modules, {"main": faculty_catalog}).start()
        self.addCleanup(patch.stopall)
        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                "CREATE TABLE questions (id INTEGER PRIMARY KEY, subject TEXT, question TEXT)"
            )
            conn.execute(
                "CREATE TABLE question_history "
                "(id INTEGER PRIMARY KEY, user_id INTEGER, subject TEXT, question_id INTEGER)"
            )
            conn.execute(
                "INSERT INTO questions VALUES (1, 'histology', 'Question body')"
            )
            conn.execute(
                "INSERT INTO question_history VALUES (1, 42, 'histology', 1)"
            )

    def tearDown(self):
        self.temp_dir.cleanup()

    def request(self, question_id="1", destination="biochemistry", auth=None):
        async def json_body():
            return {"destination_subject": destination}

        return SimpleNamespace(
            headers={"Authorization": auth or webapp_server.ADMIN_SESSION_TOKEN},
            match_info={"id": question_id},
            json=json_body,
        )

    async def test_move_changes_only_subject_and_preserves_question_id(self):
        with patch.object(webapp_server, "DB_PATH", str(self.db_path)):
            response = await webapp_server.handle_admin_question_move(self.request())

        self.assertEqual(response.status, 200)
        with sqlite3.connect(self.db_path) as conn:
            row = conn.execute("SELECT id, subject, question FROM questions").fetchone()
            history_subject = conn.execute(
                "SELECT subject FROM question_history WHERE question_id=1"
            ).fetchone()[0]
        self.assertEqual(row, (1, "biochemistry", "Question body"))
        self.assertEqual(history_subject, "biochemistry")
        self.assertIn("2 курс", json.loads(response.text)["destination_path"])

    async def test_duplicate_question_is_rejected_without_modification(self):
        with sqlite3.connect(self.db_path) as conn:
            conn.execute("INSERT INTO questions VALUES (2, 'biochemistry', '  QUESTION   BODY  ')")

        with patch.object(webapp_server, "DB_PATH", str(self.db_path)):
            response = await webapp_server.handle_admin_question_move(self.request())

        self.assertEqual(response.status, 409)
        with sqlite3.connect(self.db_path) as conn:
            source = conn.execute("SELECT subject FROM questions WHERE id=1").fetchone()[0]
        self.assertEqual(source, "histology")

    async def test_invalid_destination_and_non_admin_are_rejected(self):
        with patch.object(webapp_server, "DB_PATH", str(self.db_path)):
            invalid = await webapp_server.handle_admin_question_move(
                self.request(destination="not-a-subject")
            )
            forbidden = await webapp_server.handle_admin_question_move(
                self.request(auth="invalid")
            )

        self.assertEqual(invalid.status, 400)
        self.assertEqual(forbidden.status, 403)

    async def test_destination_catalog_contains_course_paths(self):
        destinations = webapp_server._admin_subject_destinations()
        histology = next(item for item in destinations if item["subject_key"] == "histology")
        self.assertIn("Лечебное дело", histology["path"])
        self.assertIn("2 курс", histology["path"])
        with patch.object(webapp_server, "DB_PATH", str(self.db_path)):
            with sqlite3.connect(self.db_path) as conn:
                conn.execute(
                    "INSERT INTO questions VALUES (2, 'predgak_therapy', 'Another question')"
                )
            destinations = webapp_server._admin_subject_destinations()
        self.assertIn(
            "predgak_therapy",
            {item["subject_key"] for item in destinations},
        )


if __name__ == "__main__":
    unittest.main()
