from collections import Counter
from copy import deepcopy
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from predgak_catalog import PREDGAK_SUBJECT_KEYS
from predgak_collection import assigned_bank, export_collection, import_collection, load_collection, parse_document, source_text
from predgak_import import import_batch


SAMPLE='''Вопрос 39 (исходный №13). Текст вопроса?
1\\. Первый.
2\\. Второй. \\!\\!
3\\. Третий.

Правильный ответ 2\\. Объяснение.
confidence: HIGH
'''


class CollectionTests(unittest.TestCase):
    def test_markdown_escapes_repeated_markers_and_unrelated_numbers(self):
        row=parse_document(SAMPLE,'unrelated.md')[0]
        self.assertEqual(row['options'],['Первый.','Второй.','Третий.'])
        self.assertEqual(row['correct_option'],2)
        self.assertEqual(row['status'],'ready')
        self.assertEqual(row['review_reasons'],[])
        self.assertNotIn('target_bank',row)

    def test_marker_and_unlabelled_explanation_can_be_read_without_inventing_answer(self):
        text=SAMPLE.replace('Правильный ответ 2\\. ','')
        row=parse_document(text,'source.md')[0]
        self.assertEqual(row['correct_option'],2)
        self.assertEqual(row['explanation'],'Объяснение.')
        self.assertEqual(row['answer_method'],'unique_source_marker')
        self.assertEqual(row['status'],'ready')

    def test_conflicts_and_missing_data_are_retained_for_review(self):
        row=parse_document(SAMPLE.replace('Правильный ответ 2','Правильный ответ 1'),'source.md')[0]
        self.assertEqual(row['status'],'review')
        incomplete=parse_document('Вопрос 1. Повреждённый текст','source.md')[0]
        self.assertEqual(incomplete['status'],'review')
        with sqlite3.connect(':memory:') as conn:
            self.assertEqual(import_batch(conn,[incomplete]),{'review':1})
            self.assertEqual(conn.execute('SELECT COUNT(*) FROM questions').fetchone()[0],0)
            self.assertEqual(conn.execute('SELECT COUNT(*) FROM predgak_sources').fetchone()[0],1)

    def test_repeated_numbers_in_one_file_have_distinct_keys(self):
        rows=parse_document(SAMPLE+'\n'+SAMPLE,'source.md')
        self.assertEqual(len({r['source_key'] for r in rows}),2)

    def test_unknown_files_and_unparsed_preamble_fail_closed(self):
        row=parse_document(SAMPLE,'unknown.md')[0]
        with self.assertRaises(ValueError): assigned_bank('unknown.md',row)
        with self.assertRaises(ValueError): parse_document('Unknown text','source.md')
        with self.assertRaises(ValueError): parse_document('Unaccounted\n'+SAMPLE,'source.md')
        self.assertEqual(parse_document('```\n```','empty.md'),[])

    def test_ready_target_bank_must_be_in_catalog(self):
        row=parse_document(SAMPLE,'source.md')[0]
        row['target_bank']='anything_else'
        with sqlite3.connect(':memory:') as conn:
            with self.assertRaises(ValueError): import_batch(conn,[row])

    def test_conflicting_answers_across_sources_are_both_quarantined(self):
        first=parse_document(SAMPLE,'first.md')[0]
        second=parse_document(SAMPLE.replace('Правильный ответ 2','Правильный ответ 3').replace('Второй. \\!\\!','Второй.'),'second.md')[0]
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp)/'predgak_otvety_high (11).md').write_text('```\n```')
            with patch('predgak_collection.load_batch',return_value=([first,second],[])):
                rows,_=load_collection(tmp)
        self.assertTrue(all(r['status']=='review' for r in rows))
        self.assertTrue(all(any('разные ответы' in s for s in r['review_reasons']) for r in rows))

    def test_all_received_files_and_mixed_document_boundaries(self):
        rows,sources=load_collection()
        self.assertEqual(len(sources),42)
        self.assertEqual(Counter(s['status'] for s in sources),{'parsed':39,'legacy_source':2,'empty':1})
        self.assertEqual(len({r['source_key'] for r in rows}),len(rows))
        self.assertEqual(len(rows),597)
        self.assertEqual(sum(r['status']=='ready' for r in rows),586)
        self.assertEqual(sum(r['status']=='review' for r in rows),11)
        self.assertEqual(next(s['questions'] for s in sources if s['file'].endswith('.docx')),43)
        ready=[r for r in rows if r['status']=='ready']
        self.assertTrue(all(r['question'] and r['explanation'] and 2<=len(r['options'])<=6 for r in ready))
        self.assertTrue(all(r.get('target_bank') in PREDGAK_SUBJECT_KEYS for r in ready if 'ordinal' in r))
        ped={r['ordinal']:r for r in rows if r['source_file']=='Педгак 3 таб Алмазбек.md'}
        for ordinal,bank in {1:'child_surgery',20:'faculty_surgery',34:'hospital_surgery',51:'oncology',85:'ophthalmology',104:'combustiology',106:'general_surgery'}.items():
            self.assertEqual(ped[ordinal]['target_bank'],'predgak_'+bank)
        rheum=[r for r in rows if r['source_file']=='predgak_otvety_high (10).md']
        self.assertEqual(len(rheum),11)
        self.assertEqual(rheum[-1]['target_bank'],'predgak_pediatrics')
        self.assertTrue(all(r['status']=='ready' for r in rheum))
        disputed=[r for r in rows if r['source_file'].startswith('Спорные')]
        self.assertEqual(len(disputed),27)
        self.assertTrue(all(r['status']=='ready' for r in disputed))
        self.assertTrue(all(r['publication_approval'] for r in disputed))

    def test_only_27_approved_records_are_promoted_and_existing_questions_are_preserved(self):
        rows,_=load_collection()
        before=deepcopy(rows)
        for row in before:
            if row['source_file'].startswith('Спорные'):
                row['status']='review'
        with sqlite3.connect(':memory:') as conn:
            import_batch(conn,before)
            original=conn.execute('SELECT * FROM questions ORDER BY id').fetchall()
            review_before=conn.execute("SELECT source_key FROM predgak_sources WHERE status='review'").fetchall()
            with self.assertRaises(ValueError): import_batch(conn,rows)
            result=import_collection(conn,rows)
            self.assertEqual(result,{'unchanged':559,'promoted':27,'inserted':27,'review':11})
            self.assertEqual(conn.execute('SELECT * FROM questions ORDER BY id LIMIT 559').fetchall(),original)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM predgak_sources WHERE status='review'").fetchone()[0],11)
            self.assertEqual(conn.execute('SELECT COUNT(*) FROM predgak_sources').fetchone()[0],597)
            self.assertEqual(len(review_before),38)
            self.assertEqual(import_collection(conn,rows),{'unchanged':586,'review':11})

    def test_approval_cannot_overwrite_question_or_answer_edits(self):
        rows,_=load_collection()
        approved=deepcopy(next(r for r in rows if r['source_file']=='Спорные.md'))
        before=deepcopy(approved);before['status']='review'
        with sqlite3.connect(':memory:') as conn:
            import_batch(conn,[before])
            for field,value in [('question','Changed question'),('correct_option',1),('explanation','Changed explanation')]:
                changed=deepcopy(approved);changed[field]=value
                with self.assertRaises(ValueError): import_collection(conn,[changed])
            self.assertEqual(conn.execute('SELECT COUNT(*) FROM questions').fetchone()[0],0)

    def test_real_import_is_repeatable_and_safe_for_source_edits(self):
        rows,sources=load_collection()
        with sqlite3.connect(':memory:') as conn:
            first=import_batch(conn,rows)
            ids=conn.execute('SELECT source_key,question_id FROM predgak_sources ORDER BY source_key').fetchall()
            second=import_batch(conn,rows)
            self.assertEqual(first['inserted'],second['unchanged'])
            self.assertEqual(first['review'],second['review'])
            self.assertEqual(ids,conn.execute('SELECT source_key,question_id FROM predgak_sources ORDER BY source_key').fetchall())
            item=deepcopy(next(r for r in rows if r['status']=='ready'))
            item['question']+=' Changed'
            with self.assertRaises(ValueError): import_batch(conn,[item])
            self.assertEqual(conn.execute('PRAGMA integrity_check').fetchone()[0],'ok')
        with tempfile.TemporaryDirectory() as tmp:
            summary=export_collection(tmp,rows,sources)
            self.assertEqual(summary['ready_sources']+summary['review'],len(rows))
            self.assertEqual((Path(tmp)/'Для_проверки.md').read_text().count('## '),summary['review'])

    def test_repeated_ready_sources_reuse_ids_without_overwriting_explanations(self):
        rows=parse_document(SAMPLE+'\n'+SAMPLE,'source.md')
        for row in rows: row['target_bank']='predgak_cardiology'
        rows[1]['explanation']='Another explanation of the same question'
        with sqlite3.connect(':memory:') as conn:
            result=import_batch(conn,rows)
            self.assertEqual(result,{'inserted':1,'reused':1})
            self.assertEqual(conn.execute('SELECT COUNT(DISTINCT question_id) FROM predgak_sources').fetchone()[0],1)


if __name__=='__main__': unittest.main()
