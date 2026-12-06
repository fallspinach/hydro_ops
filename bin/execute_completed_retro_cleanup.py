"""Execute an explicitly approved forcing-only completed-retro deletion plan.

Default is full preflight only. Never delete directories or model files. An
interrupted journal requires review; it is not silently resumed.
"""
import argparse
import fcntl
import json
import os
import re
import subprocess
from collections import Counter
from contextlib import ExitStack
from pathlib import Path

from plan_baseline_cleanup import evidence
from plan_forcing_repair_cleanup import file_record

from hydro_ops.forcing.rain_repair_writer import digest
from hydro_ops.forcing.repair_transaction import atomic_json


def portable_record(record):
    """Exclude client mount IDs and asynchronous physical allocation accounting."""
    return {k: v for k, v in record.items() if k not in ('device', 'allocated_bytes', 'sha256')}


def project_record(path, root):
    current = file_record(path)
    if current['device'] != root.stat().st_dev:
        raise ValueError(f'Target is on another filesystem: {path}')
    return current


def check_plan_pin(pin, root):
    path = Path(pin['path'])
    current = project_record(path, root)
    if portable_record(current) != portable_record(pin):
        raise ValueError(f'Approved plan identity changed: {path}')
    if not pin.get('sha256') or digest(path) != pin['sha256']:
        raise ValueError(f'Approved plan content changed: {path}')


def deletion_path(entry, root, expected_links=None):
    if entry['status'] != 'eligible_for_review':
        raise ValueError('Only reviewed forcing payloads may be deleted')
    saved = entry['delete']
    path = Path(saved['path'])
    rel = path.relative_to(root/'forcing/work')
    release = root/entry['retire_release']
    release_rel = release.relative_to(root/'forcing/work')
    stamp = path.name[:8]
    if (str(path) != entry['path'] or path.resolve() != path
            or not re.fullmatch(r'\d{8}\.LDASIN_DOMAIN1', path.name)
            or not '19810101' <= stamp < '20260418'
            or len(release_rel.parts) != 1 or not release_rel.name.startswith('combined-release-')
            or release.resolve() != release
            or not (rel.parts[0] == release_rel.name or
                    (len(rel.parts) == 2 and re.fullmatch(r'combined-repair-\d+', rel.parts[0])))):
        raise ValueError(f'Outside approved forcing payload scope: {path}')
    current = project_record(path, root)
    for key in ('identity', 'inode', 'bytes'):
        if current[key] != saved[key]:
            raise ValueError(f'Deletion target changed: {path}')
    if current['links'] != (saved['links'] if expected_links is None else expected_links):
        raise ValueError(f'Hard links changed: {path}')
    return path


def check_replacement(key, proof, root):
    target = Path(proof['file']['path'])
    stamp = key.removeprefix('forcing:')
    expected = root/f'forcing/outputs/conus/retro/hourly/{stamp[:4]}/{stamp[4:6]}/{stamp}.LDASIN_DOMAIN1'
    if (not key.startswith('forcing:') or not re.fullmatch(r'\d{8}', stamp)
            or target != expected or target.resolve() != target or not proof.get('sha256')
            or portable_record(project_record(target, root)) != portable_record(proof['file'])):
        raise ValueError(f'Replacement changed or outside retro scope: {target}')


