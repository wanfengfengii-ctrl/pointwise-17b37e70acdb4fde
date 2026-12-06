import sqlite3

from issue.permits import issue_permit, load_permit
from issue.requests import load_amendment
from issue.revisions import query_amendment, submit_amendment
from issue.schedule import read_confirmed_schedule
from play.deck import read_current_beat
from play.trial import load_trial
from program.show import load_show
from program.storage import Refusal, database, name, number, query_number
from proof.previews import load_preview


_AMENDMENT_STATUS = {'pending': 202, 'conflict': 409, 'confirmed': 200}


def handle_issue(config, data):
    show_id = name(data.get('show_id'))
    with database(config.source_db) as connection:
        preview = load_preview(connection, number(data.get('preview_id'), 1))
    with database(config.issue_db, write=True) as connection:
        permit = issue_permit(connection, show_id, preview, data.get('window'))
    return 201, permit.as_dict()


def handle_amendment(config, adjudicate, data):
    show_id = name(data.get('show_id'))
    request_id = name(data.get('request_id'))
    with database(config.source_db) as connection:
        show = load_show(connection, show_id)
    with database(config.issue_db) as connection:
        known = load_amendment(connection, show_id, request_id) is not None
    if not known:
        # A trial show keeps its protection table fixed from enablement; only settled
        # requests recorded before that may still be replayed or queried.
        with database(config.play_db) as connection:
            if load_trial(connection, show_id) is not None:
                raise Refusal('schedule_locked', 409)
    try:
        observed_beat = read_current_beat(config.play_db, show_id)
    except sqlite3.OperationalError:
        observed_beat = None
    result = submit_amendment(config.issue_db, show, request_id, data.get('windows'), adjudicate, observed_beat)
    return _AMENDMENT_STATUS[result['state']], result


def handle_amendment_query(config, adjudicate, data):
    result = query_amendment(config.issue_db, name(data.get('show_id')), name(data.get('request_id')), adjudicate)
    return _AMENDMENT_STATUS[result['state']], result


def register_issue_routes(routes, config, adjudicate):
    def schedule(data):
        with database(config.issue_db) as connection:
            current = read_confirmed_schedule(connection, name(data.get('show_id')))
        return 200, vars(current)

    def permit(data):
        with database(config.issue_db) as connection:
            current = load_permit(connection, name(data.get('show_id')), query_number(data.get('permit_id')))
        return 200, current.as_dict()

    routes['POST', '/issue'] = lambda data: handle_issue(config, data)
    routes['GET', '/permit'] = permit
    routes['GET', '/schedule'] = schedule
    routes['POST', '/amend'] = lambda data: handle_amendment(config, adjudicate, data)
    routes['GET', '/amend'] = lambda data: handle_amendment_query(config, adjudicate, data)
