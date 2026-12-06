"""Independent CDO vs sparse reconstruction and corrected thermal equivalence.

Five real calendar days supply four 13--12 windows; only the two interior
windows are scored after correction. No forcing publication or activation.
"""
import argparse
import os
import subprocess
import time
from contextlib import ExitStack
from datetime import date, timedelta
from pathlib import Path

import numpy as np
from netCDF4 import Dataset
from trial_fullgrid_temperature import field, operator

from hydro_ops.download.gfs import GfsDownloader
from hydro_ops.forcing.complete_day import _load_source_day, _write_native_batch, utc_hours
from hydro_ops.forcing.gfs_gap import remap_hour
from hydro_ops.forcing.operations import OperationalLayout
from hydro_ops.forcing.physics import temperature_at_elevation
from hydro_ops.forcing.rain_repair_writer import fingerprint
from hydro_ops.forcing.repair_transaction import atomic_json
from hydro_ops.forcing.source_selection import select_hourly_source
from hydro_ops.forcing.temperature_candidates import (
    correct_temperature,
    fixed_pass_range_pull,
    remap_reference_temperature,
    vectorized_soft_anchors,
)
from hydro_ops.forcing.temperature_refresh import coupled
from hydro_ops.forcing.thermodynamic_hour import build_remap_command
from hydro_ops.forcing.thermodynamics import finalize_target_state


def baseline_tile_error(candidate, expected):
    """Check masks even on empty tiles; return error and per-hour sample counts."""
    np.testing.assert_array_equal(candidate.shape, expected.shape)
    finite = np.isfinite(candidate)
    np.testing.assert_array_equal(finite, np.isfinite(expected))
    counts = finite.sum(axis=1)
    if not finite.any():
        return 0., counts
    return float(abs(candidate[finite]-expected[finite]).max()), counts


