import argparse
import json
import sqlite3
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlencode, urlsplit
from urllib.request import Request, urlopen

from archive import editions
from archive.http import register_archive_routes
from issue import permits, requests, schedule
from issue.http import register_issue_routes
from play import deck, eligibility, queue, receipts, trial
from play.http import register_play_routes
from program import assets, revisions, show
from program.fixture import load_shift_fixture, seed_program_sources
from program.storage import Refusal, database, encode, name
from proof import previews
from proof.http import register_preview_routes


SAMPLES = Path(__file__).resolve().parent.parent / 'samples'


@dataclass(frozen=True)
class RuntimeConfig:
    state_dir: Path
    sample_dir: Path = SAMPLES

    @property
    def source_db(self):
        return self.state_dir / 'program.sqlite3'

    @property
    def issue_db(self):
        return self.state_dir / 'issue.sqlite3'

    @property
    def play_db(self):
        return self.state_dir / 'play.sqlite3'

    @property
    def archive_db(self):
        return self.state_dir / 'archive.sqlite3'


def _prepare(path, *schemata):
    with database(path, create=True, write=True) as connection:
        for schema in schemata:
            for statement in schema.split(';'):
                if statement.strip():
                    connection.execute(statement)


def _ensure_columns(path, tables):
    with database(path, create=True, write=True) as connection:
        for table, columns in tables.items():
            existing = {row['name'] for row in connection.execute(f'PRAGMA table_info({table})')}
            for column, definition in columns.items():
                if column not in existing:
                    connection.execute(f'ALTER TABLE {table} ADD COLUMN {column} {definition}')


def initialize_runtime(config):
    fixture = load_shift_fixture(config.sample_dir)
    config.state_dir.mkdir(parents=True, exist_ok=True)
    _prepare(config.source_db, assets.SCHEMA, revisions.SCHEMA, show.SCHEMA, previews.SCHEMA)
    _prepare(config.issue_db, schedule.SCHEMA, permits.SCHEMA, requests.SCHEMA)
    _prepare(config.play_db, deck.SCHEMA, queue.SCHEMA, receipts.SCHEMA, eligibility.SCHEMA, trial.SCHEMA)
    _prepare(config.archive_db, editions.SCHEMA)
    _ensure_columns(config.play_db, {'play_state': {'initial_beat': 'INTEGER'},
                                     'receipts': {'program_beat': 'INTEGER'}})
    _ensure_columns(config.archive_db, {'editions': {'timeline': 'TEXT', 'skipped': 'TEXT'}})
    with database(config.source_db, write=True) as connection:
        bound = seed_program_sources(connection, fixture)
    with database(config.issue_db, write=True) as connection:
        initial = schedule.initialize_schedule(connection, bound, fixture.windows)
    with database(config.play_db, write=True) as connection:
        deck.initialize_playout(connection, bound, fixture.initial_beat, initial)
    return bound


def _handler(routes):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            pass

        def _input(self, parsed):
            if self.command == 'GET':
                query = parse_qs(parsed.query, keep_blank_values=True)
                if any(len(values) != 1 for values in query.values()):
                    raise Refusal('duplicate_query_parameter')
                return {key: values[0] for key, values in query.items()}
            raw_size = self.headers.get('Content-Length', '')
            if not raw_size.isascii() or not raw_size.isdecimal() or len(raw_size) > 8:
                raise Refusal('invalid_content_length')
            size = int(raw_size)
            if size > 2_000_000:
                raise Refusal('request_too_large', 413)
            try:
                data = json.loads(self.rfile.read(size))
            except (ValueError, RecursionError):
                raise Refusal('invalid_json') from None
            if not isinstance(data, dict):
                raise Refusal('invalid_json_object')
            return data

        def _run(self):
            try:
                parsed = urlsplit(self.path)
                handler = routes.get((self.command, parsed.path))
                if handler is None:
                    raise Refusal('route_not_found', 404)
                status, result = handler(self._input(parsed))
            except Refusal as error:
                status, result = error.status, {'error': error.code}
            except sqlite3.OperationalError:
                status, result = 503, {'error': 'store_unavailable'}
            body = encode(result).encode('utf-8')
            try:
                self.send_response(status)
                self.send_header('Content-Type', 'application/json; charset=utf-8')
                self.send_header('Content-Length', str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError):
                return

        do_GET = _run
        do_POST = _run

    return Handler


def http_json(base, method, path, values=None):
    headers = {}
    body = None
    if method == 'GET' and values:
        path += '?' + urlencode(values)
    elif method == 'POST':
        headers['Content-Type'] = 'application/json'
        body = encode(values if values is not None else {}).encode('utf-8')
    request = Request(base + path, data=body, headers=headers, method=method)
    try:
        response = urlopen(request, timeout=3)
    except HTTPError as error:
        response = error
    with response:
        return response.status, json.loads(response.read())


