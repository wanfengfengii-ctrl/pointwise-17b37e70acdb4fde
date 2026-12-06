import json
from dataclasses import dataclass

from program.assets import load_asset_revision
from program.storage import Refusal, encode, name, number


SCHEMA = '''
CREATE TABLE IF NOT EXISTS programs (
    program_id TEXT, revision TEXT, beat_ms INTEGER NOT NULL, total_beats INTEGER NOT NULL,
    originals TEXT NOT NULL, PRIMARY KEY (program_id, revision)
);
'''


@dataclass(frozen=True)
class ProgramRevision:
    program_id: str
    revision: str
    beat_ms: int
    total_beats: int
    originals: tuple[tuple[str, str], ...]


def register_program_revision(connection, program):
    name(program.program_id)
    name(program.revision)
    number(program.beat_ms, 1)
    number(program.total_beats, 1)
    if not program.originals:
        raise Refusal('missing_originals')
    for asset_id, revision in program.originals:
        if load_asset_revision(connection, name(asset_id), name(revision)).kind != 'original':
            raise Refusal('invalid_original')
    connection.execute(
        'INSERT OR IGNORE INTO programs VALUES (?, ?, ?, ?, ?)',
        (program.program_id, program.revision, program.beat_ms, program.total_beats, encode(program.originals)),
    )
    if load_program_revision(connection, program.program_id, program.revision) != program:
        raise Refusal('program_revision_mismatch', 409)
    return program


def load_program_revision(connection, program_id, revision):
    row = connection.execute(
        'SELECT * FROM programs WHERE program_id = ? AND revision = ?', (program_id, revision),
    ).fetchone()
    if row is None:
        raise Refusal('program_not_found', 404)
    return ProgramRevision(row['program_id'], row['revision'], row['beat_ms'], row['total_beats'],
                           tuple(map(tuple, json.loads(row['originals']))))
