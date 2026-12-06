"""Source-aware NRT decisions without cluster or network access."""

import fcntl
import json
from datetime import UTC, date, datetime
from types import SimpleNamespace

import pytest

from hydro_ops.forcing import nrt_cycle
from hydro_ops.forcing.nrt_cycle import activation, fingerprint, identity, source_runs, up_to_date


def test_mixed_hour_source_runs_keep_whole_day_order():
    selections = [SimpleNamespace(product=p) for p in ["nldas2"] * 12 + ["hrrr"] * 12]
    assert list(source_runs(selections)) == [(0, 11), (12, 23)]
    assert list(source_runs(selections[:12])) == [(0, 11)]


def test_nldas_arrival_and_prism_revision_invalidate_receipt(tmp_path):
    output = tmp_path / "daily"
    output.write_bytes(b"verified output")
    previous = {"primary": ["hrrr"] * 24, "prism": {"missing": True}}
    receipt = {"status": "passed", "input_fingerprint": fingerprint(previous),
               "published_identity": identity(output)}
    assert up_to_date(output, receipt, fingerprint(previous))
    assert not up_to_date(output, receipt, fingerprint({**previous, "primary": ["nldas2"] * 24}))
    assert not up_to_date(output, receipt, fingerprint({**previous, "prism": {"mtime_ns": 123}}))
    output.write_bytes(b"unrecorded change")
    assert not up_to_date(output, receipt, fingerprint(previous))


def test_delayed_cycle_is_revisited(tmp_path):
    output = tmp_path / "daily"
    output.touch()
    receipt = {"status": "passed", "input_fingerprint": "same", "published_identity": identity(output),
               "retry_preferred_gfs_cycle": True}
    assert not up_to_date(output, receipt, "same")


def test_scheduled_activation_requires_real_acceptance(tmp_path):
    (tmp_path / "config").mkdir()
    (tmp_path / "config/nrt_gfs.toml").write_text('enabled = true\nactivation_receipt = "acceptance.json"\n')
    assert not activation(tmp_path)
    receipt = tmp_path / "acceptance.json"
    receipt.write_text(json.dumps({"status": "failed", "policy": "source_aware_recent_nrt_v1"}))
    assert not activation(tmp_path)
    receipt.write_text(json.dumps({"status": "passed", "policy": "source_aware_recent_nrt_v1"}))
    assert activation(tmp_path)


@pytest.mark.parametrize('enabled,status', [(False, 'passed'), (True, 'failed'), (True, 'passed')])
def test_operational_gfs_cannot_silently_opt_out(tmp_path, enabled, status):
    (tmp_path / 'config').mkdir()
    (tmp_path / 'config/nrt_gfs.toml').write_text(
        f'enabled = {str(enabled).lower()}\nactivation_receipt = "acceptance.json"\n')
    (tmp_path / 'acceptance.json').write_text(json.dumps({'status': status, 'policy': nrt_cycle.POLICY}))
    if enabled and status == 'passed':
        nrt_cycle.require_operational_gfs(tmp_path)
    else:
        with pytest.raises(RuntimeError, match='NRT requires'):
            nrt_cycle.require_operational_gfs(tmp_path)


