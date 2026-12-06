from program.storage import Refusal, number


def validate_beat(beat, total_beats):
    number(beat)
    if beat > total_beats:
        raise Refusal('beat_out_of_range')
    return beat


def beats_to_advance(current, target, total_beats):
    validate_beat(target, total_beats)
    if target < current:
        raise Refusal('clock_would_reverse', 409)
    return range(current + 1, target + 1)
