"""CONUS NLDAS-era four-field repair benchmark, isolated from live production."""
import argparse
import json
import os
import resource
import shutil
import sys
import time
from contextlib import ExitStack
from pathlib import Path

import h5py
import numpy as np
import pandas as pd
from benchmark_prism_window_retiming import main as rain_window
from netCDF4 import Dataset, num2date
from trial_fullgrid_temperature import field, operator

from hydro_ops.forcing.physics import (
    relative_humidity_from_specific_humidity,
    temperature_at_elevation,
)
from hydro_ops.forcing.rain_repair_writer import fingerprint
from hydro_ops.forcing.repair_batch import (
    approved_target_reconstruction,
    audit_unchanged,
    calendar_from_windows,
    copy_tile_chunks,
    source_baseline_receipt,
    source_baseline_root,
)
from hydro_ops.forcing.temperature_candidates import (
    correct_temperature,
    remap_reference_temperature,
)
from hydro_ops.forcing.temperature_refresh import coupled


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--start', default='1982-01-15')
    p.add_argument('--stream', choices=('retro', 'nrt'), default='retro')
    p.add_argument('--following-context', type=Path)
    p.add_argument('--baseline-root', type=Path, help='Isolated source-built baseline; always reconstruct PRISM targets')
    p.add_argument('--rebuild-prism-targets-from', type=pd.Timestamp)
    p.add_argument('--days', type=int, choices=[*range(1, 8), 14], default=7)
    p.add_argument('--timing-manifest', type=Path)
    p.add_argument('--mode', choices=['separate', 'combined'], required=True)
    p.add_argument('--tile-workers', type=int, choices=[1, 4, 8], default=1)
    p.add_argument('--thermal-method', choices=['fast_8_vectorized', 'fast_8_stable'], default='fast_8_vectorized')
    p.add_argument('--prism-start-edge', action='store_true',
                   help='Use a one-sided thermal stencil at the January 1981 PRISM archive start')
    p.add_argument('--prism-root', type=Path, help='Explicit frozen PRISM snapshot')
    args = p.parse_args()
    if args.rebuild_prism_targets_from is not None and args.stream != 'nrt':
        p.error('Explicit source-target recovery is currently limited to NRT')
    if args.tile_workers > 1 and args.mode != 'combined':
        p.error('Parallel tiles require combined mode')
    root = Path(os.environ['HYDRO_OPS_PROJECT_ROOT'])
    prism_root = args.prism_root or root/'forcing/inputs/oregon_state/prism/an/4km/daily'
    baseline = source_baseline_root(root, args.baseline_root) if args.baseline_root else None
    if baseline and (args.following_context or args.tile_workers <= 1):
        p.error('Source-baseline construction requires tiles without legacy following context')
    job = os.environ.get('HYDRO_OPS_CONSTRAINT_RUN_KEY', os.environ['SLURM_JOB_ID'])
    days = pd.date_range(args.start, periods=args.days)
    if args.following_context and (args.stream != 'retro' or days[-1] != pd.Timestamp('2026-04-18')):
        p.error('Following context is restricted to the April 18 retro endpoint')
    if args.prism_start_edge and (args.start not in ('1981-01-01', '1981-01-02')
                                 or args.mode != 'combined' or args.tile_workers <= 1):
        p.error('PRISM start-edge mode requires Jan 1/2 1981 and combined tiled execution')
    if days[-1] >= pd.Timestamp('2002-01-01') and not args.timing_manifest:
        p.error('Radar eras require an operational composite timing manifest')
    output = root/'forcing/work'/f'combined-repair-{job}'
    output.mkdir(exist_ok=False)
    scratch = Path(f"/scratch/{os.environ['SLURM_JOB_USER']}/job_{os.environ['SLURM_JOB_ID']}/combined-repair-{job}")
    scratch.mkdir(parents=True, exist_ok=False)
    report = {'status': 'running', 'stream': args.stream, 'mode': args.mode, 'days': args.days, 'start': args.start,
              'production_modified': False, 'scientific_acceptance': False, 'phases': {}, 'tiles': [],
              'rain_windows': [], 'files': [], 'shared_rain_cache_in_both_modes': True}
    started = time.monotonic()
    def save():
        report['elapsed_seconds'] = time.monotonic()-started
        report['peak_rss_KiB'] = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        part = output/'report.json.part'
        part.write_text(json.dumps(report, indent=2)+'\n')
        part.replace(output/'report.json')
    def archive(d):
        base = baseline or root/f'forcing/outputs/conus/{args.stream}/hourly'
        return base/d.strftime('%Y/%m/%Y%m%d.LDASIN_DOMAIN1')
    if baseline:
        report['source_baseline_root'] = str(baseline)
    report['prism_root'] = str(prism_root.resolve())
    save()
    report['tile_workers'] = args.tile_workers
    report['thermal_method'] = args.thermal_method
    try:
        if args.stream == 'nrt' or baseline:
            # Pilot is deliberately NLDAS-selected, full-calendar and PRISM-only.
            halo = 3 if baseline else 1
            for day in pd.date_range(days[0]-pd.Timedelta(days=halo), days[-1]+pd.Timedelta(days=halo)):
                with Dataset(archive(day)) as ds:
                    if (getattr(ds, 'forcing_source', None) != 'nldas2'
                            or len(ds['time']) != 24
                            or (not baseline and str(getattr(ds, 'prism_reconciliation_accepted', '')).lower() != 'true')):
                        raise ValueError(f'NRT pilot requires constrained NLDAS full days: {day}')
                if baseline:
                    source_baseline_receipt(archive(day))
                    with Dataset(archive(day)) as ds:
                        stamps = pd.DatetimeIndex(num2date(ds['time'][:], ds['time'].units, only_use_cftime_datetimes=False))
                        assert stamps.equals(pd.date_range(day, periods=24, freq='h'))
        original = [archive(d) for d in days]
        pins = {path: fingerprint(path) for path in original}
        if baseline:
            for day in pd.date_range(days[0]-pd.Timedelta(days=1), days[-1]+pd.Timedelta(days=1)):
                receipt = source_baseline_receipt(archive(day))
                pins[receipt] = fingerprint(receipt)
        windows = []
        tick = time.monotonic()
        argv = sys.argv.copy()
        try:
            for i, d in enumerate(pd.date_range(days[0], periods=args.days+1)):
                sys.argv = [argv[0], '--day', str(d.date()), '--audit-current-prism',
                            '--stream', args.stream,
                            '--export-reuse-mask', '--tile-rows', '256', '--work-suffix', f'w{i}']
                sys.argv += ['--prism-root', str(prism_root)]
                if args.timing_manifest:
                    sys.argv += ['--timing-manifest', str(args.timing_manifest)]
                if baseline:
                    sys.argv += ['--baseline-root', str(baseline)]
                if args.prism_start_edge and d == pd.Timestamp('1981-01-01'):
                    sys.argv += ['--rebuild-prism-start-window']
                if ((args.rebuild_prism_targets_from is not None and d >= args.rebuild_prism_targets_from)
                        or approved_target_reconstruction(d.date(), args.stream)):
                    sys.argv += ['--rebuild-prism-target']
                if args.following_context and d == days[-1]+pd.Timedelta(days=1):
                    sys.argv += ['--following-context', str(args.following_context)]
                path, r = rain_window()
                if not r['spatial_reuse_diagnostic']['spatial_reuse_verified']:
                    raise ValueError(f'Rain spatial reuse failed: {d}')
                windows.append(path)
                report['rain_windows'].append(r)
                save()
        finally:
            sys.argv = argv
        report['phases']['rain_windows_once'] = time.monotonic()-tick
        tick = time.monotonic()
        nldas = None if baseline else operator(root/'forcing/static/remapping/nwm_conus_1km/nldas2_bilinear.nc')
        prism = operator(root/'forcing/static/remapping/nwm_conus_1km/prism_bilinear.nc')
        with Dataset(root/'nwm/static/forcing_grid/nwm_conus_1km_elevation.nc') as ds:
            terrain = field(ds, 'elevation')
        ny, nx = terrain.shape
        with Dataset(root/'forcing/static/nldas2/NLDAS_elevation.nc4') as ds:
            nz = field(ds, 'NLDAS_elev').ravel()
        with Dataset(root/'forcing/static/prism/prism_an_4km_elevation.nc') as ds:
            pz = field(ds, 'elevation').ravel()
        native = []
        baseline_temperature_paths = []
        for d in pd.date_range(days[0]-pd.Timedelta(days=3), days[-1]+pd.Timedelta(days=3)):
            if baseline:
                path = archive(d)
                receipt = source_baseline_receipt(path)
                pins[path], pins[receipt] = fingerprint(path), fingerprint(receipt)
                baseline_temperature_paths.append(path)
                continue
            path = root/'forcing/inputs/nasa/nldas2/fora0125_hourly_v2.0'/d.strftime('%Y/NLDAS_FORA0125_H.A%Y%m%d.020.nc')
            pins[path] = fingerprint(path)
            with Dataset(path) as ds:
                stamps = pd.DatetimeIndex(num2date(ds['time'][:], ds['time'].units, only_use_cftime_datetimes=False))
                assert stamps.equals(pd.date_range(d, periods=24, freq='h'))
                assert ds['Tair'].units == 'K'
                native.append(temperature_at_elevation(field(ds, 'Tair').reshape(24, -1), nz, 0).astype('f4'))
        native = np.empty((0, 0), dtype='f4') if baseline else np.concatenate(native)
        if baseline:
            report['thermal_reference'] = 'accepted_filled_source_baseline_temperature'
        labels = pd.date_range(days[0]-pd.Timedelta(days=2), days[-1]+pd.Timedelta(days=3))
        targets = {n: [] for n in ('tmin', 'tmax')}
        unconstrained_prefix = 0
        for d in labels:
            if args.prism_start_edge and d < pd.Timestamp('1981-01-01'):
                unconstrained_prefix += 1
                for values in targets.values():
                    values.append(np.full(pz.shape, np.nan))
                continue
            for name, values in targets.items():
                path = prism_root/name/d.strftime(f'%Y/%m/prism_{name}_us_25m_%Y%m%d.nc')
                pins[path] = fingerprint(path)
                with Dataset(path) as ds:
                    assert ds[name].units == 'degC'
                    values.append(temperature_at_elevation(field(ds, name).ravel()+273.15, pz, 0))
        targets = {k: np.asarray(v) for k, v in targets.items()}
        if args.prism_start_edge:
            report['thermal_archive_edge'] = {
                'policy': 'one_sided_available_prism_windows',
                'unconstrained_prefix_windows': unconstrained_prefix,
                'first_prism_label': '1981-01-01',
                'unavailable_labels': [str(d.date()) for d in labels[:unconstrained_prefix]],
                'synthetic_prism_targets': False,
            }
        candidates = [scratch/path.name for path in original]
        for src, dst in zip(original, candidates, strict=True):
            shutil.copy2(src, dst)
        report['phases']['thermal_preparation_and_initial_copy'] = time.monotonic()-tick
        tick = time.monotonic()
        with ExitStack() as stack:
            old = [stack.enter_context(Dataset(p)) for p in original]
            out = [stack.enter_context(Dataset(p, 'r+')) for p in candidates] if args.tile_workers == 1 else []
            rain = [stack.enter_context(Dataset(p)) for p in windows]
            for i, ds in enumerate(old):
                stamps = pd.DatetimeIndex(num2date(ds['time'][:], ds['time'].units, only_use_cftime_datetimes=False))
                assert stamps.equals(pd.date_range(days[i], periods=24, freq='h'))
                for hour in range(24):
                    w, index = (i, hour+11) if hour < 13 else (i+1, hour-13)
                    assert num2date(rain[w]['time'][index], rain[w]['time'].units) == stamps[hour]
            if args.tile_workers > 1:
                from combined_repair_tiles import run_tiles

                remaining = {(y, min(y+256, ny), x, min(x+256, nx))
                             for y in range(0, ny, 256) for x in range(0, nx, 256)}
                report['assembled_chunks'] = [0]*len(candidates)
                report['streamed_tiles'] = True
                with ExitStack() as tile_stack:
                    assembled = [tile_stack.enter_context(h5py.File(p, 'r+')) for p in candidates]

                    def record_tile(metrics):
                        rectangle = tuple(metrics[k] for k in ('row_start', 'row_stop', 'column_start', 'column_stop'))
                        if rectangle not in remaining or len(metrics['files']) != len(assembled):
                            raise ValueError('Unexpected/duplicate tile ownership')
                        for i, (out_file, tile) in enumerate(zip(assembled, metrics['files'], strict=True)):
                            report['assembled_chunks'][i] += copy_tile_chunks(out_file, (*rectangle, tile))
                        remaining.remove(rectangle)
                        allocated = sum(p.stat().st_blocks*512 for p in scratch.parent.rglob('*') if p.is_file())
                        report['peak_sampled_scratch_bytes'] = max(report.get('peak_sampled_scratch_bytes', 0), allocated)
                        # All compressed chunks passed readback; only our own
                        # regenerable tile intermediates are removed.
                        for tile in metrics['files']:
                            Path(tile).unlink()
                        metrics['consumed_into_candidates'] = True
                        report['tiles'].append(metrics)
                        save()
                        print(json.dumps(metrics), flush=True)

                    run_tiles(root, scratch, native, targets, terrain, original, windows,
                              args.tile_workers, record_tile, method=args.thermal_method,
                              unconstrained_prefix=unconstrained_prefix,
                              baseline_temperature_paths=baseline_temperature_paths or None)
                    if remaining:
                        raise ValueError('Missing final tiles')
            for y in (range(0, ny, 256) if args.tile_workers == 1 else []):
                begin = time.monotonic()
                end = min(ny, y+256)
                sl, z = slice(y*nx, end*nx), terrain[y:end].ravel()
                base = remap_reference_temperature(nldas[sl], native, z).astype('f4')
                base = base[13:13+24*len(labels)].reshape(len(labels), 24, -1)
                lo, hi = [remap_reference_temperature(prism[sl], targets[k], z) for k in ('tmin', 'tmax')]
                valid = (np.isfinite(base).all(axis=(0, 1)) & np.isfinite(lo).all(axis=0)
                         & np.isfinite(hi).all(axis=0) & (hi >= lo).all(axis=0))
                metrics = {'row_start': y, 'row_stop': end, 'source_valid_cells': int(valid.sum()),
                           'remap_seconds': time.monotonic()-begin, 'thermal_seconds': 0.,
                           'write_coupling_seconds': 0.}
                corrected = None
                calc = time.monotonic()
                if args.mode == 'combined' and valid.any():
                    corrected, _ = correct_temperature(base[:, :, valid], lo[:, valid], hi[:, valid], args.thermal_method)
                metrics['thermal_seconds'] += time.monotonic()-calc
                for i in range(args.days):
                    calc = time.monotonic()
                    if args.mode == 'separate' and valid.any():
                        single, _ = correct_temperature(base[i:i+6, :, valid], lo[i:i+6, valid], hi[i:i+6, valid], args.thermal_method)
                        temperature = calendar_from_windows(single, 2)
                    elif valid.any():
                        temperature = calendar_from_windows(corrected, i+2)
                    metrics['thermal_seconds'] += time.monotonic()-calc
                    write = time.monotonic()
                    key = (slice(None), slice(y, end), slice(None))
                    fields = {n: field(old[i], n, key).reshape(24, -1) for n in ('T2D', 'Q2D', 'PSFC', 'LWDOWN')}
                    if valid.any():
                        good = np.logical_and.reduce([np.isfinite(a[:, valid]).all(axis=0) for a in fields.values()])
                        positions = np.flatnonzero(valid)[good]
                        selected = {n: a[:, positions] for n, a in fields.items()}
                        changed = coupled(selected['T2D'], selected['Q2D'], selected['PSFC'], selected['LWDOWN'], temperature[:, good])
                        rh0 = relative_humidity_from_specific_humidity(selected['Q2D'], selected['T2D'], selected['PSFC'], phase='water')
                        rh1 = relative_humidity_from_specific_humidity(changed['Q2D'], changed['T2D'], selected['PSFC'], phase='water')
                        np.testing.assert_allclose(rh0, rh1, rtol=1e-10, atol=1e-12)
                        reverse = coupled(changed['T2D'], changed['Q2D'], selected['PSFC'], changed['LWDOWN'], selected['T2D'])
                        np.testing.assert_allclose(reverse['LWDOWN'], selected['LWDOWN'], rtol=1e-10, atol=1e-10)
                        for n, values in changed.items():
                            assert np.isfinite(values).all() and (values >= 0).all()
                            fields[n][:, positions] = values
                    if args.mode == 'combined':
                        fields['RAINRATE'] = rain_values(old[i], rain[i:i+2], key)
                    for n, value in fields.items():
                        if n == 'PSFC':
                            continue
                        values = value.reshape(24, end-y, nx).astype('f4')
                        out[i][n][key] = np.ma.masked_invalid(values)
                        np.testing.assert_array_equal(field(out[i], n, key).astype('f4'), values)
                    metrics['write_coupling_seconds'] += time.monotonic()-write
                report['tiles'].append(metrics)
                save()
                print(json.dumps(metrics), flush=True)
            for ds in out:
                ds.prism_reconciliation_accepted = 'false'
                ds.diagnostic_only = 'Combined repair benchmark; inherited lineage/QC not production-valid'
        report['phases']['thermal_and_combined_writer'] = time.monotonic()-tick
        if args.tile_workers > 1:
            tick = time.monotonic()
            for candidate in candidates:
                with Dataset(candidate, 'r+') as ds:
                    ds.prism_reconciliation_accepted = 'false'
                    ds.diagnostic_only = 'Parallel combined repair benchmark; inherited lineage/QC not production-valid'
            report['phases']['compressed_tile_assembly'] = time.monotonic()-tick
        tick = time.monotonic()
        if args.mode == 'separate':
            for i, candidate in enumerate(candidates):
                staged = scratch/(candidate.name+'.rain-stage')
                shutil.copy2(candidate, staged)
                with Dataset(original[i]) as src, Dataset(staged, 'r+') as out, Dataset(windows[i]) as a, Dataset(windows[i+1]) as b:
                    for y in range(0, ny, 256):
                        key = (slice(None), slice(y, min(y+256, ny)), slice(None))
                        values = rain_values(src, [a, b], key).reshape(24, min(y+256, ny)-y, nx).astype('f4')
                        out['RAINRATE'][key] = np.ma.masked_invalid(values)
                        np.testing.assert_array_equal(field(out, 'RAINRATE', key).astype('f4'), values)
                # Replace only our own scratch intermediate, never a live file.
                staged.replace(candidate)
        report['phases']['separate_rain_copy_write'] = time.monotonic()-tick
        tick = time.monotonic()
        for i in range(1, args.days):
            with Dataset(candidates[i-1]) as a, Dataset(candidates[i]) as b, Dataset(windows[i]) as w:
                for y in range(0, ny, 256):
                    sl = slice(y, min(y+256, ny))
                    total = (field(a, 'RAINRATE', (slice(13, 24), sl, slice(None))).sum(axis=0)
                             +field(b, 'RAINRATE', (slice(0, 13), sl, slice(None))).sum(axis=0))*3600
                    expected = field(w, 'reused_target_mm', (sl, slice(None)))
                    mask = np.asarray(w['spatial_reuse_mask'][sl], dtype=bool)
                    assert np.isfinite(total[mask]).all()
                    assert np.all(abs(total[mask]-expected[mask]) <= 1e-5+1e-6*expected[mask])
        for src, candidate in zip(original, candidates, strict=True):
            report['files'].append({'candidate': str(output/candidate.name),
                                    'unchanged_chunks_verified': audit_unchanged(src, candidate)})
        report['phases']['final_window_and_payload_audit'] = time.monotonic()-tick
        if any(fingerprint(path) != pin for path, pin in pins.items()):
            raise ValueError('Inputs changed during trial')
        tick = time.monotonic()
        for candidate in candidates:
            part = output/(candidate.name+'.part')
            shutil.copy2(candidate, part)
            part.replace(output/candidate.name)
        report['phases']['retain_diagnostic_candidates'] = time.monotonic()-tick
        report['status'] = 'completed_diagnostic'
        save()
    except Exception as exc:
        report.update(status='failed', error=repr(exc))
        save()
        raise


def rain_values(original, windows, key):
    """Use verified PRISM-connected cells; retain same-hour originals elsewhere."""
    old = field(original, 'RAINRATE', key)
    sl = key[1:]
    a, b = windows
    expected = np.concatenate((field(a, 'RAINRATE', (slice(11, 24), *sl)),
                               field(b, 'RAINRATE', (slice(0, 11), *sl))))
    mask = np.concatenate((np.broadcast_to(np.asarray(a['spatial_reuse_mask'][sl], dtype=bool), (13, *old.shape[1:])),
                           np.broadcast_to(np.asarray(b['spatial_reuse_mask'][sl], dtype=bool), (11, *old.shape[1:]))))
    result = np.where(mask, expected, old)
    np.testing.assert_array_equal(np.isfinite(result), np.isfinite(old))
    assert (result[np.isfinite(result)] >= 0).all()
    return result.reshape(24, -1)


if __name__ == '__main__':
    main()
