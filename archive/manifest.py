from dataclasses import dataclass


@dataclass(frozen=True)
class ListeningEntry:
    start_id: int
    permit_id: int
    asset_id: str
    asset_revision: str
    actual_start: int
    actual_end: int


def build_manifest(snapshot):
    return tuple(
        ListeningEntry(receipt.start_id, receipt.permit_id, receipt.asset_id, receipt.asset_revision,
                       receipt.actual_start, receipt.end)
        for receipt in sorted(snapshot.completed, key=lambda receipt: receipt.start_id)
    )
