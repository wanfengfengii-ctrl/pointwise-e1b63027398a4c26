from contextlib import ExitStack
from http.server import ThreadingHTTPServer
import json
from pathlib import Path
import socket
from tempfile import TemporaryDirectory
from threading import Event, Lock, Thread
from unittest import TestCase

from issue.opening import TransportUnavailable, request_json, serve_console
from screen.install import JsonHandler, serve_screen
from script.cues import BusinessError


class RunningServer:
    def __init__(self, server):
        self.server = server
        self.port = server.server_address[1]
        self.base = f'http://127.0.0.1:{self.port}'
        self.thread = Thread(target=server.serve_forever, kwargs={'poll_interval': 0.02}, daemon=True)
        self.thread.start()
        self.closed = False

    def close(self):
        if not self.closed:
            self.closed = True
            self.server.shutdown()
            self.thread.join()
            self.server.server_close()


class ScreenRelay:
    def __init__(self, target):
        self.target = target
        self.blocked = set()
        self.drop_next = set()
        self.pause_next = {}
        self.lock = Lock()
        relay = self

        class Handler(JsonHandler):
            def do_POST(self):
                self.forward()

            def forward(self):
                try:
                    body = self.read_json()
                    with relay.lock:
                        blocked = self.path in relay.blocked
                        drop = self.path in relay.drop_next
                        relay.drop_next.discard(self.path)
                        pause = relay.pause_next.pop(self.path, None)
                        target = relay.target
                    if blocked:
                        self.write_json(503, {'error': 'unavailable', 'message': 'Relay route is paused'})
                        return
                    if pause is not None:
                        arrived, release = pause
                        arrived.set()
                        if not release.wait(timeout=4):
                            self.write_json(504, {'error': 'unavailable', 'message': 'Relay delivery timed out'})
                            return
                    result = request_json(target, self.path, body)
                except BusinessError as exc:
                    self.write_json(exc.status, {'error': exc.code, 'message': str(exc)})
                    return
                if drop:
                    self.connection.shutdown(socket.SHUT_RDWR)
                    self.close_connection = True
                else:
                    self.write_json(200, result)

        self.running = RunningServer(ThreadingHTTPServer(('127.0.0.1', 0), Handler))

    def drop_response(self, path):
        with self.lock:
            self.drop_next.add(path)

    def set_blocked(self, path, blocked):
        with self.lock:
            if blocked:
                self.blocked.add(path)
            else:
                self.blocked.discard(path)

    def defer_delivery(self, path):
        with self.lock:
            events = (Event(), Event())
            self.pause_next[path] = events
            return events

    def set_target(self, target):
        with self.lock:
            self.target = target


def cue(cue_id, duration=1, first=1, last=None, text=None):
    return {'cue_id': cue_id, 'text': cue_id if text is None else text, 'duration': duration,
            'first': first, 'last': first if last is None else last}


def projected(frames):
    return [frame['key'] for frame in frames]


def report(case_id, entered, expected, actual, downstream_expected, downstream_actual, code_paths, oracle):
    print('POINTWISE_SCENARIO ' + json.dumps({
        'case_id': case_id, 'input': entered, 'expected': expected, 'actual': actual,
        'downstream_expected': downstream_expected, 'downstream_actual': downstream_actual,
        'code_paths': code_paths, 'oracle': oracle,
    }, ensure_ascii=True, sort_keys=True))


class CaptionCase(TestCase):
    def setUp(self):
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        root = Path(self.stack.enter_context(TemporaryDirectory()))
        self.console_db = root / 'console.sqlite3'
        self.screen_db = root / 'screen.sqlite3'
        self.screen_server = self._start(serve_screen(self.screen_db, port=0))
        self.relay = ScreenRelay(self.screen_server.base)
        self.stack.callback(self.relay.running.close)
        self.console_server = self._start_console()

    def _start(self, server):
        running = RunningServer(server)
        self.stack.callback(running.close)
        return running

    def _start_console(self):
        return self._start(serve_console(self.console_db, self.relay.running.port, port=0))

    def reboot(self):
        self.console_server.close()
        self.screen_server.close()
        self.screen_server = self._start(serve_screen(self.screen_db, port=0))
        self.relay.set_target(self.screen_server.base)
        self.console_server = self._start_console()

    def console(self, path, **body):
        return request_json(self.console_server.base, path, body)

    def screen(self, path, **body):
        return request_json(self.screen_server.base, path, body)

    def draft(self, cues, session_id='live'):
        return self.console('/import', session_id=session_id, cues=cues)

    def prep(self, cues, session_id='live'):
        return self.console('/proof', **self.draft(cues, session_id))

    def open_show(self, cues=(), request_id='open', session_id='live'):
        proof = self.prep(list(cues), session_id)
        result = self.console('/open', proof_id=proof['proof_id'], request_id=request_id)
        self.assertEqual(result['status'], 'opened')
        return result

    def insert(self, program_id, proposal):
        fields = proposal.copy()
        fields['request_id'] = fields.pop('cue_id')
        return self.console('/insert', program_id=program_id, **fields)

    def accepted(self, program_id, proposal):
        result = self.insert(program_id, proposal)
        self.assertEqual(result['status'], 'accepted')
        self.assertEqual(result['receipt']['request_id'], proposal['cue_id'])
        return result

    def tick(self, program_id, beat):
        return self.screen('/tick', program_id=program_id, beat=beat)

    def view(self, program_id):
        return self.screen('/view', program_id=program_id)

    def lost_tick(self, program_id, beat):
        self.relay.drop_response('/tick')
        with self.assertRaises(TransportUnavailable):
            request_json(self.relay.running.base, '/tick', {'program_id': program_id, 'beat': beat})

    def assert_rejected(self, code, caller, path, **body):
        with self.assertRaises(BusinessError) as error:
            caller(path, **body)
        self.assertEqual(error.exception.code, code)
        return error.exception.status