def stable_correction(base, lo, hi, dtype='f8'):
    """Control working precision, leaving native/remapped storage unchanged."""
    base, lo, hi = [np.asarray(value, dtype=dtype) for value in (base, lo, hi)]
    initial, _ = vectorized_soft_anchors(base, lo, hi, extrema_tolerance=.001, smooth_conflicts=True)
    return fixed_pass_range_pull(initial.reshape(-1, base.shape[-1]),
        np.repeat(lo, 24, axis=0), np.repeat(hi, 24, axis=0), 8).reshape(base.shape)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--diagnose', action='store_true', help='Collect all discrepancies without accepting equivalence')
    parser.add_argument('--stable', action='store_true', help='Test stable anchors/trigger and temperature-only CDO oracle')
    parser.add_argument('--precision-benchmark', action='store_true',
                        help='Paired float32/float64 kernel timings on three real tiles')
    args = parser.parse_args()
    root = Path(os.environ['HYDRO_OPS_PROJECT_ROOT'])
    job = os.environ['SLURM_JOB_ID']
    mixed = int(os.environ['SLURM_ARRAY_TASK_ID']) == 1
    output = root/'forcing/work'/f'hrrr-repaired-equivalence-{job}.json'
    scratch = Path(f"/scratch/{os.environ['SLURM_JOB_USER']}/job_{job}/hrrr-equivalence")
    scratch.mkdir(parents=True, exist_ok=False)
    report = {'status': 'running', 'production_modified': False, 'scientific_acceptance': False,
              'case': 'mixed_nldas_hrrr' if mixed else 'hrrr_only',
              'scope': 'full-grid available support; GFS northern geometry included; no donor-fill equivalence',
              'groups': [], 'baseline_max_K': 0., 'gfs_max_K': 0.,
              'repaired_max': {'T2D': 0., 'Q2D': 0., 'LWDOWN': 0.},
              'compared_cells': 0, 'gfs_corrected_cells': 0,
              'baseline_compared_per_hour': [0]*120, 'empty_baseline_tiles': 0}
    report.update(diagnostic_mode=args.diagnose, discrepant_cells_gt_001K=0, diagnostic_tiles=[])
    report.update(mask_difference_samples=0, active_mask_difference_samples=0, mask_diagnostics=[])
    report.update(stable_candidate=args.stable, coupling_excluded_cells=0,
                  temperature_oracle='CDO reference temperature at target elevation' if args.stable else 'joint thermodynamic state')
    report.update(stable_working_dtype='float64', storage_dtype='float32',
                  precision_benchmarks=[], correction_seconds=0.)

    def correction(base, lo, hi):
        if not args.stable:
            return correct_temperature(base, lo, hi, 'fast_8_vectorized')[0]
        return stable_correction(base, lo, hi)
    tick = time.monotonic()
    pins = {}

    def pin(path):
        pins[Path(path)] = fingerprint(path)

    def save():
        report['elapsed_seconds'] = time.monotonic()-tick
        atomic_json(output, report)

    try:
        layout = OperationalLayout.project_defaults(root)
        with Dataset(layout.target_elevation) as ds:
            terrain = field(ds, 'elevation')
        with Dataset(layout.target_grid) as ds:
            grid_active = np.asarray(ds['active_domain'][:], bool)
        ny, nx = terrain.shape
        with Dataset(root/'forcing/static/coverage/conus/nldas2_seven_met_static_envelope_v4.nc') as ds:
            model_active = np.asarray(ds['active'][:], bool)
        geometry_path = root/'forcing/work/gfs-nrt-exploration/gfs_hrrr_gap_weights_v1.npz'
        with np.load(geometry_path) as ds:
            geometry = {name: ds[name] for name in ds.files}
        assert tuple(geometry['shape']) == (ny, nx)
        for path in (geometry_path, layout.target_elevation, layout.target_grid, layout.remap_grid):
            pin(path)
        # The established GFS downloader selects historical forecasts by valid hour.
        downloader = GfsDownloader(root/'forcing/work/gfs-nrt-exploration/cache', scratch/'gfs')
        (scratch/'gfs').mkdir()
        start = date(2026, 8, 23)
        groups = []
        fallback = {}
        static = {'hrrr': (layout.hrrr_elevation, 'HGT_surface', layout.hrrr_bilinear),
                  'nldas2': (layout.nldas2_elevation, 'NLDAS_elev', layout.nldas2_bilinear)}
        operators = {name: operator(values[2]) for name, values in static.items()}
        for i in range(5):
            hours = utc_hours(start+timedelta(days=i))
            selections = [select_hourly_source(h, layout.nldas2_root, layout.hrrr_root,
                preference=('nldas2',) if mixed and (i < 2 or (i == 2 and h.hour < 12)) else ('hrrr',))
                for h in hours]
            for product in sorted({s.product for s in selections}):
                selected = [s for s in selections if s.product == product]
                indexes = [i*24+j for j, s in enumerate(selections) if s.product == product]
                elevation_path, elevation_name, weight_path = static[product]
                for path in {s.path for s in selected} | {elevation_path, weight_path}:
                    pin(path)
                source, elevation = _load_source_day(selected, elevation_path, elevation_name)
                prefix = scratch/f'{i}-{product}'
                native, remapped = prefix.with_suffix('.native.nc'), prefix.with_suffix('.remapped.nc')
                try:
                    reference = temperature_at_elevation(np.asarray(source.air_temperature.values), elevation, 0.).astype('f4').reshape(len(selected), -1)
                    _write_native_batch(source, elevation, product, native)
                finally:
                    source.close()
                subprocess.run(build_remap_command('cdo', layout.remap_grid, weight_path, native, remapped),
                               check=True, capture_output=True, text=True)
                fast_path = prefix.with_suffix('.npy')
                fast = np.lib.format.open_memmap(fast_path, mode='w+', dtype='f4', shape=(len(selected), ny, nx))
                for y in range(0, ny, 128):
                    end = min(y+128, ny)
                    fast[:, y:end] = remap_reference_temperature(operators[product][y*nx:end*nx], reference,
                        terrain[y:end].ravel()).reshape(len(selected), end-y, nx)
                fast.flush()
                del fast, reference
                groups.append((indexes, product, remapped, fast_path))
                report['groups'].append({'indexes': indexes, 'product': product})
                save()
            for j, (h, selected) in enumerate(zip(hours, selections, strict=True)):
                if selected.product != 'hrrr':
                    continue
                gfs = downloader.hour(h)
                try:
                    values = remap_hour(gfs, geometry)
                    reference = temperature_at_elevation(gfs.T2D.values, gfs.elevation.values, 0.)
                    fast = temperature_at_elevation((reference.ravel()[geometry['addresses']]*geometry['weights']).sum(axis=1),
                                                  0., geometry['elevation']).astype('f4')
                    error = float(np.max(abs(fast-values['T2D'])))
                    report['gfs_max_K'] = max(report['gfs_max_K'], error)
                    assert error <= .001, 'GFS sparse temperature mismatch'
                    path = scratch/f'gfs-{i*24+j}.npz'
                    np.savez(path, **values, fast_T2D=fast)
                    fallback[i*24+j] = path
                finally:
                    gfs.close()
        report['gfs_hours'] = len(fallback)
        prism_path = root/'forcing/static/remapping/nwm_conus_1km/prism_bilinear.nc'
        prism_z = root/'forcing/static/prism/prism_an_4km_elevation.nc'
        pin(prism_path)
        pin(prism_z)
        prism = operator(prism_path)
        with Dataset(prism_z) as ds:
            pz = field(ds, 'elevation').ravel()
        targets = {name: [] for name in ('tmin', 'tmax')}
        for i in range(1, 5):
            label = start+timedelta(days=i)
            for name, values in targets.items():
                path = root/f'forcing/inputs/oregon_state/prism/an/4km/daily/{name}'/label.strftime(f'%Y/%m/prism_{name}_us_25m_%Y%m%d.nc')
                pin(path)
                with Dataset(path) as ds:
                    values.append(temperature_at_elevation(field(ds, name).ravel()+273.15, pz, 0.))
        with ExitStack() as stack:
            opened = [(indexes, product, stack.enter_context(Dataset(path)), np.load(fast, mmap_mode='r'))
                      for indexes, product, path, fast in groups]
            for y in range(0, ny, 64):
                end = min(y+64, ny)
                cells = (end-y)*nx
                expected = {n: np.full((120, cells), np.nan, dtype='f4') for n in ('T2D', 'PSFC', 'Q2D', 'LWDOWN')}
                candidate = expected['T2D'].copy()
                missing_reference = np.zeros((120, cells), dtype='u1')
                for indexes, product, ds, fast in opened:
                    for j, h in enumerate(indexes):
                        key = (j, slice(y, end), slice(None))
                        references = [field(ds, n, key) for n in
                            ('reference_temperature', 'reference_pressure', 'relative_humidity', 'longwave_factor')]
                        for bit, value in enumerate(references):
                            missing_reference[h] |= (~np.isfinite(value).ravel()).astype('u1') << bit
                        state = finalize_target_state(*references,
                            terrain[y:end], relative_humidity_tolerance=.2 if product == 'hrrr' else .1)
                        for name, values in zip(expected, (state.temperature, state.pressure, state.specific_humidity, state.downward_longwave), strict=True):
                            expected[name][h] = np.where(grid_active[y:end], values, np.nan).ravel()
                        if args.stable:
                            temperature_only = temperature_at_elevation(references[0], 0., terrain[y:end])
                            expected['T2D'][h] = np.where(grid_active[y:end], temperature_only, np.nan).ravel()
                        candidate[h] = np.where(grid_active[y:end], fast[j, y:end], np.nan).ravel()
                chosen = (geometry['indices'] >= y*nx) & (geometry['indices'] < end*nx)
                positions = geometry['indices'][chosen]-y*nx
                for h, path in fallback.items():
                    if not positions.size:
                        continue
                    with np.load(path) as g:
                        for name, values in expected.items():
                            values[h, positions] = g[name][chosen]
                        candidate[h, positions] = g['fast_T2D'][chosen]
                mismatch = np.isfinite(candidate) != np.isfinite(expected['T2D'])
                if args.diagnose and mismatch.any():
                    report['mask_difference_samples'] += int(mismatch.sum())
                    report['active_mask_difference_samples'] += int((mismatch & model_active[y:end].ravel()).sum())
                    codes, numbers = np.unique(missing_reference[mismatch], return_counts=True)
                    positions_bad = np.argwhere(mismatch)
                    report['mask_diagnostics'].append({'row_start': y,
                        'missing_reference_bit_counts': {str(int(c)): int(n) for c, n in zip(codes, numbers, strict=True)},
                        'bit_order': ['reference_temperature', 'reference_pressure', 'relative_humidity', 'longwave_factor'],
                        'examples': [{'hour_index': int(h), 'conus_yx': [int(y+k//nx), int(k%nx)],
                            'active': bool(model_active[y:end].ravel()[k]),
                            'fast_finite': bool(np.isfinite(candidate[h, k])),
                            'cdo_finite': bool(np.isfinite(expected['T2D'][h, k])),
                            'missing_reference_bits': int(missing_reference[h, k])}
                            for h, k in positions_bad[:10]]})
                    # Diagnose common support without claiming mask equivalence.
                    candidate[mismatch] = np.nan
                    for values in expected.values():
                        values[mismatch] = np.nan
                error, counts = baseline_tile_error(candidate, expected['T2D'])
                report['baseline_compared_per_hour'] = (
                    np.asarray(report['baseline_compared_per_hour'])+counts).tolist()
                report['empty_baseline_tiles'] += int(not counts.any())
                report['baseline_max_K'] = max(report['baseline_max_K'], error)
                assert error <= .001
                lo, hi = [remap_reference_temperature(prism[y*nx:end*nx], np.asarray(targets[name]), terrain[y:end].ravel())
                          for name in ('tmin', 'tmax')]
                a, b = [v[13:109].reshape(4, 24, cells) for v in (candidate, expected['T2D'])]
                valid = np.isfinite(a).all(axis=(0, 1)) & np.isfinite(b).all(axis=(0, 1))
                valid &= np.isfinite(lo).all(axis=0) & np.isfinite(hi).all(axis=0) & (hi >= lo).all(axis=0)
                if args.stable:
                    coupling_valid = np.logical_and.reduce([
                        np.isfinite(v[13:109]).all(axis=0) for v in expected.values()])
                    report['coupling_excluded_cells'] += int((valid & ~coupling_valid).sum())
                    # This validates unfilled reference-state coupling, not donor coverage.
                    valid &= coupling_valid
                if not valid.any():
                    continue
                if args.precision_benchmark and len(report['precision_benchmarks']) < 3:
                    sample = a[:, :, valid][:, :, :8192]
                    lower, upper = lo[:, valid][:, :8192], hi[:, valid][:, :8192]
                    timings = {'f4': [], 'f8': []}
                    # Warm both implementations, then alternate execution order.
                    for dtype in timings:
                        stable_correction(sample, lower, upper, dtype)
                    for order in (('f4', 'f8'), ('f8', 'f4')):
                        for dtype in order:
                            begin = time.monotonic()
                            stable_correction(sample, lower, upper, dtype)
                            timings[dtype].append(time.monotonic()-begin)
                    report['precision_benchmarks'].append({'row_start': y,
                        'cells': sample.shape[-1], 'seconds': timings,
                        'float64_over_float32': float(np.median(timings['f8'])/np.median(timings['f4']))})
                begin = time.monotonic()
                ca = correction(a[:, :, valid], lo[:, valid], hi[:, valid])
                cb = correction(b[:, :, valid], lo[:, valid], hi[:, valid])
                report['correction_seconds'] += time.monotonic()-begin
                if args.diagnose:
                    differences = abs(ca[1:3]-cb[1:3]).max(axis=(0, 1))
                    report['discrepant_cells_gt_001K'] += int((differences > .001).sum())
                    if (differences > .001).any():
                        selected = np.argsort(differences)[-3:]
                        positions_valid = np.flatnonzero(valid)
                        examples = []
                        for k in selected:
                            original_k = positions_valid[k]
                            aa, bb = a[:, :, original_k:original_k+1], b[:, :, original_k:original_k+1]
                            lower, upper = lo[:, original_k:original_k+1], hi[:, original_k:original_k+1]
                            variants = {}
                            for decimals in (3, 2):
                                ra = np.round(aa.astype('f8'), decimals)
                                rb = np.round(bb.astype('f8'), decimals)
                                va, _ = correct_temperature(ra, lower, upper, 'fast_8_vectorized')
                                vb, _ = correct_temperature(rb, lower, upper, 'fast_8_vectorized')
                                variants[str(decimals)] = {'baseline_equal': bool(np.array_equal(ra, rb)),
                                    'corrected_max_K': float(abs(va[1:3]-vb[1:3]).max())}
                            scalar = correction(aa, lower, upper) if args.stable else correct_temperature(aa, lower, upper, 'fast_8')[0]
                            examples.append({'conus_yx': [int(y+original_k//nx), int(original_k%nx)],
                                'corrected_max_K': float(differences[k]),
                                'baseline_fast_K': aa[:, :, 0].tolist(), 'baseline_cdo_K': bb[:, :, 0].tolist(),
                                'corrected_fast_K': ca[:, :, k].tolist(), 'corrected_cdo_K': cb[:, :, k].tolist(),
                                'target_min_K': lower[:, 0].tolist(), 'target_max_K': upper[:, 0].tolist(),
                                'fast_argmin': aa[:, :, 0].argmin(axis=1).tolist(),
                                'cdo_argmin': bb[:, :, 0].argmin(axis=1).tolist(),
                                'fast_argmax': aa[:, :, 0].argmax(axis=1).tolist(),
                                'cdo_argmax': bb[:, :, 0].argmax(axis=1).tolist(),
                                'scalar_vectorized_max_K': float(abs(scalar[:, :, 0]-ca[:, :, k]).max()),
                                'rounded_input_diagnostics_only': variants})
                        report['diagnostic_tiles'].append({'row_start': y, 'examples': examples})
                old = {n: v[13:109].reshape(4, 24, cells)[1:3, :, valid] for n, v in expected.items()}
                # Advanced indexing above preserves the day/hour/cell order.
                new = [coupled(old['T2D'], old['Q2D'], old['PSFC'], old['LWDOWN'], t[1:3]) for t in (ca, cb)]
                for name, limit in (('T2D', .001), ('Q2D', 1e-6), ('LWDOWN', .05)):
                    maximum = float(abs(new[0][name]-new[1][name]).max())
                    report['repaired_max'][name] = max(report['repaired_max'][name], maximum)
                    if not args.diagnose:
                        assert maximum <= limit, f'Corrected {name} equivalence failed: {maximum}'
                report['compared_cells'] += int(valid.sum())
                report['gfs_corrected_cells'] += int(valid[positions].sum())
                save()
        assert report['compared_cells'] > 0 and report['gfs_hours'] > 0
        assert all(n > 0 for n in report['baseline_compared_per_hour']), 'An entire hour was untested'
        assert all(fingerprint(path) == value for path, value in pins.items())
        report.update(status='diagnostic_complete_not_acceptance' if args.diagnose else 'passed_repaired_temperature_equivalence',
                      limitations='No independent donor-hole filling test; unchanged cells outside PRISM remain unconstrained.')
    except Exception as exc:
        report.update(status='failed', error=repr(exc))
        raise
    finally:
        save()


if __name__ == '__main__':
    main()
