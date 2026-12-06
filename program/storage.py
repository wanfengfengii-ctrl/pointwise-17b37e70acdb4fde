import json
import sqlite3
from contextlib import contextmanager
from pathlib import Path


class Refusal(Exception):
    def __init__(self, code, status=400):
        super().__init__(code)
        self.code = code
        self.status = status


def name(value):
    if not isinstance(value, str) or not value.strip():
        raise Refusal('invalid_identifier')
    return value


def number(value, minimum=0):
    if type(value) is not int or not minimum <= value <= 2**63 - 1:
        raise Refusal('invalid_integer')
    return value


def query_number(value):
    if not isinstance(value, str) or len(value) > 19 or not value.isascii() or not value.isdecimal():
        raise Refusal('invalid_integer')
    return number(int(value), 1)


def encode(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False)


@contextmanager
def database(path, *, write=False, create=False):
    uri = Path(path).resolve().as_uri() + ('?mode=rwc' if create else '?mode=rw')
    connection = sqlite3.connect(uri, uri=True, timeout=2, isolation_level=None)
    connection.row_factory = sqlite3.Row
    try:
        connection.execute('PRAGMA foreign_keys = ON')
        connection.execute('BEGIN IMMEDIATE' if write else 'BEGIN')
        yield connection
        connection.commit()
    except BaseException:
        connection.rollback()
        raise
    finally:
        connection.close()
