"""Extract only the reviewed navigation changes from development checkouts."""

import argparse
import ast
import difflib
import hashlib
import json
from pathlib import Path
import textwrap


def function(text,name):
    nodes=[n for n in ast.walk(ast.parse(text))
           if isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef)) and n.name==name]
    if len(nodes)!=1: raise ValueError(name)
    node=nodes[0]
    return textwrap.dedent(''.join(text.splitlines(keepends=True)[node.lineno-1:node.end_lineno]))


def delta(old,new):
    a=old.splitlines(keepends=True);b=new.splitlines(keepends=True)
    groups=difflib.SequenceMatcher(None,a,b,autojunk=False).get_grouped_opcodes(3)
    return [{'old':''.join(a[g[0][1]:g[-1][2]]),'new':''.join(b[g[0][3]:g[-1][4]])} for g in groups]


def build_payload(bot,web,source_bot,source_web):
    payload={'bot':{},'web':{}}
    def add(kind,filename,**patch):
        root=bot if kind=='bot' else web
        text=(root/filename).read_text()
        payload[kind][filename]={'sha256':hashlib.sha256(text.encode()).hexdigest(),**patch}
    helper=function((source_bot/'faculty_catalog.py').read_text(),'find_catalog_path')
    for kind,base in [('bot',bot),('web',web)]:
        original=(base/'faculty_catalog.py').read_text()
        changed=original.replace('from gak_catalog import GAK_SECTIONS, GAK_SUBJECTS_BY_SECTION, GAK_SUBJECT_KEYS',
            'from gak_catalog import GAK_SECTIONS, GAK_SUBJECTS_BY_SECTION, GAK_SUBJECT_KEYS as BASE_GAK_SUBJECT_KEYS\n'
            'from predgak_catalog import PREDGAK_NODE, PREDGAK_SUBJECT_KEYS\n\n'
            'GAK_SUBJECT_KEYS = (*BASE_GAK_SUBJECT_KEYS, *PREDGAK_SUBJECT_KEYS)')
        assignment=next(n for n in ast.parse(changed).body if isinstance(n,ast.Assign)
                        and any(isinstance(t,ast.Name) and t.id=='GAK_NODE' for t in n.targets))
        lines=changed.splitlines(keepends=True)
        lines.insert(assignment.end_lineno,"GAK_NODE['children'].append(PREDGAK_NODE)\n")
        changed=''.join(lines)+'\n\n'+helper
        add(kind,'faculty_catalog.py',replacements=delta(original,changed))
    old=(bot/'main.py').read_text()
    new=old.replace('from faculty_catalog import FACULTIES, GAK_SUBJECT_KEYS, iter_leaf_subjects',
                    'from faculty_catalog import FACULTIES, GAK_SUBJECT_KEYS, iter_leaf_subjects, find_catalog_path')
    source=(source_bot/'main.py').read_text()
    add('bot','main.py',replacements=delta(old,new),functions={
        n:function(source,n) for n in ('gak_subject_menu_inline','handle_gak_section','show_subject_modes')})
    source=(source_bot/'webapp_server.py').read_text()
    add('bot','webapp_server.py',functions={'serialize_node':function(source,'serialize_node')})
    old=(bot/'init_db.py').read_text()
    new=old.replace('conn.close()\nprint(',
        'conn.close()\nfrom predgak_release_seed import seed_predgak\nseed_predgak(DB_PATH)\nprint(')
    add('bot','init_db.py',replacements=delta(old,new))
    old=(bot/'static/app.js').read_text()
    new=old.replace("        if (group === 'gak') navigate(`subjects/${faculty}/${course}`);\n"
                    '        else navigate(`groups/${faculty}/${course}/gak`);',
                    '        const node = findCatalogNode(CONFIG?.faculties[faculty]?.subjects[String(course)], group);\n'
                    '        navigate(node?.parent_group_key ? `groups/${faculty}/${course}/${node.parent_group_key}` : `subjects/${faculty}/${course}`);')
    add('bot','static/app.js',replacements=delta(old,new))
    source=(source_web/'webapp_server.py').read_text()
    add('web','webapp_server.py',functions={'_web_learning_config':function(source,'_web_learning_config')})
    for filename in ('webapp_catalog.py','web_static/app.js'):
        add('web',filename,replacements=delta((web/filename).read_text(),(source_web/filename).read_text()))
    old=(web/'web_main.py').read_text()
    new=old.replace('    settings = WebSettings.from_env()\n',
        '    settings = WebSettings.from_env()\n    from predgak_release_seed import seed_predgak\n    seed_predgak(settings.db_path)\n')
    add('web','web_main.py',replacements=delta(old,new))
    for kind,filename in [('web','web_static/index.html'),('bot','static/index.html')]:
        base=web if kind=='web' else bot
        old=(base/filename).read_text()
        import re
        new,count=re.subn(r'(src="(?:/static/)?app\.js)(?:\?[^"\s]*)?"',r'\1?v=predgak-20261130"',old)
        if count!=1: raise ValueError(f'{kind}: expected one app script')
        add(kind,filename,replacements=delta(old,new))
    for kind,files in payload.items():
        for filename,patch in files.items():
            if not patch.get('replacements') and not patch.get('functions'):
                raise ValueError(f'{kind}/{filename}: no delta')
    return payload


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ('bot','web','source-bot','source-web'): parser.add_argument('--'+name,type=Path,required=True)
    parser.add_argument('--output',type=Path,default=Path(__file__).with_name('predgak_overlay_snippets.json'))
    args=parser.parse_args()
    data=build_payload(args.bot,args.web,args.source_bot,args.source_web)
    args.output.write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n')
    print({kind:list(files) for kind,files in data.items()})


if __name__=='__main__': main()
