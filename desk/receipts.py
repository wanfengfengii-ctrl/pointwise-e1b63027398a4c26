from dataclasses import dataclass

from desk.requests import Claim
from script.cues import missing


@dataclass(frozen=True)
class Receipt:
    receipt_id: int
    program_id: str
    request_id: str
    decided_after: int
    version: int


def init_receipts(db):
    db.execute('''CREATE TABLE IF NOT EXISTS receipts (
        receipt_id INTEGER PRIMARY KEY,
        program_id TEXT NOT NULL,
        request_id TEXT NOT NULL,
        decided_after INTEGER NOT NULL,
        version INTEGER NOT NULL,
        UNIQUE (program_id, request_id),
        FOREIGN KEY (program_id, request_id) REFERENCES claims(program_id, request_id)
    )''')


def issue_receipt(db, claim: Claim):
    if claim.status != 'accepted':
        raise ValueError('A receipt requires a recorded field acceptance')
    outcome = claim.outcome
    db.execute('''INSERT INTO receipts (program_id, request_id, decided_after, version)
                  VALUES (?, ?, ?, ?) ON CONFLICT (program_id, request_id) DO NOTHING''',
               (claim.program_id, claim.request_id, outcome['decided_after'], outcome['version']))
    return get_receipt(db, claim.program_id, claim.request_id)


def get_receipt(db, program_id, request_id):
    row = db.execute('SELECT * FROM receipts WHERE program_id = ? AND request_id = ?',
                     (program_id, request_id)).fetchone()
    if row is None:
        raise missing('receipt')
    return Receipt(**dict(row))
