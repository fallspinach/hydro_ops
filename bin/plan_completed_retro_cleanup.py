"""Read-only, file-explicit cleanup plan for completed retro repair/rerun data.

No execution mode. Unreviewed workspaces, all checkpoints, NRT, climatologies,
source inputs and audit evidence remain protected. Existing executors must not
consume this format. Execution requires a separate review and fresh preflight.
"""
import argparse
import json
import os
import re
import subprocess
from collections import Counter
from datetime import UTC, datetime
from functools import cache
from itertools import pairwise
from pathlib import Path

from backfill_forcing_summaries import audited
from plan_baseline_cleanup import evidence
from plan_forcing_repair_cleanup import file_record

from hydro_ops.forcing.repair_transaction import atomic_json

CAMPAIGN = 'aligned_fourfield_retro_v1'
DOMAINS = ('cnrfc', 'ucrb', 'b120', 'yampa')


def inventory_matches(old, current):
    return (all(old[k] == current[k] for k in ('device', 'inode', 'bytes', 'links', 'allocated_bytes'))
            and old['mtime_ns'] == current['identity'][2])


def old_model_target(root, relative):
    """Only old unqualified daily/hourly products, never tests or restarts."""
    p = Path(relative)
    parts = p.parts
    if (len(parts) != 8 or parts[:2] != ('nwm', 'outputs') or parts[2] not in DOMAINS
            or parts[3] != 'retro' or parts[4] not in ('daily', 'hourly')
            or not re.fullmatch(r'\d{8}(?:\d{2})?\.(?:LDASOUT|CHRTOUT)_DOMAIN1(?:\.daily)?', p.name)
            or parts[5:7] != (p.name[:4], p.name[4:6])):
        return None
    return root/'nwm/outputs'/parts[2]/'retro'/CAMPAIGN/Path(*parts[4:])


