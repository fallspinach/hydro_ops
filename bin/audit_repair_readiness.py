"""Independent physical checks, basin diagnostics and exact isolated subsets."""
import argparse
import json
import os
import time
from datetime import UTC, datetime
from itertools import pairwise
from pathlib import Path

import numpy as np
from finish_parallel_repair_trials import task_job
from netCDF4 import Dataset, num2date
from prepare_cnrfc_hu18_test import digest, identity
from scipy.sparse import load_npz
from subset_nwm_forcing import subset
from trial_fullgrid_temperature import field, operator

from hydro_ops.forcing.physics import (
    cosgrove_atmospheric_emissivity,
    relative_humidity_from_specific_humidity,
    temperature_at_elevation,
)
from hydro_ops.forcing.temperature_candidates import remap_reference_temperature
from hydro_ops.nwm_masks import load_masks


def main():
    p = argparse.ArgumentParser(description=__doc__)
    selection = p.add_mutually_exclusive_group(required=True)
    selection.add_argument('--candidate-job', type=int)
    selection.add_argument('--candidate-array', type=int)
    selection.add_argument('--candidate-report', type=Path)
    p.add_argument('--output-directory', type=Path)
    p.add_argument('--candidate-task', type=int, default=0)
    p.add_argument('--equivalence-gate', type=Path, required=True)
    p.add_argument('--fullgrid', action='store_true', help='Audit all CONUS active cells and all eight fields')
    args = p.parse_args()
    if args.candidate_array:
        args.candidate_job = task_job(args.candidate_array, args.candidate_task)
    root = Path(os.environ['HYDRO_OPS_PROJECT_ROOT'])
    source_report = args.candidate_report or root/'forcing/work'/f'combined-repair-{args.candidate_job}'/'report.json'
    output = root/'forcing/work'/f'repair-readiness-{os.environ["SLURM_JOB_ID"]}'
    if args.output_directory:
        args.output_directory.resolve().relative_to((root/'forcing/work').resolve())
        output = args.output_directory
    output.mkdir(parents=True, exist_ok=False)
    r = json.loads(source_report.read_text())
    stream = r.get('stream', 'retro')
    if stream not in ('retro', 'nrt'):
        raise ValueError('Unsupported source stream')
    report = {'status': 'running', 'production_modified': False, 'scientific_acceptance': False,
              'candidate_report': str(source_report), 'domains': {}, 'review_required': ['basin rainfall distribution', 'temperature discontinuities and extrema']}
    started = time.monotonic()
    try:
        assert json.loads(args.equivalence_gate.read_text())['status'] == 'passed_96_hour_baseline_gate'
        assert r['status'] == 'completed_diagnostic'
        if 'modern_replay' in r:
            assert json.loads(Path(r['modern_replay']['report']).read_text())['status'] == 'completed_diagnostic'
        if args.fullgrid:
            with Dataset(root/'forcing/static/coverage/conus/nldas2_seven_met_static_envelope_v4.nc') as ds:
                full_active = np.asarray(ds['active'][:], bool)
            report['fullgrid'] = []
            for entry in r['files']:
                src = Path(entry['candidate'])
                day = datetime.strptime(src.name[:8], '%Y%m%d').replace(tzinfo=UTC)
                with Dataset(src) as ds:
                    stamps = num2date(ds['time'][:], ds['time'].units)
                    assert len(stamps) == 24
                    assert [s.strftime('%Y%m%d%H%M%S') for s in stamps] == [
                        day.strftime('%Y%m%d')+f'{h:02d}0000' for h in range(24)]
                    for h in range(24):
                        for name in ('T2D', 'PSFC', 'Q2D', 'LWDOWN', 'RAINRATE', 'SWDOWN', 'U2D', 'V2D'):
                            v = field(ds, name, (h, slice(None), slice(None)))[full_active]
                            assert np.isfinite(v).all(), (src.name, h, name, 'active holes')
                            if name in ('Q2D', 'LWDOWN', 'RAINRATE', 'SWDOWN'):
                                assert (v >= 0).all(), (src.name, h, name, 'negative')
                            if name == 'T2D':
                                assert ((v > 180) & (v < 340)).all()
                            if name == 'PSFC':
                                assert ((v > 10000) & (v < 120000)).all()
                            if name == 'Q2D':
                                assert (v < .1).all()
                report['fullgrid'].append({'file': str(src), 'hours': 24,
                    'active_cells': int(full_active.sum()), 'all_eight_fields_finite_physical': True})
        prism_weights = operator(root/'forcing/static/remapping/nwm_conus_1km/prism_bilinear.nc')
        with Dataset(root/'nwm/static/forcing_grid/nwm_conus_1km_elevation.nc') as ds:
            terrain = field(ds, 'elevation')
        with Dataset(root/'forcing/static/prism/prism_an_4km_elevation.nc') as ds:
            prism_z = field(ds, 'elevation').ravel()
        for domain in ('cnrfc', 'ucrb'):
            mask = root/f'nwm/static/domains/{domain}/parameters/domain_masks.nc'
            window, masks, _, _ = load_masks(mask)
            active = masks['model_mask']
            ys = slice(window.south_north_start, window.south_north_end+1)
            xs = slice(window.west_east_start, window.west_east_end+1)
            records = []
            weights = load_npz(root/'timeseries/static/cnrfc/forecast_basins/weights/forcing.npz') if domain == 'cnrfc' else None
            for entry in r['files']:
                src = Path(entry['candidate'])
                day = datetime.strptime(src.name[:8], '%Y%m%d').replace(tzinfo=UTC)
                dst = output/domain/'hourly'/day.strftime('%Y/%m')/src.name
                before, sha = identity(src), digest(src)
                receipt = subset(src, dst, mask)
                assert identity(src) == before and digest(src) == sha
                receipt.update(output_identity=identity(dst), candidate_sha256=sha,
                               kind='isolated_repair_ingestion_subset_not_production_acceptance')
                dst.with_name(dst.name+'.subset.json').write_text(json.dumps(receipt, indent=2)+'\n')
                comparison_root = Path(r['source_baseline_root']) if r.get('source_baseline_root') else root/f'forcing/outputs/conus/{stream}/hourly'
                old_path = comparison_root/day.strftime('%Y/%m')/src.name
                row = {'day': str(day.date()), 'path': str(dst), 'sha256': digest(dst), 'hourly': [],
                       'max_temperature_jump_K': 0., 'old_max_temperature_jump_K': 0.}
                prev = prev_old = None
                with Dataset(dst) as new, Dataset(old_path) as old:
                    for h in range(24):
                        vals = {n: field(new, n, (h, slice(None), slice(None))) for n in ('T2D', 'PSFC', 'Q2D', 'LWDOWN', 'RAINRATE')}
                        oldvals = {n: field(old, n, (h, ys, xs)) for n in vals}
                        for n, v in vals.items():
                            assert np.isfinite(v[active]).all(), n
                        t, q, pressure, lw, rain = [vals[n][active] for n in ('T2D', 'Q2D', 'PSFC', 'LWDOWN', 'RAINRATE')]
                        assert ((t > 180) & (t < 340)).all()
                        assert ((pressure > 10000) & (pressure < 120000)).all()
                        assert ((q >= 0) & (q < .1)).all() and (lw >= 0).all() and (rain >= 0).all()
                        oldt, oldq, oldp, oldlw = [oldvals[n][active] for n in ('T2D', 'Q2D', 'PSFC', 'LWDOWN')]
                        rh = relative_humidity_from_specific_humidity(q, t, pressure, phase='water')
                        rh0 = relative_humidity_from_specific_humidity(oldq, oldt, oldp, phase='water')
                        np.testing.assert_allclose(rh, rh0, atol=2e-6, rtol=1e-5)
                        factor = lw/(cosgrove_atmospheric_emissivity(t, q, pressure)*t**4)
                        factor0 = oldlw/(cosgrove_atmospheric_emissivity(oldt, oldq, oldp)*oldt**4)
                        np.testing.assert_allclose(factor, factor0, atol=1e-12, rtol=1e-5)
                        if prev is not None:
                            row['max_temperature_jump_K'] = max(row['max_temperature_jump_K'], float(abs(t-prev).max()))
                            row['old_max_temperature_jump_K'] = max(row['old_max_temperature_jump_K'], float(abs(oldt-prev_old).max()))
                        prev, prev_old = t, oldt
                        item = {'hour': h, 'active_mean_T_K': float(t.mean()), 'active_mean_P_mm': float(rain.mean()*3600),
                                'old_active_mean_P_mm': float(oldvals['RAINRATE'][active].mean()*3600)}
                        if weights is not None:
                            assert weights.shape[1] == vals['RAINRATE'].size
                            keep = np.isfinite(vals['RAINRATE'].ravel())
                            coverage = weights@keep.astype(float)
                            item['basin_P_mm'] = np.divide(weights@np.nan_to_num(vals['RAINRATE'].ravel())*3600,
                                coverage, out=np.full(coverage.shape, np.nan), where=coverage > 0).tolist()
                            item['basin_coverage'] = coverage.tolist()
                        row['hourly'].append(item)
                records.append(row)
            diagnostics = []
            gy, gx = np.mgrid[ys, xs]
            indexes = (gy*terrain.shape[1]+gx).ravel()
            regional_weights = prism_weights[indexes]
            for first, second in pairwise(records):
                label = datetime.fromisoformat(second['day'])
                with Dataset(first['path']) as a, Dataset(second['path']) as b:
                    temperatures = np.concatenate((field(a, 'T2D')[13:], field(b, 'T2D')[:13]))
                    rain = np.concatenate((field(a, 'RAINRATE')[13:], field(b, 'RAINRATE')[:13]))*3600
                    boundary_jump = abs(field(b, 'T2D')[0]-field(a, 'T2D')[-1])
                targets = []
                for name in ('tmin', 'tmax'):
                    path = Path(r.get('prism_root', root/'forcing/inputs/oregon_state/prism/an/4km/daily'))/name/label.strftime(f'%Y/%m/prism_{name}_us_25m_%Y%m%d.nc')
                    with Dataset(path) as ds:
                        reference = temperature_at_elevation(field(ds, name).ravel()+273.15, prism_z, 0.)
                    target = remap_reference_temperature(regional_weights, reference[None, :], terrain[ys, xs].ravel())[0].reshape(active.shape)
                    targets.append(target)
                lo, hi = targets
                good = active & np.isfinite(lo) & np.isfinite(hi) & np.isfinite(temperatures).all(axis=0)
                assert good.any()
                mn, mx = temperatures[:, good].min(axis=0), temperatures[:, good].max(axis=0)
                item = {'window': second['day'], 'cells': int(good.sum()),
                        'Tmin_mae_K': float(abs(mn-lo[good]).mean()), 'Tmax_mae_K': float(abs(mx-hi[good]).mean()),
                        'max_Tmin_undershoot_K': float(np.maximum(lo[good]-mn, 0).max()),
                        'max_Tmax_overshoot_K': float(np.maximum(mx-hi[good], 0).max()),
                        'calendar_boundary_max_jump_K': float(boundary_jump[active].max()),
                        'active_mean_window_rain_mm': float(rain[:, active].sum(axis=0).mean())}
                undershoot = np.maximum(lo[good]-mn, 0)
                item['Tmin_undershoot_quantiles_K'] = dict(zip(
                    ('p50', 'p95', 'p99', 'p999'),
                    np.quantile(undershoot, [.5, .95, .99, .999]).tolist(), strict=True))
                item['Tmin_undershoot_fraction_gt_K'] = {
                    str(limit): float(np.mean(undershoot > limit)) for limit in (.5, 1., 2.)}
                worst = int(np.argmax(undershoot))
                local_y, local_x = np.where(good)
                item['worst_Tmin_cell_conus_yx'] = [
                    int(local_y[worst]+ys.start), int(local_x[worst]+xs.start)]
                item['worst_Tmin_cell_hour_index_in_13_12_window'] = int(
                    np.argmin(temperatures[:, good][:, worst]))
                if weights is not None:
                    total = rain.sum(axis=0).ravel()
                    coverage = weights@np.isfinite(total).astype(float)
                    item['basin_window_rain_mm'] = np.divide(weights@np.nan_to_num(total), coverage,
                        out=np.full(coverage.shape, np.nan), where=coverage > 0).tolist()
                diagnostics.append(item)
            report['domains'][domain] = {'forcing_root': str(output/domain/'hourly'), 'files': records,
                                          'window_scientific_diagnostics': diagnostics}
            if weights is not None:
                metadata = json.loads((root/'timeseries/static/cnrfc/forecast_basins/weights/manifest.json').read_text())
                assert len(metadata['basins']) == weights.shape[0]
                report['domains'][domain]['basin_ids'] = metadata['basins']
        report['status'] = 'passed_ingestion_checks_scientific_review_pending'
    except Exception as exc:
        report.update(status='needs_attention', error=repr(exc))
        raise
    finally:
        report['elapsed_seconds'] = time.monotonic()-started
        (output/'report.json').write_text(json.dumps(report, indent=2)+'\n')


if __name__ == '__main__':
    main()
