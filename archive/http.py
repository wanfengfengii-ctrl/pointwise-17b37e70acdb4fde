from archive.close import close_show
from archive.editions import edition_dict
from archive.lookup import lookup_archive
from program.storage import name, query_number


def handle_close(config, data):
    edition = close_show(config.archive_db, config.play_db, name(data.get('show_id')))
    return 200, edition_dict(edition)


def handle_archive(config, data):
    edition_id = query_number(data.get('edition_id'))
    return 200, lookup_archive(config.archive_db, config.source_db, edition_id)


def register_archive_routes(routes, config):
    routes['POST', '/close'] = lambda data: handle_close(config, data)
    routes['GET', '/archive'] = lambda data: handle_archive(config, data)