def consumers():
    own = os.environ.get('SLURM_JOB_ID')
    rows = subprocess.check_output(['squeue', '--me', '-h', '-o', '%i|%j|%T'], text=True)
    other = [line for line in rows.splitlines() if line.split('|')[0] != own]
    if other:
        raise ValueError('Other queued/running jobs require consumer review before cleanup: '+str(other))
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--plan-dir', type=Path, required=True)
    parser.add_argument('--approval', type=Path, required=True)
    parser.add_argument('--execute', action='store_true')
    args = parser.parse_args()
    root = Path(os.environ['HYDRO_OPS_PROJECT_ROOT']).resolve()
    base = args.plan_dir.resolve()
    base.relative_to(root/'forcing/status/cleanup')
    approval = json.loads(args.approval.read_text())
    if (approval.get('status') != 'user_approved' or approval.get('scope') != 'eligible_for_review_forcing_only'
            or Path(approval['plan_dir']).resolve() != base):
        raise ValueError('Explicit matching forcing-only approval required')
    for pin in approval['plan_files']:
        check_plan_pin(pin, root)
    report = json.loads((base/'report.json').read_text())
    if report['status'] != 'review_required' or report['mode'] != 'plan_only_no_deletion':
        raise ValueError('Plan is not ready for review')
    entries = []
    with (base/'entries.jsonl').open() as f:
        for line in f:
            row = json.loads(line)
            if row['status'] == 'eligible_for_review':
                entries.append(row)
    if len(entries) != approval['files'] or len({e['path'] for e in entries}) != len(entries):
        raise ValueError('Approved file count differs or duplicate deletion paths')
    proofs = json.loads((base/'replacement-proofs.json').read_text())
    retained = json.loads((base/'retained-evidence.json').read_text())
    selected = {e['replacement_proof'] for e in entries}
    needed = {p for k in selected for p in proofs[k]['evidence']}
    needed.update(p for e in entries for p in e['retain_release_evidence'])
    releases = {root/e['retire_release'] for e in entries}
    protected_inodes = {proofs[k]['file']['inode'] for k in selected}
    journal_path = base/'deletion-journal.jsonl'
    status_path = base/'execution.json'
    state = {'status': 'preflight', 'files': len(entries), 'deleted': 0,
             'approval_sha256': digest(args.approval), 'execution_authorized': args.execute}
    with ExitStack() as stack:
        for path in (base/'execution.lock', root/'forcing/outputs/conus/.rain-repair.lock'):
            lock = stack.enter_context(path.open('a'))
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if journal_path.exists():
            raise ValueError('Existing execution journal requires interrupted-run review')
        try:
            state['consumers'] = consumers()
            atomic_json(status_path, state)
            for key in selected:
                check_replacement(key, proofs[key], root)
            for name in needed:
                if evidence(Path(name))[1] != retained[name]:
                    raise ValueError(f'Acceptance evidence changed: {name}')
            for i, row in enumerate(entries, 1):
                deletion_path(row, root)
                if row['delete']['inode'] in protected_inodes:
                    raise ValueError('Refusing current-production inode')
                if i % 2000 == 0:
                    state['preflight_checked'] = i
                    atomic_json(status_path, state)
            for release in releases:
                if (release/'RETIRED.json').exists():
                    raise ValueError('Release already retired; inspect previous cleanup')
            state['consumers'] = consumers()
            if not args.execute:
                state['status'] = 'preflight_passed'
                return
            journal = stack.enter_context(journal_path.open('x'))

            def log(item):
                journal.write(json.dumps(item)+'\n')
                journal.flush()
                os.fsync(journal.fileno())

            log({'event': 'start', 'files': len(entries), 'approval_sha256': state['approval_sha256'],
                 'plan_sha256': {name: digest(base/name) for name in
                                 ('report.json', 'entries.jsonl', 'replacement-proofs.json', 'retained-evidence.json')}})
            # Invalidate historical transaction retries before removing their originals.
            for release in sorted(releases):
                atomic_json(release/'RETIRED.json', {'status': 'retired_for_approved_payload_cleanup',
                    'plan': str(base), 'journal': str(journal_path), 'evidence_retained': True})
            log({'event': 'retry_paths_retired', 'release_roots': len(releases)})
            removed = Counter()
            state['status'] = 'deleting'
            for i, row in enumerate(entries, 1):
                if i % 1000 == 1:
                    consumers()
                saved = row['delete']; key = saved['inode']
                check_replacement(row['replacement_proof'], proofs[row['replacement_proof']], root)
                path = deletion_path(row, root, expected_links=saved['links']-removed[key])
                log({'event': 'intent', 'path': str(path), 'identity': saved['identity']})
                path.unlink()
                removed[key] += 1
                state['deleted'] = i
                log({'event': 'deleted', 'path': str(path)})
                if i % 500 == 0:
                    atomic_json(status_path, state)
            state.update(status='completed', retired_release_roots=len(releases),
                         planned_reclaimable_allocated_bytes=report['reclaimable_allocated_bytes'])
            log({'event': 'completed', 'deleted': state['deleted']})
        except BaseException as error:
            state.update(status='needs_attention', error=str(error))
            raise
        finally:
            atomic_json(status_path, state)


if __name__ == '__main__':
    main()
