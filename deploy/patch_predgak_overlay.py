"""Apply the reviewed PredGAK delta to an immutable production image."""

import argparse
import ast
import hashlib
import json
from pathlib import Path
import textwrap


def replace_once(text, old, new):
    if not old or text.count(old)!=1:
        raise ValueError(f'Expected one patch anchor: {old[:90]!r}')
    return text.replace(old,new,1)


def replace_function(text, name, replacement):
    nodes=[n for n in ast.walk(ast.parse(text))
           if isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef)) and n.name==name]
    if len(nodes)!=1:
        raise ValueError(f'Expected one function {name}')
    node=nodes[0]
    lines=text.splitlines(keepends=True)
    indent=' '*node.col_offset
    lines[node.lineno-1:node.end_lineno]=[textwrap.indent(replacement.rstrip(),indent)+'\n']
    return ''.join(lines)


def apply_overlay(kind,root,payload):
    root=Path(root)
    # Validate every file before changing any of them.
    for filename,patch in payload[kind].items():
        path=root/filename
        digest=hashlib.sha256(path.read_text().encode()).hexdigest()
        if digest!=patch['sha256']:
            raise ValueError(f'{kind}/{filename}: production baseline differs')
    for filename,patch in payload[kind].items():
        path=root/filename
        text=path.read_text()
        for edit in patch.get('replacements',[]):
            text=replace_once(text,edit['old'],edit['new'])
        for name,replacement in patch.get('functions',{}).items():
            text=replace_function(text,name,replacement)
        if patch.get('append'):
            text+='\n\n'+patch['append'].rstrip()+'\n'
        if path.suffix=='.py':
            ast.parse(text,filename=filename)
        path.write_text(text)
        print(f'Patched {kind}/{filename}')


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('kind',choices=('bot','web'))
    parser.add_argument('root',type=Path)
    parser.add_argument('--payload',type=Path,default=Path(__file__).with_name('predgak_overlay_snippets.json'))
    args=parser.parse_args()
    apply_overlay(args.kind,args.root,json.loads(args.payload.read_text()))


if __name__=='__main__': main()
