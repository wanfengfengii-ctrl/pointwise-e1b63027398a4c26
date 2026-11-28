from dataclasses import dataclass
from itertools import groupby

from close.verification import HandoverEvidence
from script.cues import Origin


@dataclass(frozen=True)
class BookEntry:
    key: str
    text: str
    first_beat: int
    last_beat: int
    origin: Origin

    @classmethod
    def from_wire(cls, value):
        return cls(value['key'], value['text'], value['first_beat'], value['last_beat'],
                   Origin(**value['origin']))


def make_book_entries(evidence: HandoverEvidence):
    if not evidence.complete:
        raise ValueError('Book entries require complete handover evidence')
    entries = []
    for key, frames in groupby(evidence.view.frames, key=lambda frame: frame.key):
        if key is None:
            continue
        first = last = next(frames)
        for last in frames:
            pass
        entries.append(BookEntry(key, first.text, first.beat, last.beat, first.origin))
    return tuple(entries)
