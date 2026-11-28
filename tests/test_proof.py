from tests import CaptionCase, cue, projected, report


class ProofTests(CaptionCase):
    def test_impossible_open(self):
        draft = self.draft([cue('A', duration=2), cue('B', duration=2)])
        self.assert_rejected('no_schedule', self.console, '/proof', **draft)
        self.assert_rejected('not_found', self.console, '/open', proof_id=1, request_id='impossible')
        self.assert_rejected('not_found', self.console, '/release', release_id=1)
        self.assert_rejected('not_found', self.screen, '/view', program_id='P-1')
        self.assertEqual(self.open_show(request_id='impossible')['program_id'], 'P-1')

    def test_backtrack(self):
        entered = [cue('A', duration=2, last=2), cue('B')]
        proof = self.prep(entered)
        beats = [row['cue_id'] for row in proof['beats']]
        self.assertEqual(beats, ['B', 'A', 'A'])
        opened = self.console('/open', proof_id=proof['proof_id'], request_id='backtrack')
        self.assertEqual(opened['status'], 'opened')
        program = opened['program_id']
        for beat in (1, 2, 3):
            self.tick(program, beat)
        actual = projected(self.view(program)['frames'])
        expected_frames = ['release/B', 'release/A', 'release/A']
        self.assertEqual(actual, expected_frames)
        report('v1.backtrack', entered, ['B', 'A', 'A'], beats, expected_frames, actual,
               ['issue/schedule.py', 'issue/proofs.py', 'screen/install.py', 'screen/playout.py'],
               'B must start at 1. The only legal start left for the two-beat A is 2.')

    def test_tie_break(self):
        entered = [cue('Z', last=2), cue('A', last=2)]
        result = self.prep(entered)
        reverse = self.prep(list(reversed(entered)))
        expected = [{'cue_id': 'A', 'start': 1}, {'cue_id': 'Z', 'start': 2}]
        self.assertEqual(result['placements'], expected)
        self.assertEqual(reverse['placements'], expected)
        self.assertEqual(result['beats'], reverse['beats'])

    def test_empty_proof(self):
        proof = self.prep([])
        self.assertEqual(proof['beats'], [])
        self.assertEqual(proof['placements'], [])
        opened = self.console('/open', proof_id=proof['proof_id'], request_id='empty')
        self.assertEqual(opened['status'], 'opened')
        self.assertEqual(self.view(opened['program_id'])['frames'], [])
        self.assertEqual(self.tick(opened['program_id'], 1),
                         {'beat': 1, 'key': None, 'text': None, 'origin': None})

    def test_end_of_program_limits_placement(self):
        self.assertEqual(self.prep([cue('A', duration=2, first=9999, last=10000)])['beats'],
                         [{'beat': 9999, 'cue_id': 'A'}, {'beat': 10000, 'cue_id': 'A'}])
        self.assert_rejected('no_schedule', self.console, '/proof',
                             **self.draft([cue('A', duration=2, first=10000)]))
