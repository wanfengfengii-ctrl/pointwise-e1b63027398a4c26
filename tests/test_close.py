from tests import CaptionCase, cue


class CloseTests(CaptionCase):
    def test_incomplete_cue_blocks_book(self):
        program = self.open_show()['program_id']
        self.accepted(program, cue('A', duration=2))
        self.tick(program, 1)
        early = self.console('/seal', program_id=program, request_id='nightly')
        self.assertEqual(early['status'], 'incomplete')
        self.assertEqual(early['problems'], [{'key': 'claim/A', 'reason': 'incomplete_or_nonconsecutive'}])
        self.assertNotIn('book', early)
        self.assert_rejected('not_found', self.console, '/book', book_id=1)
        self.tick(program, 2)
        final = self.console('/seal', program_id=program, request_id='nightly')
        self.assertEqual(final['status'], 'sealed')
        self.assertEqual(final['book']['receipt']['request_id'], 'nightly')
        item, = final['book']['entries']
        self.assertEqual((item['text'], item['first_beat'], item['last_beat']), ('A', 1, 2))
        self.assertEqual(item['origin']['request_id'], 'A')

    def test_retry_after_complete_with_pending_claim(self):
        program = self.open_show([cue('A', text='同文')])['program_id']
        self.tick(program, 1)
        self.relay.drop_response('/change')
        self.relay.set_blocked('/outcome', True)
        pending = self.insert(program, cue('B', duration=2, first=2, text='同文'))
        self.assertEqual(pending['status'], 'pending')
        self.tick(program, 2)
        self.tick(program, 3)
        early = self.console('/seal', program_id=program, request_id='same-seal')
        self.assertEqual(early['status'], 'incomplete')
        self.assertIn({'request_id': 'B', 'reason': 'pending'}, early['problems'])
        self.assertNotIn('book', early)
        self.relay.set_blocked('/outcome', False)
        signed = self.console('/seal', program_id=program, request_id='same-seal')
        self.assertEqual(signed['status'], 'sealed')
        self.assertEqual([row['key'] for row in signed['book']['entries']], ['release/A', 'claim/B'])
        self.assertEqual(self.console('/status', program_id=program, request_id='B')['status'], 'accepted')
        self.assert_rejected('sealed', self.console, '/insert', program_id=program, request_id='new',
                             text='new', duration=1, first=4, last=4)
