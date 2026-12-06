"""Read-only comparison of an alternative hourly CSV and accepted basin forcing."""
import calendar
import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd
from netCDF4 import Dataset, num2date
from scipy.stats import linregress, theilslopes


def metrics(ours, alternative):
    a, b = np.asarray(ours, float), np.asarray(alternative, float)
    keep = np.isfinite(a) & np.isfinite(b)
    a, b = a[keep], b[keep]
    if not len(a):
        return {'count': 0}
    return {'count': len(a), 'ours_mean': float(a.mean()), 'alternative_mean': float(b.mean()),
            'bias_ours_minus_alternative': float((a-b).mean()),
            'mae': float(np.abs(a-b).mean()), 'rmse': float(np.sqrt(np.mean((a-b)**2))),
            'correlation': float(np.corrcoef(a, b)[0, 1]) if a.std() and b.std() else None}


def annual_statistics(paired):
    """UTC water years; endpoint midnight belongs to the preceding hour/day."""
    labels = paired.index - pd.Timedelta(hours=1)
    years = labels.year + (labels.month >= 10)
    rows = []
    for year, frame in paired.groupby(years):
        expected = int((pd.Timestamp(year=int(year), month=10, day=1)
                        - pd.Timestamp(year=int(year)-1, month=10, day=1)).total_seconds()/3600)
        row = {'water_year': int(year), 'hours': len(frame), 'expected_hours': expected,
               'complete': len(frame) == expected and bool(frame.notna().all().all())}
        for source in ('ours', 'alternative'):
            row[f'{source}_temperature_C'] = float(frame[f'{source}_temperature_C'].mean())
            row[f'{source}_precipitation_mm'] = float(frame[f'{source}_precipitation_mm'].sum(min_count=1))
        rows.append(row)
    return pd.DataFrame(rows).set_index('water_year')


def align_alternative(frame, labeling):
    """Normalize hourly labels to interval ends without changing values."""
    if labeling not in ('start', 'end'):
        raise ValueError('Alternative labeling must be start or end')
    result = frame.copy()
    if labeling == 'start':
        result.index += pd.Timedelta(hours=1)
    return result


