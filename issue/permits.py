from dataclasses import dataclass

from issue.schedule import read_confirmed_schedule
from program.storage import Refusal, number
from proof.windows import BeatWindow


SCHEMA = '''
CREATE TABLE IF NOT EXISTS permits (
    permit_id INTEGER PRIMARY KEY, show_id TEXT NOT NULL, preview_id INTEGER NOT NULL,
    schedule_version INTEGER NOT NULL, asset_id TEXT NOT NULL, asset_revision TEXT NOT NULL,
    start INTEGER NOT NULL, end INTEGER NOT NULL
);
'''


@dataclass(frozen=True)
class Permit:
    permit_id: int
    show_id: str
    preview_id: int
    schedule_version: int
    asset_id: str
    asset_revision: str
    window: BeatWindow

    def as_dict(self):
        return vars(self).copy()


def issue_permit(connection, show_id, preview, raw_window):
    schedule = read_confirmed_schedule(connection, show_id)
    if (preview.show_id != show_id or preview.schedule_version != schedule.version or
            preview.protection != schedule.windows):
        raise Refusal('stale_preview', 409)
    if not isinstance(raw_window, (tuple, list)) or len(raw_window) != 2:
        raise Refusal('invalid_candidate')
    window = BeatWindow(*map(number, raw_window))
    if window not in preview.candidates:
        raise Refusal('invalid_candidate')
    cursor = connection.execute(
        'INSERT INTO permits (show_id, preview_id, schedule_version, asset_id, asset_revision, start, end) '
        'VALUES (?, ?, ?, ?, ?, ?, ?)',
        (show_id, preview.preview_id, schedule.version, preview.asset_id, preview.asset_revision, *window),
    )
    return Permit(cursor.lastrowid, show_id, preview.preview_id, schedule.version, preview.asset_id,
                  preview.asset_revision, window)


def load_permit(connection, show_id, permit_id):
    row = connection.execute('SELECT * FROM permits WHERE show_id = ? AND permit_id = ?', (show_id, permit_id)).fetchone()
    if row is None:
        raise Refusal('permit_not_found', 404)
    values = dict(row)
    window = BeatWindow(values.pop('start'), values.pop('end'))
    return Permit(**values, window=window)
