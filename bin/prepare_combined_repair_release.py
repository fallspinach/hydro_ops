"""Bounded release controller; live mode requires a passed sandbox rehearsal."""
import argparse
import fcntl
import json
import os
import shutil
from contextlib import ExitStack
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

from subset_nwm_forcing import subset

from hydro_ops.forcing.combined_repair_release import (
    POLICY,
    SOURCE_AUTHORIZATION,
    rewrite_metadata,
    source_release_evidence,
    stage_live_candidate,
    verify_payloads,
    verify_static_envelope,
)
from hydro_ops.forcing.rain_repair_writer import digest, fingerprint
from hydro_ops.forcing.repair_transaction import atomic_json, publish, sandbox


def summary_scope(dates, terminal_day=None, archive_start=None, stream="retro"):
    """Defer only reductions lacking the terminal midnight or complete month."""
    summaries = {d+timedelta(days=offset) for d in dates for offset in (-1, 0)}
    if archive_start is not None:
        if archive_start != min(dates) or archive_start.day != 1 or terminal_day is not None:
            raise ValueError('Archive-start scope requires the first full NRT calendar month')
        summaries = {d for d in summaries if d >= archive_start}
    months = {d.replace(day=1) for d in summaries}
    deferred = []
    if terminal_day is not None:
        if (stream != 'nrt' and terminal_day != date(2026, 4, 18)) or max(dates) > terminal_day:
            raise ValueError('Terminal summary policy is limited to April 18, 2026')
        if terminal_day in summaries:
            summaries.remove(terminal_day)
            deferred.append({'resolution': 'daily', 'period': str(terminal_day),
                             'reason': 'next production midnight unavailable'})
        if terminal_day.replace(day=1) in months:
            months.remove(terminal_day.replace(day=1))
            deferred.append({'resolution': 'monthly', 'period': str(terminal_day)[:7],
                             'reason': 'production month incomplete'})
    return summaries, months, deferred


def release_stream(report):
    stream = report.get('stream', 'retro')
    if stream not in ('retro', 'nrt'):
        raise ValueError('Unsupported release stream')
    return stream


def require_nrt_batch_gate(boundary, path):
    if path is None or boundary.get('stream') != 'nrt':
        raise ValueError('NRT batch requires stream-aware boundary and live release gates')
    gate = json.loads(path.read_text())
    if (gate.get('status') not in ('published_hourly_daily_current_monthly_pending',
                                 'published_all_products_current')
            or gate.get('stream') != 'nrt' or not gate.get('production_modified')
            or not gate.get('originals_retained')):
        raise ValueError('NRT live release gate has not passed')


