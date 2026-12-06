import base64
import binascii
import hashlib
from dataclasses import dataclass

from program.storage import Refusal, name, number


SCHEMA = '''
CREATE TABLE IF NOT EXISTS assets (
    asset_id TEXT, revision TEXT, kind TEXT NOT NULL, beats INTEGER NOT NULL,
    audio BLOB NOT NULL, PRIMARY KEY (asset_id, revision)
);
CREATE TABLE IF NOT EXISTS current_assets (
    asset_id TEXT PRIMARY KEY, revision TEXT NOT NULL,
    FOREIGN KEY (asset_id, revision) REFERENCES assets (asset_id, revision)
);
'''


@dataclass(frozen=True)
class AssetRevision:
    asset_id: str
    revision: str
    kind: str
    beats: int
    audio: bytes

    def as_audio(self):
        return {
            'asset_id': self.asset_id, 'revision': self.revision, 'kind': self.kind,
            'beats': self.beats, 'sha256': hashlib.sha256(self.audio).hexdigest(),
            'audio_base64': base64.b64encode(self.audio).decode('ascii'),
        }


def register_asset_revision(connection, asset, *, make_current=True):
    name(asset.asset_id)
    name(asset.revision)
    number(asset.beats, 1)
    if asset.kind not in ('original', 'description') or not isinstance(asset.audio, bytes) or not asset.audio:
        raise Refusal('invalid_asset')
    previous = connection.execute(
        'SELECT * FROM assets WHERE asset_id = ? AND revision = ?',
        (asset.asset_id, asset.revision),
    ).fetchone()
    if previous is not None:
        if AssetRevision(**dict(previous)) != asset:
            raise Refusal('asset_revision_mismatch', 409)
    else:
        registered = connection.execute(
            'SELECT kind FROM assets WHERE asset_id = ? LIMIT 1', (asset.asset_id,),
        ).fetchone()
        if registered is not None and registered['kind'] != asset.kind:
            raise Refusal('asset_kind_mismatch', 409)
        connection.execute(
            'INSERT INTO assets VALUES (?, ?, ?, ?, ?)',
            (asset.asset_id, asset.revision, asset.kind, asset.beats, asset.audio),
        )
        if make_current:
            connection.execute(
                'INSERT INTO current_assets VALUES (?, ?) ON CONFLICT(asset_id) '
                'DO UPDATE SET revision = excluded.revision', (asset.asset_id, asset.revision),
            )
    connection.execute('INSERT OR IGNORE INTO current_assets VALUES (?, ?)', (asset.asset_id, asset.revision))
    return asset


def load_asset_revision(connection, asset_id, revision):
    row = connection.execute(
        'SELECT * FROM assets WHERE asset_id = ? AND revision = ?', (asset_id, revision),
    ).fetchone()
    if row is None:
        raise Refusal('asset_not_found', 404)
    return AssetRevision(**dict(row))


def load_current_asset(connection, asset_id):
    row = connection.execute('SELECT revision FROM current_assets WHERE asset_id = ?', (asset_id,)).fetchone()
    if row is None:
        raise Refusal('asset_not_found', 404)
    return load_asset_revision(connection, asset_id, row['revision'])


def asset_from_request(data):
    audio = data.get('audio_base64')
    if not isinstance(audio, str):
        raise Refusal('invalid_audio')
    try:
        decoded = base64.b64decode(audio, validate=True)
    except (ValueError, binascii.Error):
        raise Refusal('invalid_audio') from None
    return AssetRevision(data.get('asset_id'), data.get('revision'), data.get('kind'), data.get('beats'), decoded)
