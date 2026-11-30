"""Patch only the GAK price sources in the verified production images."""

import argparse
from pathlib import Path


def replace_once(text,old,new):
    if text.count(old)!=1:
        raise ValueError(f'Expected exactly one price anchor: {old!r}')
    return text.replace(old,new,1)


def patch(kind,root):
    root=Path(root)
    if kind=='bot':
        path=root/'access_policy.py'
        text=path.read_text()
        text=replace_once(text,
            '    return SUBJECT_PRICES.get(canonical_access_key(subject_key), DEFAULT_SUBJECT_PRICE)',
            '    key = canonical_access_key(subject_key)\n'
            '    if key == "gak":\n'
            '        return get_gak_price()\n'
            '    return SUBJECT_PRICES.get(key, DEFAULT_SUBJECT_PRICE)')
        path.write_text('from gak_pricing import get_gak_price\n'+text)
        path=root/'static/app.js'
        path.write_text(replace_once(path.read_text(),"'Все разделы · 500 сом'",'`Все разделы · ${subj.price} сом`'))
        path=root/'static/index.html'
        path.write_text(replace_once(path.read_text(),'app.js?v=predgak-20261130','app.js?v=gak-pricing-20261130'))
    else:
        path=root/'webapp_server.py'
        text=replace_once(path.read_text(),
            '"faculty": "Лечебное дело", "course": 6, "price": 500,',
            '"faculty": "Лечебное дело", "course": 6, "price": get_gak_price(),')
        path.write_text('from gak_pricing import get_gak_price\n'+text)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('kind',choices=('bot','web'))
    parser.add_argument('root',type=Path)
    args=parser.parse_args()
    patch(args.kind,args.root)
