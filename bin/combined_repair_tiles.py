"""Spawn-safe chunk-aligned workers for isolated combined repair benchmarks."""
import multiprocessing
import resource
import time
from concurrent.futures import FIRST_COMPLETED, ProcessPoolExecutor, wait
from pathlib import Path

import h5py
import numpy as np
from netCDF4 import Dataset
from trial_fullgrid_temperature import field, operator

from hydro_ops.forcing.physics import relative_humidity_from_specific_humidity
from hydro_ops.forcing.repair_batch import REPLACED, calendar_from_windows
from hydro_ops.forcing.temperature_candidates import (
    correct_temperature,
    remap_reference_temperature,
)
from hydro_ops.forcing.temperature_refresh import coupled

STATE = {}


def initialize(root, inputs, originals, windows, scratch, method, unconstrained_prefix=0,
               baseline_temperature_paths=None):
    root = Path(root)
    STATE.update(native=np.load(inputs/'native.npy', mmap_mode='r'),
                 lo=np.load(inputs/'tmin.npy', mmap_mode='r'),
                 hi=np.load(inputs/'tmax.npy', mmap_mode='r'),
                 terrain=np.load(inputs/'terrain.npy', mmap_mode='r'),
                 nldas=None if baseline_temperature_paths else operator(root/'forcing/static/remapping/nwm_conus_1km/nldas2_bilinear.nc'),
                 prism=operator(root/'forcing/static/remapping/nwm_conus_1km/prism_bilinear.nc'),
                 originals=originals, windows=windows, scratch=scratch, method=method,
                 unconstrained_prefix=unconstrained_prefix,
                 baseline_temperature_paths=baseline_temperature_paths)


def read_baseline_temperature(paths, bounds):
    """Use already-filled baseline temperatures at their actual target elevation."""
    y, end, x, xend = bounds
    values = []
    for path in paths:
        with Dataset(path) as ds:
            if ds['T2D'].units != 'K':
                raise ValueError('Baseline temperature must be in Kelvin')
            values.append(field(ds, 'T2D', (slice(None), slice(y, end), slice(x, xend)))
                          .reshape(24, -1).astype('f4'))
    return np.concatenate(values)


def correct_available_windows(base, lo, hi, method, prefix=0):
    """Leave unavailable leading windows untouched; never fabricate PRISM targets."""
    if not 0 <= prefix < len(base):
        raise ValueError('Invalid unconstrained leading window count')
    if prefix == 0:
        return correct_temperature(base, lo, hi, method)[0]
    result = np.array(base, dtype=np.float64, copy=True)
    result[prefix:] = correct_temperature(base[prefix:], lo[prefix:], hi[prefix:], method)[0]
    return result


