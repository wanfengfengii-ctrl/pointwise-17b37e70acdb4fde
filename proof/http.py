from issue.schedule import read_confirmed_schedule
from program.show import load_show
from program.storage import database, name, query_number
from proof.previews import create_preview, load_preview


def handle_preview(config, data):
    show_id = name(data.get('show_id'))
    with database(config.issue_db) as connection:
        confirmed = read_confirmed_schedule(connection, show_id)
    with database(config.source_db, write=True) as connection:
        show = load_show(connection, show_id)
        preview = create_preview(connection, show, confirmed.version, data.get('windows', confirmed.windows),
                                 data.get('asset_id'), data.get('asset_revision'))
    return 201, preview.as_dict()


def register_preview_routes(routes, config):
    def read(data):
        with database(config.source_db) as connection:
            preview = load_preview(connection, query_number(data.get('preview_id')))
        return 200, preview.as_dict()

    routes['POST', '/preview'] = lambda data: handle_preview(config, data)
    routes['GET', '/preview'] = read
