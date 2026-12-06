from dataclasses import dataclass

from program.revisions import ProgramRevision, load_program_revision
from program.storage import Refusal, name


SCHEMA = '''
CREATE TABLE IF NOT EXISTS shows (
    show_id TEXT PRIMARY KEY, program_id TEXT NOT NULL, revision TEXT NOT NULL,
    FOREIGN KEY (program_id, revision) REFERENCES programs (program_id, revision)
);
'''


@dataclass(frozen=True)
class Show:
    show_id: str
    program: ProgramRevision

    @property
    def total_beats(self):
        return self.program.total_beats


def bind_show(connection, show_id, program_id, revision):
    name(show_id)
    program = load_program_revision(connection, program_id, revision)
    connection.execute('INSERT OR IGNORE INTO shows VALUES (?, ?, ?)', (show_id, program_id, revision))
    show = load_show(connection, show_id)
    if show.program != program:
        raise Refusal('show_binding_mismatch', 409)
    return show


def load_show(connection, show_id):
    row = connection.execute('SELECT * FROM shows WHERE show_id = ?', (name(show_id),)).fetchone()
    if row is None:
        raise Refusal('show_not_found', 404)
    return Show(show_id, load_program_revision(connection, row['program_id'], row['revision']))
