"""Full-grid sandbox transaction/retry, subset and summary integration.

This is transport acceptance only, never scientific or live publication approval.
"""
import argparse
import json
import os
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

from subset_nwm_forcing import subset

from hydro_ops.forcing.model_interval import load_forcing_reducers
from hydro_ops.forcing.rain_repair_writer import digest, fingerprint
from hydro_ops.forcing.repair_batch import (
    audit_unchanged,
    source_baseline_receipt,
    source_baseline_root,
)
from hydro_ops.forcing.repair_transaction import atomic_json, publish
from hydro_ops.forcing.temporal_summary import (
    input_path,
    next_month,
    summarize,
    summary_path,
)


def link(source, target):
    target.parent.mkdir(parents=True, exist_ok=True)
    os.link(source, target)


def destination_path(root, day):
    """Construct a new calendar destination, without an input existence check."""
    return Path(root)/day.strftime('%Y/%m/%Y%m%d.LDASIN_DOMAIN1')


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--audit-job', type=int, required=True)
    p.add_argument('--daily-only', action='store_true', help='Explicitly omit monthly test when archive month is incomplete')
    p.add_argument('--context-root', type=Path, help='Explicit isolated calendar context for sandbox reducers')
    args = p.parse_args()
    root = Path(os.environ['HYDRO_OPS_PROJECT_ROOT'])
    output = root/'forcing/work'/f'fullsize-repair-publication-{os.environ["SLURM_JOB_ID"]}'
    output.mkdir(exist_ok=False)
    report = {'status': 'running', 'production_modified': False, 'scientific_acceptance': False,
              'scope': 'sandbox transport; diagnostic candidates only; mixed repaired/unrepaired month',
              'files': [], 'daily': []}
    tick = time.monotonic()
    pins = {}
    try:
        gate_path = root/'forcing/work'/f'repair-readiness-{args.audit_job}/report.json'
        gate = json.loads(gate_path.read_text())
        assert gate['status'] == 'passed_ingestion_checks_scientific_review_pending'
        candidate_report = json.loads(Path(gate['candidate_report']).read_text())
        assert candidate_report['status'] == 'completed_diagnostic'
        stream = candidate_report.get('stream', 'retro')
        if stream not in ('retro', 'nrt'):
            raise ValueError('Unsupported source stream')
        report['stream'] = stream
        baseline_root = candidate_report.get('source_baseline_root')
        if baseline_root:
            baseline_root = source_baseline_root(root, baseline_root)
            report['source_build'] = True
            report['comparison_basis'] = 'accepted source baseline, not replaced archive'
        archive = root/f'forcing/outputs/conus/{stream}'
        dates = []
        for i, row in enumerate(candidate_report['files']):
            candidate = Path(row['candidate'])
            day = datetime.strptime(candidate.name[:8], '%Y%m%d').replace(tzinfo=UTC).date()
            dates.append(day)
            original = input_path(args.context_root or archive/'hourly', day)
            pins[original] = fingerprint(original)
            pins[candidate] = fingerprint(candidate)
            comparison = original
            if baseline_root:
                comparison = input_path(baseline_root, day)
                source_baseline_receipt(comparison)
                pins[comparison] = fingerprint(comparison)
            unchanged = audit_unchanged(comparison, candidate)
            backup = destination_path(output/'originals', day)
            target = destination_path(output/'hourly', day)
            link(original, backup)
            link(original, target)
            audit = output/f'{day}.transport-audit.json'
            atomic_json(audit, {'status': 'passed', 'scientific_acceptance': False,
                               'files': [{'path': str(candidate), 'sha256': digest(candidate)}],
                               'source_gate': str(gate_path), 'comparison_source': str(comparison),
                               'unchanged_chunks_verified': unchanged})
            plan = output/f'{day}.plan.json'
            atomic_json(plan, {'target': str(target), 'candidate': str(candidate),
                'original_snapshot': str(backup), 'old_identity': list(fingerprint(target)),
                'old_sha256': digest(original), 'new_sha256': digest(candidate),
                'audit': str(audit), 'audit_sha256': digest(audit),
                'receipt': str(output/f'{day}.receipt.json')})
            started = time.monotonic()
            if i == 0:
                try:
                    publish(plan, root, interrupt_after_replace=True)
                except RuntimeError as exc:
                    assert str(exc) == 'Injected interruption after replacement'
                else:
                    raise AssertionError('Expected injected interruption')
                result = publish(plan, root)
                assert result['recovered_after_replace']
            else:
                publish(plan, root)
            before = fingerprint(target)
            assert publish(plan, root)['status'] == 'already_published'
            assert fingerprint(target) == before and digest(target) == digest(candidate)
            for domain in ('cnrfc', 'ucrb', 'b120', 'yampa'):
                destination = destination_path(output/domain/'hourly', day)
                subset(target, destination, root/f'nwm/static/domains/{domain}/parameters/domain_masks.nc')
            report['files'].append({'day': str(day), 'seconds': time.monotonic()-started,
                                    'retry_idempotent': True, 'four_subsets_verified': True})
            atomic_json(output/'report.json', report)
        assert dates == sorted(dates)
        # Include the preceding daily interval because midnight is revised too.
        first, last = dates[0]-timedelta(days=1), dates[-1]
        for day in (first, last+timedelta(days=1)):
            original = input_path(args.context_root or archive/'hourly', day)
            pins[original] = fingerprint(original)
            link(original, destination_path(output/'hourly', day))
        reducers, names, units = load_forcing_reducers(root/'config/forcing_daily_reducers.toml')
        for offset in range((last-first).days+1):
            day = first+timedelta(days=offset)
            target = summary_path(output/'daily', day)
            summarize(output/'hourly', target, day, day+timedelta(days=1),
                      reducers, names, units, domain='conus', stream=stream)
            report['daily'].append(str(target))
            atomic_json(output/'report.json', report)
        # A real full calendar month: unchanged daily inputs for other dates.
        if args.daily_only:
            assert all(fingerprint(path) == value for path, value in pins.items())
            report.update(status='passed_sandbox_publication', monthly='not_tested_explicit_daily_only',
                          interrupted_replace_recovered=True, source_identities_unchanged=True)
            return
        month = first.replace(day=1)
        assert last < next_month(month), 'Choose a within-month test block'
        stop = next_month(month)
        for offset in range((stop-month).days):
            day = month+timedelta(days=offset)
            target = summary_path(output/'daily', day)
            if not target.exists():
                original = summary_path(archive/'daily', day)
                pins[original] = fingerprint(original)
                link(original, target)
        monthly = summary_path(output/'monthly', month, monthly=True)
        summarize(output/'daily', monthly, month, stop, reducers, names, units,
                  from_daily=True, domain='conus', stream=stream)
        assert all(fingerprint(path) == value for path, value in pins.items())
        report.update(status='passed_sandbox_publication', monthly=str(monthly),
                      interrupted_replace_recovered=True, source_identities_unchanged=True)
    except Exception as exc:
        report.update(status='failed', error=repr(exc))
        raise
    finally:
        report['elapsed_seconds'] = time.monotonic()-tick
        atomic_json(output/'report.json', report)


if __name__ == '__main__':
    main()
