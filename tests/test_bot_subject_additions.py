import sqlite3
import unittest

from deploy.bot_subject_additions import BANKS, sync_bot_subject_additions


class BotSubjectAdditionTests(unittest.TestCase):
    def test_banks_seed_with_source_multiplicity_and_are_idempotent(self):
        conn = sqlite3.connect(":memory:")
        conn.execute(
            """CREATE TABLE questions (
                id INTEGER PRIMARY KEY, subject TEXT, question TEXT, option1 TEXT,
                option2 TEXT, option3 TEXT, option4 TEXT, option5 TEXT,
                correct_option INTEGER, explanation TEXT
            )"""
        )

        first = sync_bot_subject_additions(conn, "web_question_data/subject_additions")
        second = sync_bot_subject_additions(conn, "web_question_data/subject_additions")
        counts = dict(conn.execute("SELECT subject, COUNT(*) FROM questions GROUP BY subject"))

        self.assertEqual(sum(first.values()), 2482)
        self.assertTrue(all(count == 0 for count in second.values()))
        for subject, _, expected_count in BANKS:
            self.assertEqual(counts[subject], expected_count)

        conn.close()


if __name__ == "__main__":
    unittest.main()
