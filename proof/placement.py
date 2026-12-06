from program.storage import number
from proof.windows import BeatWindow


Placement = BeatWindow


def candidate_placements(windows, beats):
    number(beats, 1)
    return tuple(
        Placement(start, start + beats)
        for window in windows
        for start in range(window.start, window.end - beats + 1)
    )
