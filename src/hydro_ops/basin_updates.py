"""Fail-closed reuse of basin month checkpoints for revision-aware updates."""
import json
import shutil
from pathlib import Path

from hydro_ops.basin_statistics import selected_month_days
from hydro_ops.web.globus_transfer import atomic_json, digest


def canonical_nrt_receipt(item):
    """Follow the promoted model archive without accepting changed source values."""
    old = '/nwm/outputs/cnrfc/nrt/aligned_fourfield_nrt_v1/'
    return {**item, 'path': item['path'].replace(old, '/nwm/outputs/cnrfc/nrt/')}


def reuse_reason(record, checkpoint, days, weight_hash):
    """Return None only when a checkpoint still describes the current inputs."""
    if record.get('day_numbers') != days:
        return 'changed_day_coverage'
    if record.get('weight_hash') != weight_hash:
        return 'changed_weights'
    if not checkpoint.is_file() or digest(checkpoint) != record.get('checkpoint_sha256'):
        return 'missing_or_corrupt_checkpoint'
    for item in record['inputs']:
        path = Path(item['path'])
        if not path.is_file():
            return 'missing_source'
        stat = path.stat()
        if stat.st_size != item['size'] or stat.st_mtime_ns != item['mtime_ns']:
            return 'revised_source'
    return None


def stage_reusable_months(previous, plan):
    """Copy verified checkpoints into fresh work directories, never overwrite."""
    audit = json.loads((previous/'assembly-audit.json').read_text())
    old_plan = json.loads((previous/'plan.json').read_text())
    if audit['status'] != 'consolidated_audit_passed' or audit['errors']:
        raise ValueError('Previous campaign has not passed audit')
    if old_plan.get('stream', 'retro') != 'nrt' or plan.get('stream') != 'nrt':
        raise ValueError('NRT-only checkpoint reuse')
    if old_plan['source_sha256'] != plan['source_sha256']:
        raise ValueError('Changed basin collection')
    old_entries = {e['year']: e for e in old_plan['entries']}
    weight_hash = digest(Path(plan['weights'])/'manifest.json')
    report = {'reused': [], 'recompute': {}, 'previous_campaign': str(previous)}
    for entry in plan['entries']:
        destination = Path(entry['work'])/'months'
        destination.mkdir(parents=True, exist_ok=False)
        old = old_entries.get(entry['year'])
        for month in range(1, 13):
            days = selected_month_days(entry['year'], month, entry['start_date'], entry['end_date'])
            if not days:
                continue
            stamp = f'{entry["year"]:04d}-{month:02d}'
            source = Path(old['work'])/'months'/f'{stamp}.npz' if old else None
            receipt = source.with_suffix('.json') if source else None
            reason = 'new_month'
            if receipt and receipt.is_file():
                record = json.loads(receipt.read_text())
                record['inputs'] = [canonical_nrt_receipt(i) for i in record['inputs']]
                reason = reuse_reason(record, source, days, weight_hash)
            if reason:
                report['recompute'][stamp] = reason
            else:
                shutil.copy2(source, destination/source.name)
                atomic_json(destination/receipt.name, record)
                if digest(destination/source.name) != record['checkpoint_sha256']:
                    raise ValueError('Checkpoint changed while copying')
                report['reused'].append(stamp)
    return report
