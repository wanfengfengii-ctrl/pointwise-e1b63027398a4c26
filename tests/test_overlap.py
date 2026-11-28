from concurrent.futures import ThreadPoolExecutor

from tests import CaptionCase, cue, projected


class OverlapTests(CaptionCase):
    def test_running_cue_keeps_pace(self):
        program = self.open_show()['program_id']
        self.accepted(program, cue('A', duration=2, last=2))
        self.lost_tick(program, 1)
        refused = self.insert(program, cue('B'))
        self.assertEqual(refused, {'program_id': program, 'request_id': 'B', 'status': 'incompatible'})
        self.assertEqual(self.console('/status', program_id=program, request_id='B'), refused)
        self.tick(program, 2)
        self.assertEqual(projected(self.view(program)['frames']), ['claim/A', 'claim/A'])

    def test_start_crosses_application_delivery(self):
        program = self.open_show()['program_id']
        self.accepted(program, cue('A', duration=2, last=2))
        self.assertEqual(self.view(program)['through'], 0)
        arrived, release = self.relay.defer_delivery('/change')
        with ThreadPoolExecutor(max_workers=1) as pool:
            waiting = pool.submit(self.insert, program, cue('B'))
            try:
                self.assertTrue(arrived.wait(timeout=3), 'Insertion did not reach the relay')
                self.assertEqual(self.tick(program, 1)['key'], 'claim/A')
            finally:
                release.set()
            result = waiting.result(timeout=5)
        self.assertEqual(result['status'], 'incompatible')
        self.assertNotIn('receipt', result)
        self.assertEqual(self.tick(program, 2)['key'], 'claim/A')

    def test_next_beat_only(self):
        program = self.open_show([cue('A', duration=2, last=2)])['program_id']
        first = self.tick(program, 1)
        self.assert_rejected('unexpected_beat', self.screen, '/tick', program_id=program, beat=3)
        self.assertEqual(self.view(program)['frames'], [first])
        self.assertEqual(self.view(program)['through'], 1)
        self.assert_rejected('unexpected_beat', self.screen, '/tick', program_id=program, beat=1)
        self.assert_rejected('not_found', self.screen, '/tick', program_id='unknown', beat=1)
        self.assertEqual(self.tick(program, 2)['key'], 'release/A')
        self.assertEqual(self.tick(program, 3)['key'], None)

    def test_running_remainder_occupies_future_beat(self):
        program = self.open_show([cue('A', duration=2, last=2)])['program_id']
        self.tick(program, 1)
        refused = self.insert(program, cue('B', first=2))
        self.assertEqual(refused['status'], 'incompatible')
        self.assertNotIn('receipt', refused)
        self.accepted(program, cue('C', first=3))
        self.assertEqual(self.tick(program, 2)['key'], 'release/A')
        self.assertEqual(self.tick(program, 3)['key'], 'claim/C')
