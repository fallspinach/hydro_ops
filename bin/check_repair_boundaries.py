"""Compare shared calendar days from independently repaired overlapping batches."""
import argparse
import json
import os
import sys
from datetime import datetime, timedelta
from itertools import pairwise
from pathlib import Path

import numpy as np
from finish_parallel_repair_trials import task_job
from netCDF4 import Dataset
from trial_fullgrid_temperature import field

from hydro_ops.forcing.precipitation_reconciliation import ConservativeOperator
from hydro_ops.forcing.prism_safeguards import audit_direct_depth, weak_support_targets
from hydro_ops.forcing.rain_repair_writer import digest, fingerprint


def reference_archive(project, left, right, stream):
    roots = [r.get('source_baseline_root') for r in (left, right)]
    if any(roots):
        if not all(roots) or roots[0] != roots[1]:
            raise ValueError('Shared window requires the same source baseline')
        from hydro_ops.forcing.repair_batch import source_baseline_root
        return source_baseline_root(project, roots[0]), 13
    return project/f'forcing/outputs/conus/{stream}/hourly', 12


def archive_edge_required(path, *, stream, offset, first_day, archive_start):
    """Omit only a nonexistent predecessor at an explicitly declared NRT start."""
    if archive_start is None:
        return True
    if stream != 'nrt' or first_day != archive_start:
        raise ValueError('Declared archive start must match the first NRT candidate day')
    return not (offset == -1 and not path.exists())


