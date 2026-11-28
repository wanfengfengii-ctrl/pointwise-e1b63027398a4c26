from dataclasses import dataclass

MAX_BEAT = 10_000
MAX_SQL_INTEGER = (1 << 63) - 1


class BusinessError(Exception):
    def __init__(self, status, code, message):
        super().__init__(message)
        self.status = status
        self.code = code


def invalid(message):
    return BusinessError(422, 'invalid_input', message)


def missing(label):
    return BusinessError(404, 'not_found', f'Unknown {label}')


def request_conflict():
    return BusinessError(409, 'request_conflict', 'Request ID is bound to other parameters')


def require_fields(value, *names):
    if not isinstance(value, dict) or value.keys() != set(names):
        raise invalid('Expected fields: ' + ', '.join(names))
    return value


def require_name(value, name):
    if not isinstance(value, str) or not value.strip():
        raise invalid(f'{name} must be a nonblank string')
    return value


def require_integer(value, name, *, minimum=1, maximum=MAX_SQL_INTEGER):
    if type(value) is not int or not minimum <= value <= maximum:
        raise invalid(f'{name} must be an integer between {minimum} and {maximum}')
    return value


@dataclass(frozen=True)
class Cue:
    cue_id: str
    text: str
    duration: int
    first: int
    last: int


def parse_cue(value):
    value = require_fields(value, 'cue_id', 'text', 'duration', 'first', 'last')
    cue_id = require_name(value['cue_id'], 'cue_id')
    text = value['text']
    if not isinstance(text, str) or not text:
        raise invalid('text must be a nonempty string')
    duration = require_integer(value['duration'], 'duration', maximum=MAX_BEAT)
    first = require_integer(value['first'], 'first', maximum=MAX_BEAT)
    last = require_integer(value['last'], 'last', maximum=MAX_BEAT)
    if first > last:
        raise invalid('first cannot follow last')
    return Cue(cue_id, text, duration, first, last)


def parse_cues(values):
    if not isinstance(values, list):
        raise invalid('cues must be an array')
    cues = tuple(parse_cue(value) for value in values)
    if len({cue.cue_id for cue in cues}) != len(cues):
        raise invalid('cue_id must be unique within a draft')
    return cues


@dataclass(frozen=True)
class Origin:
    kind: str
    cue_id: str
    release_id: int | None = None
    revision_id: int | None = None
    request_id: str | None = None

    @property
    def key(self):
        return f'{self.kind}/{self.cue_id}'


def release_origin(cue, release_id, revision_id):
    return Origin('release', cue.cue_id, release_id=release_id, revision_id=revision_id)


def claim_origin(cue):
    return Origin('claim', cue.cue_id, request_id=cue.cue_id)
