"""Compare fast T reconstruction to actual daily CDO/thermodynamic production path."""
import json
import os
import subprocess
import time
from datetime import date
from pathlib import Path

import numpy as np
from netCDF4 import Dataset, num2date
from trial_fullgrid_temperature import field, operator

from hydro_ops.forcing.complete_day import _load_source_day, _write_native_batch, utc_hours
from hydro_ops.forcing.hybrid import HybridWeights
from hydro_ops.forcing.operations import OperationalLayout
from hydro_ops.forcing.physics import temperature_at_elevation
from hydro_ops.forcing.rain_repair_writer import fingerprint
from hydro_ops.forcing.source_selection import select_hourly_source
from hydro_ops.forcing.temperature_candidates import remap_reference_temperature
from hydro_ops.forcing.thermodynamic_hour import build_remap_command
from hydro_ops.forcing.thermodynamics import finalize_target_state
from hydro_ops.forcing.weights import validate_weight_manifest

DATES = ['2021-10-25', '2025-05-15', '2026-04-12', '2026-04-13']


def main():
    day = date.fromisoformat(DATES[int(os.environ['SLURM_ARRAY_TASK_ID'])])
    root = Path(os.environ['HYDRO_OPS_PROJECT_ROOT'])
    job = os.environ['SLURM_JOB_ID']
    output = root/'forcing/work'/f'modern-temperature-equivalence-{job}.json'
    scratch = Path(f"/scratch/{os.environ['SLURM_JOB_USER']}/job_{job}/temperature-equivalence")
    scratch.mkdir(parents=True, exist_ok=False)
    report = {'status': 'running', 'day': str(day), 'production_modified': False,
              'scientific_acceptance': False, 'hours': [], 'tolerance_K': .001,
              'default_hybrid_weights': HybridWeights().__dict__,
              'scope': 'NLDAS-selected daily baseline before PRISM and donor filling; not nonzero hybrid weights or HRRR fallback'}
    started = time.monotonic()
    def save():
        report['elapsed_seconds'] = time.monotonic()-started
        output.write_text(json.dumps(report, indent=2)+'\n')
    save()
    try:
        layout = OperationalLayout.project_defaults(root)
        hours = utc_hours(day)
        selected = [select_hourly_source(h, layout.nldas2_root, layout.hrrr_root) for h in hours]
        report['selected_products'] = [s.product for s in selected]
        if any(s.product != 'nldas2' for s in selected):
            raise ValueError('NLDAS reconstruction not applicable to selected fallback source')
        archive = root/'forcing/outputs/conus/retro/hourly'/day.strftime('%Y/%m/%Y%m%d.LDASIN_DOMAIN1')
        mask_path = root/'nwm/static/operational/nwm.v3.1.6/domain/wrfinput_CONUS_NLDAS2.nc'
        paths = {s.path for s in selected} | {archive, layout.target_grid, layout.remap_grid,
                layout.target_elevation, layout.nldas2_elevation, layout.nldas2_bilinear, mask_path}
        pins = {p: fingerprint(p) for p in paths}
        report['inputs'] = {str(p): list(v) for p, v in pins.items()}
        with Dataset(archive) as ds:
            report['archive_source_metadata'] = {n: str(ds.getncattr(n)) for n in ds.ncattrs()
                                                  if n.startswith('hybrid') or n in ('forcing_source', 'forcing_source_id')}
            if getattr(ds, 'forcing_source', '') != 'nldas2':
                raise ValueError('Archive provenance does not establish NLDAS baseline')
        validate_weight_manifest(selected[0].path, 'nldas2', layout.target_grid, layout.nldas2_bilinear)
        source, elevation = _load_source_day(selected, layout.nldas2_elevation, 'NLDAS_elev')
        native, remapped = scratch/'native.nc', scratch/'remapped.nc'
        try:
            reference = temperature_at_elevation(np.asarray(source['air_temperature'].values), elevation, 0.).astype('f4').reshape(24, -1)
            _write_native_batch(source, elevation, 'nldas2', native)
        finally:
            source.close()
        tick = time.monotonic()
        subprocess.run(build_remap_command('cdo', layout.remap_grid, layout.nldas2_bilinear,
                                           native, remapped), check=True, capture_output=True, text=True)
        report['production_remap_seconds'] = time.monotonic()-tick
        weights = operator(layout.nldas2_bilinear)
        with Dataset(layout.target_elevation) as ds:
            terrain = field(ds, 'elevation')
        with Dataset(mask_path) as ds:
            active = np.asarray(ds['XLAND'][:]).squeeze() == 1
        with Dataset(layout.target_grid) as ds:
            grid_active = np.asarray(ds['active_domain'][:], dtype=bool)
        ny, nx = terrain.shape
        metrics = [{'hour': h, 'compared': 0, 'active_compared': 0, 'mask_difference': 0,
                    'active_mask_difference': 0, 'both_missing_active': 0,
                    'max_abs_K': 0., 'sum_abs_K': 0.} for h in range(24)]
        with Dataset(remapped) as ds:
            stamps = list(num2date(ds['time'][:], ds['time'].units))
            assert [(s.year, s.month, s.day, s.hour) for s in stamps] == [(h.year, h.month, h.day, h.hour) for h in hours]
            for y in range(0, ny, 256):
                end = min(y+256, ny)
                z = terrain[y:end]
                fast = remap_reference_temperature(weights[y*nx:end*nx], reference, z.ravel()).astype('f4').reshape(24, end-y, nx)
                for h, m in enumerate(metrics):
                    key = (h, slice(y, end), slice(None))
                    values = [field(ds, n, key) for n in ('reference_temperature', 'reference_pressure', 'relative_humidity', 'longwave_factor')]
                    state = finalize_target_state(*values, z, relative_humidity_tolerance=.10)
                    expected = np.where(grid_active[y:end], state.temperature, np.nan).astype('f4')
                    fast[h] = np.where(grid_active[y:end], fast[h], np.nan)
                    finite_a, finite_b = np.isfinite(fast[h]), np.isfinite(expected)
                    good = finite_a & finite_b
                    region = active[y:end]
                    error = abs(fast[h][good].astype('f8')-expected[good])
                    m['compared'] += int(good.sum())
                    m['active_compared'] += int((good & region).sum())
                    m['mask_difference'] += int((finite_a != finite_b).sum())
                    m['active_mask_difference'] += int(((finite_a != finite_b) & region).sum())
                    m['both_missing_active'] += int((~finite_a & ~finite_b & region).sum())
                    m['max_abs_K'] = max(m['max_abs_K'], float(error.max()) if error.size else 0.)
                    m['sum_abs_K'] += float(error.sum())
        for m in metrics:
            m['mean_abs_K'] = m['sum_abs_K']/max(m['compared'], 1)
        report['hours'] = metrics
        if any(m['mask_difference'] or m['max_abs_K'] > .001 or not m['active_compared'] for m in metrics):
            raise ValueError('Temperature or mask equivalence gate failed')
        if any(fingerprint(p) != v for p, v in pins.items()):
            raise ValueError('Inputs changed during comparison')
        report['status'] = 'passed_baseline_temperature_equivalence'
    except Exception as exc:
        report.update(status='needs_attention', error=repr(exc))
        raise
    finally:
        save()


if __name__ == '__main__':
    main()
