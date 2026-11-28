"""Replay both orders of the live insertion using the existing HTTP test relay."""
from concurrent.futures import ThreadPoolExecutor
import json
import unittest

from tests import CaptionCase, cue, projected


class LiveInsertionIncident(CaptionCase):
    def start_shift(self):
        program = self.open_show()['program_id']
        self.accepted(program, cue('A', duration=2, last=2, text='送餐安排'))
        return program, cue('B', text='本轮捐助提示')

    def check_incident(self, expected, actual):
        print(json.dumps({'case': self._testMethodName, 'expected': expected, 'actual': actual},
                         ensure_ascii=True, sort_keys=True), flush=True)
        if actual != expected:
            self.fail('LIVE_INSERTION_PROMISE_MISMATCH')

    def test_first_frame_overtakes_insertion(self):
        program, b = self.start_shift()
        arrived, deliver = self.relay.defer_delivery('/change')
        with ThreadPoolExecutor(max_workers=1) as pool:
            waiting = pool.submit(self.insert, program, b)
            try:
                self.assertTrue(arrived.wait(3), 'Insertion delivery did not reach the relay')
                self.lost_tick(program, 1)
            finally:
                deliver.set()
            result = waiting.result(timeout=5)
        self.tick(program, 2)
        status = self.console('/status', program_id=program, request_id='B')
        close = self.console('/seal', program_id=program, request_id='handover')
        refused = {'program_id': program, 'request_id': 'B', 'status': 'incompatible'}
        self.check_incident(
            {'first': refused, 'lookup': refused, 'frames': ['claim/A', 'claim/A'],
             'handover': 'sealed', 'origins': ['A']},
            {'first': result, 'lookup': status, 'frames': projected(self.view(program)['frames']),
             'handover': close['status'],
             'origins': [item['origin']['request_id'] for item in close.get('book', {}).get('entries', [])]},
        )

    def test_lost_insertion_acknowledgement(self):
        program, b = self.start_shift()
        self.relay.set_blocked('/outcome', True)
        self.relay.drop_response('/change')
        first = self.insert(program, b)
        self.reboot()
        lookup = self.console('/status', program_id=program, request_id='B')
        self.relay.set_blocked('/outcome', False)
        recovered = self.console('/status', program_id=program, request_id='B')
        retry = self.insert(program, b)
        pending = {'program_id': program, 'request_id': 'B', 'status': 'pending'}
        self.check_incident(
            {'first': pending, 'lookup': pending, 'recovered': 'accepted', 'same': True},
            {'first': first, 'lookup': lookup, 'recovered': recovered['status'],
             'same': recovered == retry and 'receipt' in recovered},
        )

    def test_saved_plan_arrives_after_acceptance(self):
        program, b = self.start_shift()
        saved = self.screen('/plan', program_id=program)
        result = self.accepted(program, b)
        replay = self.screen('/publish-plan', **saved)
        for beat in (1, 2, 3):
            self.tick(program, beat)
        close = self.console('/seal', program_id=program, request_id='handover')
        self.check_incident(
            {'plan': {'status': 'stale', 'version': result['receipt']['version']},
             'frames': ['claim/B', 'claim/A', 'claim/A'], 'handover': 'sealed', 'origins': ['B', 'A']},
            {'plan': replay, 'frames': projected(self.view(program)['frames']), 'handover': close['status'],
             'origins': [item['origin']['request_id'] for item in close.get('book', {}).get('entries', [])]},
        )


if __name__ == '__main__':
    unittest.main(verbosity=2)
