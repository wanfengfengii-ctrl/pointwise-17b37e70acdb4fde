import json
from dataclasses import dataclass

from archive.manifest import ListeningEntry
from program.storage import Refusal, encode


SCHEMA = '''
CREATE TABLE IF NOT EXISTS editions (
    edition_id INTEGER PRIMARY KEY, show_id TEXT NOT NULL UNIQUE, entries TEXT NOT NULL
);
'''


@dataclass(frozen=True)
class Edition:
    edition_id: int
    show_id: str
    entries: tuple[ListeningEntry, ...]


def _edition(row):
    if row is None:
        return None
    entries = tuple(ListeningEntry(**entry) for entry in json.loads(row['entries']))
    return Edition(row['edition_id'], row['show_id'], entries)


def save_edition(connection, show_id, entries):
    connection.execute('INSERT OR IGNORE INTO editions (show_id, entries) VALUES (?, ?)',
                       (show_id, encode([vars(entry) for entry in entries])))
    return load_show_edition(connection, show_id)


def load_edition(connection, edition_id):
    edition = _edition(connection.execute('SELECT * FROM editions WHERE edition_id = ?', (edition_id,)).fetchone())
    if edition is None:
        raise Refusal('edition_not_found', 404)
    return edition


def load_show_edition(connection, show_id):
    return _edition(connection.execute('SELECT * FROM editions WHERE show_id = ?', (show_id,)).fetchone())