def hourly_replacement_coverage(old_path, replacement_path, accepted_intervals):
    """Verify actual interval-end timestamps, including a final midnight record.

    Used for boundary files that fail the conservative full-calendar-day check.
    Does not read model fields or require rebuilding accepted outputs.
    """
    import netCDF4 as nc
    import numpy as np

    def times(path):
        with nc.Dataset(path) as ds:
            var = ds['time']
            raw = var[:]
            if raw.ndim != 1 or not len(raw) or np.ma.getmaskarray(raw).any() or not np.isfinite(raw).all():
                raise ValueError('Invalid hourly timestamps')
            decoded = list(nc.num2date(raw, var.units, calendar=getattr(var, 'calendar', 'standard'),
                                      only_use_cftime_datetimes=False, only_use_python_datetimes=True))
            if any(a >= b for a, b in pairwise(decoded)):
                raise ValueError('Unordered or duplicate hourly timestamps')
            return decoded
    old, new = times(old_path), times(replacement_path)
    if not set(old).issubset(set(new)):
        raise ValueError('Replacement is missing an old hourly timestamp')
    evidence = set()
    for stamp in old:
        matches = [p for start, end, p in accepted_intervals if start < stamp <= end]
        if not matches:
            raise ValueError('Hourly timestamp outside accepted interval-end coverage')
        evidence.update(matches)
    return {'acceptance': sorted(evidence), 'timestamps': [t.isoformat() for t in old],
            'policy': 'actual_hourly_records_within_start_exclusive_end_inclusive'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--inventory', type=Path, required=True)
    parser.add_argument('--output-dir', type=Path, required=True)
    args = parser.parse_args()
    root = Path(os.environ['HYDRO_OPS_PROJECT_ROOT']).resolve()
    out = args.output_dir.resolve()
    out.relative_to(root/'forcing/status/cleanup')
    out.mkdir(parents=True, exist_ok=False)
    inventory, inventory_proof = evidence(args.inventory.resolve())
    if inventory['status'] != 'review_required' or any(r['errors'] for r in inventory['workspaces']):
        raise ValueError('Complete, error-free inventory required')
    report = {'status': 'running', 'mode': 'plan_only_no_deletion', 'created': datetime.now(UTC).isoformat(),
              'inventory': inventory_proof, 'scope': 'completed retro release payloads, their raw candidates and old unqualified model outputs',
              'protected': ['all NRT work', 'all restart/spinup files', 'all climatology files',
                            'current model and forcing archives', 'all evidence/configuration/scripts',
                            'unreviewed workspaces', '1979-1980 and terminal April18 forcing boundary'],
              'execution_requirements': ['explicit user approval', 'fresh active/queued consumer review',
                  'recheck every deletion/replacement/evidence identity', 'retire affected release retry paths before deleting payloads',
                  'switch downstream model readers and climatologies before removing old unqualified model outputs',
                  'preserve all JSON/audit evidence and durable execution journal'],
              'scheduler': subprocess.check_output(['squeue', '--me', '-h', '-o', '%i|%j|%T|%o|%Z'], text=True),
              'counts': {}, 'root_reviews': {}, 'errors': []}
    report['deferred_model_reason'] = ('Web raster builder still selects repaired_rain_retro_v1 climatology. '
        'Retain old model outputs until downstream campaign/table cutover is verified.')
    atomic_json(out/'report.json', report)
    proofs = {}

    def pin(path):
        path = Path(path)
        key = str(path)
        data, proof = evidence(path)
        if key in proofs and proofs[key] != proof:
            raise ValueError(f'Evidence changed during planning: {path}')
        proofs[key] = proof
        return data

    @cache
    def forcing_proof(stamp):
        target = root/'forcing/outputs/conus/retro/hourly'/f'{stamp[:4]}/{stamp[4:6]}/{stamp}.LDASIN_DOMAIN1'
        before = file_record(target)
        audited(target, 'retro')
        manifest_path = Path(str(target)+'.manifest.json')
        manifest = pin(manifest_path)
        publication = Path(manifest['static_envelope']['audit'])
        pub = pin(publication)
        day = manifest['day']
        plan_path = publication.parent/f'{day}.plan.json'
        plan = pin(plan_path)
        pin(Path(plan['receipt']))
        pin(Path(plan['audit']))
        if (not manifest.get('combined_repair') or pub.get('status') != 'published'
                or manifest.get('derived_products_pending', True)
                or before != file_record(target)):
            raise ValueError('Current retro replacement or derived completion not accepted')
        return {'file': before, 'sha256': plan['new_sha256'], 'evidence': [str(p) for p in
                (manifest_path, publication, plan_path, Path(plan['receipt']), Path(plan['audit']))]}

    @cache
    def model_month(domain, month):
        path = root/f'nwm/runs/{domain}/retro/{CAMPAIGN}/{month}/accepted.json'
        data = pin(path)
        expected = root/f'nwm/outputs/{domain}/retro/{CAMPAIGN}'
        if (not data.get('passed') or data.get('stream') != 'retro'
                or Path(data.get('outputs', '')).resolve() != expected):
            raise ValueError('Model replacement campaign/month not accepted')
        return str(path)

    # Authorize roots only through their successful retro publication records.
    # Raw candidates are selected by exact paths in those accepted release plans.
    releases, candidates = {}, {}
    for item in inventory['workspaces']:
        rel = item['path']
        if not rel.startswith('forcing/work/combined-release-'):
            continue
        base = root/rel
        try:
            path = base/'live/report.json'
            live = pin(path)
            if (live.get('status') != 'published_all_products_current'
                    or live.get('stream', 'retro') != 'retro' or live.get('derived_products_pending') is not False):
                raise ValueError('Not a completed retro release')
            days, raw_candidates = {}, {}
            for row in live['days']:
                stamp = row['day'].replace('-', '')
                if not '19810101' <= stamp < '20260418':
                    continue
                expected = root/f'forcing/outputs/conus/retro/hourly/{stamp[:4]}/{stamp[4:6]}/{stamp}.LDASIN_DOMAIN1'
                if Path(row['publication']['path']).resolve() != expected:
                    raise ValueError('Release target is not canonical retro')
                plan_path = base/f"{row['day']}.plan.json"
                plan = pin(plan_path)
                meta_path = base/f"{row['day']}.metadata.json"
                meta = pin(meta_path)
                if meta.get('status') != 'passed' or meta.get('source_sha256') != plan['new_sha256']:
                    raise ValueError('Release preparation evidence mismatch')
                days[stamp] = [str(path), str(plan_path), str(meta_path)]
                raw = Path(plan['candidate'])
                if (raw.parent.parent == root/'forcing/work'
                        and re.fullmatch(r'combined-repair-\d+', raw.parent.name)
                        and raw.name == stamp+'.LDASIN_DOMAIN1'):
                    raw_candidates[str(raw)] = (rel, stamp, days[stamp])
            releases[rel] = days
            candidates.update(raw_candidates)
            report['root_reviews'][rel] = {'status': 'completed_retro_release', 'days': len(days)}
        except (OSError, ValueError, KeyError, TypeError) as exc:
            report['root_reviews'][rel] = {'status': 'protected', 'reason': str(exc)}
    counts, groups, all_inodes = Counter(), {}, {}
    replacement_proofs = {}
    ledger = Path(inventory['ledger'])
    with ledger.open() as src, (out/'entries.jsonl').open('x') as entries:
        for index, line in enumerate(src, 1):
            old = json.loads(line)
            rel = old['path']; path = root/rel
            key = (old['device'], old['inode'])
            all_inodes[key] = max(all_inodes.get(key, 0), old['allocated_bytes'])
            target = old_model_target(root, rel)
            release = '/'.join(Path(rel).parts[:3])
            raw = candidates.get(str(path))
            stamp = path.name[:8]
            local = Path(rel).parts[3:]
            # Include only dated CONUS payloads under known release locations.
            release_payload = (release in releases and stamp in releases[release]
                and re.fullmatch(r'\d{8}\.LDASIN_DOMAIN1', path.name)
                and (local[:1] in (('originals',), ('prepared',), ('published',))
                     or (len(local) == 2 and local[0] == 'live')))
            if target is None and not raw and not release_payload:
                counts['protected_or_unreviewed'] += 1
                continue
            result = {'path': str(path), 'status': 'blocked', 'inventory': old}
            try:
                current = file_record(path)
                if path.resolve() != path or not inventory_matches(old, current):
                    raise ValueError('Deletion target changed since inventory or traverses a symlink')
                if target is not None:
                    domain = Path(rel).parts[2]
                    proof_key = 'model:'+str(target)
                    replacement = file_record(target)
                    if replacement['bytes'] <= 0 or target.resolve() != target:
                        raise ValueError('Invalid model replacement')
                    proof = {'file': replacement, 'evidence': [model_month(domain, stamp[:6])]}
                    reason = 'superseded model output with accepted same-date replacement'
                else:
                    proof_key = 'forcing:'+stamp
                    proof = forcing_proof(stamp)
                    reason = 'completed retro release payload; retire retry path before deletion'
                    result['retire_release'] = raw[0] if raw else release
                    result['retain_release_evidence'] = raw[2] if raw else releases[release][stamp]
                replacement = proof['file']
                if (current['device'], current['inode']) == (replacement['device'], replacement['inode']):
                    result.update(status='retained_current_inode', reason='Still linked to accepted replacement')
                else:
                    replacement_proofs[proof_key] = proof
                    status = 'deferred_model_cutover' if target is not None else 'eligible_for_review'
                    result.update(status=status, delete=current, replacement_proof=proof_key, reason=reason)
                    if status == 'eligible_for_review':
                        group = groups.setdefault(key, {'count': 0, 'links': current['links'], 'allocated': current['allocated_bytes']})
                        group['count'] += 1
                        if group['links'] != current['links']:
                            group['links_changed'] = True
            except (OSError, ValueError, KeyError, TypeError) as exc:
                result['reason'] = str(exc)
            counts[result['status']] += 1
            entries.write(json.dumps(result)+'\n')
            if index % 10000 == 0:
                report.update(scanned_entries=index, counts=dict(counts))
                atomic_json(out/'report.json', report)
    eligible = [g for g in groups.values() if g['count'] == g['links'] and not g.get('links_changed')]
    atomic_json(out/'replacement-proofs.json', replacement_proofs)
    atomic_json(out/'retained-evidence.json', proofs)
    report.update(status='review_required', counts=dict(counts), scanned_entries=index,
                  inventory_unique_allocated_bytes=sum(all_inodes.values()),
                  eligible_unique_inodes=len(groups), reclaimable_inodes=len(eligible),
                  reclaimable_allocated_bytes=sum(g['allocated'] for g in eligible),
                  retained_external_link_inodes=len(groups)-len(eligible),
                  note='Reclaim estimate counts only inodes whose complete link count is in this plan. Filesystem snapshots may reduce actual savings.',
                  entries=str(out/'entries.jsonl'), replacement_proofs=str(out/'replacement-proofs.json'),
                  retained_evidence=str(out/'retained-evidence.json'))
    atomic_json(out/'report.json', report)


if __name__ == '__main__':
    main()
