from close.books import decode_book
from script.cues import missing, require_integer


def get_book(db, book_id):
    require_integer(book_id, 'book_id')
    row = db.execute('SELECT * FROM books WHERE book_id = ?', (book_id,)).fetchone()
    if row is None:
        raise missing('book')
    return decode_book(row)
