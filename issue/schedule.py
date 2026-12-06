import json
from dataclasses import dataclass

from program.storage import Refusal, encode
from proof.windows import BeatWindow, normalize_windows


SCHEMA = '''
CREATE TABLE IF NOT EXISTS schedules (
    show_id TEXT PRIMARY KEY, version INTEGER NOT NULL, windows TEXT NOT NULL
);
'''


@dataclass(frozen=True)
class ProtectionSchedule:
    show_id: str
    version: int
    windows: tuple[BeatWindow, ...]


def initialize_schedule(connection, show, raw):
    windows = normalize_windows(raw, show.total_beats)
    connection.execute('INSERT OR IGNORE INTO schedules VALUES (?, 1, ?)', (show.show_id, encode(windows)))
    return read_confirmed_schedule(connection, show.show_id)


def read_confirmed_schedule(connection, show_id):
    row = connection.execute('SELECT * FROM schedules WHERE show_id = ?', (show_id,)).fetchone()
    if row is None:
        raise Refusal('show_not_found', 404)
    return ProtectionSchedule(show_id, row['version'], tuple(BeatWindow(*pair) for pair in json.loads(row['windows'])))


def publish_schedule(connection, show_id, base_version, windows):
    changed = connection.execute(
        'UPDATE schedules SET version = version + 1, windows = ? WHERE show_id = ? AND version = ?',
        (encode(windows), show_id, base_version),
    ).rowcount
    if changed != 1:
        raise Refusal('schedule_version_mismatch', 409)
    return read_confirmed_schedule(connection, show_id)
