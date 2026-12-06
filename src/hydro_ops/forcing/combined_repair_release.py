"""Metadata-only release preparation for the accepted four-field correction.

These helpers do not publish live data or infer acceptance from SLURM status.
"""
import json
import os
import shutil

import h5py
import numpy as np
from netCDF4 import Dataset

from hydro_ops.forcing.rain_repair_writer import FIELDS

POLICY = 'prism_interval_end_13_12_fast8stable_f64_v1'
PREPARED_STATE = 'accepted_candidate_receipt_controls_publication'
SOURCE_AUTHORIZATION = 'audited-source-built-nrt-v1'


def scoped_acceptance(audit, authorization):
    """Shared publisher/consumer contract; source builds replace all eight fields."""
    source = authorization == SOURCE_AUTHORIZATION
    return (authorization in ('audited-four-field-production-v1', SOURCE_AUTHORIZATION)
            and audit.get('policy') == POLICY
            and audit.get('changed_fields') == (list(FIELDS) if source else ['RAINRATE', 'T2D', 'Q2D', 'LWDOWN'])
            and audit.get('metadata_and_payload_verified') is True
            and audit.get('fullgrid_accepted') is True
            and (not source or (audit.get('source_build_accepted') is True
                               and audit.get('static_envelope_verified') is True
                               and bool(audit.get('source_evidence')))))


def source_release_evidence(metadata, review_path):
    """Bind the reviewed scientific result to the prepared payload's audit chain."""
    from pathlib import Path

    from hydro_ops.forcing.rain_repair_writer import digest

    e = metadata['evidence']
    for name in ('physical_audit', 'candidate_report'):
        if digest(e[name]) != e[name+'_sha256']:
            raise ValueError('Source-built acceptance evidence changed')
    candidate = json.loads(Path(e['candidate_report']).read_text())
    audit = json.loads(Path(e['physical_audit']).read_text())
    review = json.loads(Path(review_path).read_text())
    if (review.get('status') != 'passed_bounded_numerical_test'
            or Path(e['candidate_report']).parent.name != f"combined-repair-{review.get('candidate_job')}"
            or Path(e['physical_audit']).parent.name != f"repair-readiness-{review.get('audit_job')}"
            or audit.get('candidate_report') != e['candidate_report']
            or audit.get('status') != 'passed_ingestion_checks_scientific_review_pending'
            or not audit.get('fullgrid')
            or not all(r.get('all_eight_fields_finite_physical') for r in audit['fullgrid'])
            or candidate.get('stream') != 'nrt'
            or candidate.get('status') != 'completed_diagnostic'
            or candidate.get('thermal_reference') != 'accepted_filled_source_baseline_temperature'
            or candidate.get('source_build', {}).get('legacy_forcing_inputs_used') is not False
            or not candidate.get('source_baseline_root')
            or candidate['source_baseline_root'] != e.get('source_baseline_root')
            or metadata.get('all_eight_fields_and_time_unchanged') is not True):
        raise ValueError('Source-built scientific review does not match prepared candidates')
    return {'scientific_review': str(review_path), 'scientific_review_sha256': digest(review_path),
            'candidate_report': e['candidate_report'], 'candidate_report_sha256': e['candidate_report_sha256'],
            'physical_audit': e['physical_audit'], 'physical_audit_sha256': e['physical_audit_sha256'],
            'baseline_root': candidate['source_baseline_root']}


def verify_static_envelope(path, mask_path):
    """Reconstruct missing provenance only after checking all eight payloads."""
    from hydro_ops.forcing.rain_repair_writer import digest, fingerprint

    before = fingerprint(path)
    mask_before = fingerprint(mask_path)
    with Dataset(mask_path) as ds:
        keep = np.asarray(ds['keep'][:], dtype=bool)
        active = np.asarray(ds['active'][:], dtype=bool)
    if keep.shape != active.shape or np.any(active & ~keep):
        raise ValueError('Invalid static-envelope mask')
    with Dataset(path) as ds:
        for name in FIELDS:
            v = ds[name]
            if v.shape != (24, *keep.shape):
                raise ValueError('Incomplete calendar or wrong envelope grid')
            for hour in range(24):
                values = np.ma.asarray(v[hour]).filled(np.nan)
                finite = np.isfinite(values)
                if np.any(finite & ~keep) or np.any(active & ~finite):
                    raise ValueError(f'Static-envelope payload failure: {name} hour {hour}')
    if before != fingerprint(path) or mask_before != fingerprint(mask_path):
        raise ValueError('Envelope audit input changed')
    return {'policy': 'nldas2_seven_met_static_envelope_v4', 'mask': str(mask_path),
            'mask_file_sha256': digest(mask_path), 'valid_outside_mask': 0,
            'missing_active_values': 0, 'verified_fields': list(FIELDS),
            'input_identity': list(before), 'verification': 'all-eight-field finite-mask readback'}


