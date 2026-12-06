import json
from dataclasses import dataclass

from program.storage import encode


SCHEMA = '''
CREATE TABLE IF NOT EXISTS amendments (
    show_id TEXT, request_id TEXT, requested TEXT NOT NULL, base_version INTEGER NOT NULL,
    observed_beat INTEGER, result TEXT, PRIMARY KEY (show_id, request_id)
);
CREATE UNIQUE INDEX IF NOT EXISTS one_pending_amendment ON amendments(show_id) WHERE result IS NULL;
'''


@dataclass(frozen=True)
class AmendmentRequest:
    show_id: str
    request_id: str
    requested: list[list[int]]
    base_version: int
    observed_beat: int | None
    result: dict | None = None

    def proposal(self):
        return {key: value for key, value in vars(self).items() if key != 'result'}


def load_amendment(connection, show_id, request_id):
    row = connection.execute('SELECT * FROM amendments WHERE show_id = ? AND request_id = ?',
                             (show_id, request_id)).fetchone()
    if row is None:
        return None
    return AmendmentRequest(show_id, request_id, json.loads(row['requested']), row['base_version'],
                            row['observed_beat'], json.loads(row['result']) if row['result'] is not None else None)


def record_pending(connection, request):
    connection.execute('INSERT INTO amendments VALUES (?, ?, ?, ?, ?, NULL)',
                       (request.show_id, request.request_id, encode(request.requested), request.base_version,
                        request.observed_beat))


def record_decision(connection, request, result):
    connection.execute('UPDATE amendments SET result = ? WHERE show_id = ? AND request_id = ? AND result IS NULL',
                       (encode(result), request.show_id, request.request_id))