def calculate(bounds):
    from benchmark_combined_repair import rain_values
    s = STATE
    begin = time.monotonic()
    y, end, x, xend = bounds
    _, nx = s['terrain'].shape
    z = s['terrain'][y:end, x:xend].ravel()
    sl = (np.arange(y, end)[:, None]*nx+np.arange(x, xend)).ravel()
    labels = len(s['lo'])
    base = (read_baseline_temperature(s['baseline_temperature_paths'], bounds)
            if s.get('baseline_temperature_paths') else
            remap_reference_temperature(s['nldas'][sl], s['native'], z).astype('f4'))
    base = base[13:13+24*labels].reshape(labels, 24, -1)
    lo, hi = [remap_reference_temperature(s['prism'][sl], s[k], z) for k in ('lo', 'hi')]
    prefix = s.get('unconstrained_prefix', 0)
    valid = (np.isfinite(base).all(axis=(0, 1)) & np.isfinite(lo[prefix:]).all(axis=0)
             & np.isfinite(hi[prefix:]).all(axis=0) & (hi[prefix:] >= lo[prefix:]).all(axis=0))
    record = {'row_start': y, 'row_stop': end, 'column_start': x, 'column_stop': xend,
              'source_valid_cells': int(valid.sum()),
              'remap_seconds': time.monotonic()-begin, 'files': []}
    tick = time.monotonic()
    if valid.any():
        corrected = correct_available_windows(base[:, :, valid], lo[:, valid], hi[:, valid],
                                              s['method'], prefix)
    record['thermal_seconds'] = time.monotonic()-tick
    tick = time.monotonic()
    for i, original in enumerate(s['originals']):
        key = (slice(None), slice(y, end), slice(x, xend))
        path = s['scratch']/f'tile-{y}-{x}-{i}.h5'
        with Dataset(original) as old, Dataset(s['windows'][i]) as a, Dataset(s['windows'][i+1]) as b:
            fields = {n: field(old, n, key).reshape(24, -1) for n in ('T2D', 'Q2D', 'PSFC', 'LWDOWN')}
            if valid.any():
                temperature = calendar_from_windows(corrected, i+2)
                good = np.logical_and.reduce([np.isfinite(v[:, valid]).all(axis=0) for v in fields.values()])
                positions = np.flatnonzero(valid)[good]
                selected = {n: v[:, positions] for n, v in fields.items()}
                changed = coupled(selected['T2D'], selected['Q2D'], selected['PSFC'], selected['LWDOWN'], temperature[:, good])
                rh0 = relative_humidity_from_specific_humidity(selected['Q2D'], selected['T2D'], selected['PSFC'], phase='water')
                rh1 = relative_humidity_from_specific_humidity(changed['Q2D'], changed['T2D'], selected['PSFC'], phase='water')
                np.testing.assert_allclose(rh0, rh1, rtol=1e-10, atol=1e-12)
                reverse = coupled(changed['T2D'], changed['Q2D'], selected['PSFC'], changed['LWDOWN'], selected['T2D'])
                np.testing.assert_allclose(reverse['LWDOWN'], selected['LWDOWN'], rtol=1e-10, atol=1e-10)
                for name, values in changed.items():
                    assert np.isfinite(values).all() and (values >= 0).all()
                    fields[name][:, positions] = values
            fields['RAINRATE'] = rain_values(old, [a, b], key)
            with h5py.File(original) as template, h5py.File(path, 'w') as output:
                for name in REPLACED:
                    src = template[name]
                    assert src.chunks is not None and src.dtype == np.dtype('f4')
                    assert 'scale_factor' not in old[name].ncattrs() and 'add_offset' not in old[name].ncattrs()
                    fill = old[name].getncattr('_FillValue')
                    values = fields[name].reshape(24, end-y, xend-x).astype('f4')
                    encoded = np.where(np.isfinite(values), values, fill)
                    dst = output.create_dataset(name, data=encoded, dtype=src.dtype, chunks=(1, 256, 256),
                                                compression=src.compression, compression_opts=src.compression_opts,
                                                shuffle=src.shuffle, fletcher32=src.fletcher32, fillvalue=fill,
                                                maxshape=(24, None, None))
                    np.testing.assert_array_equal(dst[:], encoded)
        record['files'].append(str(path))
    record['write_coupling_seconds'] = time.monotonic()-tick
    record['worker_peak_rss_KiB'] = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return record


def run_tiles(root, scratch, native, targets, terrain, originals, windows, workers, record,
              method='fast_8_vectorized', unconstrained_prefix=0, baseline_temperature_paths=None):
    inputs = scratch/'tile-inputs'
    inputs.mkdir()
    for name, values in dict(native=native, terrain=terrain, **targets).items():
        np.save(inputs/f'{name}.npy', values)
    with ProcessPoolExecutor(max_workers=workers, mp_context=multiprocessing.get_context('spawn'),
                             initializer=initialize,
                             initargs=(root, inputs, originals, windows, scratch, method,
                                       unconstrained_prefix, baseline_temperature_paths)) as pool:
        # Bound temporary time-by-cell arrays to one spatial compression chunk.
        ny, nx = terrain.shape
        bounds = iter((y, min(y+256, ny), x, min(x+256, nx))
                      for y in range(0, ny, 256) for x in range(0, nx, 256))
        pending = set()
        for _ in range(workers):
            item = next(bounds, None)
            if item is not None:
                pending.add(pool.submit(calculate, item))
        while pending:
            ready, pending = wait(pending, return_when=FIRST_COMPLETED)
            for future in ready:
                # The parent consumes/removes this tile before replacing its
                # work slot. Scratch cannot accumulate a whole domain of tiles.
                record(future.result())
                item = next(bounds, None)
                if item is not None:
                    pending.add(pool.submit(calculate, item))