def rewrite_metadata(path, evidence):
    """Retire inherited diagnostics; never represent old QC as new QC."""
    if evidence.get('status') != 'passed' or not evidence.get('source_sha256'):
        raise ValueError('Passed, hash-bound evidence required')
    historical = {}
    with Dataset(path, 'r+') as ds:
        for name in list(ds.ncattrs()):
            if (name.startswith(('prism_', 'rain_repair_')) or name in
                    ('diagnostic_only', 'calendar_day_source_root', 'forcing_window', 'valid_time')):
                historical[name] = str(ds.getncattr(name))
                ds.delncattr(name)
        for name in list(ds.variables):
            if name.startswith(('prism_', 'precip_')) or name == 'forcing_qc_flags':
                destination = 'historical_'+name
                if destination in ds.variables:
                    raise ValueError(f'Historical variable collision: {destination}')
                ds.renameVariable(name, destination)
        for name in ('RAINRATE', 'T2D', 'Q2D', 'LWDOWN'):
            for attr in ('vmin', 'vmax', 'actual_range'):
                if attr in ds[name].ncattrs():
                    ds[name].delncattr(attr)
        ds.setncatts({
            'combined_repair_policy': POLICY,
            'combined_repair_evidence': json.dumps(evidence, sort_keys=True),
            'prism_constraint_frequency': 'daily',
            'prism_constraint_record_hours': '13 UTC preceding date through 12 UTC label date, inclusive',
            'calendar_record_hours': '00 through 23 UTC',
            'temperature_correction_method': 'fast_8_stable; float64 calculation; float32 storage',
            'temperature_coupling': 'preserve archived relative humidity and atmospheric longwave factor',
            'temperature_numerical_sensitivity': 'rare anchor-choice sensitivity accepted by user; not exact CDO equivalence',
            'historical_diagnostics_notice': 'historical_* variables are pre-repair evidence, not current quality flags',
            'publication_state': PREPARED_STATE,
            'prism_reconciliation_accepted': 'true',
        })
        if evidence.get('source_baseline_root'):
            ds.forcing_stream = evidence['stream']
            ds.forcing_build_mode = 'source_baseline_with_daily_prism_constraints'
            ds.temperature_coupling = 'preserve source-baseline relative humidity and atmospheric longwave factor'
            ds.historical_diagnostics_notice = 'historical_* variables describe the unconstrained source baseline, not current quality flags'
        if evidence.get('archive_edge'):
            ds.prism_archive_edge = json.dumps(evidence['archive_edge'], sort_keys=True)
            ds.prism_archive_edge_notice = (
                'January 1981 archive edge: available thermal targets only; '
                'December 1980 portion of the January 1 precipitation window is not republished')
    return historical


def stage_live_candidate(source, destination, scratch):
    """Link immutable, final-metadata candidates; retain old prepared-file support.

    The caller must validate the source hash and use the audited transaction to
    publish. Neither the link nor these attributes constitute live publication.
    Same-filesystem linking fails closed rather than silently adding a huge copy.
    """
    with Dataset(source) as ds:
        ready = (getattr(ds, 'publication_state', '') == PREPARED_STATE
                 and getattr(ds, 'prism_reconciliation_accepted', '') == 'true')
    if ready:
        os.link(source, destination)
        return 'immutable_prepared_hardlink'
    # Previously accepted workspaces predate final-metadata preparation.
    shutil.copy2(source, scratch)
    with Dataset(scratch, 'r+') as ds:
        ds.prism_reconciliation_accepted = 'true'
        ds.publication_state = PREPARED_STATE
    verify_payloads(source, scratch)
    shutil.copy2(scratch, destination)
    return 'legacy_metadata_copy'


def verify_payloads(original, prepared):
    """Check all eight fields and time without decompressing chunked fields."""
    chunks = 0
    with h5py.File(original) as a, h5py.File(prepared) as b:
        for name in (*FIELDS, 'time'):
            x, y = a[name], b[name]
            if (x.shape, x.dtype, x.chunks) != (y.shape, y.dtype, y.chunks):
                raise ValueError(f'Changed encoding: {name}')
            pa, pb = x.id.get_create_plist(), y.id.get_create_plist()
            if ([pa.get_filter(i) for i in range(pa.get_nfilters())] !=
                    [pb.get_filter(i) for i in range(pb.get_nfilters())]):
                raise ValueError(f'Changed filters: {name}')
            for attr in ('_FillValue', 'scale_factor', 'add_offset', 'units'):
                np.testing.assert_array_equal(x.attrs.get(attr), y.attrs.get(attr))
            if x.chunks is None:
                np.testing.assert_array_equal(x[()], y[()])
            else:
                if x.id.get_num_chunks() != y.id.get_num_chunks():
                    raise ValueError(f'Changed allocation: {name}')
                for i in range(x.id.get_num_chunks()):
                    offset = x.id.get_chunk_info(i).chunk_offset
                    if x.id.read_direct_chunk(offset) != y.id.read_direct_chunk(offset):
                        raise ValueError(f'Changed payload: {name}/{offset}')
                    chunks += 1
    return chunks
