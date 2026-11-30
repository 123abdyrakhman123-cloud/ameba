"""Add the reviewed collection without replacing questions, accounts or sessions."""

from pathlib import Path
import sqlite3

from predgak_collection import import_collection, load_collection


def seed_predgak(db_path):
    path=Path(db_path).resolve()
    if not path.is_file():
        raise ValueError(f'Existing database required: {path}')
    backup=path.with_name(path.name+'.before-predgak-20261130')
    with sqlite3.connect(f'file:{path}?mode=ro',uri=True) as source:
        if source.execute('PRAGMA quick_check').fetchone()[0]!='ok':
            raise ValueError('Database failed quick_check')
        if not backup.exists():
            pending=backup.with_suffix(backup.suffix+'.tmp')
            with sqlite3.connect(pending) as target:
                source.backup(target)
                if target.execute('PRAGMA quick_check').fetchone()[0]!='ok':
                    raise ValueError('Backup failed quick_check')
            pending.replace(backup)
    rows,_=load_collection()
    with sqlite3.connect(path,timeout=60) as conn:
        result=import_collection(conn,rows)
    print(f'[predgak] {result}; backup: {backup}',flush=True)
    return result
