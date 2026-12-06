from dataclasses import dataclass

from program.storage import Refusal, database
from proof.windows import BeatWindow, overlaps


SCHEMA = '''
CREATE TABLE IF NOT EXISTS receipts (
    start_id INTEGER PRIMARY KEY, show_id TEXT NOT NULL, permit_id INTEGER NOT NULL,
    asset_id TEXT NOT NULL, asset_revision TEXT NOT NULL, actual_start INTEGER NOT NULL,
    end INTEGER NOT NULL, completed_at INTEGER, UNIQUE (show_id, permit_id)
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

    @property
    def window(self):
        return BeatWindow(self.actual_start, self.end)


@dataclass(frozen=True)
class PerformanceSnapshot:
    beat: int
    closed: bool
    active: tuple[PlayReceipt, ...]
    completed: tuple[PlayReceipt, ...]


def _receipt(row):
    return PlayReceipt(row['start_id'], row['show_id'], row['permit_id'], row['asset_id'],
                       row['asset_revision'], row['actual_start'], row['end'])


def write_start_receipt(connection, permit, beat):
    cursor = connection.execute(
        'INSERT INTO receipts (show_id, permit_id, asset_id, asset_revision, actual_start, end) '
        'VALUES (?, ?, ?, ?, ?, ?)',
        (permit.show_id, permit.permit_id, permit.asset_id, permit.asset_revision, beat, permit.window.end),
    )
    return PlayReceipt(cursor.lastrowid, permit.show_id, permit.permit_id, permit.asset_id, permit.asset_revision,
                       beat, permit.window.end)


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
        active, completed = [], []
        for row in connection.execute('SELECT * FROM receipts WHERE show_id = ? ORDER BY start_id', (show_id,)):
            entries = active if row['completed_at'] is None else completed
            entries.append(_receipt(row))
        if seal and not active and not state['closed']:
            connection.execute('UPDATE play_state SET closed = 1 WHERE show_id = ?', (show_id,))
        return PerformanceSnapshot(state['beat'], bool(state['closed'] or (seal and not active)),
                                   tuple(active), tuple(completed))
