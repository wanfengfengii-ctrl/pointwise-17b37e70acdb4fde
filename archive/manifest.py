from dataclasses import dataclass


@dataclass(frozen=True)
class ListeningEntry:
    start_id: int
    permit_id: int
    asset_id: str
    asset_revision: str
    actual_start: int
    actual_end: int
    program_beat: int | None = None


def entry_dict(entry):
    result = {'start_id': entry.start_id, 'permit_id': entry.permit_id, 'asset_id': entry.asset_id,
              'asset_revision': entry.asset_revision, 'actual_start': entry.actual_start,
              'actual_end': entry.actual_end}
    if entry.program_beat is not None:
        result['program_beat'] = entry.program_beat
    return result


def build_manifest(snapshot):
    return tuple(
        ListeningEntry(receipt.start_id, receipt.permit_id, receipt.asset_id, receipt.asset_revision,
                       receipt.actual_start, receipt.end, receipt.program_beat)
        for receipt in sorted(snapshot.completed, key=lambda receipt: receipt.start_id)
    )
