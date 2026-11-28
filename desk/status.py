from dataclasses import asdict

from desk.receipts import get_receipt, issue_receipt
from desk.requests import finish_claim, get_claim
from script.cues import MAX_BEAT, require_name
from script.sessions import dump_json, transaction


def _matches(claim, decision):
    if not isinstance(decision, dict):
        return False
    beat = decision.get('decided_after')
    version = decision.get('version')
    return (
        decision.get('program_id') == claim.program_id
        and decision.get('request_id') == claim.request_id
        and dump_json(decision.get('cue')) == dump_json(asdict(claim.cue))
        and decision.get('status') in ('accepted', 'incompatible')
        and type(beat) is int and 0 <= beat <= MAX_BEAT
        and type(version) is int and version >= 0
    )


def record_outcome(db, claim, decision):
    if claim.outcome is not None or not _matches(claim, decision):
        return claim
    claim = finish_claim(db, claim, decision)
    if claim.status == 'accepted':
        issue_receipt(db, claim)
    return claim


def refresh_claim(db, screen, claim):
    if claim.outcome is None:
        decision = screen.outcome(claim.program_id, claim.request_id)
        return record_outcome(db, claim, decision)
    return claim


def claim_response(db, claim):
    result = {'program_id': claim.program_id, 'request_id': claim.request_id, 'status': claim.status}
    if claim.status == 'accepted':
        result['receipt'] = asdict(get_receipt(db, claim.program_id, claim.request_id))
    return result


def get_status(db, screen, program_id, request_id):
    require_name(program_id, 'program_id')
    require_name(request_id, 'request_id')
    with transaction(db):
        claim = get_claim(db, program_id, request_id)
        return claim_response(db, refresh_claim(db, screen, claim))
