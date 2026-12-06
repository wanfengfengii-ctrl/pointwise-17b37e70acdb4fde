import io
import json
import struct
import wave
from dataclasses import dataclass

from program.assets import AssetRevision, register_asset_revision
from program.revisions import ProgramRevision, register_program_revision
from program.show import bind_show


@dataclass(frozen=True)
class ShiftFixture:
    show_id: str
    program: ProgramRevision
    windows: list[list[int]]
    initial_beat: int
    assets: tuple[dict, ...]


def load_shift_fixture(directory):
    schedule = json.loads((directory / 'show.json').read_text(encoding='utf-8'))
    assets = json.loads((directory / 'sounds.json').read_text(encoding='utf-8'))
    source = schedule['program']
    program = ProgramRevision(source['program_id'], source['revision'], source['beat_ms'],
                              source['total_beats'], tuple(map(tuple, source['originals'])))
    return ShiftFixture(schedule['show_id'], program, schedule['protection'], schedule['initial_beat'], tuple(assets))


def _short_sample(beats, beat_ms, hz):
    sample_rate = 8000
    frame_count = sample_rate * beat_ms * beats // 1000
    frames = b''.join(
        struct.pack('<h', 2200 if frame * hz * 2 // sample_rate % 2 == 0 else -2200)
        for frame in range(frame_count)
    )
    destination = io.BytesIO()
    with wave.open(destination, 'wb') as stream:
        stream.setparams((1, 2, sample_rate, 0, 'NONE', 'not compressed'))
        stream.writeframes(frames)
    return destination.getvalue()


def seed_program_sources(connection, fixture):
    for spec in fixture.assets:
        audio = _short_sample(spec['beats'], fixture.program.beat_ms, spec['hz'])
        asset = AssetRevision(spec['asset_id'], spec['revision'], spec['kind'], spec['beats'], audio)
        register_asset_revision(connection, asset, make_current=False)
    program = register_program_revision(connection, fixture.program)
    return bind_show(connection, fixture.show_id, program.program_id, program.revision)
