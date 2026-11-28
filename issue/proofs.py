from dataclasses import asdict, dataclass
import json

from issue.schedule import find_schedule
from issue.timeline import Placement, expand_timeline, parse_placements
from script.cues import BusinessError, Cue, invalid, missing, parse_cues, require_fields, require_integer, require_name
from script.revisions import get_revision
from script.sessions import dump_json, transaction


@dataclass(frozen=True)
class Proof:
    proof_id: int
    session_id: str
    revision_id: int
    cues: tuple[Cue, ...]
    placements: tuple[Placement, ...]
    beats: list[dict]

    def to_wire(self):
        return {
            'proof_id': self.proof_id,
            'session_id': self.session_id,
            'revision_id': self.revision_id,
            'cues': [asdict(cue) for cue in self.cues],
            'placements': [asdict(item) for item in self.placements],
            'beats': self.beats,
        }

    @classmethod
    def from_wire(cls, value):
        require_fields(value, 'proof_id', 'session_id', 'revision_id', 'cues', 'placements', 'beats')
        proof_id = require_integer(value['proof_id'], 'proof_id')
        session_id = require_name(value['session_id'], 'session_id')
        revision_id = require_integer(value['revision_id'], 'revision_id')
        cues = parse_cues(value['cues'])
        placements = parse_placements(value['placements'])
        beats = expand_timeline(cues, placements)
        if dump_json(value['beats']) != dump_json(beats):
            raise invalid('Proof beats do not match the fixed placements')
        return cls(proof_id, session_id, revision_id, cues, placements, beats)


def init_proofs(db):
    db.execute('''CREATE TABLE IF NOT EXISTS proofs (
        proof_id INTEGER PRIMARY KEY,
        revision_id INTEGER NOT NULL UNIQUE REFERENCES revisions(revision_id),
        document TEXT NOT NULL
    )''')


def _read_proof(row):
    return Proof.from_wire({'proof_id': row['proof_id'], **json.loads(row['document'])})


def get_proof(db, proof_id):
    require_integer(proof_id, 'proof_id')
    row = db.execute('SELECT * FROM proofs WHERE proof_id = ?', (proof_id,)).fetchone()
    if row is None:
        raise missing('proof')
    return _read_proof(row)


def make_proof(db, session_id, revision_id):
    revision = get_revision(db, session_id, revision_id)
    with transaction(db):
        saved = db.execute('SELECT * FROM proofs WHERE revision_id = ?', (revision_id,)).fetchone()
        if saved is not None:
            return _read_proof(saved)
        placements = find_schedule(revision.cues)
        if placements is None:
            raise BusinessError(422, 'no_schedule', 'The draft has no complete schedule')
        beats = expand_timeline(revision.cues, placements)
        document = {
            'session_id': session_id,
            'revision_id': revision_id,
            'cues': [asdict(cue) for cue in revision.cues],
            'placements': [asdict(item) for item in placements],
            'beats': beats,
        }
        result = db.execute('INSERT INTO proofs (revision_id, document) VALUES (?, ?)',
                            (revision_id, dump_json(document)))
        return Proof(result.lastrowid, session_id, revision_id, revision.cues, placements, beats)
