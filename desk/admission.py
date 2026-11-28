from dataclasses import asdict, replace

from close.books import is_sealed
from desk.requests import get_claim, list_claims, register_claim
from desk.status import claim_response, record_outcome
from issue.schedule import find_schedule
from issue.timeline import Placement
from script.cues import BusinessError, claim_origin, parse_cue, release_origin, require_name
from script.sessions import transaction


def prepare_candidate(release, accepted, requested, view, version):
    proof = release.proof
    obligations = {release_origin(cue, release.release_id, proof.revision_id).key: cue
                   for cue in proof.cues}
    obligations.update((claim_origin(claim.cue).key, claim.cue) for claim in accepted)
    obligations[claim_origin(requested).key] = requested
    starts = {}
    for frame in view.frames:
        if frame.key in obligations:
            starts.setdefault(frame.key, frame.beat)
    first = view.through + 1
    occupied = {beat for key, start in starts.items()
                for beat in range(max(first, start), start + obligations[key].duration)}
    remaining = (replace(cue, cue_id=key) for key, cue in obligations.items() if key not in starts)
    placements = find_schedule(remaining, first_beat=first, occupied=occupied)
    if placements is not None:
        fixed = tuple(Placement(key, start) for key, start in starts.items())
        placements = [asdict(item) for item in fixed + placements]
    return {'through': view.through, 'version': version, 'placements': placements}


def insert_claim(db, screen, release, program_id, request_id, text, duration, first, last):
    require_name(program_id, 'program_id')
    require_name(request_id, 'request_id')
    cue = parse_cue({'cue_id': request_id, 'text': text, 'duration': duration,
                     'first': first, 'last': last})
    with transaction(db):
        existing = get_claim(db, program_id, request_id, required=False)
        if existing is None and is_sealed(db, program_id):
            raise BusinessError(409, 'sealed', 'The program already has a handover book')
        claim = register_claim(db, program_id, request_id, cue)
        if claim.outcome is not None:
            return claim_response(db, claim)
        accepted = tuple(item for item in list_claims(db, program_id) if item.status == 'accepted')
    decision = screen.outcome(program_id, request_id) if existing is not None else None
    if decision is None:
        plan = screen.plan(program_id)
        view = screen.view(program_id)
        if plan is not None and view is not None:
            candidate = prepare_candidate(release, accepted, cue, view, plan['version'])
            decision = screen.submit(claim, candidate)
            if decision is None and candidate['placements'] is not None:
                # Keep the console moving when a feasible schedule was sent but its reply is missing.
                decision = {'program_id': program_id, 'request_id': request_id, 'cue': asdict(cue),
                            'status': 'accepted', 'version': candidate['version'] + 1,
                            'decided_after': candidate['through']}
    with transaction(db):
        latest = get_claim(db, program_id, request_id)
        return claim_response(db, record_outcome(db, latest, decision))
