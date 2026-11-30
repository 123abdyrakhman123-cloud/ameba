"""Parse, classify and import a reviewable PredGAK source batch locally."""

import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import re
import sqlite3
import unicodedata

from predgak_catalog import PREDGAK_SUBJECT_KEYS, bank_for_question


SOURCE_DIR = Path(__file__).parent / 'question_data' / 'predgak'
BATCH_ID = 'predgak-2026-11-30'
SECTIONS = {
    'therapy': 'Терапия', 'pediatrics': 'Педиатрия', 'infections': 'Инфекционные болезни',
    'child_infections': 'Детские инфекции', 'psychiatry': 'Психиатрия',
    'ozz': 'ОЗЗ', 'surgery': 'Хирургия', 'aig': 'АиГ',
}
ROUTES = {39: 'therapy', 40: 'therapy', 48: 'therapy', 53: 'psychiatry', 80: 'child_infections',
          **{n: 'infections' for n in (38, 41, 42, 50, 51, 59, 88)}}
REVIEW_REASONS = {
    43: 'Ранее запрошена проверка ответа; в актуальном LOW указан вариант 5. Ответ не заменялся.',
    50: 'Вариант 3 содержит посторонний фрагмент «авершения теста»; исходный текст сохранён.',
    54: 'Ранее запрошена проверка ответа; в актуальном LOW указан вариант 2. Ответ не заменялся.',
    58: 'Вопрос обрывается на «консультировать ребенка в». Нужна полная формулировка.',
    62: 'Конфликт: знаком ! отмечен вариант 1, а строка правильного ответа указывает вариант 3.',
    71: 'В замечаниях назван удалённым дублем; в текущем файле он есть. Не удалять без подтверждения.',
    79: 'По замечаниям отложен для дополнительной проверки. Текст из сообщения сохранён.',
}
REQUESTED_NUMBERS = {38,39,40,41,42,43,48,50,51,53,54,56,59,71,72,79,80,88}
HEADER = re.compile(r'^Вопрос\s+(\d+)\s*\(исходный\s*№\s*(\d+)\)\.\s*', re.M)
ANSWER = re.compile(r'^правильный\s+ответ\s+(?:\(вариант\s*)?(\d+)\)?\s*', re.M | re.I)
PHRASES = (
    re.compile(re.escape('(данный термин в этом учебнике не используется)'), re.I),
    re.compile(r'Кудайбергенова\s+И\.\s*О\.\s*\(ред\.\)', re.I),
)


def clean_text(value):
    for pattern in PHRASES:
        value = pattern.sub('', value)
    return value


def normalized(value):
    value = unicodedata.normalize('NFKC', value or '').casefold().replace('ё', 'е')
    return ' '.join(value.split())


def parse_source(text, source_name):
    headers = list(HEADER.finditer(text))
    if not headers:
        raise ValueError(f'{source_name}: no questions found')
    rows = []
    for index, header in enumerate(headers):
        number, original_number = int(header[1]), int(header[2])
        block = text[header.end():headers[index+1].start() if index+1 < len(headers) else len(text)]
        answers = list(ANSWER.finditer(block))
        if len(answers) != 1:
            raise ValueError(f'{source_name} #{number}: expected exactly one explicit answer')
        answer = answers[0]
        body = block[:answer.start()]
        option_markers = list(re.finditer(r'^\s*([1-6])\.\s*', body, re.M))
        expected = list(range(1, len(option_markers)+1))
        if not 2 <= len(expected) <= 6 or [int(m[1]) for m in option_markers] != expected:
            raise ValueError(f'{source_name} #{number}: invalid option numbering')
        options, marked = [], []
        for oi, marker in enumerate(option_markers):
            value = body[marker.end():option_markers[oi+1].start() if oi+1 < len(option_markers) else len(body)].strip()
            if re.search(r'!\s*$', value):
                marked.append(oi+1)
                value = re.sub(r'\s*!\s*$', '', value)
            if not value:
                raise ValueError(f'{source_name} #{number}: empty option')
            options.append(clean_text(value))
        remainder = block[answer.end():]
        confidence = re.search(r'^confidence:\s*(HIGH|LOW)\s*$', remainder, re.M)
        explanation = remainder[:confidence.start()] if confidence else remainder
        explanation = re.sub(r'\n?```\s*$', '', explanation).strip()
        correct = int(answer[1])
        if correct not in expected:
            raise ValueError(f'{source_name} #{number}: answer out of range')
        if not explanation:
            raise ValueError(f'{source_name} #{number}: missing explanation')
        reasons = [REVIEW_REASONS[number]] if number in REVIEW_REASONS else []
        if marked and marked != [correct] and not reasons:
            reasons.append('Номер ответа не совпадает с восклицательным маркером источника.')
        question = clean_text(body[:option_markers[0].start()].strip())
        if not question:
            raise ValueError(f'{source_name} #{number}: missing question')
        rows.append(dict(
            source_key=f'{BATCH_ID}:{number}', number=number, original_number=original_number,
            source_file=source_name, question=question, options=options,
            correct_option=correct, explanation=clean_text(explanation), marked_options=marked,
            confidence=confidence[1] if confidence else None,
            section=ROUTES.get(number, 'pediatrics'),
            status='review' if reasons else 'ready', review_reasons=reasons,
        ))
    return rows


