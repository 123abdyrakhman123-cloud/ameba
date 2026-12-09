import sqlite3
import tempfile
import unittest
from pathlib import Path

from question_update_notifications import (
    capture_question_bank_updates,
    ensure_question_update_schema,
    set_question_update_template,
)
from webapp_schema import init_web_database


class QuestionUpdateNotificationTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = str(Path(self.temp_dir.name) / "questions.db")
        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                """CREATE TABLE questions (
                    id INTEGER PRIMARY KEY, subject TEXT, question TEXT,
                    option1 TEXT, option2 TEXT, option3 TEXT, option4 TEXT,
                    option5 TEXT, correct_option INTEGER, explanation TEXT
                )"""
            )
            for index in range(462):
                conn.execute(
                    "INSERT INTO questions(subject, question) VALUES('histology', ?)",
                    (f"existing {index}",),
                )

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_count_growth_creates_exactly_one_site_announcement(self):
        with sqlite3.connect(self.db_path) as conn:
            self.assertEqual(capture_question_bank_updates(conn), [])
            conn.executemany(
                "INSERT INTO questions(subject, question) VALUES('histology', ?)",
                [(f"new {index}",) for index in range(241)],
            )
            notices = capture_question_bank_updates(conn)
            self.assertEqual(len(notices), 1)
            self.assertEqual(notices[0]["added_count"], 241)
            self.assertEqual(notices[0]["old_count"], 462)
            self.assertEqual(notices[0]["total_count"], 703)
            self.assertIn("Добавлено: 241", notices[0]["body"])
            self.assertIn("703", notices[0]["body"])
            self.assertEqual(capture_question_bank_updates(conn), [])
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM web_announcements").fetchone()[0], 1)

    def test_admin_can_change_template_with_safe_placeholders(self):
        with sqlite3.connect(self.db_path) as conn:
            ensure_question_update_schema(conn)
            set_question_update_template(
                conn,
                "Обновился предмет {subject}",
                "+{added_count}; всего {total_count}; {path}",
            )
            conn.execute("INSERT INTO question_bank_snapshots(subject, question_count) VALUES('histology', 462)")
            conn.execute("UPDATE questions SET question='new row' WHERE id=1")
            conn.execute("INSERT INTO questions(subject, question) VALUES('histology', 'another')")
            notice = capture_question_bank_updates(conn)[0]
            self.assertEqual(notice["title"], "Обновился предмет Гистология")
            self.assertIn("+1; всего 463; Лечебное дело", notice["body"])

    def test_default_message_explains_growth_total_and_navigation(self):
        with sqlite3.connect(self.db_path) as conn:
            ensure_question_update_schema(conn)
            conn.execute(
                "INSERT INTO question_bank_snapshots(subject, question_count) VALUES('histology', 462)"
            )
            conn.executemany(
                "INSERT INTO questions(subject, question) VALUES('histology', ?)",
                [(f"new {index}",) for index in range(241)],
            )
            notice = capture_question_bank_updates(conn)[0]
        self.assertIn("Гистология", notice["title"])
        self.assertIn("Добавлено: 241", notice["body"])
        self.assertIn("Всего вопросов в предмете: 703", notice["body"])
        self.assertIn("Решать тесты", notice["body"])
        self.assertIn("Лечебное дело → 2 курс → Гистология", notice["body"])

    def test_web_startup_publishes_growth_but_not_existing_bank_as_new(self):
        with sqlite3.connect(self.db_path) as conn:
            conn.execute("DELETE FROM questions")
            conn.executemany(
                "INSERT INTO questions(subject, question) VALUES('histology', ?)",
                [(f"existing {index}",) for index in range(462)],
            )
        init_web_database(self.db_path)
        with sqlite3.connect(self.db_path) as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM web_announcements").fetchone()[0], 0)
            conn.executemany(
                "INSERT INTO questions(subject, question) VALUES('histology', ?)",
                [(f"new {index}",) for index in range(241)],
            )
        init_web_database(self.db_path)
        with sqlite3.connect(self.db_path) as conn:
            title, body = conn.execute(
                "SELECT title, body FROM web_announcements ORDER BY id DESC LIMIT 1"
            ).fetchone()
        self.assertIn("Гистология", title)
        self.assertIn("Добавлено: 241", body)
        self.assertIn("Всего вопросов в предмете: 703", body)


if __name__ == "__main__":
    unittest.main()