def adjacent_blocks(root, jobs, report, *, archive_edges=False, archive_start=None, archive_end=None):
    """Audit cross-block 13--12 rain totals using the same accepted target mask."""
    project = root.parent.parent
    records = []
    report['audit_jobs'] = jobs
    report['candidate_identities'] = {}
    report['original_identities'] = {}
    report['audit_sha256'] = {}
    for job in jobs:
        audit_path = root/f'repair-readiness-{job}/report.json'
        audit = json.loads(audit_path.read_text())
        report['audit_sha256'][str(job)] = digest(audit_path)
        assert audit['status'] == 'passed_ingestion_checks_scientific_review_pending'
        record = json.loads(Path(audit['candidate_report']).read_text())
        stream = record.get('stream', 'retro')
        if stream not in ('retro', 'nrt') or report.get('stream', stream) != stream:
            raise ValueError('Boundary gate requires one consistent repair stream')
        report['stream'] = stream
        assert record['status'] == 'completed_diagnostic' and record['thermal_method'] == 'fast_8_stable'
        assert len(audit['fullgrid']) == len(record['files'])
        for row in record['files']:
            path = Path(row['candidate'])
            audited_subset = next(r for r in audit['domains']['cnrfc']['files']
                                  if Path(r['path']).name == path.name)
            receipt = json.loads(Path(audited_subset['path']+'.subset.json').read_text())
            expected = receipt['candidate_sha256']
            assert digest(path) == expected
            report['candidate_identities'][str(path.resolve())] = list(fingerprint(path))
            stamp = path.name[:8]
            original = project/f'forcing/outputs/conus/{stream}/hourly/{stamp[:4]}/{stamp[4:6]}'/path.name
            report['original_identities'][str(original)] = list(fingerprint(original))
        records.append(record)
    records.sort(key=lambda r: r['start'])
    if archive_edges:
        first, last = records[0], records[-1]
        archive = project/f'forcing/outputs/conus/{report["stream"]}/hourly'
        edges = []
        for record, offset, window in ((first, -1, first['rain_windows'][0]),
                                       (last, 1, last['rain_windows'][-1])):
            candidate = Path(record['files'][0 if offset < 0 else -1]['candidate'])
            day = datetime.strptime(candidate.name[:8], '%Y%m%d').date()+timedelta(days=offset)  # noqa: DTZ007
            path = archive/day.strftime('%Y/%m/%Y%m%d.LDASIN_DOMAIN1')
            if archive_end is not None:
                last_day = Path(last['files'][-1]['candidate']).name[:8]
                if report['stream'] != 'nrt' or last_day != archive_end.replace('-', ''):
                    raise ValueError('Declared archive end must match last NRT candidate day')
                if offset == 1 and not path.exists():
                    report['absent_trailing_edge'] = {'path': str(path), 'archive_end': archive_end,
                        'reason': 'declared terminal NRT day; successor not published'}
                    continue
            if not archive_edge_required(path, stream=report['stream'], offset=offset,
                                         first_day=first['start'], archive_start=archive_start):
                report['absent_leading_edge'] = {'path': str(path),
                    'archive_start': archive_start, 'reason': 'no preceding NRT production day'}
                continue
            report['original_identities'][str(path)] = list(fingerprint(path))
            edges.append({'start': str(day), 'files': [{'candidate': str(path)}],
                          'rain_windows': [window], 'source_baseline_root': record.get('source_baseline_root')})
        records = sorted([*edges, *records], key=lambda r: r['start'])
        report['archive_edges_checked'] = True
    weights = project/'forcing/static/remapping/nwm_conus_1km/nwm_to_prism_conservative_masked.nc'
    operator = ConservativeOperator.from_cdo(weights)
    with Dataset(weights) as ds:
        fraction = np.asarray(ds['dst_grid_frac'][:])
        area = np.asarray(ds['dst_grid_area'][:])*fraction
    with Dataset(project/'nwm/static/operational/nwm.v3.1.6/domain/wrfinput_CONUS_NLDAS2.nc') as ds:
        active = np.asarray(ds['XLAND'][:]).squeeze() == 1
    weak = weak_support_targets(operator, fraction, active, threshold=.1)
    for left, right in pairwise(records):
        a, b = [Path(r['candidate']) for r in (left['files'][-1], right['files'][0])]
        label = datetime.strptime(b.name[:8], '%Y%m%d').date()  # noqa: DTZ007 -- date only
        assert datetime.strptime(a.name[:8], '%Y%m%d').date()+timedelta(days=1) == label  # noqa: DTZ007
        assert left['rain_windows'][-1]['day'] == right['rain_windows'][0]['day'] == str(label)
        archive, split = reference_archive(project, left, right, report['stream'])
        if left.get('source_baseline_root'):
            from hydro_ops.forcing.repair_batch import source_baseline_receipt
            for day, name in ((label, b.name), (label-timedelta(days=1), a.name)):
                path = archive/day.strftime('%Y/%m')/name
                receipt = source_baseline_receipt(path)
                for pinned in (path, receipt):
                    report['original_identities'][str(pinned)] = list(fingerprint(pinned))
        with Dataset(a) as ca, Dataset(b) as cb, Dataset(archive/label.strftime('%Y/%m')/b.name) as ob, Dataset(archive/(label-timedelta(days=1)).strftime('%Y/%m')/a.name) as oa:
            shape = ca['RAINRATE'].shape[1:]
            target = np.full(shape, np.nan)
            actual = np.full(shape, np.nan)
            jump_max, reference_jump_max = 0., 0.
            for y in range(0, shape[0], 256):
                sl = slice(y, y+256)
                target[sl] = (field(oa, 'RAINRATE', (slice(split,24),sl,slice(None))).sum(0)
                              +field(ob, 'RAINRATE', (slice(0,split),sl,slice(None))).sum(0))*3600
                actual[sl] = (field(ca, 'RAINRATE', (slice(13,24),sl,slice(None))).sum(0)
                              +field(cb, 'RAINRATE', (slice(0,13),sl,slice(None))).sum(0))*3600
                jump = abs(field(cb, 'T2D', (0,sl,slice(None)))-field(ca, 'T2D', (23,sl,slice(None))))
                reference_jump = abs(field(ob, 'T2D', (0,sl,slice(None)))-field(oa, 'T2D', (23,sl,slice(None))))
                good = active[sl] & np.isfinite(jump) & np.isfinite(reference_jump)
                if good.any():
                    jump_max = max(jump_max, float(jump[good].max()))
                    reference_jump_max = max(reference_jump_max, float(reference_jump[good].max()))
            report.setdefault('temperature_joins', []).append({'window_label': str(label),
                'absolute_midnight_jump_max_K': jump_max, 'reference_absolute_midnight_jump_max_K': reference_jump_max,
                'interpretation': 'absolute jumps, not added corrections; regional window diagnostics are reviewed separately'})
        flat = target.ravel()
        estimate = operator.apply(flat)
        incomplete = np.bincount(operator.target_index[~np.isfinite(flat[operator.source_index])], minlength=operator.target_size)>0
        prism = project/'forcing/inputs/oregon_state/prism/an/4km/daily/ppt'/label.strftime('%Y/%m/prism_ppt_us_25m_%Y%m%d.nc')
        report['original_identities'][str(prism)] = list(fingerprint(prism))
        with Dataset(prism) as ds:
            p = field(ds, 'ppt').ravel()
        hard = np.isfinite(p)&np.isfinite(estimate)&(fraction>0)&~incomplete&~weak
        rebuilt = [r.get('target_reconstruction') for r in
                   (left['rain_windows'][-1], right['rain_windows'][0])]
        if any(rebuilt):
            if not all(rebuilt) or rebuilt[0] != rebuilt[1]:
                raise ValueError(f'Conflicting shared-window target policies: {label}')
            if rebuilt[0]['policy'] != 'existing_direct_conservative_fallback':
                raise ValueError('Unrecognized rebuilt precipitation target')
            check = audit_direct_depth(actual.ravel(), np.where(hard, p, np.nan), operator, area)
            assert hard.any() and check['accepted'], f'Rebuilt cross-block target failed: {label}'
            report['pairs'].append({'window_label': str(label),
                                    'target_policy': rebuilt[0]['policy'], 'audit': check})
            continue
        mask = np.bincount(operator.source_index[hard[operator.target_index]], minlength=operator.source_size)>0
        error = abs(actual.ravel()[mask]-flat[mask])
        assert mask.any() and np.isfinite(error).all()
        assert np.all(error <= 1e-5+1e-6*flat[mask]), f'Cross-block conservation failed: {label}'
        report['pairs'].append({'window_label': str(label), 'cells': int(mask.sum()),
                                'max_depth_error_mm': float(error.max())})
    assert all(list(fingerprint(path)) == identity for path, identity in report['candidate_identities'].items())
    assert all(list(fingerprint(path)) == identity for path, identity in report['original_identities'].items())
    report['status'] = 'passed_adjacent_block_gate'


