from dataclasses import dataclass

from script.cues import missing


@dataclass(frozen=True)
class PlaybackPosition:
    program_id: str
    beat: int
    active_key: str | None
    remaining: int


def init_positions(db):
    db.execute('''CREATE TABLE IF NOT EXISTS positions (
        program_id TEXT PRIMARY KEY REFERENCES installs(program_id),
        beat INTEGER NOT NULL CHECK (beat >= 0),
        active_key TEXT,
        remaining INTEGER NOT NULL CHECK (remaining >= 0),
        CHECK ((active_key IS NULL AND remaining = 0) OR
               (active_key IS NOT NULL AND remaining > 0))
    )''')


def create_position(db, program_id):
    position = PlaybackPosition(program_id, 0, None, 0)
    db.execute('INSERT INTO positions VALUES (?, ?, ?, ?)', (program_id, 0, None, 0))
    return position


def get_position(db, program_id):
    row = db.execute('SELECT * FROM positions WHERE program_id = ?', (program_id,)).fetchone()
    if row is None:
        raise missing('screen program')
    return PlaybackPosition(**dict(row))


def save_position(db, position):
    db.execute('UPDATE positions SET beat = ?, active_key = ?, remaining = ? WHERE program_id = ?',
               (position.beat, position.active_key, position.remaining, position.program_id))
