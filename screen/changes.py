from dataclasses import asdict, dataclass, replace
import json

from issue.schedule import find_schedule
from issue.timeline import Placement, parse_placements, validate_timeline
from screen.position import get_position
from script.cues import (BusinessError, Cue, MAX_BEAT, Origin, claim_origin, invalid, missing, parse_cue,
                         release_origin, request_conflict, require_fields, require_integer, require_name)
from script.sessions import dump_json, transaction


@dataclass(frozen=True)
class PlannedCue:
    cue: Cue
    origin: Origin
    start: int

    @property
    def key(self):
        return self.origin.key

    def for_schedule(self):
        return replace(self.cue, cue_id=self.key)


@dataclass(frozen=True)
class Plan:
    program_id: str
    version: int
    entries: tuple[PlannedCue, ...]

    def placements(self):
        return [asdict(Placement(entry.key, entry.start)) for entry in self.entries]


def init_plan_store(db):
    db.executescript('''
        CREATE TABLE IF NOT EXISTS plans (
            program_id TEXT PRIMARY KEY REFERENCES installs(program_id),
            version INTEGER NOT NULL CHECK (version >= 0),
            entries TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS outcomes (
            program_id TEXT NOT NULL REFERENCES plans(program_id),
            request_id TEXT NOT NULL,
            decision TEXT NOT NULL,
            PRIMARY KEY (program_id, request_id)
        );
    ''')


def _encode_entries(entries):
    return dump_json([asdict(entry) for entry in entries])


def save_opening_plan(db, release):
    proof = release.proof
    starts = {item.cue_id: item.start for item in proof.placements}
    entries = tuple(PlannedCue(cue, release_origin(cue, release.release_id, proof.revision_id),
                               starts[cue.cue_id]) for cue in sorted(proof.cues, key=lambda cue: cue.cue_id))
    db.execute('INSERT INTO plans VALUES (?, ?, ?)', (release.program_id, 0, _encode_entries(entries)))


def read_plan(db, program_id):
    row = db.execute('SELECT version, entries FROM plans WHERE program_id = ?', (program_id,)).fetchone()
    if row is None:
        raise missing('screen plan')
    entries = tuple(PlannedCue(parse_cue(item['cue']), Origin(**item['origin']), item['start'])
                    for item in json.loads(row['entries']))
    return Plan(program_id, row['version'], entries)


def _save_updated_plan(db, previous, entries):
    version = previous.version + 1
    entries = tuple(sorted(entries, key=lambda entry: entry.key))
    db.execute('UPDATE plans SET version = ?, entries = ? WHERE program_id = ?',
               (version, _encode_entries(entries), previous.program_id))
    return version


def _read_decision(db, program_id, request_id):
    row = db.execute('SELECT decision FROM outcomes WHERE program_id = ? AND request_id = ?',
                     (program_id, request_id)).fetchone()
    return None if row is None else json.loads(row['decision'])


def read_outcome(db, program_id, request_id):
    require_name(program_id, 'program_id')
    require_name(request_id, 'request_id')
    with transaction(db, write=False):
        get_position(db, program_id)
        return {'decision': _read_decision(db, program_id, request_id)}


def _actual_starts(db, program_id, through):
    """First displayed beat for every key the screen has actually put on air."""
    rows = db.execute('''SELECT frame FROM actual_frames
                         WHERE program_id = ? AND beat <= ? ORDER BY beat''',
                      (program_id, through))
    starts = {}
    for row in rows:
        frame = json.loads(row['frame'])
        key = frame.get('key')
        if key is not None:
            starts.setdefault(key, frame['beat'])
    return starts


def _resolve_placements(proposed, starts, through):
    """Keep the aired prefix intact and reschedule only cues that have not started."""
    obligations = {item.key: item for item in proposed}
    fixed = {key: start for key, start in starts.items() if key in obligations}
    occupied = set()
    for key, start in fixed.items():
        cue = obligations[key].cue
        occupied.update(range(max(through + 1, start), start + cue.duration))
    remaining = (replace(item.cue, cue_id=key) for key, item in obligations.items() if key not in fixed)
    tail = find_schedule(remaining, first_beat=through + 1, occupied=occupied)
    if tail is None:
        return None
    return [(key, start) for key, start in fixed.items()] + [(item.cue_id, item.start) for item in tail]


def apply_plan_change(db, program_id, request_id, cue, candidate=None):
    require_name(program_id, 'program_id')
    require_name(request_id, 'request_id')
    cue = parse_cue(cue)
    if cue.cue_id != request_id:
        raise invalid('cue_id must match request_id')
    with transaction(db):
        saved = _read_decision(db, program_id, request_id)
        if saved is not None:
            if parse_cue(saved['cue']) != cue:
                raise request_conflict()
            return {'decision': saved}

        plan = read_plan(db, program_id)
        if candidate is not None:
            require_fields(candidate, 'through', 'version', 'placements')
            require_integer(candidate['through'], 'through', minimum=0, maximum=MAX_BEAT)
            version = require_integer(candidate['version'], 'version', minimum=0)
            if version != plan.version:
                return {'decision': None}

        position = get_position(db, program_id)
        through = position.beat
        entry = PlannedCue(cue, claim_origin(cue), 0)
        proposed = plan.entries + (entry,)
        starts = _resolve_placements(proposed, _actual_starts(db, program_id, through), through)

        version = plan.version
        status = 'incompatible'
        if starts is not None:
            placements = tuple(Placement(key, start) for key, start in starts)
            if {item.cue_id for item in placements} == {item.key for item in proposed}:
                validate_timeline(tuple(item.for_schedule() for item in proposed), placements)
                by_key = {item.cue_id: item.start for item in placements}
                updated = [replace(item, start=by_key[item.key]) for item in proposed]
                version = _save_updated_plan(db, plan, updated)
                status = 'accepted'
        decision = {'program_id': program_id, 'request_id': request_id, 'cue': asdict(cue),
                    'status': status, 'version': version, 'decided_after': through}
        db.execute('INSERT INTO outcomes VALUES (?, ?, ?)', (program_id, request_id, dump_json(decision)))
        return {'decision': decision}


def get_plan_snapshot(db, program_id):
    require_name(program_id, 'program_id')
    plan = read_plan(db, program_id)
    return {'program_id': plan.program_id, 'version': plan.version, 'placements': plan.placements()}


def publish_plan(db, program_id, version, placements):
    require_name(program_id, 'program_id')
    require_integer(version, 'version', minimum=0)
    placements = parse_placements(placements)
    with transaction(db):
        plan = read_plan(db, program_id)
        if version < plan.version:
            return {'status': 'stale', 'version': plan.version}
        if version > plan.version:
            raise BusinessError(409, 'plan_conflict', 'The referenced version does not yet exist')
        position = get_position(db, program_id)
        starts = {item.cue_id: item.start for item in placements}
        entries = plan.entries
        validate_timeline(tuple(item.for_schedule() for item in entries), placements)
        for entry in entries:
            proposed = starts[entry.key]
            if entry.start <= position.beat:
                if proposed != entry.start:
                    raise BusinessError(409, 'plan_conflict', 'An already started cue must retain its placement')
            elif proposed <= position.beat:
                raise BusinessError(409, 'plan_conflict', 'An unstarted cue cannot be assigned a past beat')
        updated = tuple(replace(entry, start=starts.get(entry.key, entry.start)) for entry in plan.entries)
        version = plan.version
        if updated != plan.entries:
            version = _save_updated_plan(db, plan, updated)
        return {'status': 'published', 'version': version}