def server_url(server):
    return f'http://127.0.0.1:{server.server_port}'


def make_play_authority(config, port=0):
    routes = {('POST', '/decide'): lambda data: (200, eligibility.decide_amendment(config.play_db, data))}
    return ThreadingHTTPServer(('127.0.0.1', port), _handler(routes))


def _register_sources(routes, config):
    def read_show(data):
        with database(config.source_db) as connection:
            return 200, asdict(show.load_show(connection, name(data.get('show_id'))))

    def register_asset(data):
        with database(config.source_db, write=True) as connection:
            asset = assets.register_asset_revision(connection, assets.asset_from_request(data))
        return 201, asset.as_audio()

    def read_asset(data):
        asset_id = name(data.get('asset_id'))
        with database(config.source_db) as connection:
            if 'revision' in data:
                asset = assets.load_asset_revision(connection, asset_id, name(data['revision']))
            else:
                asset = assets.load_current_asset(connection, asset_id)
        return 200, asset.as_audio()

    routes['GET', '/show'] = read_show
    routes['POST', '/asset'] = register_asset
    routes['GET', '/asset'] = read_asset


def make_public_server(config, authority_url, port=0):
    def adjudicate(data):
        return http_json(authority_url, 'POST', '/decide', data)

    routes = {}
    _register_sources(routes, config)
    register_preview_routes(routes, config)
    register_issue_routes(routes, config, adjudicate)
    register_play_routes(routes, config)
    register_archive_routes(routes, config)
    return ThreadingHTTPServer(('127.0.0.1', port), _handler(routes))


@contextmanager
def running(server):
    worker = Thread(target=server.serve_forever, kwargs={'poll_interval': 0.05}, daemon=True)
    worker.start()
    try:
        yield server
    finally:
        server.shutdown()
        worker.join()
        server.server_close()


def serve(config, port=8000):
    initialize_runtime(config)
    with running(make_play_authority(config)) as authority:
        with make_public_server(config, server_url(authority), port) as public:
            print(server_url(public), flush=True)
            try:
                public.serve_forever()
            except KeyboardInterrupt:
                return


def _demo():
    with TemporaryDirectory(prefix='liuqiao-demo-') as directory:
        config = RuntimeConfig(Path(directory))
        bound = initialize_runtime(config)
        with running(make_play_authority(config)) as authority, running(
            make_public_server(config, server_url(authority))
        ) as public:
            def call(method, path, expected=200, **data):
                status, result = http_json(server_url(public), method, path, dict(data, show_id=bound.show_id))
                if status != expected:
                    raise RuntimeError(f'{method} {path}: {status} {result}')
                return result

            preview = call('POST', '/preview', 201, asset_id='D')
            if preview['candidates'] != [[4, 8], [5, 9]]:
                raise RuntimeError(f"unexpected D candidates: {preview['candidates']}")
            d = call('POST', '/issue', 201, preview_id=preview['preview_id'], window=[4, 8])
            e_preview = call('POST', '/preview', 201, asset_id='E')
            e = call('POST', '/issue', 201, preview_id=e_preview['preview_id'], window=[8, 9])
            for permit in (d, e):
                call('POST', '/air', 202, permit_id=permit['permit_id'])
            call('POST', '/advance', beat=4)
            first = call('GET', '/status', permit_id=d['permit_id'])['receipt']
            amendment = call('POST', '/amend', 409, request_id='protect-tail', windows=[[0, 4], [6, 7], [9, 12]])
            if amendment['state'] != 'conflict' or amendment['blocking_start_ids'] != [first['start_id']]:
                raise RuntimeError(f'unexpected amendment: {amendment}')
            call('POST', '/advance', beat=12)
            closed = call('POST', '/close')
            archive = call('GET', '/archive', edition_id=closed['edition_id'])
            played = [[item['asset_id'], item['actual_start'], item['actual_end'], item['source']['revision']]
                      for item in archive['entries']]
            if played != [['D', 4, 8, 'r1'], ['E', 8, 9, 'r1']]:
                raise RuntimeError(f'unexpected archive: {played}')
            print(encode({'show_id': bound.show_id, 'D_candidates': preview['candidates'],
                          'amendment': amendment, 'edition_id': archive['edition_id'], 'played': played}))


def main():
    parser = argparse.ArgumentParser(description='Liuqiao accessible broadcast service')
    commands = parser.add_subparsers(dest='command', required=True)
    server = commands.add_parser('serve')
    server.add_argument('--state-dir', required=True, type=Path)
    server.add_argument('--port', type=int, default=8000)
    commands.add_parser('demo')
    arguments = parser.parse_args()
    if arguments.command == 'demo':
        _demo()
    else:
        serve(RuntimeConfig(arguments.state_dir), arguments.port)


if __name__ == '__main__':
    main()
