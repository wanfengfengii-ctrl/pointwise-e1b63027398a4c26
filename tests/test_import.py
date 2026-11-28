from tests import CaptionCase, cue


class ImportTests(CaptionCase):
    def test_invalid_window_rejects(self):
        old = self.draft([cue('old')])
        self.assertEqual(self.assert_rejected('invalid_input', self.console, '/import', session_id='live',
                                              cues=[cue('bad', first=3, last=2)]), 422)
        self.assertEqual(self.console('/proof', **old)['beats'], [{'beat': 1, 'cue_id': 'old'}])

    def test_atomic_batch(self):
        old = self.draft([cue('old', text='保留')])
        abandoned = old['revision_id'] + 1
        self.assert_rejected('invalid_input', self.console, '/import', session_id='live',
                             cues=[cue('valid', first=2), cue('bad', first=3, last=2)])
        self.assert_rejected('not_found', self.console, '/proof', session_id='live', revision_id=abandoned)
        self.assertEqual(self.console('/draft', **old)['cues'], [cue('old', text='保留')])
        next_revision = self.draft([cue('complete')])
        self.assertEqual(next_revision['revision_id'], abandoned)
        self.assertEqual(self.console('/draft', **next_revision)['cues'], [cue('complete')])

    def test_invalid_fields_and_duplicate_ids(self):
        cases = [[cue('A'), cue('A', first=2)], [cue('A', duration=True)],
                 [cue('A', first=1.5)], [cue('A', duration=0)],
                 [{**cue('A'), 'unknown': 1}], [cue('A', text='')]]
        for values in cases:
            with self.subTest(values=values):
                self.assert_rejected('invalid_input', self.console, '/import', session_id='live', cues=values)
        saved = self.draft([cue('A', text=' 相同 '), cue('B', first=2, text=' 相同 ')])
        self.assertEqual(saved['revision_id'], 1)
        self.assertEqual([row['text'] for row in self.console('/draft', **saved)['cues']], [' 相同 ', ' 相同 '])
