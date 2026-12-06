"""Reformat existing pilot tables by basin without re-reading or recalculating source data."""
import argparse
import csv
from pathlib import Path

from hydro_ops.basin_statistics import write_basin_csvs, write_basin_netcdfs
from hydro_ops.web.globus_transfer import atomic_json, digest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', required=True, type=Path)
    parser.add_argument('--format', choices=['netcdf', 'csv'], default='netcdf')
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    groups = []
    sources = []
    for resolution in ['daily', 'monthly']:
        path = args.source/(resolution+'.csv')
        sources.append({'path': path.name, 'sha256': digest(path)})
        with path.open(newline='') as stream:
            groups.append([{k: v if k in ('basin', 'date', 'month') else float(v) if v else float('nan')
                            for k, v in row.items()} for row in csv.DictReader(stream)])
    output = args.output or args.source/('time-series-'+args.format)
    files = (write_basin_netcdfs if args.format == 'netcdf' else write_basin_csvs)(output, *groups)
    atomic_json(output/'export.json', {
        'status': 'exported', 'format': args.format,
        'layout': 'basin_statistics.<resolution>.nc' if args.format == 'netcdf' else '<resolution>/<basin>.csv',
        'precision': 'float32 NetCDF values, float64 time; four decimal places CSV',
        'time_bounds': 'UTC calendar intervals; no redundant seconds field',
        'missing': 'NetCDF missing value / empty CSV field', 'units': 'unchanged from source columns',
        'rounding': 'Serialization only; rounded CSVs are not inputs to further reductions',
        'coverage': 'Omitted from series; internal coverage thresholds and missing-value checks unchanged',
        'minimum_observed_coverage': min(v for rows in groups for row in rows for k, v in row.items() if k.endswith('_coverage')),
        'source_tables_retained_for_audit': sources,
        'files': [{'path': str(p.relative_to(output)), 'sha256': digest(p)} for p in files]})
    print(output)


if __name__ == '__main__':
    main()