def main():
    root = Path(os.environ['HYDRO_OPS_PROJECT_ROOT'])/'forcing/work'
    report = {'status': 'running', 'production_modified': False, 'pairs': []}
    try:
        if sys.argv[1] == '--audits':
            parser = argparse.ArgumentParser()
            parser.add_argument('--audits', type=int, nargs='+', required=True)
            parser.add_argument('--archive-edges', action='store_true')
            parser.add_argument('--archive-end', help='Declared last NRT production date')
            parser.add_argument('--archive-start', help='Declared first NRT production date (YYYY-MM-DD)')
            args = parser.parse_args()
            if (args.archive_start or args.archive_end) and not args.archive_edges:
                parser.error('--archive-start requires --archive-edges')
            adjacent_blocks(root, args.audits, report, archive_edges=args.archive_edges,
                            archive_start=args.archive_start, archive_end=args.archive_end)
            return
        for pair in ((0, 1), (2, 3)):
            reports = [json.loads((root/f'combined-repair-{task_job(int(sys.argv[1]), i)}'/'report.json').read_text()) for i in pair]
            assert all(r['status'] == 'completed_diagnostic' for r in reports)
            files = [{Path(f['candidate']).name: f['candidate'] for f in r['files']} for r in reports]
            shared = files[0].keys() & files[1].keys()
            assert len(shared) == 1
            for day in shared:
                maxima = dict.fromkeys(('RAINRATE', 'T2D', 'Q2D', 'LWDOWN'), 0.)
                with Dataset(files[0][day]) as a, Dataset(files[1][day]) as b:
                    assert a['time'].units == b['time'].units
                    np.testing.assert_array_equal(a['time'][:], b['time'][:])
                    for y in range(0, a['T2D'].shape[1], 256):
                        key = (slice(None), slice(y, y+256), slice(None))
                        for name in maxima:
                            x, z = field(a, name, key), field(b, name, key)
                            good = np.isfinite(x)
                            np.testing.assert_array_equal(good, np.isfinite(z))
                            if good.any():
                                maxima[name] = max(maxima[name], float(abs(x[good]-z[good]).max()))
                report['pairs'].append({'day': day, 'maxima': maxima})
                for name, tolerance in {'RAINRATE': 0., 'T2D': .001, 'Q2D': 1e-6, 'LWDOWN': .05}.items():
                    assert maxima[name] <= tolerance, (name, maxima)
        report['status'] = 'passed_overlap_gate'
    except Exception as exc:
        report.update(status='needs_attention', error=repr(exc))
        raise
    finally:
        (root/f'repair-boundary-check-{os.environ["SLURM_JOB_ID"]}.json').write_text(json.dumps(report, indent=2)+'\n')


if __name__ == '__main__':
    main()
