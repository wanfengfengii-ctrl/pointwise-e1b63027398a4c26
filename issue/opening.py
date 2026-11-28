import argparse
from dataclasses import asdict
from http.client import HTTPException
import json
from threading import Thread
from urllib.error import HTTPError
from urllib.request import ProxyHandler, Request, build_opener

from close.books import init_books, seal_program
from close.retrieval import get_book
from desk.admission import insert_claim
from desk.receipts import init_receipts
from desk.requests import init_claims
from desk.status import get_status
from issue.proofs import init_proofs, make_proof
from issue.releases import freeze_release, get_release, init_releases
from screen.install import serve_json, serve_screen
from screen.readback import ExecutionView
from script.cues import BusinessError, missing, request_conflict, require_integer, require_name
from script.imports import import_script
from script.revisions import get_revision, init_revisions
from script.sessions import dump_json, init_sessions, open_db, transaction


class TransportUnavailable(Exception):
    pass


def request_json(base, path, body):
    request = Request(base + path, data=dump_json(body).encode('utf-8'),
                      headers={'Content-Type': 'application/json'}, method='POST')
    opener = build_opener(ProxyHandler({}))
    try:
        with opener.open(request, timeout=5) as response:
            result = json.load(response)
            if not isinstance(result, dict):
                raise ValueError('Expected a response object')
            return result
    except HTTPError as exc:
        with exc:
            try:
                error = json.load(exc)
                code = error['error']
                message = error['message']
            except (OSError, HTTPException, ValueError, KeyError, TypeError) as failure:
                raise TransportUnavailable(path) from failure
        raise BusinessError(exc.code, code, message) from exc
    except (OSError, HTTPException, ValueError) as exc:
        raise TransportUnavailable(path) from exc


class ScreenClient:
    def __init__(self, port):
        self.base = f'http://127.0.0.1:{port}'

    def _call(self, path, body):
        try:
            return request_json(self.base, path, body)
        except TransportUnavailable:
            return None
        except BusinessError as exc:
            if exc.status >= 500:
                return None
            raise

    def install(self, release):
        return self._call('/install', {'program_id': release.program_id, 'release': release.to_wire()})

    def plan(self, program_id):
        return self._call('/plan', {'program_id': program_id})

    def submit(self, claim, candidate=None):
        body = {'program_id': claim.program_id, 'request_id': claim.request_id,
                'cue': asdict(claim.cue)}
        if candidate is not None:
            body['candidate'] = candidate
        result = self._call('/change', body)
        return None if result is None else result.get('decision')

    def outcome(self, program_id, request_id):
        result = self._call('/outcome', {'program_id': program_id, 'request_id': request_id})
        return None if result is None else result.get('decision')

    def view(self, program_id):
        result = self._call('/view', {'program_id': program_id})
        return None if result is None else ExecutionView.from_wire(result)


def init_openings(db):
    db.execute('''CREATE TABLE IF NOT EXISTS openings (
        request_id TEXT PRIMARY KEY,
        proof_id INTEGER NOT NULL REFERENCES proofs(proof_id),
        release_id INTEGER NOT NULL UNIQUE REFERENCES releases(release_id),
        program_id TEXT NOT NULL UNIQUE,
        confirmed INTEGER NOT NULL DEFAULT 0 CHECK (confirmed IN (0, 1))
    )''')


def get_open_release(db, program_id):
    require_name(program_id, 'program_id')
    row = db.execute('SELECT release_id FROM openings WHERE program_id = ? AND confirmed = 1',
                     (program_id,)).fetchone()
    if row is None:
        raise missing('opened program')
    return get_release(db, row['release_id'])


def open_program(db, screen, proof_id, request_id):
    require_integer(proof_id, 'proof_id')
    require_name(request_id, 'request_id')
    with transaction(db):
        binding = db.execute('SELECT * FROM openings WHERE request_id = ?', (request_id,)).fetchone()
        if binding is None:
            release = freeze_release(db, proof_id)
            db.execute('''INSERT INTO openings (request_id, proof_id, release_id, program_id)
                          VALUES (?, ?, ?, ?)''',
                       (request_id, proof_id, release.release_id, release.program_id))
            confirmed = False
        else:
            if binding['proof_id'] != proof_id:
                raise request_conflict()
            release = get_release(db, binding['release_id'])
            confirmed = bool(binding['confirmed'])
    identity = {'program_id': release.program_id, 'release_id': release.release_id}
    if not confirmed:
        response = screen.install(release)
        with transaction(db):
            if response == {'status': 'installed', **identity}:
                db.execute('UPDATE openings SET confirmed = 1 WHERE request_id = ?', (request_id,))
            confirmed = bool(db.execute('SELECT confirmed FROM openings WHERE request_id = ?',
                                        (request_id,)).fetchone()['confirmed'])
    return {'status': 'opened' if confirmed else 'pending', **identity}


def serve_console(db_path, screen_port, port=8410):
    with open_db(db_path) as db:
        for initialize in (init_sessions, init_revisions, init_proofs, init_releases,
                           init_openings, init_claims, init_receipts, init_books):
            initialize(db)
    screen = ScreenClient(screen_port)

    def insert(db, program_id, request_id, text, duration, first, last):
        release = get_open_release(db, program_id)
        return insert_claim(db, screen, release, program_id, request_id, text, duration, first, last)

    def seal(db, program_id, request_id):
        release = get_open_release(db, program_id)
        return seal_program(db, screen, release, request_id)

    routes = {
        '/import': (('session_id', 'cues'), import_script),
        '/draft': (('session_id', 'revision_id'), lambda db, **fields: asdict(get_revision(db, **fields))),
        '/proof': (('session_id', 'revision_id'), lambda db, **fields: make_proof(db, **fields).to_wire()),
        '/open': (('proof_id', 'request_id'), lambda db, **fields: open_program(db, screen, **fields)),
        '/release': (('release_id',), lambda db, **fields: get_release(db, **fields).to_wire()),
        '/insert': (('program_id', 'request_id', 'text', 'duration', 'first', 'last'), insert),
        '/status': (('program_id', 'request_id'), lambda db, **fields: get_status(db, screen, **fields)),
        '/seal': (('program_id', 'request_id'), seal),
        '/book': (('book_id',), lambda db, **fields: {'status': 'sealed', 'book': asdict(get_book(db, **fields))}),
    }
    return serve_json(db_path, port, routes)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='Public live caption console')
    parser.add_argument('--db', required=True)
    parser.add_argument('--port', type=int, default=8410)
    parser.add_argument('--screen-port', type=int, default=8411)
    parser.add_argument('--host', choices=('127.0.0.1',), default='127.0.0.1')
    parser.add_argument('--screen-db', help='Start an accompanying screen using its own database')
    args = parser.parse_args()
    if args.screen_db is None:
        with serve_console(args.db, args.screen_port, args.port) as server:
            server.serve_forever()
    else:
        with serve_screen(args.screen_db, port=0) as screen:
            worker = Thread(target=screen.serve_forever, daemon=True)
            worker.start()
            try:
                with serve_console(args.db, screen.server_address[1], args.port) as server:
                    server.serve_forever()
            finally:
                screen.shutdown()
                worker.join()
