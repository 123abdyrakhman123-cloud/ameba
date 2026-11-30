"""Reviewable November source collection. No source file or live DB is modified."""

import argparse
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path
import re
import sqlite3
import unicodedata
import zipfile
from xml.etree import ElementTree as ET

from predgak_catalog import PREDGAK_NODE, bank_for_question
from predgak_import import SOURCE_DIR, _identity, clean_text, import_batch, load_batch


COLLECTION_DIR = SOURCE_DIR / 'november30'
MIXED_SOURCE_HASHES = {
    'ГАК.md': 'ac00fa2c22bb66bd99ccd15a57b027eabda7deafa18d8b05735211f70e95d725',
    'Педгак 3 таб Алмазбек.md': 'd7bd836c6b867b6c6c7fd4553bc403daaed6ebf46bd043e0a582c36350645e66',
    'Спорные.md': 'cc54641ae7d07b1eb05ea7c9269ff031a7677a12d7585a22935eb800b81ffcdc',
    'Спорные (1).md': '90a5f3d11f6978e7e17cd058ef46b8ddb2efb4b0acdcf9adf282244b5dc037b2',
}
APPROVED_DISPUTED_BANKS = {
    'Спорные.md': {1:'pediatrics',2:'cardiology',3:'pediatrics',4:'hospital_surgery'},
    'Спорные (1).md': {
        5:'faculty_surgery',6:'ent',7:'neurology',8:'child_infections',9:'endocrinology',
        10:'faculty_surgery',11:'child_infections',12:'oncology',14:'pediatrics',
        15:'gynecology',16:'gastroenterology',17:'traumatology',18:'pediatrics',
        19:'gastroenterology',20:'endocrinology',21:'pediatrics',22:'general_surgery',
        23:'urology',24:'faculty_surgery',25:'infections',26:'general_surgery',
        27:'endocrinology',28:'traumatology',
    },
}
UNNUMBERED_HEADINGS = (
    'Каким симптомом характеризуется почечный синдром геморрагического васкулита?',
)
FILE_BANKS = {
    'predgak_otvety_high (1).md': 'anesthesiology',
    'predgak_otvety_low (1).md': 'anesthesiology',
    'predgak_otvety_high (2).md': 'faculty_surgery',
    'predgak_otvety_low (2).md': 'faculty_surgery',
    'predgak_otvety_high (3).md': 'ent',
    'predgak_otvety_low (3).md': 'ent',
    'predgak_otvety_high (4).md': 'hospital_surgery',
    'predgak_otvety_low (4).md': 'hospital_surgery',
    'predgak_otvety_high (5).md': 'traumatology',
    'predgak_otvety_low (5).md': 'traumatology',
    'predgak_otvety_low (6).md': 'urology',
    'predgak_otvety_high (6).md': 'gastroenterology',
    'predgak_otvety_low (7).md': 'gastroenterology',
    'predgak_otvety_high (7).md': 'hematology',
    'predgak_otvety_low (8).md': 'hematology',
    'predgak_otvety_high_CVS.md': 'cardiology',
    'predgak_otvety_high (2) (1).md': 'clinical_pharmacology',
    'predgak_otvety_low (2) (1).md': 'clinical_pharmacology',
    'predgak_otvety_high (8).md': 'nephrology',
    'predgak_otvety_low (9).md': 'nephrology',
    'predgak_otvety_high (9).md': 'pulmonology',
    'predgak_otvety_low (10).md': 'pulmonology',
    'predgak_otvety_high (10).md': 'rheumatology',
    'predgak_otvety_low (11).md': 'rheumatology',
    'predgak_otvety_high (11).md': 'family_medicine',
    'predgak_otvety_low (12).md': 'family_medicine',
    'Невра.md': 'neurology', 'Невра (1).md': 'neurology',
    'Фтиз.md': 'phthisiology', 'Фтиз (1).md': 'phthisiology',
    'Псих (1).md': 'psychiatry',
    'Инфекции.md': 'infections', 'Инфекции (1).md': 'infections',
    'Дерма.md': 'dermatology', 'Дерма (1).md': 'dermatology',
    'ОСТАКТИ ХАЙ.docx': 'hospital_surgery',
    'Спорные.md': None, 'Спорные (1).md': None,
}
HEADER = re.compile(
    r'^(?:#{1,6}\s*)?(?:(?P<label>Вопрос|Без ответа)'
    r'(?:\s+(?P<number>\d+))?(?:\s*\(исходный\s*№\s*(?P<original>\d+)\))?'
    r'[.:]?\s*|(?P<subject>АКУШЕРСТВО|ИНФЕКЦИЯ|ПСИХИАТРИЯ)\s+)', re.M)