def finalize_live(root, output, terminal_day=None, daily_only=False, archive_start=None, check_only=False):
    """Close pending flags only after current hourly/subset/summary lineage checks."""
    from audit_repaired_forcing_lineage import audit_summary
    from backfill_forcing_summaries import audited
    from publish_prism_repair_wave import acquire_locks

    from hydro_ops.forcing.temporal_summary import summary_path

    report_path = output/'live/report.json'
    report = json.loads(report_path.read_text())
    stream = release_stream(report)
    if report['status'] not in ('published_hourly_subsets_summaries_pending', 'published_all_products_current',
                                'published_available_products_current_terminal_deferred',
                                'published_hourly_daily_current_monthly_pending'):
        raise ValueError('Live publication incomplete')
    dates = [datetime.fromisoformat(row['day']).date() for row in report['days']]
    if archive_start is not None:
        if stream != 'nrt':
            raise ValueError('Archive-start exclusion is limited to NRT')
        meta = json.loads((output/f'{archive_start}.metadata.json').read_text())
        gate = json.loads(Path(meta['evidence']['release_gate']).read_text())
        expected = root/'forcing/outputs/conus/nrt/hourly'/(archive_start-timedelta(days=1)).strftime('%Y/%m/%Y%m%d.LDASIN_DOMAIN1')
        if (gate.get('status') != 'passed_adjacent_block_gate'
                or gate.get('stream') != 'nrt'
                or gate.get('absent_leading_edge', {}).get('archive_start') != str(archive_start)
                or gate.get('absent_leading_edge', {}).get('path') != str(expected)
                or any((root/f'forcing/outputs/{d}/nrt/hourly'/(archive_start-timedelta(days=1)).strftime('%Y/%m/%Y%m%d.LDASIN_DOMAIN1')).exists()
                       for d in ('conus', 'cnrfc', 'b120', 'ucrb', 'yampa'))):
            raise ValueError('Archive-start scope lacks matching boundary evidence or predecessor exists')
    if terminal_day is not None and stream == 'nrt':
        meta = json.loads((output/f'{min(dates)}.metadata.json').read_text())
        gate = json.loads(Path(meta['evidence']['release_gate']).read_text())
        expected = root/'forcing/outputs/conus/nrt/hourly'/(terminal_day+timedelta(days=1)).strftime('%Y/%m/%Y%m%d.LDASIN_DOMAIN1')
        if (gate.get('status') != 'passed_adjacent_block_gate'
                or gate.get('absent_trailing_edge', {}).get('archive_end') != str(terminal_day)
                or gate.get('absent_trailing_edge', {}).get('path') != str(expected)
                or expected.exists()):
            raise ValueError('Terminal NRT scope requires matching missing-successor evidence')
    summaries, months, deferred = summary_scope(dates, terminal_day, archive_start, stream)
    if daily_only:
        if stream != 'nrt' or terminal_day is not None:
            raise ValueError('Daily-only finalization is limited to bounded NRT publication')
        deferred += [{'resolution': 'monthly', 'period': str(m)[:7],
                      'reason': 'bounded NRT pilot; refresh after remaining month is repaired'} for m in sorted(months)]
        months = set()
    with ExitStack() as stack:
        acquire_locks(stack, root, min(dates), max(dates))
        for day in dates:
            relative = day.strftime('%Y/%m/%Y%m%d.LDASIN_DOMAIN1')
            audited(root/f'forcing/outputs/conus/{stream}/hourly'/relative, stream)
            for domain in ('cnrfc', 'b120', 'ucrb', 'yampa'):
                child = root/f'forcing/outputs/{domain}/{stream}/hourly'/relative
                receipt = json.loads(Path(str(child)+'.subset.json').read_text())
                if (receipt['status'] != 'passed' or receipt['output_identity'] != list(fingerprint(child))
                        or receipt['source_identity'] != list(fingerprint(receipt['source']))):
                    raise ValueError('Stale hourly subset')
        for domain in ('conus', 'cnrfc', 'b120', 'ucrb', 'yampa'):
            base = root/f'forcing/outputs/{domain}/{stream}'
            paths = [(summary_path(base/'daily', d), 'daily') for d in sorted(summaries)]
            paths += [(summary_path(base/'monthly', d, monthly=True), 'monthly')
                      for d in sorted(months)]
            for path, resolution in paths:
                audit_summary(path, resolution)
                if domain != 'conus':
                    receipt = json.loads(Path(str(path)+'.subset.json').read_text())
                    if (receipt['status'] != 'passed' or receipt['output_identity'] != list(fingerprint(path))
                            or receipt['source_identity'] != list(fingerprint(receipt['source']))):
                        raise ValueError('Stale summary subset')
        if check_only:
            atomic_json(output/'finalization-readiness.json', {
                'status': 'passed', 'stream': stream, 'production_modified': False,
                'archive_start': str(archive_start) if archive_start else None,
                'daily': sorted(map(str, summaries)), 'monthly': sorted(map(str, months)),
                'deferred': deferred})
            return
        for day in dates:
            path = root/f'forcing/outputs/conus/{stream}/hourly' /day.strftime('%Y/%m/%Y%m%d.LDASIN_DOMAIN1.manifest.json')
            manifest = json.loads(path.read_text())
            manifest.update(derived_products_pending=bool(deferred), derived_products_deferred=deferred,
                            derived_lineage_review=str(report_path))
            atomic_json(path, manifest)
            if stream == 'nrt':
                receipt_path = Path(str(path).removesuffix('.manifest.json')+'.nrt-receipt.json')
                receipt = json.loads(receipt_path.read_text())
                receipt.update(derived_products_pending=bool(deferred), derived_products_deferred=deferred,
                               derived_lineage_review=str(report_path))
                atomic_json(receipt_path, receipt)
        report.update(status=('published_hourly_daily_current_monthly_pending' if daily_only else
                              'published_available_products_current_terminal_deferred' if deferred
                              else 'published_all_products_current'), derived_products_pending=bool(deferred),
                      derived_products_deferred=deferred,
                      production_modified=True, completion_review='hourly and derived current identities checked')
        atomic_json(report_path, report)


