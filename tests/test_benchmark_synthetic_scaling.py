"""Tests for the hand-authored sequence scaling benchmark data."""

from tools.benchmark_sequence_scaling import benchmark_size, synthetic_person_waves


def test_synthetic_sequence_input_has_unique_person_wave_keys():
    frame = synthetic_person_waves(3)

    assert len(frame) == 24
    assert not frame.duplicated(["cohort", "person_id", "wave"]).any()
    assert frame["person_id"].str.startswith("HRS|synthetic-").all()


def test_sequence_benchmark_runs_without_real_data():
    seconds, peak_mib, people, intervals = benchmark_size(3)

    assert seconds >= 0
    assert peak_mib > 0
    assert people == 3
    assert intervals > 0
