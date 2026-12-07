"""Idempotently seed the approved faculty-specific question banks."""

from pathlib import Path
from collections import Counter

from import_questions import parse_file


BANKS = (
    ("ped_hygiene_children", "hygiene_children_adolescents.txt", 490),
    ("mpd_hygiene_children", "hygiene_children_adolescents.txt", 490),
    ("ped_faculty_pediatrics", "faculty_pediatrics.txt", 95),
    ("ped_epidemiology", "epidemiology.txt", 494),
    ("mpd_epidemiology", "epidemiology.txt", 494),
    ("pharm_analytical_chemistry", "analytical_chemistry.txt", 419),
)


def sync_bot_subject_additions(conn, data_dir):
    data_dir = Path(data_dir)
    inserted_by_subject = {}
    for subject, filename, expected_count in BANKS:
        questions = parse_file(str(data_dir / filename))
        if len(questions) != expected_count:
            raise ValueError(
                f"{subject}: expected {expected_count} parsed questions, got {len(questions)}"
            )

        existing = Counter(
            tuple(row)
            for row in conn.execute(
                """SELECT question, option1, option2, option3, option4, option5,
                          correct_option, explanation
                   FROM questions WHERE subject=?""",
                (subject,),
            )
        )
        expected = Counter(
            (
                question["question"], question["option1"], question["option2"],
                question["option3"], question["option4"], question["option5"],
                question["correct_option"], question["explanation"],
            )
            for question in questions
        )
        inserted = 0
        for row, expected_count in expected.items():
            missing = max(0, expected_count - existing[row])
            for _ in range(missing):
                conn.execute(
                    """INSERT INTO questions (
                        subject, question, option1, option2, option3, option4, option5,
                        correct_option, explanation
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (subject, *row),
                )
            inserted += missing
        inserted_by_subject[subject] = inserted
    return inserted_by_subject
