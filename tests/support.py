import json
import unittest
from contextlib import ExitStack
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit

from program.runtime import RuntimeConfig, http_json, initialize_runtime, make_play_authority, make_public_server, running, server_url


OLD = [[0, 4], [9, 12]]
REVISED = [[0, 4], [6, 7], [9, 12]]


class Relay:
    def __init__(self, upstream):
        target = urlsplit(upstream)
        relay = self
        self.mode = 'online'

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, format, *args):
                pass

            def do_POST(self):
                length = int(self.headers.get('Content-Length', '0'))
                body = self.rfile.read(length)
                mode = relay.mode
                if mode == 'down':
                    self.close_connection = True
                    return
                connection = HTTPConnection(target.hostname, target.port, timeout=2.5)
                try:
                    connection.request('POST', self.path, body, {'Content-Type': 'application/json'})
                    response = connection.getresponse()
                    output = response.read()
                    if mode == 'drop':
                        self.close_connection = True
                        return
                    self.send_response(response.status)
                    self.send_header('Content-Type', 'application/json')
                    self.send_header('Content-Length', str(len(output)))
                    self.end_headers()
                    self.wfile.write(output)
                finally:
                    connection.close()

        self.server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        self.url = server_url(self.server)


class BroadcastCase(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(TemporaryDirectory(prefix='liuqiao-test-'))
        self.config = RuntimeConfig(Path(directory))
        self.services = ExitStack()
        self.addCleanup(self.services.close)
        self.start()

    def start(self):
        self.show_id = initialize_runtime(self.config).show_id
        authority = self.services.enter_context(running(make_play_authority(self.config)))
        self.link = Relay(server_url(authority))
        self.services.enter_context(running(self.link.server))
        public = self.services.enter_context(running(make_public_server(self.config, self.link.url)))
        self.base = server_url(public)

    def reopen(self):
        self.services.close()
        self.start()

    def call(self, method, path, expected=200, **data):
        status, result = http_json(self.base, method, path, dict(data, show_id=self.show_id))
        self.assertEqual(expected, status, result)
        return result

    def preview(self, asset='D', **data):
        return self.call('POST', '/preview', 201, asset_id=asset, **data)

    def permit(self, asset, window):
        proof = self.preview(asset)
        return self.call('POST', '/issue', 201, preview_id=proof['preview_id'], window=window)['permit_id']

    def advance(self, beat):
        return self.call('POST', '/advance', beat=beat)

    def air(self, permit, expected=200):
        return self.call('POST', '/air', expected, permit_id=permit)

    def status(self, permit):
        return self.call('GET', '/status', permit_id=permit)

    def amend(self, expected=200, request='R', windows=REVISED):
        return self.call('POST', '/amend', expected, request_id=request, windows=windows)

    def formal(self):
        return self.call('GET', '/schedule')

    def archived_assets(self, edition):
        saved = self.call('GET', '/archive', edition_id=edition['edition_id'])
        return [entry['source']['asset_id'] for entry in saved['entries']]


def emit_scenario(case_id, inputs, expected, actual, downstream_expected, downstream_actual, code_paths, oracle):
    print('POINTWISE_SCENARIO ' + json.dumps({
        'case_id': case_id, 'input': inputs, 'expected': expected, 'actual': actual,
        'downstream_expected': downstream_expected, 'downstream_actual': downstream_actual,
        'code_paths': code_paths, 'oracle': oracle,
    }, ensure_ascii=False, sort_keys=True))
