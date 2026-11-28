from tests import CaptionCase, cue, projected, report


class LiveTests(CaptionCase):
    def test_insert_before_start(self):
        program = self.open_show()['program_id']
        a = cue('A', duration=2, last=2)
        b = cue('B')
        self.accepted(program, a)
        old = self.screen('/plan', program_id=program)
        self.assertEqual(old['placements'], [{'cue_id': 'claim/A', 'start': 1}])
        accepted = self.accepted(program, b)
        self.assertEqual(self.screen('/publish-plan', **old),
                         {'status': 'stale', 'version': accepted['receipt']['version']})
        actual = [self.tick(program, beat) for beat in (1, 2, 3)]
        self.assertEqual(projected(actual), ['claim/B', 'claim/A', 'claim/A'])
        self.assertEqual([row['origin']['request_id'] for row in actual], ['B', 'A', 'A'])
        self.assertEqual(self.view(program)['frames'], actual)
        book = self.console('/seal', program_id=program, request_id='seal')['book']
        order = [item['origin']['request_id'] for item in book['entries']]
        self.assertEqual(order, ['B', 'A'])
        report('v4', {'A': a, 'B': b, 'late_plan': old['placements']},
               ['claim/B', 'claim/A', 'claim/A'], projected(actual), ['B', 'A'], order,
               ['desk/admission.py', 'screen/changes.py', 'screen/playout.py', 'close/entries.py'],
               'B has one start at 1, so A must use its alternate start at 2.')

    def test_same_text_sources(self):
        program = self.open_show()['program_id']
        self.accepted(program, cue('A', duration=2, last=2, text='同文'))
        self.accepted(program, cue('B', text='同文'))
        for beat in (1, 2, 3):
            self.tick(program, beat)
        rows = self.view(program)['frames']
        self.assertEqual([item['text'] for item in rows], ['同文'] * 3)
        self.assertEqual([item['origin']['request_id'] for item in rows], ['B', 'A', 'A'])
        book = self.console('/seal', program_id=program, request_id='seal')['book']
        self.assertEqual([(row['origin']['request_id'], row['first_beat'], row['last_beat'])
                          for row in book['entries']], [('B', 1, 1), ('A', 2, 3)])

    def test_current_plan_publication_obeys_actual_prefix(self):
        program = self.open_show([cue('A', duration=2, last=2)])['program_id']
        current = self.screen('/plan', program_id=program)
        replacement = {**current, 'placements': [{'cue_id': 'release/A', 'start': 2}]}
        updated = self.screen('/publish-plan', **replacement)
        self.assertEqual(updated, {'status': 'published', 'version': current['version'] + 1})
        self.assertIsNone(self.tick(program, 1)['key'])
        self.assertEqual(self.tick(program, 2)['key'], 'release/A')
        published = self.screen('/plan', program_id=program)
        self.assert_rejected('plan_conflict', self.screen, '/publish-plan',
                             **{**published, 'placements': [{'cue_id': 'release/A', 'start': 1}]})
        self.assertEqual(self.screen('/plan', program_id=program), published)
        self.assertEqual(self.tick(program, 3)['key'], 'release/A')