ANSWER = re.compile(
    r'^(?:правильный\s+ответ\s*(?:\(вариант\s*)?|'
    r'верный\s+ответ\s*[:—-]?\s*|'
    r'верным\s+ответом\s+(?:на\s+данный\s+тестовый\s+вопрос\s+)?'
    r'является\s+(?:(?:вариант|пункт)\s*)?)([1-6])\)?[.:]?\s*', re.M | re.I)
OPTION = re.compile(r'^\s*([1-6])[.)]\s+', re.M)
CONFIDENCE = re.compile(r'^confidence:\s*(HIGH|LOW)\s*$', re.M | re.I)
MARKDOWN_ESCAPE = re.compile(r'\\([\\`*_{}\[\]()#+.!>\-:])')
BANK_SECTIONS = {
    leaf['key']: group['key'].removeprefix('predgak_').removesuffix('_section')
    for group in PREDGAK_NODE['children'] for leaf in group['children']
}
BANK_LABELS = {leaf['key']: f"{group['name']} / {leaf['name']}"
               for group in PREDGAK_NODE['children'] for leaf in group['children']}


def source_text(path):
    if path.suffix.lower()=='.docx':
        with zipfile.ZipFile(path) as archive:
            root=ET.fromstring(archive.read('word/document.xml'))
        ns={'w':'http://schemas.openxmlformats.org/wordprocessingml/2006/main'}
        return '\n'.join(''.join(t.text or '' for t in p.findall('.//w:t',ns))
                         for p in root.findall('.//w:p',ns))
    return path.read_text(encoding='utf-8-sig')


def plain_markdown(text):
    text=MARKDOWN_ESCAPE.sub(r'\1',text.replace('\r\n','\n').replace('\r','\n'))
    text=re.sub(r'^\s*```[^\n]*$', '',text,flags=re.M)
    return text.replace('**','')


def parse_document(text, name):
    text=plain_markdown(text)
    for heading in UNNUMBERED_HEADINGS:
        text=re.sub(r'^'+re.escape(heading), 'Вопрос '+heading, text, flags=re.M)
    headers=list(HEADER.finditer(text))
    if not headers and text.strip():
        raise ValueError(f'{name}: nonempty file without recognizable questions')
    if headers and text[:headers[0].start()].strip():
        raise ValueError(f'{name}: unaccounted text before first question')
    rows=[]
    for ordinal,header in enumerate(headers,1):
        end=headers[ordinal].start() if ordinal<len(headers) else len(text)
        block=text[header.end():end].strip()
        answers=list(ANSWER.finditer(block))
        reasons=[]
        if len(answers)>1:
            reasons.append('Несколько строк правильного ответа в одном блоке.')
        answer=answers[0] if answers else None
        body=block[:answer.start()] if answer else block
        markers=list(OPTION.finditer(body))
        options=[]
        marked=[]
        implicit_explanation=''
        for oi,marker in enumerate(markers):
            value=body[marker.end():markers[oi+1].start() if oi+1<len(markers) else len(body)].strip()
            if answer is None and oi==len(markers)-1:
                parts=re.split(r'\n\s*\n',value,maxsplit=1)
                if len(parts)==2:
                    value,implicit_explanation=parts
            if re.search(r'!+\s*$',value):
                marked.append(int(marker[1]))
                value=re.sub(r'\s*!+\s*$','',value)
            options.append(clean_text(value))
        question=clean_text(body[:markers[0].start()].strip() if markers else body)
        correct=int(answer[1]) if answer else (marked[0] if len(marked)==1 else None)
        remainder=block[answer.end():] if answer else implicit_explanation
        confidence=CONFIDENCE.search(remainder)
        explanation=clean_text((remainder[:confidence.start()] if confidence else remainder).strip())
        trailing=remainder[confidence.end():].strip() if confidence else ''
        if confidence:
            trailing=CONFIDENCE.sub(lambda m: '' if m[1].upper()==confidence[1].upper() else m[0], trailing).strip()
        if trailing:
            reasons.append('После confidence остался неразобранный текст.')
        if not 2<=len(options)<=6 or [int(m[1]) for m in markers]!=list(range(1,len(options)+1)):
            reasons.append('Повреждена нумерация вариантов.')
        if not correct or correct>len(options):
            reasons.append('Нет однозначной строки правильного ответа.')
        if not explanation:
            reasons.append('Нет отдельного объяснения.')
        if marked and marked!=[correct]:
            reasons.append('Маркер ! противоречит строке правильного ответа.')
        if not question or any(not x for x in options):
            reasons.append('Пустая формулировка или вариант.')
        if re.search(r'ВОПРОС ПОВРЕЖД[ЕЁ]Н|авершения теста|ный вопрос й вопрос|ченный вопрос|ущенный вопрос',block,re.I):
            reasons.append('В исходнике отмечено повреждение или есть посторонние фрагменты.')
        rows.append(dict(
            source_key='predgak-collection-2026-11-30:'+hashlib.sha256(name.encode()).hexdigest()[:16]+f':{ordinal}',
            number=int(header['number'] or ordinal), original_number=int(header['original'] or header['number'] or ordinal),
            ordinal=ordinal, source_file=name, source_label=header[0].strip(),
            question=question, options=options, correct_option=correct, explanation=explanation,
            marked_options=marked, confidence=confidence[1].upper() if confidence else None,
            raw_block=text[header.start():end], review_reasons=reasons,
            answer_method='explicit' if answer else 'unique_source_marker',
            status='review' if reasons else 'ready', section='therapy',
        ))
    return rows