def load_batch(source_dir=SOURCE_DIR):
    items, sources, seen = [], [], set()
    for filename in ('high.md', 'low.md', 'text_additions.md'):
        path = Path(source_dir) / filename
        raw = path.read_bytes()
        text = raw.decode('utf-8-sig')
        rows = parse_source(text, filename)
        for row in rows:
            if row['number'] in seen:
                raise ValueError(f"Repeated source number {row['number']}; reconcile sources explicitly")
            seen.add(row['number'])
        items.extend(rows)
        sources.append(dict(file=filename, questions=len(rows), sha256=hashlib.sha256(raw).hexdigest(),
                            removed=[len(p.findall(text)) for p in PHRASES]))
    return sorted(items, key=lambda row: row['number']), sources


def _hash(item):
    fields = {key:item[key] for key in ('number','original_number','question','options','correct_option','explanation','status')}
    return hashlib.sha256(json.dumps(fields, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def _identity(question, options, correct):
    values=list(options)
    return normalized(question), tuple(normalized(v) for v in values+[None]*(6-len(values))), correct


def import_batch(conn, items, bank_by_section=None, *, approved_review_keys=()):
    """Keep all sources; publish ready rows only. Repeated imports preserve IDs."""
    banks = {key:f'predgak_{key}' for key in SECTIONS} if bank_by_section is None else bank_by_section
    if set(banks) != set(SECTIONS) or any(not re.fullmatch(r'[a-z0-9_]{1,64}', bank) for bank in banks.values()):
        raise ValueError('An explicit, valid bank key is required for every PredGAK section')
    keys = [row['source_key'] for row in items]
    if len(set(keys)) != len(keys):
        raise ValueError('Duplicate source keys')
    for row in items:
        if row['section'] not in banks or row['status'] not in {'ready','review'}:
            raise ValueError('Invalid section or review status')
        if row.get('target_bank') is not None and row['target_bank'] not in PREDGAK_SUBJECT_KEYS:
            raise ValueError('Unknown target PredGAK subject')
        if row['status']=='review':
            continue
        if not row['question'] or not row['explanation'] or not 2 <= len(row['options']) <= 6:
            raise ValueError('Incomplete source item')
        if row['correct_option'] not in range(1,len(row['options'])+1):
            raise ValueError('Invalid answer')
        if not all(str(value or '').strip() for value in row['options']):
            raise ValueError('Empty answer option')
        if row['status']=='ready' and row.get('review_reasons'):
            raise ValueError('Review issues must be resolved explicitly before publishing')
        if row['status']=='ready' and row.get('marked_options') and row['marked_options']!=[row['correct_option']]:
            raise ValueError('Conflicting answer cannot be published')
    counts = Counter()
    conn.execute('SAVEPOINT predgak_import')
    try:
        conn.execute('''CREATE TABLE IF NOT EXISTS questions (
            id INTEGER PRIMARY KEY AUTOINCREMENT, subject TEXT NOT NULL, question TEXT NOT NULL,
            option1 TEXT, option2 TEXT, option3 TEXT, option4 TEXT, option5 TEXT,
            correct_option INTEGER, explanation TEXT, option6 TEXT)''')
        if 'option6' not in {r[1] for r in conn.execute('PRAGMA table_info(questions)')}:
            conn.execute('ALTER TABLE questions ADD COLUMN option6 TEXT')
        conn.execute('CREATE INDEX IF NOT EXISTS idx_predgak_subject_lookup ON questions(subject)')
        conn.execute('''CREATE TABLE IF NOT EXISTS predgak_sources (
            source_key TEXT PRIMARY KEY, number INTEGER NOT NULL, original_number INTEGER NOT NULL,
            source_file TEXT NOT NULL, section TEXT NOT NULL, status TEXT NOT NULL,
            content_hash TEXT NOT NULL, source_json TEXT NOT NULL, question_id INTEGER,
            owns_question INTEGER NOT NULL DEFAULT 0)''')
        for item in items:
            digest = _hash(item)
            old = conn.execute('SELECT content_hash,question_id,owns_question,status FROM predgak_sources WHERE source_key=?', (item['source_key'],)).fetchone()
            # Approval can publish an unchanged review record, never replace edited content.
            promoting = bool(old and item['source_key'] in approved_review_keys
                             and old[3]=='review' and old[1] is None and item['status']=='ready'
                             and old[0]==_hash({**item,'status':'review'}))
            if old and old[0] != digest and not promoting:
                raise ValueError(f"Source #{item['number']} changed; review before replacing a published record")
            if promoting:
                counts['promoted'] += 1
            question_id = old[1] if old else None
            owns_question = old[2] if old else 0
            if item['status']=='ready':
                bank = item.get('target_bank') or (bank_for_question(item['number'], item['section']) if bank_by_section is None else banks[item['section']])
                identity = _identity(item['question'],item['options'],item['correct_option'])
                matches = [r[0] for r in conn.execute(
                    'SELECT id,question,option1,option2,option3,option4,option5,option6,correct_option FROM questions WHERE subject=?', (bank,))
                    if _identity(r[1],r[2:8],r[8]) == identity]
                if question_id is not None:
                    existing = conn.execute('SELECT question,option1,option2,option3,option4,option5,option6,correct_option,subject FROM questions WHERE id=?',(question_id,)).fetchone()
                    if not existing or _identity(existing[0],existing[1:7],existing[7]) != identity:
                        raise ValueError('Imported question was removed or edited; refusing to overwrite it')
                    if existing[8] != bank and not owns_question:
                        raise ValueError('Cannot move a pre-existing question reused by this import')
                    if matches and question_id not in matches:
                        raise ValueError('Target already has a different question ID; manual merge required')
                    conn.execute('UPDATE questions SET subject=? WHERE id=?',(bank,question_id))
                    counts['unchanged'] += 1
                elif matches:
                    question_id = matches[0]
                    counts['reused'] += 1
                else:
                    options = item['options']+[None]*(6-len(item['options']))
                    cursor = conn.execute('''INSERT INTO questions(subject,question,option1,option2,option3,option4,option5,option6,correct_option,explanation)
                        VALUES (?,?,?,?,?,?,?,?,?,?)''', (bank,item['question'],*options,item['correct_option'],item['explanation']))
                    question_id = cursor.lastrowid
                    owns_question = 1
                    counts['inserted'] += 1
            else:
                counts['review'] += 1
            conn.execute('''INSERT INTO predgak_sources(source_key,number,original_number,source_file,section,status,content_hash,source_json,question_id,owns_question)
                VALUES (?,?,?,?,?,?,?,?,?,?) ON CONFLICT(source_key) DO UPDATE SET
                source_file=excluded.source_file,section=excluded.section,source_json=excluded.source_json,
                status=excluded.status,content_hash=excluded.content_hash,
                question_id=excluded.question_id,owns_question=excluded.owns_question''',
                (item['source_key'],item['number'],item['original_number'],item['source_file'],item['section'],item['status'],digest,
                 json.dumps(item,ensure_ascii=False),question_id,owns_question))
        conn.execute('RELEASE predgak_import')
    except Exception:
        conn.execute('ROLLBACK TO predgak_import')
        conn.execute('RELEASE predgak_import')
        raise
    return dict(counts)


def export_batch(output_dir, items, sources):
    root=Path(output_dir)
    root.mkdir(parents=True,exist_ok=True)
    summary=[]
    all_markdown=['# ПредГАК: объединённая база', '', 'Номера и ответы сохранены из источников. Записи «review» не опубликованы в таблице вопросов.', '']
    review=['# ПредГАК: требуется уточнение', '']
    for section,label in SECTIONS.items():
        selected=[row for row in items if row['section']==section]
        ready=[row for row in selected if row['status']=='ready']
        lines=[f'# ПредГАК · {label}', '', f'Всего: {len(selected)}. Готовы к локальному импорту: {len(ready)}.', '']
        import_lines=[]
        for row in selected:
            block=[f"## №{row['number']} · исходный №{row['original_number']}", '',
                   f"Источник: {row['source_file']}. Статус: {row['status']}.", '', row['question'], '']
            block.extend(f'{i}. {value}' for i,value in enumerate(row['options'],1))
            block.extend(['',f"Ответ источника: вариант {row['correct_option']}.",'',row['explanation'],''])
            if row['review_reasons']:
                block.extend(['**Для проверки:** '+ ' '.join(row['review_reasons']), ''])
                review.extend(block)
            else:
                import_lines.extend(['[Q] '+row['question']])
                import_lines.extend(('[A+] ' if i==row['correct_option'] else '[A-] ')+value
                                    for i,value in enumerate(row['options'],1))
                import_lines.extend(['[E] '+row['explanation'],'[/]',''])
            lines.extend(block)
        (root/f'{label}.md').write_text('\n'.join(lines),encoding='utf-8')
        imports=root/'import'
        imports.mkdir(exist_ok=True)
        (imports/f'{section}.txt').write_text('\n'.join(import_lines),encoding='utf-8')
        all_markdown.extend(lines)
        summary.append(dict(section=section,label=label,total=len(selected),ready=len(ready),review=len(selected)-len(ready)))
    manifest=dict(batch_id=BATCH_ID,total=len(items),ready=sum(s['ready'] for s in summary),
                  review=sum(s['review'] for s in summary),sections=summary,sources=sources,
                  missing_requested=sorted(REQUESTED_NUMBERS-{row['number'] for row in items}),
                  production_modified=False,access_rules_modified=False)
    (root/'all_questions.json').write_text(json.dumps(items,ensure_ascii=False,indent=2),encoding='utf-8')
    (root/'manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding='utf-8')
    (root/'ПредГАК_все_вопросы.md').write_text('\n'.join(all_markdown),encoding='utf-8')
    (root/'Для_проверки.md').write_text('\n'.join(review),encoding='utf-8')
    report=['# Итоги сборки ПредГАК', '', '| Раздел | Всего | Готовы локально | На проверке |', '| --- | ---: | ---: | ---: |']
    report.extend(f"| {s['label']} | {s['total']} | {s['ready']} | {s['review']} |" for s in summary)
    report.extend(['',f"Всего: {manifest['total']}; готово: {manifest['ready']}; на проверке: {manifest['review']}.", '',
        'Объединены HIGH (25), LOW (42) и вопросы из сообщений (12). Номера из сообщений больше не считаются отсутствующими.',
        '№39, 40, 48: терапия; №38, 41, 42, 50, 51, 59, 88: инфекции; №80: детские инфекции; №53: психиатрия.',
        'Остальные вопросы отнесены к педиатрии; спорные записи сохранены в этом разделе со статусом review.',
        'Из нового списка не получены тексты №56 и №72. Номера в скобках не использовались вместо отображаемых номеров.',
        'Удалено 4 вхождения фразы о неиспользуемом термине и 17 упоминаний редактора. Оригиналы сохранены в исходных файлах.',
        '№43, 50, 54, 58, 62, 71 и 79 не включены в файлы импорта: полные тексты и причины находятся в «Для_проверки.md».',
        '№71 не удалён из исходников и не опубликован: подтверждённый дубль по тексту не установлен. Для №72 текста нет.',
        'Ответы не исправлялись и независимо медицински не проверялись. Метки HIGH/LOW являются метками авторов файлов.',
        'predgak-review.sqlite3 — отдельная локальная база: в questions только готовые записи, в predgak_sources сохранены все записи.',
        'В prod ничего не загружено; права доступа и существующий ГАК не изменены. Размещение в интерфейсе требует подтверждения.',
        'Импорт повторяемый: повторный запуск не создаёт дубли и сохраняет ID. Перенос собственной импортированной записи меняет раздел без нового ID.', ''])
    (root/'00_Итоги.md').write_text('\n'.join(report),encoding='utf-8')
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--db', type=Path, required=True, help='Explicit local review database')
    parser.add_argument('--source-dir', type=Path, default=SOURCE_DIR)
    parser.add_argument('--export-dir', type=Path)
    args = parser.parse_args()
    path = args.db.resolve()
    if path == Path('/data') or Path('/data') in path.parents or Path('/data-web') in path.parents:
        parser.error('This preparation CLI does not modify production database paths')
    items,sources = load_batch(args.source_dir)
    path.parent.mkdir(parents=True,exist_ok=True)
    with sqlite3.connect(path) as conn:
        result = import_batch(conn,items)
    if args.export_dir:
        export_batch(args.export_dir,items,sources)
    print(json.dumps(dict(total=len(items),import_result=result,sections=dict(Counter(row['section'] for row in items)),
                         missing_requested=sorted(REQUESTED_NUMBERS-{r['number'] for r in items}),sources=sources),ensure_ascii=False,indent=2))


if __name__ == '__main__':
    main()
