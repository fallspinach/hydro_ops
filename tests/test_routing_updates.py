import pytest

from hydro_ops.routing_updates import affected_months


def test_endpoint_revision_invalidates_previous_month(tmp_path):
    path=tmp_path/'20261101.CHRTOUT_DOMAIN1'
    path.write_bytes(b'fixture')
    stat=path.stat()
    receipts=[{'path':str(path),'size':stat.st_size,'mtime_ns':stat.st_mtime_ns}]
    assert affected_months(receipts,'2026-04-17','2026-11-15','2026-11-15')==[]
    receipts[0]['size']-=1
    assert affected_months(receipts,'2026-04-17','2026-11-15','2026-11-15')==['2026-10','2026-11']
    assert affected_months([],'2026-04-17','2026-11-30','2026-12-01')==['2026-12']
    with pytest.raises(ValueError):
        affected_months([],'2026-04-17','2026-11-30','2026-11-29')
