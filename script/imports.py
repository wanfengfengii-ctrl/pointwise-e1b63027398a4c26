from script.cues import parse_cues, require_name
from script.revisions import save_revision
from script.sessions import ensure_session, transaction


def import_script(db, session_id, cues):
    require_name(session_id, 'session_id')
    validated = parse_cues(cues)
    with transaction(db):
        ensure_session(db, session_id)
        revision = save_revision(db, session_id, validated)
    return {'session_id': session_id, 'revision_id': revision.revision_id}
