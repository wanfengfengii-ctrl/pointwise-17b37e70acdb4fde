from archive.editions import edition_dict, load_edition
from archive.manifest import entry_dict
from program.assets import load_asset_revision
from program.storage import database


def resolve_original_audio(connection, entry):
    return load_asset_revision(connection, entry.asset_id, entry.asset_revision).as_audio()


def lookup_archive(archive_path, source_path, edition_id):
    with database(archive_path) as connection:
        edition = load_edition(connection, edition_id)
    with database(source_path) as connection:
        entries = [dict(entry_dict(entry), source=resolve_original_audio(connection, entry))
                   for entry in edition.entries]
    result = edition_dict(edition)
    result['entries'] = entries
    return result
