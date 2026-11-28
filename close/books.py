from dataclasses import asdict, dataclass
import json

from close.entries import BookEntry, make_book_entries
from close.verification import verify_handover
from script.cues import require_name
from script.sessions import dump_json, transaction


@dataclass(frozen=True)
class SealReceipt:
    program_id: str
    request_id: str
    book_id: int
    through: int


@dataclass(frozen=True)
class Book:
    book_id: int
    program_id: str
    release_id: int
    entries: tuple[BookEntry, ...]
    receipt: SealReceipt


def init_books(db):
    db.execute('''CREATE TABLE IF NOT EXISTS books (
        book_id INTEGER PRIMARY KEY,
        program_id TEXT NOT NULL UNIQUE REFERENCES openings(program_id),
        release_id INTEGER NOT NULL REFERENCES releases(release_id),
        request_id TEXT NOT NULL,
        through INTEGER NOT NULL,
        entries TEXT NOT NULL
    )''')


def is_sealed(db, program_id):
    return db.execute('SELECT 1 FROM books WHERE program_id = ?', (program_id,)).fetchone() is not None


def decode_book(row):
    entries = tuple(BookEntry.from_wire(item) for item in json.loads(row['entries']))
    receipt = SealReceipt(row['program_id'], row['request_id'], row['book_id'], row['through'])
    return Book(row['book_id'], row['program_id'], row['release_id'], entries, receipt)


def seal_program(db, screen, release, request_id):
    require_name(request_id, 'request_id')
    program_id = release.program_id
    with transaction(db):
        row = db.execute('SELECT * FROM books WHERE program_id = ?', (program_id,)).fetchone()
        if row is not None:
            return {'status': 'sealed', 'book': asdict(decode_book(row))}
        evidence = verify_handover(db, screen, release)
        if not evidence.complete:
            return {'status': 'incomplete', 'program_id': program_id, 'problems': evidence.problems}
        entries = make_book_entries(evidence)
        through = evidence.view.through
        result = db.execute('''INSERT INTO books (program_id, release_id, request_id, through, entries)
                               VALUES (?, ?, ?, ?, ?)''',
                            (program_id, release.release_id, request_id, through,
                             dump_json([asdict(item) for item in entries])))
        book_id = result.lastrowid
        receipt = SealReceipt(program_id, request_id, book_id, through)
        return {'status': 'sealed', 'book': asdict(Book(book_id, program_id, release.release_id, entries, receipt))}
