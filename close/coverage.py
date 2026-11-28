from collections import defaultdict
from dataclasses import dataclass

from desk.obligations import DisplayObligation
from screen.playout import ActualFrame


@dataclass(frozen=True)
class CoverageResult:
    problems: tuple[dict, ...]

    @property
    def complete(self):
        return not self.problems


def _check_item(obligation, frames):
    if not frames:
        return 'not_shown'
    cue = obligation.cue
    if any(frame.origin != obligation.origin or frame.text != cue.text for frame in frames):
        return 'source_or_text_mismatch'
    start = frames[0].beat
    if not cue.first <= start <= cue.last:
        return 'outside_window'
    if [frame.beat for frame in frames] != list(range(start, start + cue.duration)):
        return 'incomplete_or_nonconsecutive'
    return None


def check_coverage(obligations: tuple[DisplayObligation, ...], frames: tuple[ActualFrame, ...]):
    known = {item.key for item in obligations}
    observed = defaultdict(list)
    for frame in frames:
        if frame.key is not None:
            observed[frame.key].append(frame)
    problems = [{'key': key, 'reason': 'unexpected_source'} for key in sorted(observed.keys() - known)]
    for obligation in obligations:
        reason = _check_item(obligation, observed[obligation.key])
        if reason is not None:
            problems.append({'key': obligation.key, 'reason': reason})
    return CoverageResult(tuple(problems))
