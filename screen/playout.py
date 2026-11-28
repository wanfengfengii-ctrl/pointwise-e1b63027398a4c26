from dataclasses import asdict, dataclass
import json

from screen.changes import read_plan
from screen.position import PlaybackPosition, get_position, save_position
from script.cues import BusinessError, MAX_BEAT, Origin, require_integer, require_name
from script.sessions import dump_json, transaction


@dataclass(frozen=True)
class ActualFrame:
    beat: int
    key: str | None = None
    text: str | None = None
    origin: Origin | None = None

    @classmethod
    def from_wire(cls, value):
        origin = None if value['origin'] is None else Origin(**value['origin'])
        return cls(value['beat'], value['key'], value['text'], origin)


def init_playout(db):
    db.execute('''CREATE TABLE IF NOT EXISTS actual_frames (
        program_id TEXT NOT NULL REFERENCES positions(program_id),
        beat INTEGER NOT NULL,
        frame TEXT NOT NULL,
        PRIMARY KEY (program_id, beat)
    )''')


def advance_tick(db, program_id, beat):
    require_name(program_id, 'program_id')
    require_integer(beat, 'beat', maximum=MAX_BEAT)
    with transaction(db):
        position = get_position(db, program_id)
        if beat != position.beat + 1:
            raise BusinessError(409, 'unexpected_beat', f'Expected beat {position.beat + 1}')
        plan = read_plan(db, program_id)
        if position.active_key is not None:
            entry = next(item for item in plan.entries if item.key == position.active_key)
            remaining = position.remaining - 1
        else:
            entry = next((item for item in plan.entries if item.start == beat), None)
            remaining = 0 if entry is None else entry.cue.duration - 1
        if entry is None:
            frame = ActualFrame(beat)
            active_key = None
        else:
            frame = ActualFrame(beat, entry.key, entry.cue.text, entry.origin)
            active_key = entry.key if remaining else None
        data = asdict(frame)
        db.execute('INSERT INTO actual_frames VALUES (?, ?, ?)', (program_id, beat, dump_json(data)))
        save_position(db, PlaybackPosition(program_id, beat, active_key, remaining))
        return data


def read_actual_frames(db, program_id, through):
    rows = db.execute('''SELECT frame FROM actual_frames
                         WHERE program_id = ? AND beat <= ? ORDER BY beat''', (program_id, through))
    return tuple(ActualFrame.from_wire(json.loads(row['frame'])) for row in rows)
