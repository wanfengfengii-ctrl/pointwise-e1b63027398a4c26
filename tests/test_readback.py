from tests import CaptionCase, cue


class ReadTests(CaptionCase):
    def test_sealed_book_survives_restart(self):
        opened = self.open_show([cue('A', first=3), cue('Z', first=1)])
        program = opened['program_id']
        for beat in (1, 2, 3):
            self.tick(program, beat)
        view = self.view(program)
        first = self.console('/seal', program_id=program, request_id='shift')
        self.assertEqual(first['status'], 'sealed')
        book = first['book']
        number = book['book_id']
        self.assertEqual(self.console('/book', book_id=number), first)
        self.assertEqual([item['key'] for item in book['entries']], ['release/Z', 'release/A'])
        self.assertEqual([item['first_beat'] for item in book['entries']], [1, 3])
        self.assertEqual([item['origin']['release_id'] for item in book['entries']], [opened['release_id']] * 2)
        self.assertEqual(book['receipt']['through'], 3)
        self.reboot()
        self.assertEqual(self.view(program), view)
        self.assertEqual(self.console('/book', book_id=number), first)
        self.assertEqual(self.console('/seal', program_id=program, request_id='shift'), first)
        self.tick(program, 4)
        self.assertEqual(self.console('/book', book_id=number), first)

    def test_empty_program(self):
        program = self.open_show()['program_id']
        signed = self.console('/seal', program_id=program, request_id='empty')
        self.assertEqual(signed['status'], 'sealed')
        self.assertEqual(signed['book']['entries'], [])
        self.assertEqual(signed['book']['receipt']['through'], 0)
        self.reboot()
        self.assertEqual(self.console('/book', book_id=signed['book']['book_id']), signed)
        self.assertEqual(self.console('/seal', program_id=program, request_id='another'), signed)
        self.assert_rejected('not_found', self.console, '/book', book_id=signed['book']['book_id'] + 1)
