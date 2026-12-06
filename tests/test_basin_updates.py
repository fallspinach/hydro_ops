import json

import pytest

from hydro_ops.basin_updates import reuse_reason, stage_reusable_months
from hydro_ops.web.globus_transfer import digest


def test_revision_coverage_and_weight_detection(tmp_path):
    source = tmp_path/'source'
    source.write_bytes(b'old')
    checkpoint = tmp_path/'checkpoint'
    checkpoint.write_bytes(b'values')
    stat = source.stat()
    record = {'day_numbers': [1, 2], 'weight_hash': 'weights', 'checkpoint_sha256': digest(checkpoint),
              'inputs': [{'path': str(source), 'size': stat.st_size, 'mtime_ns': stat.st_mtime_ns}]}
    assert reuse_reason(record, checkpoint, [1, 2], 'weights') is None
    assert reuse_reason(record, checkpoint, [1, 2, 3], 'weights') == 'changed_day_coverage'
    assert reuse_reason(record, checkpoint, [1, 2], 'new') == 'changed_weights'
    source.write_bytes(b'updated value')
    assert reuse_reason(record, checkpoint, [1, 2], 'weights') == 'revised_source'
    checkpoint.write_bytes(b'corrupt')
    assert reuse_reason(record, checkpoint, [1, 2], 'weights') == 'missing_or_corrupt_checkpoint'


def test_rejects_unaudited_previous(tmp_path):
    (tmp_path/'assembly-audit.json').write_text(json.dumps({'status': 'failed', 'errors': ['gap']}))
    (tmp_path/'plan.json').write_text('{}')
    with pytest.raises(ValueError, match='not passed'):
        stage_reusable_months(tmp_path, {})


def test_revision_detection_follows_promoted_model_path(tmp_path):
    from hydro_ops.basin_updates import canonical_nrt_receipt
    old = tmp_path/'nwm/outputs/cnrfc/nrt/aligned_fourfield_nrt_v1/daily/2026/11/file'
    old.parent.mkdir(parents=True); old.write_bytes(b'old')
    stat = old.stat()
    item = {'path': str(old), 'size': stat.st_size, 'mtime_ns': stat.st_mtime_ns}
    redirected = canonical_nrt_receipt(item)
    live = tmp_path/'nwm/outputs/cnrfc/nrt/daily/2026/11/file'
    assert redirected['path'] == str(live)
    live.parent.mkdir(parents=True); live.write_bytes(b'revised')
    checkpoint = tmp_path/'checkpoint'; checkpoint.write_bytes(b'checkpoint')
    record = {'day_numbers': [1], 'weight_hash': 'weights',
              'checkpoint_sha256': digest(checkpoint), 'inputs': [redirected]}
    assert reuse_reason(record, checkpoint, [1], 'weights') == 'revised_source'
    assert old.read_bytes() == b'old'
    assert canonical_nrt_receipt({'path': '/forcing/nrt/file'}) == {'path': '/forcing/nrt/file'}
