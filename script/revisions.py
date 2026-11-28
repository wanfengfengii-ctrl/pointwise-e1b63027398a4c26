from dataclasses import asdict, dataclass
import json

from script.cues import Cue, missing, parse_cues, require_integer, require_name
from script.sessions import dump_json


@dataclass(frozen=True)
class DraftRevision:
    revision_id: int
    session_id: str
    cues: tuple[Cue, ...]


def init_revisions(db):
    db.executescript('''
        CREATE TABLE IF NOT EXISTS revisions (
            revision_id INTEGER PRIMARY KEY,
            session_id TEXT NOT NULL REFERENCES sessions(session_id),
            cues TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS revisions_by_session
            ON revisions(session_id, revision_id);
    ''')


def save_revision(db, session_id, cues):
    result = db.execute('INSERT INTO revisions (session_id, cues) VALUES (?, ?)',
                        (session_id, dump_json([asdict(cue) for cue in cues])))
    return DraftRevision(result.lastrowid, session_id, cues)


def get_revision(db, session_id, revision_id):
    require_name(session_id, 'session_id')
    require_integer(revision_id, 'revision_id')
    row = db.execute('SELECT cues FROM revisions WHERE session_id = ? AND revision_id = ?',
                     (session_id, revision_id)).fetchone()
    if row is None:
        raise missing('draft revision')
    return DraftRevision(revision_id, session_id, parse_cues(json.loads(row['cues'])))
