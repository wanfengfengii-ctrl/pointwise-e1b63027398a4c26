from issue.timeline import Placement
from script.cues import MAX_BEAT


def find_schedule(cues, *, first_beat=1, occupied=()):
    ordered = sorted(cues, key=lambda cue: cue.cue_id)
    candidates = [range(max(first_beat, cue.first),
                        min(cue.last, MAX_BEAT - cue.duration + 1) + 1)
                  for cue in ordered]
    cursors = [iter(choices) for choices in candidates]
    fixed = 0
    for beat in occupied:
        fixed |= 1 << (beat - 1)
    masks = [fixed]
    placements = []
    while len(placements) < len(ordered):
        index = len(placements)
        cue = ordered[index]
        for start in cursors[index]:
            mask = ((1 << cue.duration) - 1) << (start - 1)
            if not mask & masks[-1]:
                placements.append(Placement(cue.cue_id, start))
                masks.append(masks[-1] | mask)
                break
        else:
            if not placements:
                return None
            cursors[index] = iter(candidates[index])
            placements.pop()
            masks.pop()
    return tuple(placements)
