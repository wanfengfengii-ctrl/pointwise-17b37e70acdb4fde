from archive.editions import load_show_edition, save_edition
from archive.manifest import build_manifest
from play.receipts import read_performance
from program.storage import Refusal, database


def close_show(archive_path, play_path, show_id):
    with database(archive_path) as connection:
        previous = load_show_edition(connection, show_id)
    if previous is not None:
        return previous
    snapshot = read_performance(play_path, show_id, seal=True)
    if snapshot.active:
        raise Refusal('playout_active', 409)
    entries = build_manifest(snapshot)
    with database(archive_path, write=True) as connection:
        return save_edition(connection, show_id, entries)