def compare(root, alternative, output, basin='GYRC1', alternative_labeling='end'):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt

    root, alternative, output = Path(root).resolve(), Path(alternative).resolve(), Path(output).resolve()
    output.mkdir(parents=True, exist_ok=False)
    pins, sources = [], []
    for stream in ('retro', 'nrt'):
        folder = (root/'timeseries/outputs/cnrfc'/stream/'forecast_basins').resolve()
        path = folder/'basin_forcing.hourly.nc'
        before = path.stat()
        pins.append((path, before.st_size, before.st_mtime_ns))
        with Dataset(path) as ds:
            j = list(ds['basin_id'][:]).index(basin)
            assert ds['temperature_K'].units == 'K' and ds['precipitation_mm'].units == 'mm'
            dates = num2date(ds['time_bounds'][:, 1], ds['time'].units,
                            only_use_cftime_datetimes=False)
            frame = pd.DataFrame({
                'ours_temperature_C': np.ma.filled(ds['temperature_K'][:, j], np.nan).astype(float)-273.15,
                'ours_precipitation_mm': np.ma.filled(ds['precipitation_mm'][:, j], np.nan)},
                index=pd.DatetimeIndex(dates))
        sources.append(frame)
    ours = pd.concat(sources).sort_index()
    if ours.index.has_duplicates:
        raise ValueError('Duplicate archive timestamps')
    stat = alternative.stat()
    pins.append((alternative, stat.st_size, stat.st_mtime_ns))
    old = pd.read_csv(alternative, usecols=['Date', 'T2D', 'PREC'])
    old['Date'] = pd.to_datetime(old['Date'], errors='raise')
    if old['Date'].duplicated().any() or old['Date'].dt.tz is not None:
        raise ValueError('Duplicate or unexpectedly timezone-aware alternative timestamps')
    old = old.set_index('Date').sort_index().rename(columns={
        'T2D': 'alternative_temperature_C', 'PREC': 'alternative_precipitation_mm'})
    original_coverage = [str(old.index.min()), str(old.index.max())]
    old = align_alternative(old, alternative_labeling)
    invalid = {}
    for f in old:
        old[f] = pd.to_numeric(old[f], errors='coerce')
        bad = ~np.isfinite(old[f])
        bad |= (old[f] < -100) | (old[f] > 70) if 'temperature' in f else old[f] < 0
        invalid[f] = int(bad.sum())
        old.loc[bad, f] = np.nan
    paired = ours.join(old, how='inner')
    if paired.empty or ((paired.index.minute != 0) | (paired.index.second != 0)).any():
        raise ValueError('No common hourly timestamps or non-hour-aligned timestamps')
    paired.index.name = 'interval_end_UTC'
    paired.to_csv(output/'paired_hourly.csv.gz', float_format='%.5f', compression='gzip')
    annual = annual_statistics(paired)
    annual.to_csv(output/'annual_water_years.csv')
    complete = annual.loc[annual.complete].copy()
    if len(complete) < 3:
        raise ValueError('Too few complete common water years')
    labels = paired.index-pd.Timedelta(hours=1)
    wy = labels.year+(labels.month >= 10)
    full = paired.loc[np.isin(wy, complete.index)]
    month_labels = full.index-pd.Timedelta(hours=1)
    monthly = full.groupby(month_labels.to_period('M')).agg({
        c: 'sum' if 'precipitation' in c else 'mean' for c in full})
    seasonal = monthly.groupby(monthly.index.month).mean()
    monthly.to_csv(output/'monthly_complete_water_years.csv')
    seasonal.to_csv(output/'seasonal_cycle.csv', index_label='month')
    diurnal = full.groupby(full.index.hour).mean()
    diurnal.to_csv(output/'diurnal_cycle_utc_interval_end.csv', index_label='hour')
    trends = {}
    for field in ('temperature_C', 'precipitation_mm'):
        trends[field] = {}
        for source in ('ours', 'alternative', 'difference'):
            y = (complete[f'ours_{field}']-complete[f'alternative_{field}'] if source == 'difference'
                 else complete[f'{source}_{field}'])
            fit = linregress(complete.index, y)
            robust = theilslopes(y, complete.index)
            trends[field][source] = {'ols_per_decade': float(fit.slope*10),
                                     'theil_sen_per_decade': float(robust.slope*10)}
    # Additional timing sensitivity after the declared timestamp normalization.
    lags = []
    for shift in range(-12, 13):
        shifted = old.copy()
        shifted.index += pd.Timedelta(hours=shift)
        aligned = ours.join(shifted, how='inner').reindex(paired.index)
        for field in ('temperature_C', 'precipitation_mm'):
            m = metrics(aligned[f'ours_{field}'], aligned[f'alternative_{field}'])
            lags.append({'alternative_timestamp_shift_hours': shift, 'field': field, **m})
    pd.DataFrame(lags).to_csv(output/'timestamp_shift_sensitivity.csv', index=False)
    summary = {
        'basin': basin, 'difference_definition': 'ours minus alternative',
        'timestamp_convention': f'Alternative Date labels interval {alternative_labeling}; both series compared at UTC interval ends',
        'alternative_timestamp_shift_hours': 1 if alternative_labeling == 'start' else 0,
        'original_alternative_coverage': original_coverage,
        'lag_diagnostic_reference': 'Additional hours after timestamp normalization',
        'alternative_coverage': [str(old.index.min()), str(old.index.max())],
        'common_coverage': [str(paired.index.min()), str(paired.index.max())],
        'common_hours': len(paired), 'alternative_invalid_or_missing': invalid,
        'complete_water_years': complete.index.tolist(),
        'excluded_partial_or_missing_water_years': annual.index[~annual.complete].tolist(),
        'hourly_metrics': {f: metrics(paired[f'ours_{f}'], paired[f'alternative_{f}'])
                           for f in ('temperature_C', 'precipitation_mm')},
        'complete_water_year_means': {c: float(complete[c].mean()) for c in complete if c.startswith(('ours_', 'alternative_'))},
        'trends': trends, 'trend_caution': 'Descriptive slopes, not climate attribution or significance tests; forcing-method changes may cause discontinuities',
        'spatial_caution': 'Same basin ID; equivalence of legacy polygon, mask and spatial weighting not yet verified',
        'sources': [{'path': str(p), 'size': s, 'mtime_ns': m} for p, s, m in pins],
        'alternative_sha256': hashlib.sha256(alternative.read_bytes()).hexdigest(),
        'missing_precipitation_dates': sorted(set(old.index[old.alternative_precipitation_mm.isna()].strftime('%Y-%m-%d'))),
        'best_correlation_shift_diagnostic': {
            f: max((r for r in lags if r['field'] == f), key=lambda r: r['correlation'])
            for f in ('temperature_C', 'precipitation_mm')},
    }
    colors = {'ours': '#0072B2', 'alternative': '#D55E00'}
    plt.rcParams.update({'font.size': 11, 'axes.spines.top': False, 'axes.spines.right': False})
    fig, axes = plt.subplots(2, 2, figsize=(14, 8), constrained_layout=True)
    for row, (field, unit) in enumerate([('temperature_C', '°C'), ('precipitation_mm', 'mm / water year')]):
        for source, color in colors.items():
            y = complete[f'{source}_{field}']
            slope, intercept = np.polyfit(complete.index, y, 1)
            axes[row, 0].plot(complete.index, y, color=color, label=source.capitalize())
            axes[row, 0].plot(complete.index, slope*complete.index+intercept, '--', color=color,
                              label=f'{source}: {slope*10:+.2f} {unit}/decade')
        diff = complete[f'ours_{field}']-complete[f'alternative_{field}']
        axes[row, 1].plot(complete.index, diff, color='#333333')
        axes[row, 1].axhline(0, color='gray', lw=.8)
        axes[row, 0].set_ylabel(unit)
        axes[row, 1].set_ylabel(f'Difference ({unit})')
        axes[row, 0].legend(fontsize=9)
        for ax in axes[row]:
            ax.set_xlabel('Water year (October–September)')
            ax.grid(alpha=.2)
    fig.suptitle(f'{basin}: annual means / totals and descriptive trends\nComplete common water years only; difference = ours − alternative')
    fig.savefig(output/'annual_trends.png', dpi=150)
    plt.close(fig)
    for name, data, xlabel, ticks, ticklabels in [
        ('seasonal_cycle', seasonal, 'Calendar month', range(1, 13), list(calendar.month_abbr)[1:]),
        ('diurnal_cycle', diurnal, 'UTC hour — interval-end timestamps', range(0, 24, 3), range(0, 24, 3))]:
        fig, axes = plt.subplots(2, 2, figsize=(13, 8), constrained_layout=True)
        for row, field in enumerate(('temperature_C', 'precipitation_mm')):
            unit = '°C' if row == 0 else ('mm / month' if name == 'seasonal_cycle' else 'mm / hour')
            for source, color in colors.items():
                axes[row, 0].plot(data.index, data[f'{source}_{field}'], marker='o', color=color, label=source.capitalize())
            axes[row, 1].plot(data.index, data[f'ours_{field}']-data[f'alternative_{field}'], marker='o', color='#333333')
            axes[row, 1].axhline(0, color='gray', lw=.8)
            axes[row, 0].set_ylabel(unit)
            axes[row, 1].set_ylabel(f'Difference ({unit})')
            axes[row, 0].legend()
        for ax in axes.flat:
            ax.set_xticks(list(ticks), list(ticklabels))
            ax.set_xlabel(xlabel)
            ax.grid(alpha=.2)
        fig.suptitle(f'{basin}: {name.replace("_", " ")} — complete common water years\nDifference = ours − alternative; timestamps aligned to UTC interval ends')
        fig.savefig(output/f'{name}.png', dpi=150)
        plt.close(fig)
    fig, axes = plt.subplots(1, 2, figsize=(12, 4.5), constrained_layout=True)
    lagdata = pd.DataFrame(lags)
    for ax, field in zip(axes, ('temperature_C', 'precipitation_mm')):
        d = lagdata.loc[lagdata.field == field]
        ax.plot(d.alternative_timestamp_shift_hours, d.correlation, 'o-')
        ax.axvline(0, color='gray', ls='--')
        ax.set(title=field, xlabel='Additional hours after timestamp normalization', ylabel='Hourly correlation')
        ax.grid(alpha=.2)
    fig.suptitle(f'{basin}: residual time-alignment sensitivity after declared normalization')
    fig.savefig(output/'timestamp_sensitivity.png', dpi=150)
    plt.close(fig)
    for path, size, mtime in pins:
        if (path.stat().st_size, path.stat().st_mtime_ns) != (size, mtime):
            raise ValueError('Source changed during comparison')
    summary['status'] = 'passed'
    (output/'summary.json').write_text(json.dumps(summary, indent=2, allow_nan=False)+'\n')
    return summary