def publish_live(root, output, scratch, source_review=None):
    """Reuse tested candidates and transaction machinery, preserving originals."""
    from publish_prism_repair_wave import DOMAINS, acquire_locks, publish_subsets
    rehearsal = json.loads((output/'report.json').read_text())
    source_build = rehearsal.get('source_build', False)
    if source_build and source_review is None:
        raise ValueError('Source-built release requires matching scientific review')
    stream = release_stream(rehearsal)
    if rehearsal['status'] not in ('passed_metadata_publication_rehearsal', 'prepared_from_accepted_audit') or not 1 <= len(rehearsal['days']) <= 7:
        raise ValueError('Passed bounded release rehearsal required')
    dates = [datetime.fromisoformat(r['day']).date() for r in rehearsal['days']]
    live_work = output/'live'
    live_work.mkdir(exist_ok=True)
    report = {'status': 'running', 'stream': stream, 'days': [], 'originals_retained': True,
              'source_build': source_build,
              'production_modified': False,
              'derived_products_pending': True, 'model_runs_authorized': False}
    with ExitStack() as stack:
        acquire_locks(stack, root, min(dates), max(dates), timeout_seconds=900)
        try:
            for day in dates:
                relative = day.strftime('%Y/%m/%Y%m%d.LDASIN_DOMAIN1')
                target = root/f'forcing/outputs/conus/{stream}/hourly'/relative
                source = output/'prepared'/relative
                metadata = json.loads((output/f'{day}.metadata.json').read_text())
                source_evidence = source_release_evidence(metadata, source_review) if source_build else None
                source_receipt = None
                if source_build:
                    from hydro_ops.forcing.repair_batch import (
                        source_baseline_receipt,
                        source_baseline_root,
                    )
                    baseline = source_baseline_root(root, source_evidence['baseline_root'])/relative
                    source_receipt = json.loads(source_baseline_receipt(baseline).read_text())
                sandbox_plan = json.loads((output/f'{day}.plan.json').read_text())
                if digest(source) != metadata['sha256']:
                    raise ValueError('Prepared payload changed after rehearsal')
                old_manifest = live_work/f'{day}.original-manifest.json'
                nrt_receipt = Path(str(target)+'.nrt-receipt.json')
                old_nrt_receipt = live_work/f'{day}.original-nrt-receipt.json'
                manifest_path = Path(str(target)+'.manifest.json')
                plan_path = live_work/f'{day}.plan.json'
                if not plan_path.exists():
                    if digest(target) != sandbox_plan['old_sha256']:
                        raise ValueError('Live original changed since rehearsal')
                    old = json.loads(manifest_path.read_text())
                    if old_manifest.exists():
                        if json.loads(old_manifest.read_text()) != old:
                            raise ValueError('Original manifest changed during preparation')
                    else:
                        atomic_json(old_manifest, old)
                    if stream == 'nrt' and nrt_receipt.exists() and not old_nrt_receipt.exists():
                        atomic_json(old_nrt_receipt, json.loads(nrt_receipt.read_text()))
                    if source_build or not isinstance(old.get('static_envelope'), dict):
                        mask = root/'forcing/static/coverage/conus/nldas2_seven_met_static_envelope_v4.nc'
                        original_check = None if source_build else verify_static_envelope(target, mask)
                        candidate_check = verify_static_envelope(source, mask)
                        atomic_json(live_work/f'{day}.envelope-readback.json', {
                            'status': 'passed', 'old_sha256': sandbox_plan['old_sha256'],
                            'new_sha256': metadata['sha256'],
                            'original': original_check, 'candidate': candidate_check})
                    candidate = live_work/source.name
                    staged = scratch/source.name
                    part = candidate.with_name(candidate.name+'.part')
                    stage_live_candidate(source, part, staged)
                    os.replace(part, candidate)
                    checksum = digest(candidate)
                    gate = live_work/f'{day}.acceptance.json'
                    acceptance = {'status': 'passed', 'policy': POLICY,
                        'changed_fields': ['RAINRATE', 'T2D', 'Q2D', 'LWDOWN'],
                        'metadata_and_payload_verified': True, 'fullgrid_accepted': True,
                        'metadata_evidence': str(output/f'{day}.metadata.json'),
                        'files': [{'path': str(candidate), 'sha256': checksum}]}
                    if source_build:
                        from hydro_ops.forcing.rain_repair_writer import FIELDS
                        acceptance.update(changed_fields=list(FIELDS), source_build_accepted=True,
                                          static_envelope_verified=True, source_evidence=source_evidence,
                                          source_baseline_receipt=source_receipt)
                    atomic_json(gate, acceptance)
                    atomic_json(plan_path, {'authorization': SOURCE_AUTHORIZATION if source_build else 'audited-four-field-production-v1',
                        'stream': stream,
                        'target': str(target), 'candidate': str(candidate),
                        'original_snapshot': sandbox_plan['original_snapshot'],
                        'old_identity': list(fingerprint(target)), 'old_sha256': sandbox_plan['old_sha256'],
                        'new_sha256': checksum, 'audit': str(gate), 'audit_sha256': digest(gate),
                        'receipt': str(live_work/f'{day}.transaction.json')})
                plan = json.loads(plan_path.read_text())
                result = publish(plan_path, root, production=True)
                report['production_modified'] = True
                old = json.loads(old_manifest.read_text())
                identity = dict(zip(('inode', 'bytes', 'mtime_ns'), fingerprint(target), strict=True))
                evidence = {'status': 'published', 'policy': POLICY, 'published_identity': identity,
                    'file_sha256': plan['new_sha256'], 'candidate_audit': plan['audit']}
                publication = live_work/f'{day}.publication.json'
                atomic_json(publication, evidence)
                if not source_build and isinstance(old.get('static_envelope'), dict):
                    envelope = dict(old['static_envelope'])
                else:
                    readback = live_work/f'{day}.envelope-readback.json'
                    checked = json.loads(readback.read_text())
                    if (checked['status'] != 'passed' or checked['old_sha256'] != plan['old_sha256']
                            or checked['new_sha256'] != plan['new_sha256']):
                        raise ValueError('Missing/stale envelope readback evidence')
                    envelope = dict(checked['candidate'], reconstruction_audit=str(readback))
                envelope.update(published_identity=identity, file_sha256=plan['new_sha256'],
                    audit=str(publication), verification='inherited envelope; repair preserves finite masks',
                    active_values_unchanged=False, retained_values_unchanged=False)
                verification = 'accepted_fourfield_repair_and_metadata_payload_verification'
                if source_build:
                    verification = 'accepted_source_build_and_metadata_payload_verification'
                    envelope['verification'] = 'all-eight-field candidate envelope readback'
                    evidence['source_build'] = source_evidence
                    atomic_json(publication, evidence)
                stale = [day-timedelta(days=1), day]
                atomic_json(manifest_path, {'day': str(day), 'daily_file': str(target), 'verified': True,
                    'verification': verification,
                    'published_identity': identity, 'compression': old.get('compression'),
                    'static_envelope': envelope, 'combined_repair': evidence,
                    'previous_manifest': str(old_manifest), 'derived_products_pending': True,
                    'daily_dates_to_refresh': [str(d) for d in stale],
                    'monthly_periods_to_refresh': sorted({d.strftime('%Y-%m') for d in stale})})
                if stream == 'nrt':
                    from hydro_ops.forcing.nrt_cycle import identity as nrt_identity
                    refreshed = (dict(source_receipt) if source_build else
                                 json.loads(old_nrt_receipt.read_text()) if old_nrt_receipt.exists() else {})
                    if source_build:
                        # A baseline fingerprint is not a constrained NRT fingerprint.
                        refreshed.pop('input_fingerprint', None)
                        refreshed['source_build'] = source_evidence
                    for key in ('rain_repair', 'temperature_refresh'):
                        refreshed.pop(key, None)
                    refreshed.update(status='passed', verified=True, day=str(day), daily_file=str(target),
                        forcing_stream='nrt', published_identity=nrt_identity(target), sha256=plan['new_sha256'],
                        complete_day=True, prism_constrained=True, combined_repair=evidence,
                        previous_nrt_receipt=str(old_nrt_receipt) if old_nrt_receipt.exists() else None,
                        derived_products_pending=True,
                        verification=verification)
                    atomic_json(nrt_receipt, refreshed)
                # Keep old subset inodes/receipts before the established atomic subset writer.
                for domain in DOMAINS:
                    child = root/f'forcing/outputs/{domain}/{stream}/hourly'/relative
                    backup = live_work/'original-subsets'/domain/relative
                    if child.exists() and not backup.exists():
                        backup.parent.mkdir(parents=True, exist_ok=True)
                        os.link(child, backup)
                        receipt = Path(str(child)+'.subset.json')
                        if receipt.exists():
                            shutil.copy2(receipt, Path(str(backup)+'.subset.json'))
                subsets = publish_subsets(root, relative, scratch, stream=stream)
                report['days'].append({'day': str(day), 'publication': result, 'subsets': subsets})
                atomic_json(live_work/'report.json', report)
            report['status'] = 'published_hourly_subsets_summaries_pending'
        except Exception as exc:
            report.update(status='needs_attention', error=repr(exc))
            raise
        finally:
            atomic_json(live_work/'report.json', report)
            atomic_json(root/f'forcing/work/combined-release-{os.environ["SLURM_JOB_ID"]}.json', report)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--audit-job', required=True, type=int)
    parser.add_argument('--publication-job', type=int)
    parser.add_argument('--boundary-gate', type=Path, help='Accepted adjacent-block gate; prepare directly without repeating sandbox rehearsal')
    parser.add_argument('--work-dir', required=True, type=Path)
    parser.add_argument('--publish-live', action='store_true', help='Publish only an already rehearsed batch, retaining originals')
    parser.add_argument('--check-finalization', action='store_true', help='Read-only check of the exact finalization requirements')
    parser.add_argument('--finalize-live', action='store_true', help='Verify derived lineage and close completed live batch')
    parser.add_argument('--terminal-day', type=date.fromisoformat)
    parser.add_argument('--archive-start', type=date.fromisoformat, help='First NRT calendar day, bound to accepted missing-predecessor evidence')
    parser.add_argument('--daily-only', action='store_true', help='NRT pilot finalization; explicitly retain monthly pending flag')
    parser.add_argument('--nrt-release-gate', type=Path, help='Passed bounded live NRT release before batch publication')
    parser.add_argument('--source-review', type=Path, help='Matching scientific review for source-built NRT release')
    args = parser.parse_args()
    root = Path(os.environ['HYDRO_OPS_PROJECT_ROOT']).resolve()
    output = sandbox(args.work_dir, root)
    output.mkdir(parents=True, exist_ok=True)
    with (output/'controller.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if args.finalize_live or args.check_finalization:
            finalize_live(root, output, args.terminal_day, args.daily_only, args.archive_start, args.check_finalization)
            return
        scratch = Path(f'/scratch/{os.environ["SLURM_JOB_USER"]}/job_{os.environ["SLURM_JOB_ID"]}/release')
        scratch.mkdir(parents=True, exist_ok=True)
        if args.publish_live:
            publish_live(root, output, scratch, args.source_review)
            return
        audit_path = root/f'forcing/work/repair-readiness-{args.audit_job}/report.json'
        audit = json.loads(audit_path.read_text())
        transport_root = root/f'forcing/work/fullsize-repair-publication-{args.publication_job}'
        boundary = None
        if args.boundary_gate:
            boundary = json.loads(args.boundary_gate.read_text())
            if boundary['status'] != 'passed_adjacent_block_gate' or args.audit_job not in boundary['audit_jobs']:
                raise ValueError('Matching adjacent-block acceptance required')
            if digest(audit_path) != boundary['audit_sha256'][str(args.audit_job)]:
                raise ValueError('Physical audit changed since boundary acceptance')
        else:
            transport = json.loads((transport_root/'report.json').read_text())
        candidate_report = json.loads(Path(audit['candidate_report']).read_text())
        stream = release_stream(candidate_report)
        if stream == 'nrt':
            if boundary is None:
                if (transport.get('stream') != 'nrt' or not transport.get('source_identities_unchanged')
                        or not transport.get('interrupted_replace_recovered')):
                    raise ValueError('NRT release requires matching passed sandbox recovery evidence')
            else:
                require_nrt_batch_gate(boundary, args.nrt_release_gate)
        if (audit['status'] != 'passed_ingestion_checks_scientific_review_pending'
                or (boundary is None and transport['status'] != 'passed_sandbox_publication')
                or candidate_report['thermal_method'] != 'fast_8_stable'
                or candidate_report['status'] != 'completed_diagnostic'):
            raise ValueError('Accepted physical, method and transport evidence required')
        files = candidate_report['files']
        if not 1 <= len(files) <= 7:
            raise ValueError('Initial release rehearsal is bounded to seven days')
        grid = {Path(r['file']).resolve(): r for r in audit['fullgrid']}
        report = {'status': 'running', 'stream': stream, 'policy': POLICY, 'production_modified': False,
                  'live_publication_authorized': False, 'days': [], 'originals_retained': True}
        report['source_build'] = bool(candidate_report.get('source_baseline_root'))
        try:
            for row in files:
                source = Path(row['candidate']).resolve()
                day = datetime.strptime(source.name[:8], '%Y%m%d').replace(tzinfo=UTC).date()
                relative = day.strftime('%Y/%m/%Y%m%d.LDASIN_DOMAIN1')
                if not grid[source]['all_eight_fields_finite_physical']:
                    raise ValueError('Missing full-grid gate')
                if boundary is not None:
                    if list(fingerprint(source)) != boundary['candidate_identities'].get(str(source)):
                        raise ValueError('Candidate changed after boundary acceptance')
                    live = root/f'forcing/outputs/conus/{stream}/hourly'/relative
                    if list(fingerprint(live)) != boundary['original_identities'].get(str(live)):
                        raise ValueError('Original changed after boundary acceptance')
                    original = output/'originals'/relative
                    original.parent.mkdir(parents=True, exist_ok=True)
                    if not original.exists():
                        os.link(live, original)
                    old_plan = {'candidate': str(source), 'new_sha256': digest(source),
                                'old_sha256': digest(original), 'original_snapshot': str(original)}
                else:
                    old_plan = json.loads((transport_root/f'{day}.plan.json').read_text())
                if Path(old_plan['candidate']).resolve() != source or digest(source) != old_plan['new_sha256']:
                    raise ValueError('Candidate differs from tested publication')
                original = Path(old_plan['original_snapshot'])
                live = root/f'forcing/outputs/conus/{stream}/hourly'/relative
                if digest(live) != old_plan['old_sha256']:
                    raise ValueError('Live original changed since tested repair')
                candidate = output/'prepared'/relative
                evidence_path = output/f'{day}.metadata.json'
                if not evidence_path.exists():
                    if candidate.exists():
                        raise ValueError('Unreceipted prepared file; inspect before retry')
                    staged = scratch/source.name
                    shutil.copy2(source, staged)
                    evidence = {'status': 'passed', 'source_sha256': old_plan['new_sha256'],
                                'physical_audit': str(audit_path), 'physical_audit_sha256': digest(audit_path),
                                'candidate_report': audit['candidate_report'],
                                'candidate_report_sha256': digest(audit['candidate_report']),
                                'release_gate': str(args.boundary_gate) if boundary is not None else str(transport_root/'report.json'),
                                'nrt_live_release_gate': str(args.nrt_release_gate) if args.nrt_release_gate else None,
                                'nrt_live_release_gate_sha256': digest(args.nrt_release_gate) if args.nrt_release_gate else None,
                                'temperature_sensitivity_user_accepted': True}
                    if report['source_build']:
                        evidence['source_baseline_root'] = candidate_report['source_baseline_root']
                        evidence['stream'] = stream
                    if candidate_report.get('thermal_archive_edge'):
                        evidence['archive_edge'] = {
                            'thermal': candidate_report['thermal_archive_edge'],
                            'precipitation': [r['archive_start_reconstruction']
                                              for r in candidate_report['rain_windows']
                                              if 'archive_start_reconstruction' in r],
                        }
                    history = rewrite_metadata(staged, evidence)
                    chunks = verify_payloads(source, staged)
                    candidate.parent.mkdir(parents=True, exist_ok=True)
                    part = candidate.with_name(candidate.name+'.part')
                    shutil.copy2(staged, part)
                    os.replace(part, candidate)
                    atomic_json(evidence_path, {'status': 'passed', 'policy': POLICY,
                        'source_sha256': old_plan['new_sha256'], 'sha256': digest(candidate),
                        'all_eight_fields_and_time_unchanged': True, 'chunks_verified': chunks,
                        'historical_attributes': history, 'evidence': evidence})
                prepared = json.loads(evidence_path.read_text())
                if (prepared['source_sha256'] != old_plan['new_sha256']
                        or digest(candidate) != prepared['sha256']):
                    raise ValueError('Prepared candidate identity mismatch')
                if boundary is not None:
                    # Live writer needs preserved-original evidence, not a repeated
                    # sandbox transaction or another set of test subsets.
                    atomic_json(output/f'{day}.plan.json', old_plan)
                    report['days'].append({'day': str(day), 'metadata': str(evidence_path)})
                    atomic_json(output/'report.json', report)
                    continue
                target = output/'published'/relative
                target.parent.mkdir(parents=True, exist_ok=True)
                plan_path = output/f'{day}.plan.json'
                if not plan_path.exists():
                    if not target.exists():
                        os.link(original, target)
                    gate = output/f'{day}.acceptance.json'
                    atomic_json(gate, {'status': 'passed', 'scope': 'sandbox_metadata_release',
                        'files': [{'path': str(candidate), 'sha256': prepared['sha256']}],
                        'metadata_audit': str(evidence_path)})
                    atomic_json(plan_path, {'target': str(target), 'candidate': str(candidate),
                        'original_snapshot': str(original), 'old_identity': list(fingerprint(target)),
                        'old_sha256': old_plan['old_sha256'], 'new_sha256': prepared['sha256'],
                        'audit': str(gate), 'audit_sha256': digest(gate),
                        'receipt': str(output/f'{day}.transaction.json')})
                # Exercise interruption only for a fresh transaction, then recover.
                receipt = output/f'{day}.transaction.json'
                if not receipt.exists():
                    try:
                        publish(plan_path, root, interrupt_after_replace=True)
                    except RuntimeError as exc:
                        if str(exc) != 'Injected interruption after replacement':
                            raise
                publish(plan_path, root)
                assert publish(plan_path, root)['status'] == 'already_published'
                stale = [day-timedelta(days=1), day]
                manifest = {'day': str(day), 'daily_file': str(target), 'verified': True,
                    'verification': 'accepted_fullgrid_plus_metadata_only_payload_verification',
                    'published_identity': dict(zip(('inode', 'bytes', 'mtime_ns'), fingerprint(target), strict=True)),
                    'combined_repair': {'policy': POLICY, 'status': 'sandbox_published',
                        'audit': str(evidence_path), 'sha256': prepared['sha256']},
                    'previous_manifest': str(live)+'.manifest.json',
                    'derived_products_pending': True,
                    'daily_dates_to_refresh': [str(d) for d in stale],
                    'monthly_periods_to_refresh': sorted({d.strftime('%Y-%m') for d in stale})}
                atomic_json(Path(str(target)+'.manifest.json'), manifest)
                for domain in ('cnrfc', 'ucrb', 'b120', 'yampa'):
                    dest = output/'subsets'/domain/relative
                    done = dest.with_name(dest.name+'.release.json')
                    if not done.exists():
                        subset(target, dest, root/f'nwm/static/domains/{domain}/parameters/domain_masks.nc')
                        atomic_json(done, {'source_sha256': prepared['sha256'], 'sha256': digest(dest)})
                    else:
                        record = json.loads(done.read_text())
                        if record != {'source_sha256': prepared['sha256'], 'sha256': digest(dest)}:
                            raise ValueError('Subset changed since checkpoint')
                report['days'].append({'day': str(day), 'manifest': str(target)+'.manifest.json',
                                       'all_four_subsets': True, 'retry_verified': True})
                atomic_json(output/'report.json', report)
            report['status'] = 'prepared_from_accepted_audit' if boundary is not None else 'passed_metadata_publication_rehearsal'
        except Exception as exc:
            report.update(status='needs_attention', error=repr(exc))
            raise
        finally:
            atomic_json(output/'report.json', report)
            atomic_json(root/f'forcing/work/combined-release-{os.environ["SLURM_JOB_ID"]}.json',
                        {**report, 'workspace': str(output)})


if __name__ == '__main__':
    main()