def assigned_bank(name, row):
    """File-specific boundaries are explicit; repeated displayed numbers are not global IDs."""
    number=row['number']
    if name in APPROVED_DISPUTED_BANKS:
        return APPROVED_DISPUTED_BANKS[name][number]
    if name=='ГАК.md':
        label=row['source_label']
        if label.startswith('АКУШЕРСТВО'): return 'obstetrics'
        if label.startswith('ИНФЕКЦИЯ'): return 'infections'
        if label.startswith('ПСИХИАТРИЯ'): return 'psychiatry'
        ordinal=row['ordinal']
        if ordinal<=13: return 'gynecology'
        if ordinal<=33: return 'obstetrics'
        if ordinal<=46: return 'public_health'
        if ordinal<=48: return 'occupational'
        return 'endocrinology'
    if name=='Педгак 3 таб Алмазбек.md':
        ordinal=row['ordinal']
        if ordinal==10: return 'anesthesiology'
        if ordinal==16: return 'faculty_surgery'
        if ordinal<=19: return 'child_surgery'
        if ordinal<=33: return 'faculty_surgery'
        if ordinal<=50: return 'hospital_surgery'
        if ordinal==64: return 'urology'
        if ordinal<=84: return 'oncology'
        if ordinal<=103: return 'ophthalmology'
        if ordinal<=105: return 'combustiology'
        if ordinal<=111: return 'general_surgery'
        raise ValueError('Mixed surgery document changed; re-audit the subject boundaries')
    if name=='predgak_otvety_high (2) (1).md' and number==1:
        return 'obstetrics'
    if name=='predgak_otvety_high (10).md' and row['ordinal']==11:
        return 'pediatrics'
    if name not in FILE_BANKS:
        raise ValueError(f'{name}: subject mapping is missing')
    return FILE_BANKS[name]


def load_collection(source_dir=COLLECTION_DIR):
    legacy,legacy_sources=load_batch()
    rows=legacy
    sources=[]
    old_hashes={r['sha256'] for r in legacy_sources if r['file'] in {'high.md','low.md'}}
    paths=sorted(p for p in Path(source_dir).iterdir() if p.suffix.lower() in {'.md','.docx'})
    if not paths:
        raise ValueError('Collection is empty')
    for path in paths:
        name=unicodedata.normalize('NFC',path.name)
        digest=hashlib.sha256(path.read_bytes()).hexdigest()
        if name in MIXED_SOURCE_HASHES and MIXED_SOURCE_HASHES[name]!=digest:
            raise ValueError(f'{name}: mixed source changed; re-audit its subject boundaries')
        if digest in old_hashes:
            sources.append(dict(file=path.name,sha256=digest,status='legacy_source',questions=next(s['questions'] for s in legacy_sources if s['sha256']==digest)))
            continue
        parsed=parse_document(source_text(path),name)
        for row in parsed:
            bank=assigned_bank(name,row)
            if bank:
                row['target_bank']='predgak_'+bank
                row['section']=BANK_SECTIONS[row['target_bank']]
            else:
                row['review_reasons'].append('Нужно подтвердить распределение по предметам; исходный раздел спорный или смешанный.')
                row['status']='review'
            if name in APPROVED_DISPUTED_BANKS:
                row['accepted_source_warnings']=row['review_reasons']
                row['review_reasons']=[]
                row['status']='ready'
                row['publication_approval']='User requested publication of these 27 source questions unchanged'
        rows.extend(parsed)
        sources.append(dict(file=path.name,sha256=digest,status='parsed' if parsed else 'empty',questions=len(parsed)))
    # Same question/options with different source answers must not enter a training session.
    identities=defaultdict(list)
    for row in rows:
        key=_identity(row['question'],row['options'],None)
        identities[key].append(row)
    for group in identities.values():
        if len({row['correct_option'] for row in group if row['correct_option']})>1:
            for row in group:
                row['status']='review'
                row['review_reasons'].append('В разных источниках одинаковому вопросу с теми же вариантами даны разные ответы.')
    return rows,sources


