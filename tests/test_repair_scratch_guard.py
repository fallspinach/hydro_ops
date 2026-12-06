"""Node-local repair scratch concurrency budget."""
import importlib.util
from pathlib import Path

import pytest


def test_slot_budget_preserves_headroom_and_caps_concurrency():
    spec = importlib.util.spec_from_file_location(
        'scratch_guard', Path(__file__).parents[1]/'bin/run_repair_scratch_guard.py')
    guard = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(guard)
    for total, slots in ((80, 0), (100, 1), (140, 1), (250, 3), (260, 3), (300, 4), (1000, 4)):
        assert guard.available_slots(total*guard.GIB) == slots
    assert guard.required_slots(['--days', '7', '--mode', 'combined', '--tile-workers', '4']) == 1
    for days in ('1', '3', '6'):
        assert guard.required_slots(['--days', days, '--mode', 'combined', '--tile-workers', '4']) == 1
    assert guard.required_slots(['--days', '14', '--mode', 'combined', '--tile-workers', '4']) == 2
    assert guard.required_slots([]) == 2
    assert guard.reservation(400*guard.GIB, [], 280*guard.GIB) == (4, 280*guard.GIB)
    assert guard.reservation(1000*guard.GIB, [], 280*guard.GIB) == (4, 280*guard.GIB)
    assert guard.reservation(295*guard.GIB, [], 64*guard.GIB) == (1, 64*guard.GIB)
    assert guard.reservation(295*guard.GIB, [], 128*guard.GIB) == (2, 128*guard.GIB)
    with pytest.raises(RuntimeError, match='too small'):
        guard.reservation(290*guard.GIB, [], 280*guard.GIB)
