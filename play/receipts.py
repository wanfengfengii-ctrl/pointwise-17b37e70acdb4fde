from dataclasses import dataclass

from program.storage import Refusal, database
from proof.windows import BeatWindow, overlaps


SCHEMA = '''
CREATE TABLE IF NOT EXISTS receipts (
    start_id INTEGER PRIMARY KEY, show_id TEXT NOT NULL, permit_id INTEGER NOT NULL,
    asset_id TEXT NOT NULL, asset_revision TEXT NOT NULL, actual_start INTEGER NOT NULL,
    end INTEGER NOT NULL, completed_at INTEGER, program_beat INTEGER,
    UNIQUE (show_id, permit_id)
);
CREATE INDEX IF NOT EXISTS receipts_by_show ON receipts (show_id, start_id);
'''


@dataclass(frozen=True)
class PlayReceipt:
    start_id: int
    show_id: str
    permit_id: int
    asset_id: str
    asset_revision: str
    actual_start: int
    end: int
    program_beat: int | None = None

    @property
    def window(self):
        return BeatWindow(self.actual_start, self.end)


@dataclass(frozen=True)
class PerformanceSnapshot:
    beat: int
    closed: bool
    active: tuple[PlayReceipt, ...]
    completed: tuple[PlayReceipt, ...]


def receipt_dict(receipt):
    result = {'start_id': receipt.start_id, 'show_id': receipt.show_id, 'permit_id': receipt.permit_id,
              'asset_id': receipt.asset_id, 'asset_revision': receipt.asset_revision,
              'actual_start': receipt.actual_start, 'end': receipt.end}
    if receipt.program_beat is not None:
        result['program_beat'] = receipt.program_beat
    return result


def snapshot_dict(snapshot):
    return {'beat': snapshot.beat, 'closed': snapshot.closed,
            'active': [receipt_dict(receipt) for receipt in snapshot.active],
            'completed': [receipt_dict(receipt) for receipt in snapshot.completed]}


def _receipt(row):
    return PlayReceipt(row['start_id'], row['show_id'], row['permit_id'], row['asset_id'],
                       row['asset_revision'], row['actual_start'], row['end'], row['program_beat'])


def write_start_receipt(connection, permit, beat, *, program_beat=None, end=None):
    actual_end = permit.window.end if end is None else end
    cursor = connection.execute(
        'INSERT INTO receipts (show_id, permit_id, asset_id, asset_revision, actual_start, end, program_beat) '
        'VALUES (?, ?, ?, ?, ?, ?, ?)',
        (permit.show_id, permit.permit_id, permit.asset_id, permit.asset_revision, beat, actual_end, program_beat),
    )
    return PlayReceipt(cursor.lastrowid, permit.show_id, permit.permit_id, permit.asset_id,
                       permit.asset_revision, beat, actual_end, program_beat)


def load_receipt(connection, show_id, permit_id):
    row = connection.execute('SELECT * FROM receipts WHERE show_id = ? AND permit_id = ?',
                             (show_id, permit_id)).fetchone()
    if row is None:
        return None, None
    return _receipt(row), row['completed_at']


def record_completion(connection, show_id, beat):
    rows = connection.execute(
        'UPDATE receipts SET completed_at = end WHERE show_id = ? AND end <= ? AND completed_at IS NULL '
        'RETURNING *', (show_id, beat),
    )
    return tuple(sorted(map(_receipt, rows), key=lambda item: item.start_id))


def has_active(connection, show_id):
    return connection.execute('SELECT 1 FROM receipts WHERE show_id = ? AND completed_at IS NULL LIMIT 1',
                              (show_id,)).fetchone() is not None


def receipts_by_state(connection, show_id):
    active, completed = [], []
    for row in connection.execute('SELECT * FROM receipts WHERE show_id = ? ORDER BY start_id', (show_id,)):
        (active if row['completed_at'] is None else completed).append(_receipt(row))
    return tuple(active), tuple(completed)


def protection_conflicts(connection, show_id, windows, observed_beat):
    rows = connection.execute('SELECT * FROM receipts WHERE show_id = ? AND end > ? ORDER BY start_id',
                              (show_id, -1 if observed_beat is None else observed_beat))
    return [receipt.start_id for receipt in map(_receipt, rows)
            if any(overlaps(receipt.window, window) for window in windows)]


def read_performance(path, show_id, *, seal=False):
    with database(path, write=seal) as connection:
        state = connection.execute('SELECT beat, closed FROM play_state WHERE show_id = ?', (show_id,)).fetchone()
        if state is None:
            raise Refusal('show_not_found', 404)
        active, completed = receipts_by_state(connection, show_id)
        if seal and not active and not state['closed']:
            connection.execute('UPDATE play_state SET closed = 1 WHERE show_id = ?', (show_id,))
        return PerformanceSnapshot(state['beat'], bool(state['closed'] or (seal and not active)),
                                   active, completed)
