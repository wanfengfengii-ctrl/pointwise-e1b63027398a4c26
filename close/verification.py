from dataclasses import dataclass

from close.coverage import check_coverage
from desk.obligations import collect_obligations
from screen.readback import ExecutionView


@dataclass(frozen=True)
class HandoverEvidence:
    view: ExecutionView | None
    problems: tuple[dict, ...]

    @property
    def complete(self):
        return self.view is not None and not self.problems


def verify_handover(db, screen, release):
    obligations = collect_obligations(db, screen, release)
    problems = [{'request_id': request_id, 'reason': 'pending'} for request_id in obligations.pending]
    view = screen.view(release.program_id)
    if view is None:
        return HandoverEvidence(None, tuple(problems + [{'reason': 'screen_unavailable'}]))
    if view.program_id != release.program_id or view.release_id != release.release_id:
        return HandoverEvidence(None, tuple(problems + [{'reason': 'execution_identity_mismatch'}]))
    coverage = check_coverage(obligations.items, view.frames)
    return HandoverEvidence(view, tuple(problems) + coverage.problems)
