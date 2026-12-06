import importlib
import json
import os
import sys
from pathlib import Path

import pytest


def setup_plan(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / 'bin'))
    m = importlib.import_module('execute_completed_retro_cleanup')
    root = tmp_path
    base = root / 'forcing/status/cleanup/test'
    base.mkdir(parents=True)
    release = root / 'forcing/work/combined-release-test'
    release.mkdir(parents=True)
    old = release / '19810102.LDASIN_DOMAIN1'
    old.write_bytes(b'obsolete')
    target = root / 'forcing/outputs/conus/retro/hourly/1981/01/19810102.LDASIN_DOMAIN1'
    target.parent.mkdir(parents=True)
    target.write_bytes(b'accepted replacement')
    ev = release / 'accepted.json'
    ev.write_text('{"passed": true}')
    entry = {'status': 'eligible_for_review', 'path': str(old), 'delete': m.file_record(old),
                 'replacement_proof': 'forcing:19810102', 'retire_release': str(release.relative_to(root)),
                 'retain_release_evidence': [str(ev)]}
    data = {'report.json': {'status': 'review_required', 'mode': 'plan_only_no_deletion',
                            'reclaimable_allocated_bytes': old.stat().st_blocks * 512},
            'replacement-proofs.json': {'forcing:19810102': {'file': m.file_record(target),
                  'sha256': m.digest(target), 'evidence': [str(ev)]}},
            'retained-evidence.json': {str(ev): m.evidence(ev)[1]}}
    for name, obj in data.items():
        (base / name).write_text(json.dumps(obj))
    (base / 'entries.jsonl').write_text(json.dumps(entry) + '\n')
    approval = base / 'approval.json'
    approval.write_text(json.dumps({'status': 'user_approved', 'scope': 'eligible_for_review_forcing_only',
        'plan_dir': str(base), 'files': 1, 'plan_files': [{**m.file_record(base / n), 'sha256': m.digest(base / n)} for n in [*data, 'entries.jsonl']]}))
    monkeypatch.setenv('HYDRO_OPS_PROJECT_ROOT', str(root))
    monkeypatch.setattr(m, 'consumers', lambda: '')
    monkeypatch.setattr(sys, 'argv', ['execute', '--plan-dir', str(base), '--approval', str(approval), '--execute'])
    return m, base, old, target, ev, entry


def test_deletes_only_payload_preserves_evidence_and_retires_retry(tmp_path, monkeypatch):
    m, base, old, target, ev, _ = setup_plan(tmp_path, monkeypatch)
    m.main()
    assert not old.exists()
    assert target.read_bytes() == b'accepted replacement'
    assert ev.exists() and (old.parent / 'RETIRED.json').exists()
    assert json.loads((base / 'execution.json').read_text())['deleted'] == 1
    assert [json.loads(x)['event'] for x in (base / 'deletion-journal.jsonl').read_text().splitlines()] == [
        'start', 'retry_paths_retired', 'intent', 'deleted', 'completed']


@pytest.mark.parametrize('change', ['replacement', 'evidence', 'payload'])
def test_changed_inputs_block_all_deletion(tmp_path, monkeypatch, change):
    m, base, old, target, ev, _ = setup_plan(tmp_path, monkeypatch)
    {'replacement': target, 'evidence': ev, 'payload': old}[change].write_bytes(b'changed')
    with pytest.raises(ValueError):
        m.main()
    assert old.exists() and not (base / 'deletion-journal.jsonl').exists()


def test_hardlink_decrement_and_protected_scope(tmp_path, monkeypatch):
    m, _, old, _, _, entry = setup_plan(tmp_path, monkeypatch)
    other = old.parent / '19810103.LDASIN_DOMAIN1'
    os.link(old, other)
    entry['delete'] = m.file_record(old)
    other.unlink()
    with pytest.raises(ValueError, match='Hard links'):
        m.deletion_path(entry, tmp_path)
    assert m.deletion_path(entry, tmp_path, expected_links=1) == old
    entry['status'] = 'deferred_model_cutover'
    with pytest.raises(ValueError):
        m.deletion_path(entry, tmp_path)


def test_node_local_device_numbers_do_not_invalidate_plan(tmp_path, monkeypatch):
    m, base, old, target, ev, entry = setup_plan(tmp_path, monkeypatch)
    # Saved records came from a different compute-node mount.
    entry['delete']['device'] += 100
    (base/'entries.jsonl').write_text(json.dumps(entry)+'\n')
    proofs=json.loads((base/'replacement-proofs.json').read_text())
    proofs['forcing:19810102']['file']['device'] += 100
    (base/'replacement-proofs.json').write_text(json.dumps(proofs))
    approval=json.loads((base/'approval.json').read_text())
    approval['plan_files']=[{**m.file_record(Path(pin['path'])),
                            'device':pin['device']+200,'sha256':m.digest(pin['path'])}
                           for pin in approval['plan_files']]
    (base/'approval.json').write_text(json.dumps(approval))
    m.main()
    assert not old.exists() and target.exists() and ev.exists()


def test_plan_content_change_rejected_even_with_preserved_stat(tmp_path, monkeypatch):
    m, base, old, _, _, _ = setup_plan(tmp_path, monkeypatch)
    path=base/'report.json';before=path.stat()
    path.write_text(path.read_text().replace('review_required','review_requ1red'))
    os.utime(path,ns=(before.st_atime_ns,before.st_mtime_ns))
    with pytest.raises(ValueError,match='plan content changed'):
        m.main()
    assert old.exists()


def test_different_live_filesystem_rejected(tmp_path, monkeypatch):
    m, _, old, _, _, entry=setup_plan(tmp_path, monkeypatch)
    original=m.file_record
    monkeypatch.setattr(m,'file_record',lambda p:dict(original(p),device=original(p)['device']+1))
    with pytest.raises(ValueError,match='another filesystem'):
        m.deletion_path(entry,tmp_path)
    assert old.exists()


def test_delayed_allocation_accounting_does_not_change_file_identity(tmp_path, monkeypatch):
    m, _, old, target, ev, _=setup_plan(tmp_path,monkeypatch)
    original=m.file_record
    monkeypatch.setattr(m,'file_record',lambda p:dict(original(p),allocated_bytes=original(p)['allocated_bytes']+8192))
    m.main()
    assert not old.exists() and target.exists() and ev.exists()
