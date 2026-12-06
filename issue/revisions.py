from http.client import HTTPException

from issue.requests import AmendmentRequest, load_amendment, record_decision, record_pending
from issue.schedule import publish_schedule, read_confirmed_schedule
from program.storage import Refusal, database
from proof.windows import normalize_windows


def _result(request, schedule, state, *, blocking=(), reason=None):
    return {
        'show_id': request.show_id, 'request_id': request.request_id, 'requested': request.requested,
        'state': state, 'version': schedule.version, 'windows': [list(window) for window in schedule.windows],
        'blocking_start_ids': list(blocking), 'reason': reason,
    }


def _resolve(path, request, adjudicate):
    if request.result is not None:
        return request.result
    try:
        status, reply = adjudicate(request.proposal())
    except (OSError, HTTPException, ValueError):
        status, reply = 503, None
    with database(path, write=True) as connection:
        current = load_amendment(connection, request.show_id, request.request_id)
        if current.result is not None:
            return current.result
        schedule = read_confirmed_schedule(connection, request.show_id)
        if (status != 200 or not isinstance(reply, dict) or reply.get('proposal') != request.proposal() or
                reply.get('state') not in ('confirmed', 'conflict')):
            return _result(request, schedule, 'pending')
        state = reply['state']
        if state == 'confirmed':
            if reply.get('version') != request.base_version + 1:
                return _result(request, schedule, 'pending')
            schedule = publish_schedule(connection, request.show_id, request.base_version, reply['windows'])
        elif reply.get('version') != request.base_version:
            return _result(request, schedule, 'pending')
        response = _result(request, schedule, state, blocking=reply['blocking_start_ids'], reason=reply['reason'])
        record_decision(connection, request, response)
        return response


def submit_amendment(path, show, request_id, windows, adjudicate, observed_beat):
    normalize_windows(windows, show.total_beats)
    requested = [list(pair) for pair in windows]
    with database(path, write=True) as connection:
        request = load_amendment(connection, show.show_id, request_id)
        if request is not None:
            if request.requested != requested:
                raise Refusal('request_mismatch', 409)
        else:
            if connection.execute('SELECT 1 FROM amendments WHERE show_id = ? AND result IS NULL',
                                  (show.show_id,)).fetchone() is not None:
                raise Refusal('amendment_in_progress', 409)
            schedule = read_confirmed_schedule(connection, show.show_id)
            request = AmendmentRequest(show.show_id, request_id, requested, schedule.version, observed_beat)
            record_pending(connection, request)
    return _resolve(path, request, adjudicate)


def query_amendment(path, show_id, request_id, adjudicate):
    with database(path) as connection:
        request = load_amendment(connection, show_id, request_id)
    if request is None:
        raise Refusal('amendment_not_found', 404)
    return _resolve(path, request, adjudicate)
