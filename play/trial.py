import json
from dataclasses import dataclass

from issue.permits import load_permit
from issue.schedule import read_confirmed_schedule
from play.queue import enqueue_delivery
from play.receipts import (load_receipt, receipt_dict, receipts_by_state, record_completion,
                           write_start_receipt)
from program.clock import validate_beat
from program.storage import Refusal, database, encode, name, number
from proof.windows import BeatWindow, overlaps


SCHEMA = '''
CREATE TABLE IF NOT EXISTS trial_shows (
    show_id TEXT PRIMARY KEY, permit_id INTEGER NOT NULL, insertion_start INTEGER NOT NULL,
    sync_beat INTEGER NOT NULL, skip_beats TEXT NOT NULL, protection TEXT NOT NULL,
    next_output INTEGER NOT NULL, next_program INTEGER NOT NULL, skipped TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS trial_timeline (
    show_id TEXT NOT NULL, output_beat INTEGER NOT NULL, program_beat INTEGER,
    kind TEXT NOT NULL, permit_id INTEGER, PRIMARY KEY (show_id, output_beat)
);
'''


@dataclass(frozen=True)
class Trial:
    show_id: str
    permit_id: int
    insertion_start: int
    sync_beat: int
    skip_beats: tuple
    protection: tuple
    next_output: int
    next_program: int
    skipped: tuple

    def setting(self):
        return {'show_id': self.show_id, 'permit_id': self.permit_id, 'sync_beat': self.sync_beat,
                'skip_beats': list(self.skip_beats)}


def load_trial(connection, show_id):
    row = connection.execute('SELECT * FROM trial_shows WHERE show_id = ?', (show_id,)).fetchone()
    if row is None:
        return None
    return Trial(row['show_id'], row['permit_id'], row['insertion_start'], row['sync_beat'],
                 tuple(json.loads(row['skip_beats'])),
                 tuple(BeatWindow(*pair) for pair in json.loads(row['protection'])),
                 row['next_output'], row['next_program'], tuple(json.loads(row['skipped'])))


def _play_state(connection, show_id):
    row = connection.execute('SELECT * FROM play_state WHERE show_id = ?', (show_id,)).fetchone()
    if row is None:
        raise Refusal('show_not_found', 404)
    return row


def _parse_skip_beats(raw):
    if not isinstance(raw, (list, tuple)) or not raw:
        raise Refusal('invalid_skip_beats')
    beats = [number(item) for item in raw]
    if len(set(beats)) != len(beats):
        raise Refusal('duplicate_skip_beat')
    return beats


def register_delay(play_path, issue_path, data):
    show_id = name(data.get('show_id'))
    permit_id = number(data.get('permit_id'), 1)
    sync_beat = number(data.get('sync_beat'))
    skips = _parse_skip_beats(data.get('skip_beats'))
    with database(play_path, write=True) as play:
        state = _play_state(play, show_id)
        with database(issue_path) as issue:
            permit = load_permit(issue, show_id, permit_id)
            existing = load_trial(play, show_id)
            if existing is not None:
                if (existing.permit_id == permit_id and existing.sync_beat == sync_beat
                        and set(existing.skip_beats) == set(skips)):
                    return existing.setting()
                raise Refusal('delay_mismatch', 409)
            start = permit.window.start
            if sync_beat > state['total_beats'] or sync_beat <= start:
                raise Refusal('beat_out_of_range')
            if any(not start < beat < sync_beat for beat in skips):
                raise Refusal('beat_out_of_range')
            if state['closed']:
                raise Refusal('show_closed', 409)
            if (state['beat'] != state['initial_beat'] or
                    play.execute('SELECT 1 FROM receipts WHERE show_id = ? LIMIT 1', (show_id,)).fetchone() or
                    play.execute('SELECT 1 FROM deliveries WHERE show_id = ? LIMIT 1', (show_id,)).fetchone()):
                raise Refusal('show_already_started', 409)
            if issue.execute('SELECT 1 FROM amendments WHERE show_id = ? AND result IS NULL LIMIT 1',
                             (show_id,)).fetchone():
                raise Refusal('amendment_in_progress', 409)
            schedule = read_confirmed_schedule(issue, show_id)
            if permit.window.end - permit.window.start != 1 or start < state['initial_beat']:
                raise Refusal('permit_ineligible', 409)
            if any(overlaps(permit.window, window) for window in schedule.windows):
                raise Refusal('permit_ineligible', 409)
            if any(window.start <= beat < window.end for beat in skips for window in schedule.windows):
                raise Refusal('protection_conflict', 409)
            trial = Trial(show_id, permit_id, start, sync_beat, tuple(sorted(set(skips))), schedule.windows,
                          state['initial_beat'], state['initial_beat'], ())
            play.execute('INSERT INTO trial_shows VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)',
                         (show_id, permit_id, start, sync_beat, encode(list(trial.skip_beats)),
                          encode([list(window) for window in schedule.windows]),
                          state['initial_beat'], state['initial_beat'], '[]'))
            return trial.setting()


