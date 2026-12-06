from typing import NamedTuple

from program.storage import Refusal, number


class BeatWindow(NamedTuple):
    start: int
    end: int


def normalize_windows(raw, total_beats):
    if not isinstance(raw, (list, tuple)):
        raise Refusal('invalid_protection')
    segments = []
    for segment in raw:
        if not isinstance(segment, (list, tuple)) or len(segment) != 2:
            raise Refusal('invalid_window')
        start, end = map(number, segment)
        if start > end or end > total_beats:
            raise Refusal('invalid_window')
        if start < end:
            segments.append(BeatWindow(start, end))
    merged = []
    for segment in sorted(segments):
        if merged and segment.start <= merged[-1].end:
            previous = merged.pop()
            segment = BeatWindow(previous.start, max(previous.end, segment.end))
        merged.append(segment)
    return tuple(merged)


def free_windows(protection, total_beats):
    cursor = 0
    for blocked in protection:
        if cursor < blocked.start:
            yield BeatWindow(cursor, blocked.start)
        cursor = blocked.end
    if cursor < total_beats:
        yield BeatWindow(cursor, total_beats)


def overlaps(first, second):
    return max(first.start, second.start) < min(first.end, second.end)
