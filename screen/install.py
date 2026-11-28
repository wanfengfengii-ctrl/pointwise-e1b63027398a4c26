import argparse
from dataclasses import asdict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json

from issue.releases import Release
from screen.changes import (apply_plan_change, get_plan_snapshot, init_plan_store,
                            publish_plan, read_outcome, save_opening_plan)
from screen.playout import advance_tick, init_playout
from screen.position import create_position, init_positions
from screen.readback import get_view
from script.cues import BusinessError, invalid, missing, request_conflict, require_fields, require_name
from script.sessions import dump_json, open_db, transaction


def init_installs(db):
    db.execute('''CREATE TABLE IF NOT EXISTS installs (
        program_id TEXT PRIMARY KEY,
        release_id INTEGER NOT NULL UNIQUE,
        document TEXT NOT NULL
    )''')


def install_release(db, program_id, release):
    require_name(program_id, 'program_id')
    release = Release.from_wire(release)
    if program_id != release.program_id:
        raise invalid('program_id does not match the release')
    document = dump_json(release.to_wire())
    with transaction(db):
        row = db.execute('SELECT document FROM installs WHERE program_id = ?', (program_id,)).fetchone()
        if row is None:
            db.execute('INSERT INTO installs VALUES (?, ?, ?)', (program_id, release.release_id, document))
            create_position(db, program_id)
            save_opening_plan(db, release)
        elif row['document'] != document:
            raise request_conflict()
    return {'status': 'installed', 'program_id': program_id, 'release_id': release.release_id}


class JsonHandler(BaseHTTPRequestHandler):
    def read_json(self):
        try:
            size = int(self.headers.get('Content-Length', ''))
            if size <= 0:
                raise ValueError('Expected a body')
            return json.loads(self.rfile.read(size))
        except (ValueError, OverflowError) as exc:
            raise invalid('Expected a JSON request body') from exc

    def write_json(self, status, body):
        data = dump_json(body).encode('utf-8')
        try:
            self.send_response(status)
            self.send_header('Content-Type', 'application/json; charset=utf-8')
            self.send_header('Content-Length', str(len(data)))
            self.end_headers()
            self.wfile.write(data)
        except (BrokenPipeError, ConnectionResetError):
            return

    def log_message(self, format, *args):
        return


def serve_json(db_path, port, routes):
    class Handler(JsonHandler):
        def do_GET(self):
            if self.path == '/ready':
                self.write_json(200, {'ready': True})
            else:
                self.write_json(404, {'error': 'not_found', 'message': 'Unknown endpoint'})

        def do_POST(self):
            try:
                if self.path not in routes:
                    raise missing('endpoint')
                fields, handle = routes[self.path]
                body = self.read_json()
                if self.path == '/change' and isinstance(body, dict) and 'candidate' in body:
                    fields = (*fields, 'candidate')
                require_fields(body, *fields)
                with open_db(db_path) as db:
                    result = handle(db, **body)
            except BusinessError as exc:
                self.write_json(exc.status, {'error': exc.code, 'message': str(exc)})
            else:
                self.write_json(200, result)

    return ThreadingHTTPServer(('127.0.0.1', port), Handler)


def serve_screen(db_path, port=8411):
    with open_db(db_path) as db:
        for initialize in (init_installs, init_positions, init_plan_store, init_playout):
            initialize(db)
    routes = {
        '/install': (('program_id', 'release'), install_release),
        '/change': (('program_id', 'request_id', 'cue'), apply_plan_change),
        '/outcome': (('program_id', 'request_id'), read_outcome),
        '/plan': (('program_id',), get_plan_snapshot),
        '/publish-plan': (('program_id', 'version', 'placements'), publish_plan),
        '/tick': (('program_id', 'beat'), advance_tick),
        '/view': (('program_id',), lambda db, **fields: asdict(get_view(db, **fields))),
    }
    return serve_json(db_path, port, routes)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='Live caption screen service')
    parser.add_argument('--db', required=True)
    parser.add_argument('--port', type=int, default=8411)
    args = parser.parse_args()
    with serve_screen(args.db, args.port) as server:
        server.serve_forever()
