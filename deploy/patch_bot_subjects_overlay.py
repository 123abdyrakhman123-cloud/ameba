"""Patch only the bot catalog and startup hook in the pinned production image."""

from pathlib import Path
import sys


def replace_once(source, old, new, label):
    count = source.count(old)
    if count != 1:
        raise ValueError(f"{label}: expected one anchor, found {count}")
    return source.replace(old, new, 1)


def patch_catalog(path):
    source = path.read_text()
    replacements = (
        (
            '                _mapped("ped_pediatrics3", "👶 Педиатрия"),\n'
            '                _mapped("ped_propinternal", "🩻 Пропедевтика внутренних болезней"),',
            '                _mapped("ped_pediatrics3", "👶 Педиатрия"),\n'
            '                _mapped("ped_hygiene_children", "🧼 Гигиена детей и подростков"),\n'
            '                _mapped("ped_propinternal", "🩻 Пропедевтика внутренних болезней"),',
            "pediatrics course 3",
        ),
        (
            '                _mapped("ped_lor", "👂 ЛОР"),\n'
            '                _mapped("ped_ophthalmology", "👁 Офтальмология"),',
            '                _mapped("ped_lor", "👂 ЛОР"),\n'
            '                _mapped("ped_faculty_pediatrics", "👶 Факультетская педиатрия"),\n'
            '                _mapped("ped_ophthalmology", "👁 Офтальмология"),',
            "pediatrics course 4",
        ),
        (
            '                _mapped("ped_pediatrics5", "👶 Педиатрия 5"),\n'
            '                _mapped("pediatrics_infections", "🦠 Детские инфекции"),',
            '                _mapped("ped_pediatrics5", "👶 Педиатрия 5"),\n'
            '                _mapped("ped_epidemiology", "🦠 Эпидемиология"),\n'
            '                _mapped("pediatrics_infections", "🦠 Детские инфекции"),',
            "pediatrics course 5",
        ),
        (
            '3: [_mapped("mpd_propinternal", "🩻 Пропедевтика внутренних болезней"), _mapped("mpd_pathophysiology", "🫀 Патологическая физиология"), _mapped("mpd_hygiene", "🧼 Общая гигиена")],',
            '3: [_mapped("mpd_propinternal", "🩻 Пропедевтика внутренних болезней"), _mapped("mpd_pathophysiology", "🫀 Патологическая физиология"), _mapped("mpd_hygiene", "🧼 Общая гигиена"), _mapped("mpd_epidemiology", "🦠 Эпидемиология")],',
            "mpd course 3",
        ),
        (
            '5: [_mapped("mpd_infections", "🦠 Инфекционные болезни")],',
            '5: [_mapped("mpd_infections", "🦠 Инфекционные болезни"), _mapped("mpd_hygiene_children", "🧼 Гигиена детей и подростков")],',
            "mpd course 5",
        ),
        (
            '            3: [_mapped("pharm_biochemistry", "⚗️ Биохимия")],',
            '            2: [_mapped("pharm_analytical_chemistry", "⚗️ Аналитическая химия")],\n'
            '            3: [_mapped("pharm_biochemistry", "⚗️ Биохимия")],',
            "pharmacy course 2",
        ),
        (
            '    "ped_pediatrics3": "pediatrics3", "ped_pediatrics5": "pediatrics5",',
            '    "ped_pediatrics3": "pediatrics3", "ped_pediatrics5": "pediatrics5",\n'
            '    "ped_hygiene_children": "ped_hygiene_children",\n'
            '    "ped_faculty_pediatrics": "ped_faculty_pediatrics",\n'
            '    "ped_epidemiology": "ped_epidemiology",',
            "pediatrics bank mappings",
        ),
        (
            '    "mpd_pathophysiology": "pathophysiology", "mpd_hygiene": "hygiene",',
            '    "mpd_pathophysiology": "pathophysiology", "mpd_hygiene": "hygiene",\n'
            '    "mpd_hygiene_children": "mpd_hygiene_children",\n'
            '    "mpd_epidemiology": "mpd_epidemiology",',
            "mpd bank mappings",
        ),
        (
            '    "pharm_biochemistry": "biochemistry", "pharm_mmp": "mmp",',
            '    "pharm_biochemistry": "biochemistry", "pharm_mmp": "mmp",\n'
            '    "pharm_analytical_chemistry": "pharm_analytical_chemistry",',
            "pharmacy bank mapping",
        ),
    )
    for old, new, label in replacements:
        source = replace_once(source, old, new, label)
    compile(source, str(path), "exec")
    path.write_text(source)


def patch_init_db(path):
    source = path.read_text()
    source = replace_once(
        source,
        "migrate_subject_access_keys(conn)\n\nconn.commit()",
        "migrate_subject_access_keys(conn)\n"
        "from bot_subject_additions import sync_bot_subject_additions\n"
        'sync_bot_subject_additions(conn, os.path.join(os.path.dirname(__file__), "web_question_data", "subject_additions"))\n\n'
        "conn.commit()",
        "bot question-bank migration",
    )
    compile(source, str(path), "exec")
    path.write_text(source)


if __name__ == "__main__":
    catalog, init_db = map(Path, sys.argv[1:])
    patch_catalog(catalog)
    patch_init_db(init_db)
    print("Applied bot subject catalog and question-bank migration")
