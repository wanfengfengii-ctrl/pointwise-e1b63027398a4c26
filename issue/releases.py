from dataclasses import dataclass
import json

from issue.proofs import Proof, get_proof
from script.cues import missing, require_fields, require_integer
from script.sessions import dump_json


@dataclass(frozen=True)
class Release:
    release_id: int
    proof: Proof

    @property
    def program_id(self):
        return f'P-{self.release_id}'

    def to_wire(self):
        return {'release_id': self.release_id, 'proof': self.proof.to_wire()}

    @classmethod
    def from_wire(cls, value):
        require_fields(value, 'release_id', 'proof')
        release_id = require_integer(value['release_id'], 'release_id')
        return cls(release_id, Proof.from_wire(value['proof']))


def init_releases(db):
    db.execute('''CREATE TABLE IF NOT EXISTS releases (
        release_id INTEGER PRIMARY KEY,
        proof_id INTEGER NOT NULL REFERENCES proofs(proof_id),
        document TEXT NOT NULL
    )''')


def freeze_release(db, proof_id):
    proof = get_proof(db, proof_id)
    result = db.execute('INSERT INTO releases (proof_id, document) VALUES (?, ?)',
                        (proof_id, dump_json(proof.to_wire())))
    return Release(result.lastrowid, proof)


def get_release(db, release_id):
    require_integer(release_id, 'release_id')
    row = db.execute('SELECT document FROM releases WHERE release_id = ?', (release_id,)).fetchone()
    if row is None:
        raise missing('release')
    return Release(release_id, Proof.from_wire(json.loads(row['document'])))
