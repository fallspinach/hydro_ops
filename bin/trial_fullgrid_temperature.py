"""Isolated CONUS tiled fast_8 thermal trial; never publishes production files."""
import argparse
import json
import os
import shutil
import time
from pathlib import Path

import numpy as np
import pandas as pd
from netCDF4 import Dataset, num2date
from scipy.sparse import coo_matrix

from hydro_ops.forcing.physics import (
    relative_humidity_from_specific_humidity,
    temperature_at_elevation,
)
from hydro_ops.forcing.temperature_candidates import (
    correct_temperature,
    remap_reference_temperature,
)
from hydro_ops.forcing.temperature_refresh import coupled, unchanged_payloads


def field(ds, name, key=slice(None)):
    return np.ma.asarray(ds[name][key], dtype='f8').filled(np.nan)


def operator(path):
    with Dataset(path) as ds:
        return coo_matrix((np.asarray(ds['remap_matrix'][:, 0]),
            (np.asarray(ds['dst_address'][:], dtype='i8')-1,
             np.asarray(ds['src_address'][:], dtype='i8')-1)),
            shape=(len(ds.dimensions['dst_grid_size']), len(ds.dimensions['src_grid_size']))).tocsr()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--day', required=True)
    p.add_argument('--rows', type=int, default=16)
    p.add_argument('--row-start', type=int, default=0)
    p.add_argument('--row-stop', type=int)
    p.add_argument('--method', choices=['fast_8', 'fast_8_vectorized', 'independent'], default='fast_8')
    args = p.parse_args()
    if args.rows < 1:
        p.error('rows must be positive')
    root = Path(os.environ['HYDRO_OPS_PROJECT_ROOT'])
    job = os.environ['SLURM_JOB_ID']
    day = pd.Timestamp(args.day)
    output = root/'forcing/work'/f'thermal-fullgrid-{day:%Y%m%d}-{job}'
    output.mkdir(parents=True, exist_ok=False)
    scratch = Path(f"/scratch/{os.environ['SLURM_JOB_USER']}/job_{job}/thermal-trial")
    scratch.mkdir(parents=True, exist_ok=False)
    report = {'status': 'running', 'production_modified': False, 'scientific_acceptance': False,
              'day': str(day.date()), 'method': args.method, 'tiles': [],
              'scope': 'NLDAS-only reconstructed T; archived RH/emission factor preserved; rain unchanged'}
    started = time.monotonic()
    def save():
        report['elapsed_seconds'] = time.monotonic()-started
        part = output/'report.json.part'
        part.write_text(json.dumps(report, indent=2)+'\n')
        part.replace(output/'report.json')
    save()
    try:
        nldas = operator(root/'forcing/static/remapping/nwm_conus_1km/nldas2_bilinear.nc')
        prism = operator(root/'forcing/static/remapping/nwm_conus_1km/prism_bilinear.nc')
        with Dataset(root/'nwm/static/forcing_grid/nwm_conus_1km_elevation.nc') as ds:
            terrain = field(ds, 'elevation')
        ny, nx = terrain.shape
        end = ny if args.row_stop is None else args.row_stop
        if not 0 <= args.row_start < end <= ny:
            raise ValueError('Invalid row ownership')
        report.update(row_start=args.row_start, row_stop=end, tile_rows=args.rows)
        with Dataset(root/'forcing/static/nldas2/NLDAS_elevation.nc4') as ds:
            nz = field(ds, 'NLDAS_elev').ravel()
        with Dataset(root/'forcing/static/prism/prism_an_4km_elevation.nc') as ds:
            pz = field(ds, 'elevation').ravel()
        native = []
        for d in pd.date_range(day-pd.Timedelta(days=3), day+pd.Timedelta(days=3)):
            path = root/'forcing/inputs/nasa/nldas2/fora0125_hourly_v2.0'/d.strftime('%Y/NLDAS_FORA0125_H.A%Y%m%d.020.nc')
            with Dataset(path) as ds:
                stamps = pd.DatetimeIndex(num2date(ds['time'][:], ds['time'].units, only_use_cftime_datetimes=False))
                assert stamps.equals(pd.date_range(d, periods=24, freq='h'))
                assert ds['Tair'].units == 'K'
                native.append(temperature_at_elevation(field(ds, 'Tair').reshape(24, -1), nz, 0).astype('f4'))
        native = np.concatenate(native)
        labels = pd.date_range(day-pd.Timedelta(days=2), day+pd.Timedelta(days=3))
        targets = {name: [] for name in ('tmin', 'tmax')}
        for d in labels:
            for name, values in targets.items():
                path = root/'forcing/inputs/oregon_state/prism/an/4km/daily'/name/d.strftime(f'%Y/%m/prism_{name}_us_25m_%Y%m%d.nc')
                with Dataset(path) as ds:
                    assert ds[name].units == 'degC'
                    values.append(temperature_at_elevation(field(ds, name).ravel()+273.15, pz, 0))
        targets = {k: np.asarray(v) for k, v in targets.items()}
        source = root/'forcing/outputs/conus/retro/hourly'/day.strftime('%Y/%m/%Y%m%d.LDASIN_DOMAIN1')
        candidate = scratch/source.name
        shutil.copy2(source, candidate)
        report['preparation_seconds'] = time.monotonic()-started
        with Dataset(source) as old, Dataset(candidate, 'r+') as out:
            stamps = pd.DatetimeIndex(num2date(old['time'][:], old['time'].units, only_use_cftime_datetimes=False))
            assert stamps.equals(pd.date_range(day, periods=24, freq='h'))
            assert old['T2D'].shape == (24, ny, nx)
            for y in range(args.row_start, end, args.rows):
                tick = time.monotonic()
                stop = min(end, y+args.rows)
                sl = slice(y*nx, stop*nx)
                z = terrain[y:stop].ravel()
                base = remap_reference_temperature(nldas[sl], native, z).astype('f4')
                # First label starts at previous date 13Z. Six right-closed days.
                base = base[13:157].reshape(6, 24, -1)
                lo, hi = [remap_reference_temperature(prism[sl], targets[k], z) for k in ('tmin', 'tmax')]
                fields = {n: field(old, n, (slice(None), slice(y, stop), slice(None))).reshape(24, -1)
                          for n in ('T2D', 'Q2D', 'PSFC', 'LWDOWN')}
                valid = (np.isfinite(base).all(axis=(0, 1)) & np.isfinite(lo).all(axis=0)
                         & np.isfinite(hi).all(axis=0) & (hi >= lo).all(axis=0)
                         & (np.asarray(nldas[sl].sum(axis=1)).ravel() > .999)
                         & (np.asarray(prism[sl].sum(axis=1)).ravel() > .999))
                for a in fields.values():
                    valid &= np.isfinite(a).all(axis=0)
                remap_seconds = time.monotonic()-tick
                calc = time.monotonic()
                metrics = {'row_start': y, 'row_stop': stop, 'corrected_cells': int(valid.sum())}
                if valid.any():
                    adjusted, _ = correct_temperature(base[:, :, valid], lo[:, valid], hi[:, valid], args.method)
                    # Calendar day: 00–12 from label day, 13–23 from label day+1.
                    target = np.concatenate((adjusted[2, 11:], adjusted[3, :11]))
                    selected = {n: a[:, valid] for n, a in fields.items()}
                    changed = coupled(selected['T2D'], selected['Q2D'], selected['PSFC'], selected['LWDOWN'], target)
                    rh0 = relative_humidity_from_specific_humidity(selected['Q2D'], selected['T2D'], selected['PSFC'], phase='water')
                    rh1 = relative_humidity_from_specific_humidity(changed['Q2D'], target, selected['PSFC'], phase='water')
                    np.testing.assert_allclose(rh0, rh1, rtol=1e-10, atol=1e-12)
                    reverse = coupled(target, changed['Q2D'], selected['PSFC'], changed['LWDOWN'], selected['T2D'])
                    np.testing.assert_allclose(reverse['LWDOWN'], selected['LWDOWN'], rtol=1e-10, atol=1e-10)
                    metrics.update(tmin_undershoot_K=float(np.maximum(lo[2:4, valid]-adjusted[2:4].min(axis=1), 0).max()),
                                   tmax_overshoot_K=float(np.maximum(adjusted[2:4].max(axis=1)-hi[2:4, valid], 0).max()),
                                   max_added_jump_K=float(abs(np.diff((adjusted-base[:, :, valid]).reshape(-1, valid.sum()), axis=0)[47:95]).max()))
                    for n, value in changed.items():
                        assert np.isfinite(value).all()
                        assert (value > 0).all() if n == 'T2D' else (value >= 0).all()
                        fields[n][:, valid] = value
                metrics.update(remap_seconds=remap_seconds, correction_coupling_seconds=time.monotonic()-calc)
                write = time.monotonic()
                for n in ('T2D', 'Q2D', 'LWDOWN'):
                    values = fields[n].reshape(24, stop-y, nx).astype('f4')
                    out[n][:, y:stop] = np.ma.masked_invalid(values)
                    np.testing.assert_array_equal(field(out, n, (slice(None), slice(y, stop), slice(None))).astype('f4'), values)
                metrics['write_verify_seconds'] = time.monotonic()-write
                report['tiles'].append(metrics)
                save()
                print(json.dumps(metrics), flush=True)
            out.thermal_trial_method = f'{args.method}; diagnostic only; 13-12 UTC constraint; 00-23 UTC grouping'
        audit = time.monotonic()
        report['unchanged_payload_chunks'] = unchanged_payloads(source, candidate)
        report['payload_audit_seconds'] = time.monotonic()-audit
        shutil.copy2(candidate, output/candidate.name)
        report.update(status='completed_diagnostic', candidate=str(output/candidate.name))
        save()
    except Exception as exc:
        report.update(status='failed', error=repr(exc))
        save()
        raise


if __name__ == '__main__':
    main()
