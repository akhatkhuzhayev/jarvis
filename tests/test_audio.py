from jarvis.audio import FRAME, Segmenter

S, Q = b"\x01" * (FRAME * 2), b"\x00" * (FRAME * 2)


def run(frames, **kw):
    seg = Segmenter(lambda f: f == S, **kw)
    return [x for x in (seg.push(f) for f in frames) if x is not None]


def test_speech_segment_with_padding_and_end_on_silence():
    out = run([Q] * 20 + [S] * 30 + [Q] * 30)
    assert len(out) == 1
    assert len(out[0]) >= 30 * len(S)


def test_clicks_and_too_short_are_ignored():
    assert run([Q, S, Q, S, Q] * 20) == []
    assert run([S] * 5 + [Q] * 40) == []


def test_long_speech_is_cut_at_max():
    out = run([S] * 800, max_ms=6000)
    assert len(out) == 4


def test_48khz_microphone_is_resampled_to_16khz():
    import numpy as np
    from jarvis.audio import Mic
    m = Mic()
    m.src_rate = 48000
    m._cb(np.zeros(1440, np.int16).tobytes(), 1440, None, None)
    assert len(m.q.get_nowait()) == FRAME * 2
