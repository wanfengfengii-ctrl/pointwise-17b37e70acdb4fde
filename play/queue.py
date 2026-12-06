from dataclasses import dataclass


SCHEMA = '''
CREATE TABLE IF NOT EXISTS deliveries (
    queue_id INTEGER PRIMARY KEY, show_id TEXT NOT NULL, permit_id INTEGER NOT NULL,
    start INTEGER NOT NULL, UNIQUE (show_id, permit_id)
);
'''


@dataclass(frozen=True)
class QueuedDelivery:
    queue_id: int
    show_id: str
    permit_id: int
    start: int


def enqueue_delivery(connection, permit):
    connection.execute('INSERT OR IGNORE INTO deliveries (show_id, permit_id, start) VALUES (?, ?, ?)',
                       (permit.show_id, permit.permit_id, permit.window.start))


def due_deliveries(connection, show_id, beat):
    rows = connection.execute('SELECT * FROM deliveries WHERE show_id = ? AND start <= ? ORDER BY start, queue_id',
                              (show_id, beat))
    return tuple(QueuedDelivery(**dict(row)) for row in rows)


def remove_delivery(connection, delivery):
    connection.execute('DELETE FROM deliveries WHERE queue_id = ?', (delivery.queue_id,))
