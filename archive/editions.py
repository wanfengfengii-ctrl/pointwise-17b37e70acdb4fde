import json
from dataclasses import dataclass

from archive.manifest import ListeningEntry, entry_dict
from program.storage import Refusal, encode


SCHEMA = '''
CREATE TABLE IF NOT EXISTS editions (
    edition_id INTEGER PRIMARY KEY, show_id TEXT NOT NULL UNIQUE, entries TEXT NOT NULL,
    timeline TEXT, skipped TEXT
);
'''


@dataclass(frozen=True)
class Edition:
    edition_id: int
    show_id: str
    entries: tuple[ListeningEntry, ...]
    timeline: tuple | None = None
    skipped: tuple | None = None


def _edition(row):
    if row is None:
        return None
    data = dict(row)
    entries = tuple(ListeningEntry(**entry) for entry in json.loads(data['entries']))
    timeline = data.get('timeline')
    skipped = data.get('skipped')
    return Edition(data['edition_id'], data['show_id'], entries,
                   None if timeline is None else tuple(json.loads(timeline)),
                   None if skipped is None else tuple(json.loads(skipped)))


def save_edition(connection, show_id, entries, *, timeline=None, skipped=None):
    connection.execute(
        'INSERT OR IGNORE INTO editions (show_id, entries, timeline, skipped) VALUES (?, ?, ?, ?)',
        (show_id, encode([entry_dict(entry) for entry in entries]),
         None if timeline is None else encode(list(timeline)),
         None if skipped is None else encode(list(skipped))))
    return load_show_edition(connection, show_id)


def edition_dict(edition):
    result = {'edition_id': edition.edition_id, 'show_id': edition.show_id,
              'entries': [entry_dict(entry) for entry in edition.entries]}
    if edition.timeline is not None:
        result['timeline'] = list(edition.timeline)
    if edition.skipped is not None:
        result['skipped'] = list(edition.skipped)
    return result


def load_edition(connection, edition_id):
    edition = _edition(connection.execute('SELECT * FROM editions WHERE edition_id = ?', (edition_id,)).fetchone())
    if edition is None:
        raise Refusal('edition_not_found', 404)
    return edition


def load_show_edition(connection, show_id):
    return _edition(connection.execute('SELECT * FROM editions WHERE show_id = ?', (show_id,)).fetchone())