def import_collection(conn, rows):
    approved={r['source_key'] for r in rows
              if r['source_file'] in APPROVED_DISPUTED_BANKS and r['status']=='ready'}
    return import_batch(conn,rows,approved_review_keys=approved)


def export_collection(root,rows,sources):
    root=Path(root);root.mkdir(parents=True,exist_ok=True)
    ready=[r for r in rows if r['status']=='ready']
    unique={(_identity(r['question'],r['options'],r['correct_option']),r.get('target_bank') or bank_for_question(r['number'],r['section'])) for r in ready}
    summary=dict(records=len(rows),ready_sources=len(ready),unique_ready=len(unique),review=sum(r['status']=='review' for r in rows),sources=sources,
                 by_bank=dict(Counter(r.get('target_bank') or bank_for_question(r['number'],r['section']) for r in ready)))
    (root/'manifest.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf-8')
    (root/'all_questions.json').write_text(json.dumps(rows,ensure_ascii=False,indent=2),encoding='utf-8')
    review=['# ПредГАК: вопросы для проверки','']
    for r in rows:
        if r['status']!='review': continue
        parsed=[r['question'],'']
        parsed.extend(f'{i}. {value}' for i,value in enumerate(r['options'],1))
        parsed.extend(['',f"Ответ источника: {r['correct_option'] or 'не указан'}.",'',r['explanation']])
        review.extend([f"## {r['source_file']} · блок {r.get('ordinal','—')} · №{r['number']}",'',
                       '\n'.join('- '+x for x in r['review_reasons']),'',r.get('raw_block') or '\n'.join(parsed),''])
    (root/'Для_проверки.md').write_text('\n'.join(review),encoding='utf-8')
    lines=['# ПредГАК: локальная загрузка 30 ноября','',f"Записей источников: {len(rows)}. Уникальных готовых вопросов: {len(unique)}. На проверке: {summary['review']}.",'',
           '| Раздел / предмет | Готовых записей источников |','| --- | ---: |']
    lines.extend(f"| {BANK_LABELS[k]} | {v} |" for k,v in sorted(summary['by_bank'].items()))
    lines.extend(['','Пустые файлы пропущены. 27 вопросов из файлов «Спорные» включены по запросу пользователя без изменения ответов и текста.',
                  'Остальные записи со статусом review не опубликованы. Ответы источников не исправлялись.'])
    (root/'Отчёт.md').write_text('\n'.join(lines),encoding='utf-8')
    return summary


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source-dir',type=Path,default=COLLECTION_DIR)
    parser.add_argument('--export-dir',type=Path,required=True)
    parser.add_argument('--db',type=Path)
    args=parser.parse_args()
    if args.db and (str(args.db.resolve()).startswith(('/data/','/data-web/')) or not args.db.resolve().is_relative_to(Path('/tmp').resolve())):
        parser.error('This collection preview imports only into an isolated /tmp database')
    rows,sources=load_collection(args.source_dir)
    report=export_collection(args.export_dir,rows,sources)
    if args.db:
        with sqlite3.connect(args.db) as conn:
            report['import_result']=import_collection(conn,rows)
            report['questions_in_db']=conn.execute('SELECT COUNT(*) FROM questions').fetchone()[0]
    print(json.dumps({k:v for k,v in report.items() if k!='sources'},ensure_ascii=False,indent=2))


if __name__=='__main__': main()
