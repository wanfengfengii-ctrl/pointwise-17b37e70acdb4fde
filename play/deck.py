from issue.permits import load_permit
from issue.schedule import read_confirmed_schedule
from play.eligibility import can_start_permit, compatible, read_play_protection
from play.queue import due_deliveries, enqueue_delivery, remove_delivery
from play.receipts import (has_active, load_receipt, receipt_dict, record_completion, write_start_receipt)
from play.trial import advance_trial, air_trial, load_trial
from program.clock import beats_to_advance, validate_beat
from program.storage import Refusal, database, encode


SCHEMA = '''
CREATE TABLE IF NOT EXISTS play_state (
    show_id TEXT PRIMARY KEY, total_beats INTEGER NOT NULL, beat INTEGER NOT NULL, closed INTEGER NOT NULL,
    initial_beat INTEGER
);
'''


def initialize_playout(connection, show, initial_beat, schedule):
    validate_beat(initial_beat, show.total_beats)
    connection.execute('INSERT OR IGNORE INTO play_state VALUES (?, ?, ?, 0, ?)',
                       (show.show_id, show.total_beats, initial_beat, initial_beat))
    connection.execute('INSERT OR IGNORE INTO play_protection VALUES (?, ?, ?)',
                       (show.show_id, schedule.version, encode(schedule.windows)))


def _state(connection, show_id):
    row = connection.execute('SELECT * FROM play_state WHERE show_id = ?', (show_id,)).fetchone()
    if row is None:
        raise Refusal('show_not_found', 404)
    return row


def read_current_beat(path, show_id):
    with database(path) as connection:
        return _state(connection, show_id)['beat']


def _basis(play, issue, show_id):
    confirmed = read_confirmed_schedule(issue, show_id).windows
    _, applied = read_play_protection(play, show_id)
    return confirmed, applied


def _start_at(play, issue, permit, beat):
    confirmed, applied = _basis(play, issue, permit.show_id)
    busy = has_active(play, permit.show_id)
    if not can_start_permit(permit, beat, confirmed, applied, busy=busy):
        return None
    return write_start_receipt(play, permit, beat)


def submit_playout(play_path, issue_path, show_id, permit_id):
    with database(play_path, write=True) as play:
        state = _state(play, show_id)
        trial = load_trial(play, show_id)
        if trial is not None:
            return air_trial(play, issue_path, show_id, permit_id, trial)
        receipt, _ = load_receipt(play, show_id, permit_id)
        if receipt is not None:
            return {'state': 'started', 'receipt': receipt_dict(receipt)}
        beat = state['beat']
        if state['closed']:
            raise Refusal('unplayable', 409)
        with database(issue_path) as issue:
            try:
                permit = load_permit(issue, show_id, permit_id)
            except Refusal as error:
                if error.code != 'permit_not_found':
                    raise
                raise Refusal('unplayable', 409) from None
            if beat < permit.window.start:
                if not compatible(permit, *_basis(play, issue, show_id)):
                    raise Refusal('unplayable', 409)
                enqueue_delivery(play, permit)
                return {'state': 'queued', 'permit_id': permit_id, 'start': permit.window.start}
            receipt = _start_at(play, issue, permit, beat)
            if receipt is None:
                raise Refusal('unplayable', 409)
            return {'state': 'started', 'receipt': receipt_dict(receipt)}


def advance_playout(play_path, issue_path, show_id, target):
    with database(play_path, write=True) as play:
        state = _state(play, show_id)
        trial = load_trial(play, show_id)
        if trial is not None:
            return advance_trial(play, issue_path, show_id, target, trial)
        if state['closed']:
            raise Refusal('show_closed', 409)
        events = []
        for beat in beats_to_advance(state['beat'], target, state['total_beats']):
            for receipt in record_completion(play, show_id, beat):
                events.append({'beat': beat, 'state': 'completed', 'receipt': receipt_dict(receipt)})
            deliveries = due_deliveries(play, show_id, beat)
            if deliveries:
                with database(issue_path) as issue:
                    for delivery in deliveries:
                        permit = load_permit(issue, show_id, delivery.permit_id)
                        receipt = _start_at(play, issue, permit, beat)
                        if receipt is None:
                            events.append({'beat': beat, 'state': 'unplayable', 'permit_id': permit.permit_id})
                        else:
                            events.append({'beat': beat, 'state': 'started', 'receipt': receipt_dict(receipt)})
                        remove_delivery(play, delivery)
        play.execute('UPDATE play_state SET beat = ? WHERE show_id = ?', (target, show_id))
        return {'beat': target, 'events': events}
