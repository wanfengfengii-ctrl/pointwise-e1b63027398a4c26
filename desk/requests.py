from dataclasses import asdict, dataclass
import json

from script.cues import Cue, missing, parse_cue, request_conflict
from script.sessions import dump_json


@dataclass(frozen=True)
class Claim:
    program_id: str
    request_id: str
    cue: Cue
    outcome: dict | None = None

    @property
    def status(self):
        return 'pending' if self.outcome is None else self.outcome['status']


def init_claims(db):
    db.execute('''CREATE TABLE IF NOT EXISTS claims (
        program_id TEXT NOT NULL REFERENCES openings(program_id),
        request_id TEXT NOT NULL,
        cue TEXT NOT NULL,
        outcome TEXT,
        PRIMARY KEY (program_id, request_id)
    )''')


def _read_claim(row):
    return Claim(row['program_id'], row['request_id'], parse_cue(json.loads(row['cue'])),
                 None if row['outcome'] is None else json.loads(row['outcome']))


def get_claim(db, program_id, request_id, *, required=True):
    row = db.execute('SELECT * FROM claims WHERE program_id = ? AND request_id = ?',
                     (program_id, request_id)).fetchone()
    if row is None:
        if required:
            raise missing('claim')
        return None
    return _read_claim(row)


def register_claim(db, program_id, request_id, cue):
    db.execute('''INSERT INTO claims (program_id, request_id, cue) VALUES (?, ?, ?)
                  ON CONFLICT (program_id, request_id) DO NOTHING''',
               (program_id, request_id, dump_json(asdict(cue))))
    claim = get_claim(db, program_id, request_id)
    if claim.cue != cue:
        raise request_conflict()
    return claim


def finish_claim(db, claim, outcome):
    db.execute('''UPDATE claims SET outcome = ?
                  WHERE program_id = ? AND request_id = ? AND outcome IS NULL''',
               (dump_json(outcome), claim.program_id, claim.request_id))
    return get_claim(db, claim.program_id, claim.request_id)


def list_claims(db, program_id):
    rows = db.execute('SELECT * FROM claims WHERE program_id = ? ORDER BY request_id', (program_id,))
    return tuple(_read_claim(row) for row in rows)