def test_isolated_cycle_repeat_and_lock(tmp_path, monkeypatch):
    published = set()

    class Engine:
        def __init__(self, *args, **kwargs):
            self.output, self.layout, self.config = tmp_path / "output", None, {}

        def produce_day(self, day):
            status = "unchanged" if day in published else "published"
            published.add(day)
            return {"day": str(day), "status": status, "gfs_hours": 24}

    monkeypatch.setattr(nrt_cycle, "RecentNrt", Engine)
    monkeypatch.setattr(nrt_cycle, "replacement_backlog", lambda *args: [])
    state = tmp_path / "test-status"
    day = date(2026, 9, 15)
    args = (tmp_path, tmp_path / "scratch", day, day, datetime.now(UTC))
    first = nrt_cycle.run_cycle(*args, state_root=state)
    repeat = nrt_cycle.run_cycle(*args, state_root=state)
    assert first["days"][0]["status"] == "published"
    assert repeat["days"][0]["status"] == "unchanged"
    assert not (tmp_path / "forcing/status/nrt-gfs").exists()
    before = (state / "latest.json").read_bytes()
    with (state / "cycle.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        with pytest.raises(BlockingIOError):
            nrt_cycle.run_cycle(*args, state_root=state)
    assert (state / "latest.json").read_bytes() == before


def test_cycle_reports_failure_and_preserves_existing_output(tmp_path, monkeypatch):
    output = tmp_path / "previous.nc"
    output.write_bytes(b"previous accepted data")

    class Engine:
        def __init__(self, *args, **kwargs):
            self.output, self.layout, self.config = tmp_path, None, {}

        def produce_day(self, day):
            raise RuntimeError("Missing source bundle")

    monkeypatch.setattr(nrt_cycle, "RecentNrt", Engine)
    monkeypatch.setattr(nrt_cycle, "replacement_backlog", lambda *args: [])
    day = date(2026, 9, 15)
    report = nrt_cycle.run_cycle(tmp_path, tmp_path / "scratch", day, day, datetime.now(UTC),
                                 state_root=tmp_path / "status")
    assert report["status"] == "failed"
    assert report["errors"][0]["error"] == "Missing source bundle"
    assert output.read_bytes() == b"previous accepted data"


def test_window_reuse_tracks_only_its_dependencies(tmp_path, monkeypatch):
    day = date(2026, 9, 15)
    prism = tmp_path / "prism_ppt_us_25m_20260915.nc"
    prism.write_bytes(b"initial")
    records = [(None, {"day": f"2026-09-{d}", "sha256": str(d)}) for d in (13, 14, 15, 16)]
    def signature(items=records, chunks="0"):
        return nrt_cycle.window_signature(day, items, [prism], "early", chunks)
    original = signature()
    with monkeypatch.context() as patch:
        patch.setattr(nrt_cycle, "INPUT_SELECTION", "old_hourly_discovery")
        assert signature() != original
    assert signature(records[1:]) == original
    assert signature(records[:-1]) == original
    assert signature(chunks="1") != original
    records[1][1]["sha256"] = "changed"
    assert signature() != original
    records[1][1]["sha256"] = "14"
    prism.write_bytes(b"updated input")
    assert signature() != original
    with pytest.raises(ValueError):
        signature(records[2:])


def test_validated_profile_is_scoped_to_reconciliation():
    old = {"enabled": True, "assembly_workers": 4}
    config = {**old, "reconciliation_writer_profile": "validated_chunks_reuse_v1"}
    assert nrt_cycle.baseline_configuration(config) == old
    env = {}
    resolved = nrt_cycle.reconciliation_environment(config, env)
    assert resolved["HYDRO_OPS_ARCHIVE_CHUNKS"] == "1"
    assert resolved["HYDRO_OPS_NRT_REUSE_WINDOWS"] == "1"
    assert resolved["HYDRO_OPS_ARCHIVE_PRESERVE_SOURCE_CHUNKS"] == "1"
    assert env == {}
    overrides = {"HYDRO_OPS_ARCHIVE_CHUNKS": "0", "HYDRO_OPS_NRT_REUSE_WINDOWS": "0"}
    expected = {**overrides, "HYDRO_OPS_ARCHIVE_PRESERVE_SOURCE_CHUNKS": "0"}
    assert nrt_cycle.reconciliation_environment(config, overrides) == expected
    reference = nrt_cycle.reconciliation_environment({"reconciliation_writer_profile": "reference"}, {})
    assert reference == expected
    with pytest.raises(ValueError):
        nrt_cycle.reconciliation_environment({"reconciliation_writer_profile": "unknown"}, {})


def test_baseline_writer_adoption_and_rollback_preserve_fingerprints():
    old = {"enabled": True, "assembly_workers": 4}
    for profile, enabled in (("reference", False), ("validated_source_chunks_v1", True)):
        config = {**old, "baseline_writer_profile": profile,
                  "reconciliation_writer_profile": "validated_chunks_reuse_v1"}
        assert nrt_cycle.baseline_archive_options(config) == {
            "chunk_copy": enabled, "preserve_source_chunks": enabled}
        assert nrt_cycle.fingerprint(nrt_cycle.baseline_configuration(config)) == nrt_cycle.fingerprint(old)
        config.update(window_cache_enabled=True, window_cache_max_entries=32,
                      window_cache_max_bytes=160000000000, window_cache_max_age_days=14)
        assert nrt_cycle.baseline_configuration(config) == old
    assert not nrt_cycle.baseline_archive_options({})["chunk_copy"]
    with pytest.raises(ValueError, match="Unknown NRT baseline"):
        nrt_cycle.baseline_archive_options({"baseline_writer_profile": "typo"})


def test_baseline_worker_overrides_are_bounded_and_default_unchanged(monkeypatch):
    monkeypatch.delenv('HYDRO_OPS_NRT_ASSEMBLY_WORKERS', raising=False)
    monkeypatch.delenv('HYDRO_OPS_NRT_PRECIP_WORKERS', raising=False)
    assert nrt_cycle.baseline_workers({'assembly_workers': 4}) == {
        'assembly_workers': 4, 'precipitation_remap_workers': 1}
    monkeypatch.setenv('HYDRO_OPS_NRT_ASSEMBLY_WORKERS', '8')
    monkeypatch.setenv('HYDRO_OPS_NRT_PRECIP_WORKERS', '4')
    assert nrt_cycle.baseline_workers({'assembly_workers': 4}) == {
        'assembly_workers': 8, 'precipitation_remap_workers': 4}
    monkeypatch.setenv('HYDRO_OPS_NRT_PRECIP_WORKERS', '0')
    with pytest.raises(ValueError):
        nrt_cycle.baseline_workers({'assembly_workers': 4})


def test_worker_adoption_preserves_historical_baseline_fingerprint():
    old = {'assembly_workers': 4, 'enabled': True}
    adopted = {'assembly_workers': 8, 'precipitation_remap_workers': 4, 'enabled': True}
    assert nrt_cycle.baseline_configuration(adopted) == old
    adopted.update(native_repair_workers=4, gfs_sparse_writes=True)
    assert nrt_cycle.baseline_configuration(adopted) == old
    adopted.update(assembly_workers=16, precipitation_remap_workers=8, native_repair_workers=8)
    assert nrt_cycle.baseline_configuration(adopted) == old


def test_adopted_repair_options_and_reference_override(monkeypatch):
    monkeypatch.delenv('HYDRO_OPS_NRT_REPAIR_WORKERS', raising=False)
    monkeypatch.delenv('HYDRO_OPS_NRT_GFS_SPARSE_WRITES', raising=False)
    config = {'native_repair_workers': 4, 'gfs_sparse_writes': True}
    assert nrt_cycle.baseline_repair_options(config) == (4, True)
    assert nrt_cycle.baseline_repair_options({}) == (1, False)
    monkeypatch.setenv('HYDRO_OPS_NRT_REPAIR_WORKERS', '1')
    monkeypatch.setenv('HYDRO_OPS_NRT_GFS_SPARSE_WRITES', '0')
    assert nrt_cycle.baseline_repair_options(config) == (1, False)
    monkeypatch.setenv('HYDRO_OPS_NRT_GFS_SPARSE_WRITES', 'typo')
    with pytest.raises(ValueError):
        nrt_cycle.baseline_repair_options(config)


def test_readiness_requires_next_midnight_precipitation(tmp_path, monkeypatch):
    source = tmp_path/'source'; source.touch()
    layout = SimpleNamespace(nldas2_root=tmp_path, hrrr_root=tmp_path)
    monkeypatch.setattr(nrt_cycle, 'select_hourly_source',
                        lambda *a: SimpleNamespace(path=source, product='nldas2'))
    missing = datetime(2026, 11, 22, tzinfo=UTC)
    monkeypatch.setattr(nrt_cycle, 'discover_precipitation_candidates',
                        lambda t, layout: ({} if t == missing else {'nldas2': source}, None))
    monkeypatch.setattr(nrt_cycle, 'discover_stage4_six_hour', lambda *a: None)
    with pytest.raises(ValueError, match='2026-11-22T00:00:00'):
        nrt_cycle.baseline_plan(date(2026, 11, 21), layout, {})
