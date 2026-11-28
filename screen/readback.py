from dataclasses import dataclass

from screen.playout import ActualFrame, read_actual_frames
from screen.position import get_position
from script.cues import require_name
from script.sessions import transaction


@dataclass(frozen=True)
class ExecutionView:
    program_id: str
    release_id: int
    through: int
    frames: tuple[ActualFrame, ...]

    @classmethod
    def from_wire(cls, value):
        return cls(value['program_id'], value['release_id'], value['through'],
                   tuple(ActualFrame.from_wire(frame) for frame in value['frames']))


def get_view(db, program_id):
    require_name(program_id, 'program_id')
    with transaction(db, write=False):
        position = get_position(db, program_id)
        install = db.execute('SELECT release_id FROM installs WHERE program_id = ?', (program_id,)).fetchone()
        frames = read_actual_frames(db, program_id, position.beat)
        return ExecutionView(program_id, install['release_id'], position.beat, frames)
