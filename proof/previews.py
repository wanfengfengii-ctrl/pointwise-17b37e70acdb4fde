import json
from dataclasses import dataclass

from program.assets import load_asset_revision, load_current_asset
from program.storage import Refusal, encode, name
from proof.placement import Placement, candidate_placements
from proof.windows import BeatWindow, free_windows, normalize_windows


SCHEMA = '''
CREATE TABLE IF NOT EXISTS previews (
    preview_id INTEGER PRIMARY KEY, show_id TEXT NOT NULL, program_revision TEXT NOT NULL,
    asset_id TEXT NOT NULL, asset_revision TEXT NOT NULL, schedule_version INTEGER NOT NULL,
    protection TEXT NOT NULL, candidates TEXT NOT NULL
);
'''


@dataclass(frozen=True)
class Preview:
    preview_id: int
    show_id: str
    program_revision: str
    asset_id: str
    asset_revision: str
    schedule_version: int
    protection: tuple[BeatWindow, ...]
    candidates: tuple[Placement, ...]

    def as_dict(self):
        return {**vars(self), 'protection': list(self.protection), 'candidates': list(self.candidates)}


def create_preview(connection, show, schedule_version, windows, asset_id, revision=None):
    name(asset_id)
    protection = normalize_windows(windows, show.total_beats)
    asset = (load_current_asset(connection, asset_id) if revision is None else
             load_asset_revision(connection, asset_id, name(revision)))
    if asset.kind != 'description':
        raise Refusal('not_description')
    candidates = candidate_placements(free_windows(protection, show.total_beats), asset.beats)
    cursor = connection.execute(
        'INSERT INTO previews (show_id, program_revision, asset_id, asset_revision, schedule_version, '
        'protection, candidates) VALUES (?, ?, ?, ?, ?, ?, ?)',
        (show.show_id, show.program.revision, asset.asset_id, asset.revision, schedule_version,
         encode(protection), encode(candidates)),
    )
    return Preview(cursor.lastrowid, show.show_id, show.program.revision, asset.asset_id, asset.revision,
                   schedule_version, protection, candidates)


def load_preview(connection, preview_id):
    row = connection.execute('SELECT * FROM previews WHERE preview_id = ?', (preview_id,)).fetchone()
    if row is None:
        raise Refusal('preview_not_found', 404)
    values = dict(row)
    values['protection'] = tuple(BeatWindow(*pair) for pair in json.loads(row['protection']))
    values['candidates'] = tuple(Placement(*pair) for pair in json.loads(row['candidates']))
    return Preview(**values)
