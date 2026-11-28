from dataclasses import dataclass

from desk.requests import list_claims
from desk.status import refresh_claim
from script.cues import Cue, Origin, claim_origin, release_origin


@dataclass(frozen=True)
class DisplayObligation:
    cue: Cue
    origin: Origin

    @property
    def key(self):
        return self.origin.key


@dataclass(frozen=True)
class Obligations:
    items: tuple[DisplayObligation, ...]
    pending: tuple[str, ...]


def collect_obligations(db, screen, release):
    proof = release.proof
    items = [DisplayObligation(cue, release_origin(cue, release.release_id, proof.revision_id))
             for cue in proof.cues]
    pending = []
    for original in list_claims(db, release.program_id):
        claim = refresh_claim(db, screen, original)
        if claim.status == 'pending':
            pending.append(claim.request_id)
        elif claim.status == 'accepted':
            items.append(DisplayObligation(claim.cue, claim_origin(claim.cue)))
    return Obligations(tuple(items), tuple(pending))
