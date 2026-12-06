"""Isolated CONUS timing-only I/O benchmark; NOT accepted forcing production.

Reuses legacy-window spatial totals and allocates with native NLDAS timing.
This measures a fast-path ceiling, not authorization to replace radar timing.
"""
import argparse
import json
import os
import time
from contextlib import ExitStack
from datetime import date, timedelta
from pathlib import Path

import numpy as np
from netCDF4 import Dataset, date2num, num2date
from scipy.spatial import cKDTree

from hydro_ops.forcing.precipitation_reconciliation import ConservativeOperator
from hydro_ops.forcing.prism_safeguards import (
    audit_direct_depth,
    direct_conservative_depth,
    weak_support_targets,
)
from hydro_ops.forcing.prism_time_windows import window_samples
from hydro_ops.forcing.rain_repair_writer import fingerprint
from hydro_ops.forcing.repair_batch import (
    approved_target_reconstruction,
    legacy_rain_source,
    receipt_acceptance_class,
    source_baseline_receipt,
    source_baseline_root,
    timing_fractions,
)


def field(variable, key):
    return np.ma.asarray(variable[key], dtype="f8").filled(np.nan)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--day", required=True, type=date.fromisoformat)
    parser.add_argument('--stream', choices=('retro', 'nrt'), default='retro')
    parser.add_argument("--tile-rows", type=int, default=128)
    parser.add_argument("--audit-current-prism", action="store_true")
    parser.add_argument("--work-suffix", default="")
    parser.add_argument("--export-reuse-mask", action="store_true")
    parser.add_argument('--timing-manifest', type=Path)
    parser.add_argument('--rebuild-prism-start-window', action='store_true')
    parser.add_argument('--rebuild-prism-target', action='store_true')
    parser.add_argument('--following-context', type=Path)
    parser.add_argument('--baseline-root', type=Path)
    parser.add_argument('--prism-root', type=Path, help='Explicit frozen PRISM snapshot')
    args = parser.parse_args()
    approved_target = approved_target_reconstruction(args.day, args.stream)
    if args.rebuild_prism_target and ((not approved_target and args.stream != 'nrt') or not args.audit_current_prism):
        parser.error('Target reconstruction requires an explicitly approved window and current PRISM audit')
    rebuild_target = args.rebuild_prism_start_window or args.rebuild_prism_target
    if args.baseline_root:
        if not args.audit_current_prism or args.following_context:
            parser.error('Source-built baseline requires audited targets without legacy context')
        rebuild_target = True
    if args.following_context:
        if args.day != date(2026, 4, 19) or args.stream != 'retro' or not args.audit_current_prism:
            parser.error('Read-only following context requires the audited April 19 retro window')
        rebuild_target = True
    if args.rebuild_prism_start_window and (args.day != date(1981, 1, 1)
                                           or not args.audit_current_prism):
        parser.error('Archive-start reconstruction is restricted to audited 1981-01-01')
    if args.tile_rows < 1:
        parser.error("Positive tile rows required")
    if args.export_reuse_mask and not args.audit_current_prism:
        parser.error('Reuse mask requires current PRISM audit')
    root = Path(os.environ["HYDRO_OPS_PROJECT_ROOT"])
    prism_root = args.prism_root or root/'forcing/inputs/oregon_state/prism/an/4km/daily'
    baseline = source_baseline_root(root, args.baseline_root) if args.baseline_root else None
    job = os.environ.get("HYDRO_OPS_CONSTRAINT_RUN_KEY", os.environ["SLURM_JOB_ID"])
    if args.work_suffix and (not args.work_suffix.isalnum()):
        parser.error("Work suffix must be alphanumeric")
    suffix = f"-{args.work_suffix}" if args.work_suffix else ""
    output = root / "forcing/work" / f"prism-window-retiming-{job}{suffix}"
    output.mkdir(exist_ok=False)
    scratch = Path(f"/scratch/{os.environ['SLURM_JOB_USER']}/job_{os.environ['SLURM_JOB_ID']}/prism-window-retiming-{job}{suffix}")
    scratch.mkdir(exist_ok=False)
    started = time.monotonic()
    report = {"status": "running", "day": str(args.day), "production_modified": False,
              "scientific_acceptance": False, "timing": "NLDAS-only diagnostic",
              "spatial_targets": "legacy-window totals, reuse eligibility not yet audited", "phases": {}}
    report_path = output / "report.json"
    report_path.write_text(json.dumps(report, indent=2))
    days = (args.day-timedelta(days=1), args.day)
    paths = [(baseline or root / f"forcing/outputs/conus/{args.stream}/hourly") / d.strftime(
        "%Y/%m/%Y%m%d.LDASIN_DOMAIN1") for d in days]
    if args.following_context:
        expected = root/'forcing/outputs/conus/nrt/hourly/2026/04/20260419.LDASIN_DOMAIN1'
        if args.following_context.resolve() != expected.resolve() or paths[-1].exists():
            raise ValueError('Context must be the NRT April 19 file, with no retro replacement')
        paths[-1] = expected
        with Dataset(expected) as ds:
            stamps = num2date(ds['time'][:], ds['time'].units)
            if ([(s.year, s.month, s.day, s.hour) for s in stamps]
                    != [(2026, 4, 19, h) for h in range(24)]
                    or getattr(ds, 'forcing_source', None) != 'nldas2'):
                raise ValueError('Following context must contain a full NLDAS-selected calendar day')
        report['read_only_following_context'] = str(expected)
        report['following_target_policy'] = 'rebuild from current PRISM; do not reuse NRT spatial total'
    live_paths = paths.copy()
    resolved = ([(p, None, (source_baseline_receipt(p),)) for p in live_paths] if baseline
                else [legacy_rain_source(p) for p in live_paths])
    paths = [item[0] for item in resolved]
    natives = [root / "forcing/inputs/nasa/nldas2/fora0125_hourly_v2.0" / d.strftime(
        "%Y/NLDAS_FORA0125_H.A%Y%m%d.020.nc") for d in days]
    pins = {p: fingerprint(p) for p in paths+natives+live_paths}
    for _, _, evidence in resolved:
        pins.update({p: fingerprint(p) for p in evidence})
    report['legacy_rain_sources'] = [str(p) for p in paths]
    if baseline:
        report.pop('legacy_rain_sources')
        report['source_baselines'] = [str(p) for p in paths]
    timing_paths = []
    timing_indices = []
    if args.timing_manifest:
        inventory = json.loads(args.timing_manifest.read_text())
        if inventory['status'] != 'prepared_diagnostic':
            raise ValueError('Incomplete composite timing cache')
        for stamp in window_samples(args.day, kind='precipitation_interval_end'):
            item = inventory['hours'][stamp.isoformat()]
            p = Path(item['path'])
            if list(fingerprint(p)) != item['identity']:
                raise ValueError('Composite timing cache changed')
            timing_paths.append(p)
            timing_indices.append(int(item.get('time_index', 0)))
            pins[p] = fingerprint(p)
        pins[args.timing_manifest] = fingerprint(args.timing_manifest)
        report['timing'] = 'Operational composite; NLDAS then uniform weak-profile fallback'
        report['timing_manifest'] = str(args.timing_manifest)
        report['timing_cells'] = [0, 0, 0]
    classes = []
    report['acceptance_class_evidence'] = []
    for p, live, (_, manifest, _) in zip(paths, live_paths, resolved, strict=True):
        if rebuild_target:
            classes.append('accepted_fallback')
            continue
        with Dataset(p) as ds:
            value = json.loads(getattr(ds, 'prism_acceptance_classes', '{}')).get(str(args.day))
        if value is None:
            value, evidence = receipt_acceptance_class(p, args.day, manifest=manifest, logical_calendar=live)
            pins.update({q: fingerprint(q) for q in evidence})
            report['acceptance_class_evidence'].append({'calendar': str(p), 'receipts': [str(q) for q in evidence]})
        classes.append(value)
    declared_class = classes[0] if classes[0] == classes[1] else None
    revalidate = 'requires_spatial_revalidation' in classes
    if revalidate and not args.audit_current_prism:
        raise ValueError('Missing legacy rain class requires current PRISM audit')
    report['declared_acceptance_class'] = declared_class
    edge_depth = None
    if rebuild_target:
        weights = root/'forcing/static/remapping/nwm_conus_1km/nwm_to_prism_conservative_masked.nc'
        op = ConservativeOperator.from_cdo(weights)
        with Dataset(weights) as ds:
            fraction = np.asarray(ds['dst_grid_frac'][:])
            area = np.asarray(ds['dst_grid_area'][:])*fraction
        with Dataset(paths[0]) as a, Dataset(paths[1]) as b:
            depth = (field(a['RAINRATE'], (slice(12, 24), slice(None), slice(None))).sum(0)
                     + field(b['RAINRATE'], (slice(0, 12), slice(None), slice(None))).sum(0))*3600
        prism_path = prism_root/'ppt'/args.day.strftime('%Y/%m/prism_ppt_us_25m_%Y%m%d.nc')
        pins[prism_path] = fingerprint(prism_path)
        with Dataset(prism_path) as ds:
            target = field(ds['ppt'], slice(None)).ravel()
        with Dataset(root/'nwm/static/operational/nwm.v3.1.6/domain/wrfinput_CONUS_NLDAS2.nc') as ds:
            active = np.asarray(ds['XLAND'][:]).squeeze() == 1
        incomplete = np.bincount(op.target_index[~np.isfinite(depth.ravel()[op.source_index])],
                                 minlength=op.target_size) > 0
        hard = (np.isfinite(target) & (fraction > 0) & ~incomplete
                & ~weak_support_targets(op, fraction, active, threshold=.1))
        direct, _ = direct_conservative_depth(np.where(hard, target, np.nan), op, area)
        edge_depth = np.where(np.isfinite(direct.reshape(depth.shape)),
                              direct.reshape(depth.shape), depth)
        report['archive_start_reconstruction' if args.rebuild_prism_start_window else 'target_reconstruction'] = {
            'policy': 'existing_direct_conservative_fallback',
            'prism': str(prism_path), 'legacy_total_reused': False,
            'publication_scope': ('1981 only; December 1980 half-window remains unchanged'
                                  if args.rebuild_prism_start_window else f'{args.day} PRISM window only'),
        }
    arrays = []
    for p in natives:
        with Dataset(p) as ds:
            assert ds["Rainf"].units == "kg m-2"
            arrays.append(field(ds["Rainf"], slice(None)))
            gx, gy = np.meshgrid(ds["lon"][:], ds["lat"][:])
    native = np.concatenate((arrays[0][13:], arrays[1][:13])).reshape(24, -1)
    del arrays
    tree = cKDTree(np.c_[gx.ravel(), gy.ravel()])
    report["phases"]["native_read"] = time.monotonic()-started
    tick = time.monotonic()
    path = scratch / "diagnostic-rain-window.nc"
    max_error = 0.0
    with ExitStack() as stack, Dataset(paths[0]) as a, Dataset(paths[1]) as b, Dataset(path, "w") as out:
        timing = [stack.enter_context(Dataset(p)) for p in timing_paths]
        for ds, index, wanted_stamp in zip(timing, timing_indices, window_samples(args.day, kind='precipitation_interval_end')):
            assert ds['RAINRATE'].units in ('kg/m^2/s', 'kg m-2 s-1')
            stamp = num2date(ds['time'][index], ds['time'].units)
            assert (stamp.year, stamp.month, stamp.day, stamp.hour) == (wanted_stamp.year, wanted_stamp.month, wanted_stamp.day, wanted_stamp.hour)
        shape = a["RAINRATE"].shape[1:]
        assert a["RAINRATE"].shape[0] == b["RAINRATE"].shape[0] == 24
        stamps = list(num2date(a["time"][:], a["time"].units))+list(num2date(b["time"][:], b["time"].units))
        wanted = window_samples(args.day, kind="precipitation_interval_end")
        assert [(s.year, s.month, s.day, s.hour) for s in stamps[13:37]] == [
            (s.year, s.month, s.day, s.hour) for s in wanted]
        for name, n in zip(("time", "y", "x"), (24, *shape), strict=True):
            out.createDimension(name, n)
        t = out.createVariable("time", "f8", ("time",))
        t.units = "seconds since 1970-01-01 00:00:00"
        t[:] = date2num([s.replace(tzinfo=None) for s in wanted], t.units)
        rain = out.createVariable("RAINRATE", "f4", ("time", "y", "x"),
            zlib=True, complevel=2, chunksizes=(1, min(128, shape[0]), min(128, shape[1])), fill_value=-9999.)
        rain.units = "kg m-2 s-1"
        target_var = out.createVariable("reused_target_mm", "f8", ("y", "x"), zlib=True)
        timing_var = out.createVariable('repair_timing_source', 'u1', ('y', 'x'), zlib=True) if timing else None
        out.production_accepted = "false"
        out.diagnostic_only = "NLDAS-only timing; no spatial reuse acceptance"
        for lo in range(0, shape[0], args.tile_rows):
            sl = slice(lo, min(lo+args.tile_rows, shape[0]))
            target = (field(a["RAINRATE"], (slice(12, 24), sl, slice(None))).sum(axis=0)
                      + field(b["RAINRATE"], (slice(0, 12), sl, slice(None))).sum(axis=0))*3600
            if edge_depth is not None:
                target = edge_depth[sl]
            lat = field(a["lat"], (sl, slice(None)))
            lon = field(a["lon"], (sl, slice(None)))
            _, donor = tree.query(np.c_[((lon.ravel()+180)%360)-180, lat.ravel()])
            p = native[:, donor]
            total = p.sum(axis=0)
            usable = np.isfinite(p).all(axis=0) & (p >= 0).all(axis=0) & (total >= .1)
            fractions = np.full_like(p, 1/24)
            fractions[:, usable] = p[:, usable]/total[usable]
            if timing:
                primary = np.stack([field(ds['RAINRATE'], (index, sl, slice(None))).ravel()*3600
                                    for ds, index in zip(timing, timing_indices, strict=True)])
                fractions, codes = timing_fractions(primary, p)
                timing_var[sl] = codes.reshape(target.shape)
                counts = np.bincount(codes, minlength=3)
                report['timing_cells'] = [a+int(b) for a, b in zip(report['timing_cells'], counts, strict=True)]
            corrected = (fractions*target.ravel()).reshape((24, *target.shape))/3600
            rain[:, sl, :] = np.ma.masked_invalid(corrected.astype("f4"))
            target_var[sl, :] = np.ma.masked_invalid(target)
    report["phases"]["read_allocate_compress"] = time.monotonic()-tick
    tick = time.monotonic()
    with Dataset(path) as ds:
        for lo in range(0, shape[0], args.tile_rows):
            sl = slice(lo, min(lo+args.tile_rows, shape[0]))
            actual = field(ds["RAINRATE"], (slice(None), sl, slice(None))).sum(axis=0)*3600
            target = field(ds["reused_target_mm"], (sl, slice(None)))
            np.testing.assert_array_equal(np.isfinite(actual), np.isfinite(target))
            good = np.isfinite(target)
            if good.any():
                error = abs(actual[good]-target[good])
                max_error = max(max_error, float(error.max()))
                assert np.all(error <= 1e-5 + 1e-6*target[good])
    report["phases"]["readback_total_audit"] = time.monotonic()-tick
    if args.audit_current_prism:
        tick = time.monotonic()
        weights = root / "forcing/static/remapping/nwm_conus_1km/nwm_to_prism_conservative_masked.nc"
        operator = ConservativeOperator.from_cdo(weights)
        with Dataset(path) as ds:
            depth = field(ds["reused_target_mm"], slice(None)).ravel()
        estimate = operator.apply(depth)
        prism_path = prism_root / "ppt" / args.day.strftime(
            "%Y/%m/prism_ppt_us_25m_%Y%m%d.nc")
        pins[prism_path] = fingerprint(prism_path)
        with Dataset(prism_path) as ds:
            target = field(ds["ppt"], slice(None)).ravel()
        with Dataset(weights) as ds:
            fraction = np.asarray(ds["dst_grid_frac"][:])
            area = np.asarray(ds["dst_grid_area"][:])*fraction
        incomplete = np.bincount(operator.target_index[~np.isfinite(depth[operator.source_index])],
                                 minlength=operator.target_size) > 0
        good = np.isfinite(target) & np.isfinite(estimate) & (fraction > 0) & ~incomplete
        with Dataset(root / "nwm/static/operational/nwm.v3.1.6/domain/wrfinput_CONUS_NLDAS2.nc") as ds:
            active = np.asarray(ds["XLAND"][:]).squeeze() == 1
        weak = weak_support_targets(operator, fraction, active, threshold=.1)
        hard = good & ~weak
        hard_error = abs(estimate[hard]-target[hard])
        error = estimate[good]-target[good]
        volume = float(np.sum(area[good]*target[good]))
        report["spatial_reuse_diagnostic"] = {
            "current_prism": str(prism_path), "complete_support_targets": int(good.sum()),
            "max_abs_mm": float(np.max(abs(error))),
            "mean_abs_mm": float(np.mean(abs(error))),
            "outside_strict_tolerance": int(np.sum(abs(error) > .01+.001*target[good])),
            "hard_targets": int(hard.sum()),
            "hard_outside_strict_tolerance": int(np.sum(hard_error > .01+.001*target[hard])),
            "hard_max_abs_mm": float(np.max(hard_error)),
            "relative_covered_volume_error": float(np.sum(area[good]*error)/volume) if volume else None,
            "acceptance": "diagnostic only; weak-support eligibility and prior acceptance class must be reconciled"}
        # A direct conservative fallback does not promise a pointwise round-trip
        # fit on the PRISM grid. Verify its prescribed NWM totals and volume,
        # rather than silently weakening the strict-fit tolerance.
        direct = None
        if declared_class == 'accepted_fallback' or revalidate:
            direct = audit_direct_depth(depth, np.where(hard, target, np.nan), operator, area)
        eligible = ((declared_class == 'accepted_strict' and not np.any(hard_error > .01+.001*target[hard]))
                    or (declared_class == 'accepted_fallback' and direct['accepted']))
        if revalidate:
            eligible = bool(hard.any() and (not np.any(hard_error > .01+.001*target[hard])
                                           or direct['accepted']))
            report['spatial_reuse_diagnostic']['legacy_class_revalidated'] = True
        report['spatial_reuse_diagnostic'].update(
            declared_acceptance_class=declared_class,
            direct_conservative_audit=direct,
            spatial_reuse_verified=bool(eligible),
            acceptance='Spatial-total diagnostic only; timing, outside-PRISM behavior and publication not accepted')
        if args.export_reuse_mask:
            # Only replace precipitation connected to the verified PRISM target
            # footprint. Calendar assembly retains original hours elsewhere.
            covered = np.bincount(operator.source_index[hard[operator.target_index]],
                                  minlength=operator.source_size) > 0
            with Dataset(path, 'r+') as ds:
                mask = ds.createVariable('spatial_reuse_mask', 'u1', ('y', 'x'), zlib=True)
                mask[:] = covered.reshape(shape)
        report["phases"]["current_prism_spatial_check"] = time.monotonic()-tick
    if any(fingerprint(p) != pin for p, pin in pins.items()):
        raise ValueError("Inputs changed during diagnostic")
    report.update(status="completed_benchmark_only", max_total_error_mm=max_error,
                  scratch_candidate_bytes=path.stat().st_size,
                  elapsed_seconds=time.monotonic()-started,
                  note="Scratch candidate not published; excludes final eight-field copy, subsets and summaries.")
    report_path.write_text(json.dumps(report, indent=2))
    print(json.dumps(report), flush=True)
    return path, report


if __name__ == "__main__":
    main()
