from datetime import timedelta, timezone
from pathlib import Path
import ast
import tempfile
import unittest
from unittest.mock import patch

from gak_pricing import GAK_PRICE_EFFECTIVE_AT, get_gak_price
from deploy.patch_gak_pricing import patch as patch_pricing


class GakPricingTests(unittest.TestCase):
    def test_exact_boundary_and_bishkek_time(self):
        switch=GAK_PRICE_EFFECTIVE_AT
        self.assertEqual(get_gak_price(switch-timedelta(microseconds=1)),500)
        self.assertEqual(get_gak_price(switch),1000)
        self.assertEqual(get_gak_price(switch+timedelta(days=30)),1000)
        bishkek=switch.astimezone(timezone(timedelta(hours=6)))
        self.assertEqual((bishkek.year,bishkek.month,bishkek.day,bishkek.hour,bishkek.minute),(2026,11,30,11,0))
        self.assertEqual(get_gak_price(bishkek),1000)
        with self.assertRaises(ValueError): get_gak_price(switch.replace(tzinfo=None))

    def test_default_clock_is_read_for_every_call(self):
        with patch('gak_pricing.datetime') as clock:
            clock.now.return_value=GAK_PRICE_EFFECTIVE_AT-timedelta(seconds=1)
            self.assertEqual(get_gak_price(),500)
            clock.now.return_value=GAK_PRICE_EFFECTIVE_AT
            self.assertEqual(get_gak_price(),1000)

    def test_bot_canonical_gak_keys_use_schedule_and_other_subjects_do_not(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);(root/'static').mkdir()
            source=(Path(__file__).resolve().parents[1]/'access_policy.py').read_text()
            (root/'access_policy.py').write_text(source)
            (root/'static/app.js').write_text("const label = subj.access ? 'Доступ открыт' : 'Все разделы · 500 сом';")
            (root/'static/index.html').write_text('<script src="/static/app.js?v=predgak-20261130"></script>')
            patch_pricing('bot',root)
            parsed=ast.parse((root/'access_policy.py').read_text())
            fn=next(n for n in parsed.body if isinstance(n,ast.FunctionDef) and n.name=='get_subject_price')
            ns={'canonical_access_key':lambda key:'gak' if key in ('gak','gakair','predgak_pediatrics') else key,
                'get_gak_price':lambda:1000,'SUBJECT_PRICES':{'normanat':300},'DEFAULT_SUBJECT_PRICE':300}
            exec(compile(ast.Module(body=[fn],type_ignores=[]),'price-policy','exec'),ns)
            for key in ('gak','gakair','predgak_pediatrics'): self.assertEqual(ns['get_subject_price'](key),1000)
            self.assertEqual(ns['get_subject_price']('histology'),300)
            self.assertEqual(ns['get_subject_price']('normanat'),300)
            self.assertIn('${subj.price}',(root/'static/app.js').read_text())

    def test_web_patch_changes_only_the_common_gak_price(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            text='gak = {"faculty": "Лечебное дело", "course": 6, "price": 500,}\nother = {"price": 300}\n'
            (root/'webapp_server.py').write_text(text)
            patch_pricing('web',root)
            ns={}
            with patch('gak_pricing.datetime') as clock:
                clock.now.return_value=GAK_PRICE_EFFECTIVE_AT
                exec((root/'webapp_server.py').read_text(),ns)
            self.assertEqual(ns['gak']['price'],1000)
            self.assertEqual(ns['other']['price'],300)


if __name__=='__main__': unittest.main()
