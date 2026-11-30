from copy import deepcopy
from pathlib import Path
import sqlite3
import tempfile
import unittest

from predgak_import import _identity, clean_text, export_batch, import_batch, load_batch, parse_source


SAMPLE = '''Вопрос 39 (исходный №13). Текст вопроса?
1. Первый.
2. Второй. !
3. Третий.
правильный ответ 2 Объяснение. (данный термин в этом учебнике не используется) Кудайбергенова И. О. (ред.)
confidence: LOW
'''


class ParseTests(unittest.TestCase):
    def test_parses_numbers_and_explicit_route_without_changing_answer(self):
        row=parse_source(SAMPLE,'text_additions.md')[0]
        self.assertEqual((row['number'],row['original_number']), (39,13))
        self.assertEqual(row['section'],'therapy')
        self.assertEqual(row['correct_option'],2)
        self.assertEqual(row['options'],['Первый.','Второй.','Третий.'])
        self.assertNotIn('Кудайбергенова',row['explanation'])
        self.assertNotIn('данный термин',row['explanation'])

    def test_cleanup_is_idempotent_and_removes_author_spacing_variants(self):
        value='Кудайбергенова И.О. (ред.) текст (данный термин в этом учебнике не используется)'
        self.assertEqual(clean_text(clean_text(value)),clean_text(value))
        self.assertNotIn('Кудайбергенова',clean_text(value))

    def test_unmarked_and_parenthesized_answer(self):
        row=parse_source(SAMPLE.replace(' !','').replace('правильный ответ 2','Правильный ответ (вариант 2)'),'low.md')[0]
        self.assertEqual(row['correct_option'],2)

    def test_conflict_is_retained_but_not_ready_for_publication(self):
        row=parse_source(SAMPLE.replace('правильный ответ 2','правильный ответ 1'),'low.md')[0]
        self.assertEqual(row['status'],'review')
        self.assertEqual(row['marked_options'],[2])
        self.assertEqual(row['correct_option'],1)

    def test_missing_answer_is_not_dropped_silently(self):
        with self.assertRaises(ValueError): parse_source(SAMPLE.replace('правильный ответ 2','нет ответа'),'low.md')

    def test_real_corpus_has_79_records_and_all_received_moves(self):
        rows,sources=load_batch()
        self.assertEqual([r['questions'] for r in sources],[25,42,12])
        self.assertEqual(len(rows),79)
        self.assertEqual([sum(s['removed'][i] for s in sources) for i in range(2)],[4,17])
        by_number={r['number']:r for r in rows}
        for number in (38,41,42,50,51,59,88): self.assertEqual(by_number[number]['section'],'infections')
        for number in (39,40,48): self.assertEqual(by_number[number]['section'],'therapy')
        self.assertEqual(by_number[53]['section'],'psychiatry')
        self.assertEqual(by_number[80]['section'],'child_infections')
        self.assertEqual({r['number'] for r in rows if r['status']=='review'}, {43,50,54,58,62,71,79})
        self.assertFalse(any('Кудайбергенова И. О. (ред.)' in r['explanation'] for r in rows))

    def test_export_keeps_review_items_separate_and_all_sources_available(self):
        rows,sources=load_batch()
        with tempfile.TemporaryDirectory() as tmp:
            report=export_batch(tmp,rows,sources)
            self.assertEqual((report['total'],report['ready'],report['review']),(79,72,7))
            self.assertEqual(report['missing_requested'],[56,72])
            files=list((Path(tmp)/'import').glob('*.txt'))
            self.assertEqual(sum(p.read_text().count('[Q] ') for p in files),72)
            self.assertEqual((Path(tmp)/'ПредГАК_все_вопросы.md').read_text().count('## №'),79)
            self.assertEqual((Path(tmp)/'Для_проверки.md').read_text().count('## №'),7)


