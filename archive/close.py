from archive.editions import load_show_edition, save_edition
from archive.manifest import ListeningEntry, build_manifest
from play.receipts import has_active, read_performance, receipts_by_state
from play.trial import load_trial, read_timeline
from program.storage import Refusal, database


def close_show(archive_path, play_path, show_id):
    with database(archive_path) as connection:
        previous = load_show_edition(connection, show_id)
    if previous is not None:
        return previous
    with database(play_path) as connection:
        trial = load_trial(connection, show_id)
    if trial is not None:
        return _close_trial(archive_path, play_path, show_id)
    snapshot = read_performance(play_path, show_id, seal=True)
    if snapshot.active:
        raise Refusal('playout_active', 409)
    entries = build_manifest(snapshot)
    with database(archive_path, write=True) as connection:
        return save_edition(connection, show_id, entries)


def _close_trial(archive_path, play_path, show_id):
    with database(play_path, write=True) as play:
        state = play.execute('SELECT beat, total_beats FROM play_state WHERE show_id = ?', (show_id,)).fetchone()
        if state['beat'] < state['total_beats']:
            raise Refusal('show_in_progress', 409)
        if has_active(play, show_id):
            raise Refusal('playout_active', 409)
        _, completed = receipts_by_state(play, show_id)
        trial = load_trial(play, show_id)
        timeline = read_timeline(play, show_id)
        entries = tuple(
            ListeningEntry(receipt.start_id, receipt.permit_id, receipt.asset_id, receipt.asset_revision,
                           receipt.actual_start, receipt.end, receipt.program_beat)
            for receipt in completed
        )
        play.execute('UPDATE play_state SET closed = 1 WHERE show_id = ?', (show_id,))
    with database(archive_path, write=True) as connection:
        return save_edition(connection, show_id, entries, timeline=timeline, skipped=list(trial.skipped))
