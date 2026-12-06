"""Publish accepted NRT precipitation boundary hours with existing transactions.

The gate must bind unchanged other fields/hours, conservative window totals and
all-field static-envelope checks. Keep originals and refresh derived products
separately. This command never reconstructs scientific fields.
"""
import argparse
import json
import os
import shutil
from contextlib import ExitStack
from datetime import date, timedelta
from pathlib import Path

from publish_prism_repair_wave import acquire_locks, publish_subsets

from hydro_ops.forcing.nrt_cycle import identity
from hydro_ops.forcing.rain_repair_writer import digest, fingerprint
from hydro_ops.forcing.repair_transaction import (
    atomic_json,
    publish,
    sandbox,
    validate_nrt_boundary_audit,
)


def read(path):
    return json.loads(Path(path).read_text())


def prepare_candidate(source, output, scratch):
    from netCDF4 import Dataset

    from hydro_ops.forcing.combined_repair_release import PREPARED_STATE, verify_payloads

    target = output/'prepared'/source.name
    target.parent.mkdir(exist_ok=True)
    if not target.exists():
        temporary = scratch/source.name
        shutil.copy2(source, temporary)
        with Dataset(temporary, 'r+') as ds:
            ds.boundary_halo_status = PREPARED_STATE
            ds.publication_state = PREPARED_STATE
        verify_payloads(source, temporary)
        part = target.with_suffix('.part')
        shutil.copy2(temporary, part)
        if digest(temporary) != digest(part):
            raise ValueError('Boundary preparation transfer mismatch')
        os.replace(part, target)
    verify_payloads(source, target)
    with Dataset(target) as ds:
        if ds.boundary_halo_status != PREPARED_STATE or ds.publication_state != PREPARED_STATE:
            raise ValueError('Boundary candidate has unaccepted publication metadata')
    return target


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--gate', type=Path, required=True)
    parser.add_argument('--work-dir', type=Path, required=True)
    parser.add_argument('--finalize', action='store_true')
    args = parser.parse_args()
    root = Path(os.environ['HYDRO_OPS_PROJECT_ROOT']).resolve()
    out = sandbox(args.work_dir, root)
    out.mkdir(parents=True, exist_ok=True)
    gate_path = args.gate.resolve()
    gate = read(gate_path)
    if gate.get('status') != 'passed_isolated_halo_joins' or not gate.get('halos'):
        raise ValueError('Accepted isolated boundary repair required')
    rows = gate['halos']
    days = [date.fromisoformat(Path(r['original']).name[:8]) for r in rows]
    scratch = Path(f"/scratch/{os.environ['SLURM_JOB_USER']}/job_{os.environ['SLURM_JOB_ID']}")
    scratch.mkdir(parents=True, exist_ok=True)
    report = {'status':'running','stream':'nrt','days':[], 'originals_retained':True,
              'gate':str(gate_path),'gate_sha256':digest(gate_path)}
    with ExitStack() as stack:
        acquire_locks(stack,root,min(days),max(days),timeout_seconds=900)
        try:
            if args.finalize:
                from audit_repaired_forcing_lineage import audit_summary
                from backfill_forcing_summaries import audited

                from hydro_ops.forcing.temporal_summary import summary_path
                report = read(out/'report.json')
                for day in days:
                    relative=day.strftime('%Y/%m/%Y%m%d.LDASIN_DOMAIN1')
                    target=root/'forcing/outputs/conus/nrt/hourly'/relative
                    audited(target,'nrt')
                    for domain in ('conus','cnrfc','b120','ucrb','yampa'):
                        if domain!='conus':
                            child=root/f'forcing/outputs/{domain}/nrt/hourly'/relative
                            receipt=read(str(child)+'.subset.json')
                            if (receipt['status']!='passed' or receipt['output_identity']!=list(fingerprint(child))
                                    or receipt['source_identity']!=list(fingerprint(receipt['source']))):
                                raise ValueError('Stale hourly subset')
                        for d in (day-timedelta(days=1),day):
                            audit_summary(summary_path(root/f'forcing/outputs/{domain}/nrt/daily',d),'daily')
                        audit_summary(summary_path(root/f'forcing/outputs/{domain}/nrt/monthly',day.replace(day=1),monthly=True),'monthly')
                    for suffix in ('.manifest.json','.nrt-receipt.json'):
                        path=Path(str(target)+suffix)
                        if path.exists():
                            data=read(path);data['derived_products_pending']=False;atomic_json(path,data)
                report.update(status='published_all_products_current',derived_products_pending=False)
                return
            target_names = {r['original'] for r in rows}
            for path, pin in {**gate['candidate_identities'], **gate['original_identities']}.items():
                if path not in target_names and list(fingerprint(path)) != pin:
                    raise ValueError(f'Boundary gate context changed: {path}')
            # Validate all target/evidence scopes before the first replacement.
            for row,day in zip(rows,days,strict=True):
                target=root/'forcing/outputs/conus/nrt/hourly'/day.strftime('%Y/%m/%Y%m%d.LDASIN_DOMAIN1')
                if str(target)!=row['original']:
                    raise ValueError('Boundary target outside NRT calendar archive')
                candidate=Path(row['candidate'])
                if list(fingerprint(candidate))!=row['candidate_identity'] or digest(candidate)!=row['candidate_sha256']:
                    raise ValueError('Boundary candidate changed')
                check=gate['static_envelope_checks'][str(target)]
                if check['input_identity']!=row['candidate_identity'] or check['missing_active_values'] or check['valid_outside_mask']:
                    raise ValueError('Stale boundary mask audit')
                if digest(check['mask'])!=check['mask_file_sha256']:
                    raise ValueError('Envelope changed')
                original_candidate = candidate
                candidate = prepare_candidate(original_candidate, out, scratch)
                prepared_sha = digest(candidate)
                audit={'status':'passed','boundary_gate':str(gate_path),'boundary_gate_sha256':digest(gate_path),
                       'boundary_candidate':str(original_candidate),'metadata_and_payload_verified':True,
                       'prepared_sha256':prepared_sha,'files':[{'path':str(candidate),'sha256':prepared_sha}]}
                validate_nrt_boundary_audit(audit,candidate)
                plan_path=out/f'{day}.plan.json'
                if not plan_path.exists():
                    if list(fingerprint(target))!=row['old_identity']:
                        raise ValueError('Live original changed')
                    backup=out/'originals'/target.name;backup.parent.mkdir(exist_ok=True)
                    if not backup.exists(): os.link(target,backup)
                    if list(fingerprint(backup))!=row['old_identity']: raise ValueError('Original snapshot changed')
                    atomic_json(out/f'{day}.original-manifest.json',read(str(target)+'.manifest.json'))
                    receipt=Path(str(target)+'.nrt-receipt.json')
                    if receipt.exists(): atomic_json(out/f'{day}.original-nrt-receipt.json',read(receipt))
                    audit_path=out/f'{day}.acceptance.json';atomic_json(audit_path,audit)
                    atomic_json(plan_path,{'authorization':'audited-rain-only-production-v1','stream':'nrt',
                        'target':str(target),'candidate':str(candidate),'original_snapshot':str(backup),
                        'old_identity':row['old_identity'],'old_sha256':digest(backup),'new_sha256':prepared_sha,
                        'audit':str(audit_path),'audit_sha256':digest(audit_path),'receipt':str(out/f'{day}.transaction.json')})
            for row,day in zip(rows,days,strict=True):
                target=Path(row['original']);relative=day.strftime('%Y/%m/%Y%m%d.LDASIN_DOMAIN1')
                publish(out/f'{day}.plan.json',root,production=True)
                prepared_sha = read(out/f'{day}.plan.json')['new_sha256']
                pin=dict(zip(('inode','bytes','mtime_ns'),fingerprint(target),strict=True))
                evidence={'status':'published','published_identity':pin,'file_sha256':prepared_sha,
                    'candidate_audit':str(out/f'{day}.acceptance.json'),'policy':'support-aware-rain-only-v1',
                    'nonrain_compressed_chunks_unchanged':True,'active_rain_coverage_verified':True,'outside_envelope_missing':True,
                    'boundary_window':row['window'],'changed_hours':row['hours']}
                publication=out/f'{day}.publication.json';atomic_json(publication,evidence)
                envelope=dict(gate['static_envelope_checks'][str(target)],audit=str(publication),
                              published_identity=pin,file_sha256=prepared_sha)
                old=read(out/f'{day}.original-manifest.json')
                atomic_json(Path(str(target)+'.manifest.json'),{
                    'day':str(day),'daily_file':str(target),'verified':True,'static_envelope':envelope,
                    'compression':old.get('compression'),'rain_repair':evidence,
                    'previous_manifest':str(out/f'{day}.original-manifest.json'),'derived_products_pending':True})
                saved=out/f'{day}.original-nrt-receipt.json'
                if saved.exists():
                    receipt=read(saved);receipt.pop('combined_repair',None)
                    receipt.update(status='passed',published_identity=identity(target),sha256=prepared_sha,
                                   rain_repair=evidence,derived_products_pending=True)
                    atomic_json(Path(str(target)+'.nrt-receipt.json'),receipt)
                # Retain old subdomain payloads and receipts before replacement.
                for domain in ('cnrfc','ucrb','b120','yampa'):
                    child=root/f'forcing/outputs/{domain}/nrt/hourly'/relative
                    backup=out/'original-subsets'/domain/child.name;backup.parent.mkdir(parents=True,exist_ok=True)
                    if not backup.exists(): os.link(child,backup)
                    old_receipt=Path(str(child)+'.subset.json');saved_receipt=Path(str(backup)+'.subset.json')
                    if old_receipt.exists() and not saved_receipt.exists(): atomic_json(saved_receipt,read(old_receipt))
                subsets=publish_subsets(root,relative,scratch,stream='nrt')
                report['days'].append({'day':str(day),'subsets':subsets})
                atomic_json(out/'report.json',report)
            report.update(status='published_hourly_subsets_summaries_pending',derived_products_pending=True)
        except BaseException as exc:
            report.update(status='needs_attention',error=str(exc))
            raise
        finally:
            atomic_json(out/'report.json',report)


if __name__ == '__main__':
    main()
