import json
import shutil

import numpy as np
import pytest
from netCDF4 import Dataset

from hydro_ops.forcing.combined_repair_release import (
    POLICY,
    PREPARED_STATE,
    SOURCE_AUTHORIZATION,
    rewrite_metadata,
    scoped_acceptance,
    source_release_evidence,
    stage_live_candidate,
    verify_payloads,
    verify_static_envelope,
)
from hydro_ops.forcing.rain_repair_writer import FIELDS


def sample(path):
    with Dataset(path, 'w') as ds:
        ds.createDimension('time', 24)
        ds.createDimension('y', 2)
        ds.createDimension('x', 3)
        time = ds.createVariable('time', 'i4', ('time',))
        time.units = 'hours since 2003-01-10 00:00:00'
        time[:] = np.arange(24)
        for name in FIELDS:
            v = ds.createVariable(name, 'f4', ('time', 'y', 'x'), zlib=True, chunksizes=(1, 2, 3))
            v.units = 'test'
            v[:] = 1
        ds.createVariable('prism_timing_source_id', 'u1', ('time',))[:] = 1
        ds.prism_constraint_windows = 'old incorrect timestamps'
        ds.diagnostic_only = 'old benchmark'


def test_metadata_rewrite_preserves_payloads_and_retires_qc(tmp_path):
    src, dst = tmp_path/'a.nc', tmp_path/'b.nc'
    sample(src)
    shutil.copy2(src, dst)
    history = rewrite_metadata(dst, {'status': 'passed', 'source_sha256': 'abc'})
    assert history['prism_constraint_windows'] == 'old incorrect timestamps'
    assert verify_payloads(src, dst) == 24*8
    with Dataset(dst) as ds:
        assert ds.combined_repair_policy == POLICY
        assert 'prism_constraint_windows' not in ds.ncattrs()
        assert 'prism_timing_source_id' not in ds.variables
        assert 'historical_prism_timing_source_id' in ds.variables
        assert ds.publication_state == PREPARED_STATE
        assert ds.prism_reconciliation_accepted == 'true'


def test_source_metadata_preserves_all_payloads(tmp_path):
    source, target = tmp_path/'source.nc', tmp_path/'prepared.nc'
    sample(source)
    shutil.copy2(source, target)
    rewrite_metadata(target, {'status': 'passed', 'source_sha256': 'abc',
                              'source_baseline_root': '/isolated/baseline', 'stream': 'nrt'})
    assert verify_payloads(source, target) == 24*8
    with Dataset(target) as ds:
        assert ds.forcing_stream == 'nrt'
        assert ds.forcing_build_mode == 'source_baseline_with_daily_prism_constraints'
        assert 'source-baseline' in ds.temperature_coupling


def test_source_acceptance_requires_full_scope():
    audit = {'policy': POLICY, 'changed_fields': list(FIELDS),
             'metadata_and_payload_verified': True, 'fullgrid_accepted': True,
             'source_build_accepted': True, 'static_envelope_verified': True,
             'source_evidence': {'review': 'accepted'}}
    assert scoped_acceptance(audit, SOURCE_AUTHORIZATION)
    for key in audit:
        assert not scoped_acceptance({k: v for k, v in audit.items() if k != key}, SOURCE_AUTHORIZATION)
    assert not scoped_acceptance(audit, 'audited-four-field-production-v1')


def test_source_review_binds_candidate_and_audit(tmp_path):
    from hydro_ops.forcing.rain_repair_writer import digest
    candidate = tmp_path/'combined-repair-1/report.json'
    audit = tmp_path/'repair-readiness-2/report.json'
    review = tmp_path/'review.json'
    for p in (candidate, audit):
        p.parent.mkdir()
    candidate.write_text(json.dumps({'status': 'completed_diagnostic', 'stream': 'nrt',
        'thermal_reference': 'accepted_filled_source_baseline_temperature',
        'source_baseline_root': '/baseline', 'source_build': {'legacy_forcing_inputs_used': False}}))
    audit.write_text(json.dumps({'status': 'passed_ingestion_checks_scientific_review_pending',
        'candidate_report': str(candidate), 'fullgrid': [{'all_eight_fields_finite_physical': True}]}))
    record = {'status': 'passed_bounded_numerical_test', 'candidate_job': 1, 'audit_job': 2}
    review.write_text(json.dumps(record))
    meta = {'all_eight_fields_and_time_unchanged': True, 'evidence': {
        'candidate_report': str(candidate), 'candidate_report_sha256': digest(candidate),
        'physical_audit': str(audit), 'physical_audit_sha256': digest(audit),
        'source_baseline_root': '/baseline'}}
    assert source_release_evidence(meta, review)['scientific_review_sha256'] == digest(review)
    review.write_text(json.dumps(dict(record, candidate_job=9)))
    with pytest.raises(ValueError, match='does not match'):
        source_release_evidence(meta, review)
    candidate.write_text('{}')
    with pytest.raises(ValueError, match='evidence changed'):
        source_release_evidence(meta, review)


def test_missing_envelope_provenance_requires_payload_checks(tmp_path):
    source, mask = tmp_path/'source.nc', tmp_path/'mask.nc'
    sample(source)
    with Dataset(mask, 'w') as ds:
        ds.createDimension('y', 2)
        ds.createDimension('x', 3)
        ds.createVariable('keep', 'u1', ('y', 'x'))[:] = 1
        ds.createVariable('active', 'u1', ('y', 'x'))[:] = 1
    assert verify_static_envelope(source, mask)['missing_active_values'] == 0
    with Dataset(source, 'r+') as ds:
        ds['T2D'][0, 0, 0] = np.ma.masked
    with pytest.raises(ValueError, match='payload failure'):
        verify_static_envelope(source, mask)
    with Dataset(source, 'r+') as ds:
        ds['T2D'][0, 0, 0] = 1
    with Dataset(mask, 'r+') as ds:
        ds['keep'][0, 0] = 0
        ds['active'][0, 0] = 0
    with pytest.raises(ValueError, match='payload failure'):
        verify_static_envelope(source, mask)


def test_final_metadata_stages_without_copy(tmp_path):
    src, dst = tmp_path/'a.nc', tmp_path/'b.nc'
    sample(src)
    rewrite_metadata(src, {'status': 'passed', 'source_sha256': 'abc'})
    before = src.read_bytes()
    assert stage_live_candidate(src, dst, tmp_path/'unused') == 'immutable_prepared_hardlink'
    assert src.stat().st_ino == dst.stat().st_ino
    assert dst.read_bytes() == before
    assert not (tmp_path/'unused').exists()
    with pytest.raises(FileExistsError):
        stage_live_candidate(src, dst, tmp_path/'unused')


def test_old_preparation_remains_readable(tmp_path):
    src, dst = tmp_path/'a.nc', tmp_path/'b.nc'
    sample(src)
    before = src.read_bytes()
    assert stage_live_candidate(src, dst, tmp_path/'scratch') == 'legacy_metadata_copy'
    assert src.read_bytes() == before
    assert verify_payloads(src, dst) == 24*8


def test_corrupted_meteorology_fails(tmp_path):
    src, dst = tmp_path/'a.nc', tmp_path/'b.nc'
    sample(src)
    shutil.copy2(src, dst)
    with Dataset(dst, 'r+') as ds:
        ds['T2D'][0] = 5
    with pytest.raises(ValueError, match='Changed payload'):
        verify_payloads(src, dst)


def test_no_evidence_no_write(tmp_path):
    with pytest.raises(ValueError, match='hash-bound'):
        rewrite_metadata(tmp_path/'nonexistent', {'status': 'passed'})
