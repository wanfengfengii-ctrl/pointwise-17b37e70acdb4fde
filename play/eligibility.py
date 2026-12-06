import json

from play.receipts import protection_conflicts
from program.storage import Refusal, database, encode, name, number
from proof.windows import BeatWindow, normalize_windows, overlaps


SCHEMA = '''
CREATE TABLE IF NOT EXISTS play_protection (
    show_id TEXT PRIMARY KEY, version INTEGER NOT NULL, windows TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS play_decisions (
    show_id TEXT, request_id TEXT, proposal TEXT NOT NULL, result TEXT NOT NULL,
    PRIMARY KEY (show_id, request_id)
);
'''


def read_play_protection(connection, show_id):
    row = connection.execute('SELECT version, windows FROM play_protection WHERE show_id = ?', (show_id,)).fetchone()
    if row is None:
        raise Refusal('show_not_found', 404)
    return row['version'], tuple(BeatWindow(*pair) for pair in json.loads(row['windows']))


def compatible(permit, confirmed, applied):
    return not any(overlaps(permit.window, window) for window in (*confirmed, *applied))


def can_start_permit(permit, beat, confirmed, applied, *, busy):
    return permit.window.start == beat and not busy and compatible(permit, confirmed, applied)


def decide_amendment(path, data):
    show_id = name(data.get('show_id'))
    request_id = name(data.get('request_id'))
    base = number(data.get('base_version'), 1)
    observed = data.get('observed_beat')
    if observed is not None:
        number(observed)
    proposal = {'show_id': show_id, 'request_id': request_id, 'requested': data.get('requested'),
                'base_version': base, 'observed_beat': observed}
    with database(path, write=True) as connection:
        state = connection.execute('SELECT * FROM play_state WHERE show_id = ?', (show_id,)).fetchone()
        if state is None:
            raise Refusal('show_not_found', 404)
        windows = normalize_windows(proposal['requested'], state['total_beats'])
        stored = connection.execute('SELECT proposal, result FROM play_decisions WHERE show_id = ? AND request_id = ?',
                                    (show_id, request_id)).fetchone()
        if stored is not None:
            if stored['proposal'] != encode(proposal):
                raise Refusal('request_mismatch', 409)
            return json.loads(stored['result'])
        version, applied = read_play_protection(connection, show_id)
        if version != base:
            raise Refusal('schedule_version_mismatch', 409)
        # A completion during an unresolved request does not erase its original occupancy.
        blocking = protection_conflicts(connection, show_id, windows, observed)
        reason = 'show_closed' if state['closed'] else 'play_overlap' if blocking else None
        if reason is None:
            version += 1
            applied = windows
            connection.execute('UPDATE play_protection SET version = ?, windows = ? WHERE show_id = ?',
                               (version, encode(applied), show_id))
        result = {'proposal': proposal, 'state': 'confirmed' if reason is None else 'conflict',
                  'version': version, 'windows': applied, 'blocking_start_ids': blocking, 'reason': reason}
        connection.execute('INSERT INTO play_decisions VALUES (?, ?, ?, ?)',
                           (show_id, request_id, encode(proposal), encode(result)))
        return result
