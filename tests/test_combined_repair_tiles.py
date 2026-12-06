"""Changing spatial ownership must not change thermal coupling or rain selection."""
import importlib
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import h5py
import numpy as np
import pytest
from netCDF4 import Dataset
from scipy.sparse import eye


def test_worker_queue_is_bounded_by_consumption(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1]/'bin'))
    module = importlib.import_module('combined_repair_tiles')
    lock = threading.Lock()
    state = {'ready': 0, 'peak': 0}
    seen = []

    def calculate(bounds):
        with lock:
            state['ready'] += 1
            state['peak'] = max(state['peak'], state['ready'])
        return bounds

    def consume(bounds):
        with lock:
            state['ready'] -= 1
        seen.append(bounds)

    monkeypatch.setattr(module, 'calculate', calculate)
    monkeypatch.setattr(module, 'ProcessPoolExecutor',
                        lambda max_workers, **kwargs: ThreadPoolExecutor(max_workers=max_workers))
    module.run_tiles(tmp_path, tmp_path, np.zeros((1, 1)), {}, np.zeros((600, 600)),
                     [], [], 2, consume)
    assert len(set(seen)) == 9
    assert state['ready'] == 0 and state['peak'] <= 2


@pytest.mark.parametrize('source_baseline', [False, True])
def test_small_rectangle_matches_full_strip(tmp_path, monkeypatch, source_baseline):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1]/'bin'))
    module = importlib.import_module('combined_repair_tiles')
    ny, nx, labels = 4, 5, 7
    originals, windows = [], []
    for i in range(2):
        path = tmp_path/f'original-{i}.nc'
        with Dataset(path, 'w') as ds:
            ds.createDimension('time', 24)
            ds.createDimension('y', None)
            ds.createDimension('x', None)
            for name, value in {'T2D': 280., 'PSFC': 90000., 'Q2D': .004,
                                'LWDOWN': 300., 'RAINRATE': .002}.items():
                var = ds.createVariable(name, 'f4', ('time', 'y', 'x'),
                                        fill_value=-9999., chunksizes=(1, 256, 256), zlib=True)
                var[:, :ny, :nx] = np.full((24, ny, nx), value)
                if name == 'T2D':
                    var.units = 'K'
        originals.append(path)
    for i in range(3):
        path = tmp_path/f'window-{i}.nc'
        with Dataset(path, 'w') as ds:
            for name, size in [('time', 24), ('y', ny), ('x', nx)]:
                ds.createDimension(name, size)
            ds.createVariable('RAINRATE', 'f4', ('time', 'y', 'x'))[:] = .001*(i+1)
            mask = np.ones((ny, nx), dtype='u1')
            mask[:, -1] = 0
            ds.createVariable('spatial_reuse_mask', 'u1', ('y', 'x'))[:] = mask
        windows.append(path)
    full, split = tmp_path/'full', tmp_path/'split'
    full.mkdir()
    split.mkdir()
    state = {'terrain': np.zeros((ny, nx)),
             'native': np.broadcast_to((280+3*np.sin(np.arange(192)*np.pi/12))[:, None], (192, ny*nx)),
             'lo': np.full((labels, ny*nx), 276.), 'hi': np.full((labels, ny*nx), 285.),
             'nldas': eye(ny*nx, format='csr'), 'prism': eye(ny*nx, format='csr'),
             'originals': originals, 'windows': windows, 'scratch': full, 'method': 'fast_8_stable'}
    monkeypatch.setattr(module, 'STATE', state)
    if source_baseline:
        state['baseline_temperature_paths'] = originals*4
        state['native'] = np.full((192, ny*nx), np.nan)
    whole = module.calculate((0, ny, 0, nx))
    if source_baseline:
        assert whole['source_valid_cells'] == ny*nx
        with h5py.File(whole['files'][0]) as ds:
            assert np.any(ds['T2D'][:] != 280.)
    state['scratch'] = split
    parts = [module.calculate((0, ny, left, right)) for left, right in [(0, 3), (3, nx)]]
    for i in range(2):
        with h5py.File(whole['files'][i]) as expected:
            for name in ('T2D', 'Q2D', 'LWDOWN', 'RAINRATE'):
                values = []
                for part in parts:
                    with h5py.File(part['files'][i]) as ds:
                        values.append(ds[name][:])
                np.testing.assert_array_equal(np.concatenate(values, axis=2), expected[name][:])
def test_archive_start_uses_only_available_targets(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1]/'bin'))
    module = importlib.import_module('combined_repair_tiles')
    base = np.broadcast_to(280+3*np.sin(np.arange(24)[None, :, None]*np.pi/12),
                           (8, 24, 2)).copy()
    lo, hi = np.full((8, 2), 275.), np.full((8, 2), 286.)
    normal = module.correct_available_windows(base, lo, hi, 'fast_8_stable')
    expected = module.correct_temperature(base, lo, hi, 'fast_8_stable')[0]
    np.testing.assert_array_equal(normal, expected)
    lo[:2], hi[:2] = np.nan, np.nan
    edge = module.correct_available_windows(base, lo, hi, 'fast_8_stable', 2)
    np.testing.assert_array_equal(edge[:2], base[:2])
    expected = module.correct_temperature(base[2:], lo[2:], hi[2:], 'fast_8_stable')[0]
    np.testing.assert_array_equal(edge[2:], expected)
    assert np.isfinite(edge).all()