def air_trial(play, issue_path, show_id, permit_id, trial):
    receipt, _ = load_receipt(play, show_id, permit_id)
    if receipt is not None:
        return {'state': 'started', 'receipt': receipt_dict(receipt)}
    if _play_state(play, show_id)['closed']:
        raise Refusal('unplayable', 409)
    with database(issue_path) as issue:
        try:
            permit = load_permit(issue, show_id, permit_id)
        except Refusal as error:
            if error.code != 'permit_not_found':
                raise
            raise Refusal('unplayable', 409) from None
    if permit_id == trial.permit_id:
        return {'state': 'queued', 'permit_id': permit_id, 'start': permit.window.start}
    if permit.window.end - permit.window.start != 1:
        raise Refusal('unplayable', 409)
    start = permit.window.start
    rows = play.execute('SELECT permit_id, start FROM deliveries WHERE show_id = ?', (show_id,)).fetchall()
    if any(row['permit_id'] == permit_id for row in rows):
        return {'state': 'queued', 'permit_id': permit_id, 'start': start}
    occupied = {row['start'] for row in rows}
    if (start < trial.next_program or start in occupied or
            any(window.start <= start < window.end for window in trial.protection)):
        raise Refusal('unplayable', 409)
    if not trial.skipped:
        # Accepting must leave one registered quiet beat available for the required skip.
        viable = [beat for beat in trial.skip_beats
                  if beat >= trial.next_program and beat != start and beat not in occupied]
        if not viable:
            raise Refusal('unplayable', 409)
    enqueue_delivery(play, permit)
    return {'state': 'queued', 'permit_id': permit_id, 'start': start}


def _record_output(play, events, show_id, output_beat, program_beat, kind, permit_id):
    play.execute('INSERT INTO trial_timeline VALUES (?, ?, ?, ?, ?)',
                 (show_id, output_beat, program_beat, kind, permit_id))
    events.append({'beat': output_beat, 'state': 'output',
                   'output': {'output_beat': output_beat, 'program_beat': program_beat,
                              'kind': kind, 'permit_id': permit_id}})


def advance_trial(play, issue_path, show_id, target, trial):
    state = _play_state(play, show_id)
    if state['closed']:
        raise Refusal('show_closed', 409)
    total = state['total_beats']
    validate_beat(target, total)
    if target < state['beat']:
        raise Refusal('clock_would_reverse', 409)
    accepted = {row['start']: row['permit_id']
                for row in play.execute('SELECT permit_id, start FROM deliveries WHERE show_id = ?', (show_id,))}
    skip_set = set(trial.skip_beats)
    skipped = list(trial.skipped)
    next_program = trial.next_program
    events = []
    permits = {}
    with database(issue_path) as issue:
        def permit_for(permit_id):
            if permit_id not in permits:
                permits[permit_id] = load_permit(issue, show_id, permit_id)
            return permits[permit_id]

        for beat in range(trial.next_output, target + 1):
            for receipt in record_completion(play, show_id, beat):
                events.append({'beat': beat, 'state': 'completed', 'receipt': receipt_dict(receipt)})
            if beat >= total:
                # The end boundary has no output slot; only a deferred skip can remain here.
                if next_program < total:
                    skipped.append(next_program)
                    events.append({'beat': beat, 'state': 'skipped', 'program_beat': next_program})
                    next_program += 1
                continue
            if beat == trial.insertion_start:
                _record_output(play, events, show_id, beat, None, 'insertion', trial.permit_id)
                receipt = write_start_receipt(play, permit_for(trial.permit_id), beat,
                                              program_beat=trial.insertion_start, end=beat + 1)
                events.append({'beat': beat, 'state': 'started', 'receipt': receipt_dict(receipt)})
                continue
            # The skip is deferred to the last registered quiet beat still available.
            if (next_program in skip_set and next_program not in accepted
                    and not any(candidate > next_program and candidate not in accepted
                                for candidate in skip_set)):
                skipped.append(next_program)
                events.append({'beat': beat, 'state': 'skipped', 'program_beat': next_program})
                next_program += 1
            permit_id = accepted.get(next_program)
            _record_output(play, events, show_id, beat, next_program,
                           'oral' if permit_id is not None else 'program', permit_id)
            if permit_id is not None:
                receipt = write_start_receipt(play, permit_for(permit_id), beat,
                                              program_beat=next_program, end=beat + 1)
                events.append({'beat': beat, 'state': 'started', 'receipt': receipt_dict(receipt)})
                play.execute('DELETE FROM deliveries WHERE show_id = ? AND permit_id = ?',
                             (show_id, permit_id))
            next_program += 1
    play.execute('UPDATE trial_shows SET next_output = ?, next_program = ?, skipped = ? WHERE show_id = ?',
                 (target + 1, next_program, encode(skipped), show_id))
    play.execute('UPDATE play_state SET beat = ? WHERE show_id = ?', (target, show_id))
    return {'beat': target, 'events': events}


def read_timeline(connection, show_id):
    return [{'output_beat': row['output_beat'], 'program_beat': row['program_beat'],
             'kind': row['kind'], 'permit_id': row['permit_id']}
            for row in connection.execute(
                'SELECT output_beat, program_beat, kind, permit_id FROM trial_timeline '
                'WHERE show_id = ? ORDER BY output_beat', (show_id,))]


def read_trial_performance(path, show_id):
    with database(path) as play:
        state = _play_state(play, show_id)
        trial = load_trial(play, show_id)
        active, completed = receipts_by_state(play, show_id)
        return {'beat': state['beat'], 'closed': bool(state['closed']),
                'active': [receipt_dict(receipt) for receipt in active],
                'completed': [receipt_dict(receipt) for receipt in completed],
                'next_program_beat': trial.next_program,
                'timeline': read_timeline(play, show_id),
                'skipped': list(trial.skipped)}
