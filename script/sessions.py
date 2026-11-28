from contextlib import contextmanager
import json
import sqlite3


def dump_json(value):
    return json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(',', ':'))


@contextmanager
def open_db(path):
    db = sqlite3.connect(path, isolation_level=None, timeout=15)
    db.row_factory = sqlite3.Row
    try:
        db.execute('PRAGMA foreign_keys = ON')
        yield db
    finally:
        db.close()


@contextmanager
def transaction(db, *, write=True):
    db.execute('BEGIN IMMEDIATE' if write else 'BEGIN')
    try:
        yield
        db.commit()
    except BaseException:
        db.rollback()
        raise


def init_sessions(db):
    db.execute('CREATE TABLE IF NOT EXISTS sessions (session_id TEXT PRIMARY KEY)')


def ensure_session(db, session_id):
    db.execute('INSERT INTO sessions (session_id) VALUES (?) ON CONFLICT DO NOTHING',
               (session_id,))
