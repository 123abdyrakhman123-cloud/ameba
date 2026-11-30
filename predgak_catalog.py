"""Nested photo-based PredGAK catalog; access is covered by the GAK product."""


def _subject(key, name):
    return {'type': 'subject', 'key': key, 'name': name}


PREDGAK_NODE = {
    'type': 'group', 'key': 'predgak_photos', 'name': 'ПредГАК фотографии',
    'children': [
        {'type': 'group', 'key': 'predgak_therapy_section', 'name': 'Терапия', 'children': [
            _subject('predgak_rheumatology', 'Ревматология'),
            _subject('predgak_pulmonology', 'Пульмонология'),
            _subject('predgak_endocrinology', 'Эндокринология'),
            _subject('predgak_infections', 'Инфекционные болезни'),
            _subject('predgak_psychiatry', 'Психиатрия'),
            _subject('predgak_gastroenterology', 'Гастроэнтерология'),
            _subject('predgak_hematology', 'Гематология'),
            _subject('predgak_cardiology', 'Кардиология'),
            _subject('predgak_clinical_pharmacology', 'Клиническая фармакология'),
            _subject('predgak_nephrology', 'Нефрология'),
            _subject('predgak_family_medicine', 'Семейная медицина'),
            _subject('predgak_neurology', 'Неврология'),
            _subject('predgak_phthisiology', 'Фтизиатрия'),
            _subject('predgak_dermatology', 'Дерматовенерология'),
            _subject('predgak_occupational', 'Профессиональные болезни'),
        ]},
        {'type': 'group', 'key': 'predgak_pediatrics_section', 'name': 'Педиатрия', 'children': [
            _subject('predgak_pediatrics', 'Общая педиатрия'),
            _subject('predgak_child_infections', 'Детские инфекции'),
        ]},
        {'type': 'group', 'key': 'predgak_ozz_section', 'name': 'ОЗЗ', 'children': [
            _subject('predgak_public_health', 'Общественное здоровье и здравоохранение'),
        ]},
        {'type': 'group', 'key': 'predgak_surgery_section', 'name': 'Хирургия', 'children': [
            _subject('predgak_anesthesiology', 'Анестезиология и реаниматология'),
            _subject('predgak_faculty_surgery', 'Факультетская хирургия'),
            _subject('predgak_hospital_surgery', 'Госпитальная хирургия'),
            _subject('predgak_general_surgery', 'Общая хирургия'),
            _subject('predgak_child_surgery', 'Детская хирургия'),
            _subject('predgak_ent', 'Оториноларингология'),
            _subject('predgak_traumatology', 'Травматология и ортопедия'),
            _subject('predgak_urology', 'Урология'),
            _subject('predgak_oncology', 'Онкология'),
            _subject('predgak_ophthalmology', 'Офтальмология'),
            _subject('predgak_combustiology', 'Комбустиология'),
        ]},
        {'type': 'group', 'key': 'predgak_aig_section', 'name': 'АиГ', 'children': [
            _subject('predgak_obstetrics', 'Акушерство'),
            _subject('predgak_gynecology', 'Гинекология'),
        ]},
    ],
}
PREDGAK_SUBJECT_KEYS = tuple(
    leaf['key'] for section in PREDGAK_NODE['children'] for leaf in section['children']
)


def bank_for_question(number, section):
    if section == 'therapy':
        bank = {39: 'predgak_rheumatology', 40: 'predgak_pulmonology',
                48: 'predgak_endocrinology'}.get(number)
        if not bank:
            raise ValueError(f'No therapy subject assigned for question {number}')
        return bank
    bank = f'predgak_{section}'
    if bank not in PREDGAK_SUBJECT_KEYS:
        raise ValueError(f'Unknown PredGAK subject {bank}')
    return bank