class ImportTests(unittest.TestCase):
    def setUp(self):
        self.conn=sqlite3.connect(':memory:')
        self.item=parse_source(SAMPLE,'text_additions.md')[0]

    def tearDown(self): self.conn.close()

    def test_real_import_is_repeatable_and_preserves_question_ids(self):
        rows,_=load_batch()
        first=import_batch(self.conn,rows)
        ids=self.conn.execute('SELECT source_key,question_id FROM predgak_sources ORDER BY source_key').fetchall()
        second=import_batch(self.conn,rows)
        self.assertEqual(first['inserted'],72)
        self.assertEqual(first['review'],7)
        self.assertEqual(second['unchanged'],72)
        self.assertEqual(ids,self.conn.execute('SELECT source_key,question_id FROM predgak_sources ORDER BY source_key').fetchall())
        self.assertEqual(self.conn.execute('SELECT COUNT(*) FROM predgak_sources').fetchone()[0],79)
        self.assertEqual(self.conn.execute('SELECT COUNT(*) FROM questions').fetchone()[0],72)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM predgak_sources WHERE status='review' AND question_id IS NOT NULL").fetchone()[0],0)

    def test_reclassification_moves_owned_question_without_duplication(self):
        import_batch(self.conn,[self.item])
        old_id=self.conn.execute('SELECT id FROM questions').fetchone()[0]
        changed=deepcopy(self.item);changed['section']='pediatrics'
        import_batch(self.conn,[changed])
        self.assertEqual(self.conn.execute('SELECT id,subject FROM questions').fetchall(),[(old_id,'predgak_pediatrics')])

    def test_changed_source_rolls_back_whole_batch(self):
        import_batch(self.conn,[self.item])
        new=deepcopy(self.item);new['source_key']='another';new['number']=100;new['section']='pediatrics'
        changed=deepcopy(self.item);changed['explanation']='Другое объяснение'
        with self.assertRaises(ValueError): import_batch(self.conn,[new,changed])
        self.assertEqual(self.conn.execute('SELECT COUNT(*) FROM predgak_sources').fetchone()[0],1)

    def test_reuses_existing_record_without_rewriting_explanation_or_moving_it(self):
        import_batch(self.conn,[])
        cur=self.conn.execute('INSERT INTO questions(subject,question,option1,option2,option3,correct_option,explanation) VALUES (?,?,?,?,?,?,?)',
                              ('predgak_rheumatology',self.item['question'],*self.item['options'],2,'Редакторское пояснение'))
        existing_id=cur.lastrowid
        result=import_batch(self.conn,[self.item])
        self.assertEqual(result['reused'],1)
        self.assertEqual(self.conn.execute('SELECT id,explanation FROM questions').fetchall(),[(existing_id,'Редакторское пояснение')])
        moved=deepcopy(self.item);moved['section']='pediatrics'
        with self.assertRaises(ValueError): import_batch(self.conn,[moved])
        self.assertEqual(self.conn.execute('SELECT subject FROM questions').fetchone()[0],'predgak_rheumatology')

    def test_preserves_outer_transaction_and_user_changes_on_failure(self):
        self.conn.execute('CREATE TABLE unrelated(value TEXT)')
        self.conn.execute("INSERT INTO unrelated VALUES ('unsaved')")
        import_batch(self.conn,[self.item])
        self.assertTrue(self.conn.in_transaction)
        bad=deepcopy(self.item);bad['question']='changed'
        with self.assertRaises(ValueError): import_batch(self.conn,[bad])
        self.assertEqual(self.conn.execute('SELECT value FROM unrelated').fetchone()[0],'unsaved')
        self.conn.rollback()
        self.assertEqual(self.conn.execute('SELECT COUNT(*) FROM unrelated').fetchone()[0],0)

    def test_conflicting_ready_item_cannot_be_published(self):
        changed=deepcopy(self.item);changed['marked_options']=[1]
        with self.assertRaises(ValueError): import_batch(self.conn,[changed])

    def test_deduplication_keeps_decimal_points_comparators_and_option_positions(self):
        self.assertNotEqual(_identity('Q',['1.5 мг','15 мг'],1),_identity('Q',['15 мг','15 мг'],1))
        self.assertNotEqual(_identity('Q',['<5','>5'],1),_identity('Q',['5','5'],1))
        self.assertNotEqual(_identity('Q',['A',None,'B'],3),_identity('Q',['A','B'],3))

    def test_review_reason_and_invalid_bank_map_cannot_be_bypassed(self):
        changed=deepcopy(self.item);changed['review_reasons']=['Needs review']
        with self.assertRaises(ValueError): import_batch(self.conn,[changed])
        with self.assertRaises(ValueError): import_batch(self.conn,[self.item],{})


if __name__=='__main__': unittest.main()
