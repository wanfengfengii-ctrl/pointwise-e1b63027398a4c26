from tests import CaptionCase, cue, projected


class RecoveryTests(CaptionCase):
    def test_insert_replies_after_restart(self):
        program = self.open_show()['program_id']
        self.accepted(program, cue('A', duration=2, last=2))
        old = self.screen('/plan', program_id=program)
        b = cue('B')
        self.relay.drop_response('/change')
        self.relay.set_blocked('/outcome', True)
        pending = self.insert(program, b)
        self.assertEqual(pending, {'program_id': program, 'request_id': 'B', 'status': 'pending'})
        committed = self.screen('/outcome', program_id=program, request_id='B')['decision']
        self.assertEqual(committed['status'], 'accepted')
        self.assertEqual(self.console('/status', program_id=program, request_id='B'), pending)
        self.assertEqual(self.screen('/publish-plan', **old)['status'], 'stale')
        self.reboot()
        self.assertEqual(self.console('/status', program_id=program, request_id='B'), pending)
        self.relay.set_blocked('/outcome', False)
        recovered = self.console('/status', program_id=program, request_id='B')
        self.assertEqual(recovered['status'], 'accepted')
        self.assertEqual(recovered['receipt']['decided_after'], committed['decided_after'])
        self.assertEqual(recovered['receipt']['version'], committed['version'])
        self.assertNotEqual(self.assert_rejected('request_conflict', self.console, '/insert', program_id=program,
                                                 request_id='B', text='B', duration=1, first=1, last=2), 200)
        self.assertEqual(self.insert(program, b), recovered)
        for beat in (1, 2, 3):
            self.tick(program, beat)
        self.assertEqual(projected(self.view(program)['frames']), ['claim/B', 'claim/A', 'claim/A'])
        book = self.console('/seal', program_id=program, request_id='seal')['book']
        self.assertEqual([row['origin']['request_id'] for row in book['entries']], ['B', 'A'])

    def test_boot_preserves_claim_and_parameter_mismatch(self):
        program = self.open_show()['program_id']
        original = self.accepted(program, cue('once', duration=2, last=2))
        self.tick(program, 1)
        self.reboot()
        self.assertEqual(self.assert_rejected('request_conflict', self.console, '/insert', program_id=program,
                                              request_id='once', text='once', duration=2, first=1, last=3), 409)
        self.assertEqual(self.insert(program, cue('once', duration=2, last=2)), original)
        self.tick(program, 2)
        self.assertIsNone(self.tick(program, 3)['key'])
        self.assertEqual(projected(self.view(program)['frames']), ['claim/once', 'claim/once', None])

    def test_query_unavailable_then_recovers_refusal(self):
        program = self.open_show()[ 'program_id']
        self.accepted(program, cue('A', duration=2, last=2))
        self.lost_tick(program, 1)
        self.relay.drop_response('/change')
        self.relay.set_blocked('/outcome', True)
        pending = self.insert(program, cue('B'))
        self.assertEqual(pending['status'], 'pending')
        self.assertNotIn('receipt', pending)
        self.assertEqual(self.console('/status', program_id=program, request_id='B'), pending)
        self.relay.set_blocked('/outcome', False)
        outcome = self.console('/status', program_id=program, request_id='B')
        self.assertEqual(outcome['status'], 'incompatible')
        self.assertNotIn('receipt', outcome)
        self.assertEqual(self.insert(program, cue('B')), outcome)
        self.assertEqual(self.tick(program, 2)['key'], 'claim/A')

    def test_undelivered_claim_can_be_resumed(self):
        program = self.open_show()['program_id']
        self.relay.set_blocked('/change', True)
        pending = self.insert(program, cue('B', first=2))
        self.assertEqual(pending['status'], 'pending')
        self.assertEqual(self.console('/status', program_id=program, request_id='B'), pending)
        self.assertIsNone(self.tick(program, 1)['key'])
        self.reboot()
        self.relay.set_blocked('/change', False)
        accepted = self.accepted(program, cue('B', first=2))
        self.assertEqual(accepted['receipt']['decided_after'], 1)
        self.assertEqual(self.tick(program, 2)['key'], 'claim/B')
        self.assert_rejected('not_found', self.console, '/status', program_id=program, request_id='absent')
