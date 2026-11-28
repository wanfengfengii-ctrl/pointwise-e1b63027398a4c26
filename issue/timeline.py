from dataclasses import dataclass

from script.cues import BusinessError, MAX_BEAT, invalid, require_fields, require_integer, require_name


@dataclass(frozen=True)
class Placement:
    cue_id: str
    start: int


def parse_placements(values):
    if not isinstance(values, list):
        raise invalid('placements must be an array')
    placements = []
    for item in values:
        require_fields(item, 'cue_id', 'start')
        placements.append(Placement(require_name(item['cue_id'], 'cue_id'),
                                    require_integer(item['start'], 'start', maximum=MAX_BEAT)))
    return tuple(placements)


def validate_timeline(cues, placements):
    by_id = {cue.cue_id: cue for cue in cues}
    starts = {item.cue_id: item.start for item in placements}
    if len(starts) != len(placements) or starts.keys() != by_id.keys():
        raise BusinessError(422, 'invalid_timeline', 'The plan must place every cue exactly once')
    last_occupied = 0
    for cue_id, start in sorted(starts.items(), key=lambda entry: entry[1]):
        cue = by_id[cue_id]
        end = start + cue.duration - 1
        if not cue.first <= start <= cue.last or end > MAX_BEAT:
            raise BusinessError(422, 'invalid_timeline', f'Placement outside the window for {cue_id}')
        if start <= last_occupied:
            raise BusinessError(422, 'invalid_timeline', 'Placements overlap')
        last_occupied = end


def expand_timeline(cues, placements):
    validate_timeline(cues, placements)
    by_id = {cue.cue_id: cue for cue in cues}
    return [
        {'beat': beat, 'cue_id': item.cue_id}
        for item in sorted(placements, key=lambda item: item.start)
        for beat in range(item.start, item.start + by_id[item.cue_id].duration)
    ]
