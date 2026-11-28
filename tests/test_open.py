import json
from pathlib import Path
import unittest

from tests import CaptionCase, cue, projected, report


class ScriptTests(CaptionCase):
    def test_import_and_open(self):
        entered = [cue('S1', first=1, text='欢迎'), cue('S2', first=4, text='感谢')]
        draft = self.draft(entered)
        self.assertEqual(self.console('/draft', **draft)['cues'], entered)
        proof = self.console('/proof', **draft)
        self.assertEqual(proof['beats'], [{'beat': 1, 'cue_id': 'S1'}, {'beat': 4, 'cue_id': 'S2'}])
        opened = self.console('/open', proof_id=proof['proof_id'], request_id='opening')
        self.assertEqual(opened['status'], 'opened')
        self.assertEqual(self.console('/release', release_id=opened['release_id'])['proof'], proof)
        program = opened['program_id']
        self.assertEqual(self.view(program), {'program_id': program, 'release_id': opened['release_id'],
                                             'through': 0, 'frames': []})
        self.assertEqual(self.tick(program, 1)['text'], '欢迎')

    def test_revision_pin(self):
        old = self.prep([cue('S1', text='甲')])
        new = self.draft([cue('S1', text='乙')])
        opened = self.console('/open', proof_id=old['proof_id'], request_id='old')
        fixed = self.console('/release', release_id=opened['release_id'])['proof']
        self.assertEqual(fixed, old)
        self.assertNotEqual(fixed['revision_id'], new['revision_id'])
        shown = self.tick(opened['program_id'], 1)
        self.assertEqual(shown['text'], '甲')
        self.assertEqual(shown['origin']['revision_id'], old['revision_id'])

    def test_open_replay(self):
        proof = self.prep([cue('A')])
        body = {'proof_id': proof['proof_id'], 'request_id': 'fixed-open'}
        self.relay.drop_response('/install')
        pending = self.console('/open', **body)
        self.assertEqual(pending['status'], 'pending')
        program = pending['program_id']
        first = self.tick(program, 1)
        self.reboot()
        opened = self.console('/open', **body)
        self.assertEqual(opened, {**pending, 'status': 'opened'})
        self.assertEqual(self.console('/open', **body), opened)
        self.assertEqual(self.view(program)['frames'], [first])
        other = self.prep([cue('B')])
        self.assert_rejected('request_conflict', self.console, '/open',
                             request_id=body['request_id'], proof_id=other['proof_id'])

    def test_boot_preserves_draft(self):
        old = self.prep([cue('A', text='旧稿')])
        newer = self.prep([cue('A', text='新稿')])
        self.reboot()
        for proof in (old, newer):
            fields = {'session_id': proof['session_id'], 'revision_id': proof['revision_id']}
            self.assertEqual(self.console('/proof', **fields), proof)
            self.assertEqual(self.console('/draft', **fields)['cues'], proof['cues'])
        latest = self.draft([cue('A', text='最新稿')])
        self.assertGreater(latest['revision_id'], newer['revision_id'])


class SampleShiftTests(CaptionCase):
    def test_sample_shift(self):
        path = Path(__file__).resolve().parents[1] / 'fixtures' / 'shift.json'
        sample = json.loads(path.read_text(encoding='utf-8'))
        proof = self.prep(sample['cues'], sample['session_id'])
        expected_proof = [{'beat': 1, 'cue_id': 'S1'}, {'beat': 4, 'cue_id': 'S2'}]
        self.assertEqual(proof['beats'], expected_proof)
        opened = self.console('/open', proof_id=proof['proof_id'], request_id='sample-open')
        self.assertEqual(opened['status'], 'opened')
        program = opened['program_id']
        self.tick(program, 1)
        accepted = self.console('/insert', program_id=program, **sample['insert'])
        self.assertEqual(accepted['status'], 'accepted')
        self.assertEqual(self.console('/status', program_id=program, request_id='R-B'), accepted)
        self.tick(program, 2)
        early = self.console('/seal', program_id=program, request_id='handover')
        self.assertEqual(early['status'], 'incomplete')
        self.assertNotIn('book', early)
        self.tick(program, 3)
        self.tick(program, 4)
        view = self.view(program)
        expected_frames = ['release/S1', 'claim/R-B', 'claim/R-B', 'release/S2']
        self.assertEqual(projected(view['frames']), expected_frames)
        signed = self.console('/seal', program_id=program, request_id='handover')
        self.assertEqual(signed['status'], 'sealed')
        entries = signed['book']['entries']
        rows = [[item['key'], item['first_beat'], item['last_beat']] for item in entries]
        expected_rows = [['release/S1', 1, 1], ['claim/R-B', 2, 3], ['release/S2', 4, 4]]
        self.assertEqual(rows, expected_rows)
        self.assertEqual(entries[1]['text'], sample['insert']['text'])
        self.assertEqual(entries[1]['origin']['request_id'], 'R-B')
        self.assertEqual(self.console('/book', book_id=signed['book']['book_id']), signed)
        report('v1', sample, expected_proof, proof['beats'],
               {'frames': expected_frames, 'book': expected_rows},
               {'frames': projected(view['frames']), 'book': rows},
               ['issue/schedule.py', 'desk/admission.py', 'screen/playout.py', 'close/books.py'],
               'S1 only fits beat 1, R-B occupies beats 2 and 3, and S2 only fits beat 4.')


if __name__ == '__main__':
    unittest.main()
