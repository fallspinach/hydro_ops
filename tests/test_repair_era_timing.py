"""Exact cache comparisons must notice values and encoding differences."""
import importlib.util
import sys
from pathlib import Path

import numpy as np
from netCDF4 import Dataset


def test_payload_digests(tmp_path, monkeypatch):
    bin_path = Path(__file__).resolve().parents[1]/'bin'
    monkeypatch.syspath_prepend(str(bin_path))
    spec = importlib.util.spec_from_file_location('repair_era_timing_test', bin_path/'benchmark_repair_era.py')
    module = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, spec.name, module)
    spec.loader.exec_module(module)
    assert module.cache_spans(7) == [(-1, 2), (1, 2), (3, 2), (5, 2), (7, 2)]
    assert module.cache_spans(7, 3) == [(-1, 3), (2, 3), (5, 3)]
    for days in range(1, 15):
        covered = [d for start, count in module.cache_spans(days, 3)
                   for d in range(start, start+count)]
        assert covered == list(range(-1, days+1))
    path = tmp_path/'sample.nc'
    with Dataset(path, 'w') as ds:
        ds.createDimension('x', 3)
        ds.createVariable('rain', 'f4', ('x',))[:] = [1, np.nan, 2]
    before = module.payload_digests(path)
    assert before == module.payload_digests(path)
    with Dataset(path, 'r+') as ds:
        ds['rain'][0] = 3
    assert before != module.payload_digests(path)
