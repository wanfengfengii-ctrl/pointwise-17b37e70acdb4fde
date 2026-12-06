from dataclasses import asdict

from play.deck import advance_playout, submit_playout
from play.receipts import load_receipt, read_performance
from program.storage import database, name, number, query_number


def handle_air(config, data):
    result = submit_playout(config.play_db, config.issue_db, name(data.get('show_id')), number(data.get('permit_id'), 1))
    return (202 if result['state'] == 'queued' else 200), result


def handle_status(config, data):
    show_id = name(data.get('show_id'))
    permit_id = query_number(data.get('permit_id'))
    with database(config.play_db) as connection:
        receipt, completed_at = load_receipt(connection, show_id, permit_id)
    if receipt is None:
        return 200, {'state': 'not_started'}
    state = 'started' if completed_at is None else 'completed'
    return 200, {'state': state, 'receipt': vars(receipt), 'completed_at': completed_at}


def register_play_routes(routes, config):
    def advance(data):
        return 200, advance_playout(config.play_db, config.issue_db, name(data.get('show_id')), data.get('beat'))

    def performance(data):
        return 200, asdict(read_performance(config.play_db, name(data.get('show_id'))))

    routes['POST', '/air'] = lambda data: handle_air(config, data)
    routes['GET', '/status'] = lambda data: handle_status(config, data)
    routes['POST', '/advance'] = advance
    routes['GET', '/performance'] = performance
