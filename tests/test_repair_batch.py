import json

import h5py
import numpy as np
import pytest

from hydro_ops.forcing.repair_batch import (
    REPLACED,
    approved_target_reconstruction,
    assemble_tiles,
    audit_unchanged,
    calendar_from_windows,
    receipt_acceptance_class,
    timing_fractions,
)


def test_source_baseline_requires_current_full_day_receipt(tmp_path):
    from hydro_ops.forcing.nrt_cycle import identity
    from hydro_ops.forcing.repair_batch import source_baseline_receipt, source_baseline_root

    base = tmp_path/'forcing/work/pilot/baseline'
    base.mkdir(parents=True)
    assert source_baseline_root(tmp_path, base) == base
    with pytest.raises(ValueError):
        source_baseline_root(tmp_path, tmp_path/'forcing/outputs')
    path = base/'day.nc'
    path.write_bytes(b'accepted')
    receipt = path.with_name(path.name+'.nrt-receipt.json')
    data = {'status': 'passed', 'complete_day': True,
            'published_identity': identity(path), 'hourly_primary_sources': ['nldas2']*24}
    receipt.write_text(json.dumps(data))
    assert source_baseline_receipt(path) == receipt
    for key, value in [('complete_day', False), ('hourly_primary_sources', ['hrrr']*24),
                       ('status', 'failed'), ('published_identity', {})]:
        receipt.write_text(json.dumps({**data, key: value}))
        with pytest.raises(ValueError, match='accepted full NLDAS'):
            source_baseline_receipt(path)


@pytest.mark.parametrize(('day', 'stream', 'approved'), [
    ('2026-05-02', 'nrt', True), ('2026-05-02', 'retro', False),
    ('2026-05-01', 'nrt', False), ('2026-05-03', 'nrt', False),
    ('2026-03-12', 'retro', True), ('2026-03-13', 'retro', True),
    ('2026-03-12', 'unknown', False),
])
def test_only_reviewed_windows_allow_target_reconstruction(day, stream, approved):
    from datetime import date
    assert approved_target_reconstruction(date.fromisoformat(day), stream) is approved


def test_calendar_boundary_includes_noon_from_current_window():
    a = np.arange(72).reshape(3, 24, 1)
    np.testing.assert_array_equal(calendar_from_windows(a, 0).ravel(), np.arange(11, 35))
    np.testing.assert_array_equal(calendar_from_windows(a, 1).ravel(), np.arange(35, 59))
    with pytest.raises(ValueError):
        calendar_from_windows(a, 2)


def test_modern_timing_and_weak_profile_fallbacks():
    primary = np.zeros((24, 4))
    fallback = np.zeros_like(primary)
    primary[0, 0] = 2
    primary[0, 1] = .01
    primary[:, 3] = np.nan
    fallback[23, 1] = 1
    fallback[5, 3] = 2
    fractions, codes = timing_fractions(primary, fallback)
    np.testing.assert_array_equal(codes, [0, 1, 2, 1])
    np.testing.assert_allclose(fractions.sum(axis=0), 1)
    assert fractions[0, 0] == fractions[23, 1] == fractions[5, 3] == 1
    np.testing.assert_allclose(fractions[:, 2], 1/24)
    with pytest.raises(ValueError):
        timing_fractions(primary[:23], fallback)


def test_receipt_class_requires_current_published_identity(tmp_path):
    import json
    f = tmp_path/'calendar'
    f.write_text('sample')
    audit = tmp_path/'audit.json'
    audit.write_text(json.dumps({'status': 'passed', 'windows': [
        {'day': '2026-04-12', 'acceptance_class': 'accepted_strict'}]}))
    m = {'published_identity': {'path': str(f), 'bytes': f.stat().st_size, 'mtime_ns': f.stat().st_mtime_ns},
         'rain_repair': {'status': 'published', 'candidate_audit': str(audit)}}
    f.with_name('calendar.manifest.json').write_text(json.dumps(m))
    assert receipt_acceptance_class(f, '2026-04-12')[0] == 'accepted_strict'
    with pytest.raises(ValueError, match='window'):
        receipt_acceptance_class(f, '2026-04-13')
    f.write_text('changed')
    with pytest.raises(ValueError, match='Stale'):
        receipt_acceptance_class(f, '2026-04-12')


@pytest.mark.parametrize('invalid', [None, 'checksum', 'retained', 'modified', 'adjacent', 'day', 'stale'])
def test_boundary_reassembly_requires_proof_and_spatial_revalidation(tmp_path, invalid):
    import json
    f = tmp_path/'20260418.LDASIN_DOMAIN1'
    f.write_text('sample')
    window_root = tmp_path/'retired-windows'
    window = window_root/'windows/2026/04/20260418.LDASIN_DOMAIN1'
    # Only historical evidence remains; no window file is needed or trusted.
    assembly = {'retained_window_rain_exact': invalid != 'retained',
                'original_windows_modified': invalid == 'modified',
                'accepted_window_identities': {str(window): [1, 2, 3]}}
    audit = tmp_path/'audit.json'
    audit.write_text(json.dumps({'status': 'passed', 'reused_windows': str(window_root),
        'adjacent_window_equal_inside_envelope': invalid != 'adjacent',
        'files': [{'path': str(f), 'sha256': 'bad' if invalid == 'checksum' else 'accepted-hash',
                   'unchanged_chunks_verified': 10, 'envelope_assembly': assembly}]}))
    receipt = {'published_identity': {'path': str(f), 'bytes': f.stat().st_size,
                                     'mtime_ns': f.stat().st_mtime_ns},
               'rain_repair': {'status': 'published', 'candidate_audit': str(audit),
                               'file_sha256': 'accepted-hash'}}
    f.with_name(f.name+'.manifest.json').write_text(json.dumps(receipt))
    if invalid == 'stale':
        f.write_text('changed payload')
    day = '2026-04-19' if invalid == 'day' else '2026-04-18'
    if invalid:
        with pytest.raises(ValueError):
            receipt_acceptance_class(f, day)
    else:
        assert receipt_acceptance_class(f, day)[0] == 'requires_spatial_revalidation'


def test_nested_rain_receipt_identity_and_stale_top_level(tmp_path):
    import json

    f = tmp_path/'calendar'
    f.write_text('sample')
    audit = tmp_path/'audit.json'
    audit.write_text(json.dumps({'status': 'passed', 'windows': [
        {'day': '2026-03-15', 'acceptance_class': 'accepted_fallback'}]}))
    stat = f.stat()
    identity = {'inode': stat.st_ino, 'bytes': stat.st_size, 'mtime_ns': stat.st_mtime_ns}
    m = {'daily_file': str(f), 'rain_repair': {'status': 'published',
         'published_identity': identity, 'candidate_audit': str(audit)}}
    receipt = tmp_path/'calendar.manifest.json'
    receipt.write_text(json.dumps(m))
    assert receipt_acceptance_class(f, '2026-03-15')[0] == 'accepted_fallback'
    m['published_identity'] = {**identity, 'path': str(f), 'bytes': 0}
    receipt.write_text(json.dumps(m))
    with pytest.raises(ValueError, match='Stale'):
        receipt_acceptance_class(f, '2026-03-15')
    del m['published_identity']
    m['rain_repair']['published_identity']['inode'] += 1
    receipt.write_text(json.dumps(m))
    with pytest.raises(ValueError, match='Stale'):
        receipt_acceptance_class(f, '2026-03-15')


def test_missing_rain_class_requires_verified_refresh_and_revalidation(tmp_path):
    import json

    from hydro_ops.forcing.rain_repair_writer import digest

    f = tmp_path/'calendar'
    f.write_text('sample')
    audit, publication = tmp_path/'audit.json', tmp_path/'publication.json'
    audit.write_text(json.dumps({'status': 'passed_candidate_only'}))
    publication.write_text(json.dumps({'status': 'passed', 'rain_preserved': True}))
    m = {'status': 'passed', 'verified': True,
         'published_identity': {'path': str(f), 'bytes': f.stat().st_size, 'mtime_ns': f.stat().st_mtime_ns},
         'temperature_refresh': {'status': 'passed', 'unchanged_nonthermal_payloads': True,
          'candidate_audit': str(audit), 'candidate_audit_sha256': digest(audit),
          'publication_acceptance': str(publication)}}
    receipt = tmp_path/'calendar.manifest.json'
    receipt.write_text(json.dumps(m))
    assert receipt_acceptance_class(f, '2026-03-12')[0] == 'requires_spatial_revalidation'
    publication.write_text(json.dumps({'status': 'failed', 'rain_preserved': True}))
    with pytest.raises(ValueError, match='Missing rain class'):
        receipt_acceptance_class(f, '2026-03-12')


def test_nrt_rain_proof_requires_hash_and_explicit_window(tmp_path):
    import json

    from hydro_ops.forcing.rain_repair_writer import digest

    f, audit = tmp_path/'calendar', tmp_path/'audit.json'
    f.write_text('sample')
    audit.write_text(json.dumps({'status': 'passed', 'windows': ['2026-05-15']}))
    m = {'forcing_stream': 'nrt', 'verified': True,
         'published_identity': {'path': str(f), 'bytes': f.stat().st_size, 'mtime_ns': f.stat().st_mtime_ns},
         'rain_repair': {'status': 'passed', 'candidate_audit': str(audit),
                         'candidate_audit_sha256': digest(audit)}}
    f.with_name('calendar.manifest.json').write_text(json.dumps(m))
    assert receipt_acceptance_class(f, '2026-05-15')[0] == 'requires_spatial_revalidation'
    with pytest.raises(ValueError, match='NRT rain evidence'):
        receipt_acceptance_class(f, '2026-05-16')
    audit.write_text(json.dumps({'status': 'passed', 'windows': ['2026-05-15'], 'changed': True}))
    with pytest.raises(ValueError, match='NRT rain evidence'):
        receipt_acceptance_class(f, '2026-05-15')


def test_legacy_rain_source_uses_bound_original_not_shifted_live(tmp_path):
    import json
    from pathlib import Path

    from hydro_ops.forcing.combined_repair_release import POLICY
    from hydro_ops.forcing.rain_repair_writer import digest, fingerprint
    from hydro_ops.forcing.repair_batch import legacy_rain_source

    live, old = tmp_path/'calendar', tmp_path/'original'
    live.write_text('shifted 13--12 rain')
    old.write_text('original 12--11 rain')
    day = '1981-02-28'
    audit = tmp_path/f'{day}.acceptance.json'
    audit.write_text(json.dumps({'status': 'passed', 'policy': POLICY}))
    original_manifest = tmp_path/f'{day}.original-manifest.json'
    original_manifest.write_text('{}')
    plan = {'target': str(live), 'authorization': 'audited-four-field-production-v1',
            'new_sha256': digest(live), 'original_snapshot': str(old),
            'old_identity': list(fingerprint(old)), 'old_sha256': digest(old),
            'audit_sha256': digest(audit)}
    (tmp_path/f'{day}.plan.json').write_text(json.dumps(plan))
    identity = dict(zip(('inode', 'bytes', 'mtime_ns'), fingerprint(live), strict=True))
    manifest = {'day': day, 'published_identity': identity, 'combined_repair': {
        'status': 'published', 'policy': POLICY, 'published_identity': identity,
        'candidate_audit': str(audit), 'file_sha256': digest(live)}}
    Path(str(live)+'.manifest.json').write_text(json.dumps(manifest))
    resolved, historical, evidence = legacy_rain_source(live)
    assert resolved == old and historical == original_manifest
    assert audit in evidence
    old.write_text('corrupted original')
    with pytest.raises(ValueError, match='original evidence'):
        legacy_rain_source(live)


def test_legacy_rain_source_does_not_require_repaired_receipt(tmp_path):
    from hydro_ops.forcing.repair_batch import legacy_rain_source
    original = tmp_path/'original'
    original.write_text('sample')
    assert legacy_rain_source(original) == (original, None, ())


def test_audit_preserves_four_untouched_variables_and_metadata(tmp_path):
    import shutil
    a, b = tmp_path/'a.nc', tmp_path/'b.nc'
    with h5py.File(a, 'w') as f:
        for n in ['T2D', 'Q2D', 'LWDOWN', 'RAINRATE', 'PSFC', 'U2D', 'V2D', 'SWDOWN', 'time']:
            f.create_dataset(n, data=np.ones((2, 2)), chunks=(1, 2), compression='gzip')
    shutil.copy2(a, b)
    with h5py.File(b, 'r+') as f:
        f['RAINRATE'][:] = 2
        f['T2D'][:] = 3
    assert audit_unchanged(a, b) == 10
    with h5py.File(b, 'r+') as f:
        f['PSFC'][:] = 4
    with pytest.raises(ValueError, match='payload'):
        audit_unchanged(a, b)


def test_compressed_tile_assembly(tmp_path):
    candidate = tmp_path/'calendar.h5'
    with h5py.File(candidate, 'w') as f:
        for name in REPLACED:
            f.create_dataset(name, data=np.zeros((2, 4, 3), dtype='f4'),
                             chunks=(1, 2, 2), compression='gzip', shuffle=True)
    tiles = []
    for start in (0, 2):
        path = tmp_path/f'tile{start}.h5'
        with h5py.File(path, 'w') as f:
            for name in REPLACED:
                f.create_dataset(name, data=np.full((2, 2, 3), start+1, dtype='f4'),
                                 chunks=(1, 2, 2), compression='gzip', shuffle=True)
        tiles.append((start, start+2, path))
    assert assemble_tiles(candidate, tiles) == 32
    with h5py.File(candidate) as f:
        for name in REPLACED:
            assert (f[name][:, :2] == 1).all()
            assert (f[name][:, 2:] == 3).all()
    with pytest.raises(ValueError, match='ownership'):
        assemble_tiles(candidate, tiles[1:])


@pytest.mark.parametrize('legacy_chunks', [False, True])
def test_rectangular_tiles_with_partial_edges(tmp_path, legacy_chunks):
    import shutil

    from hydro_ops.forcing.repair_batch import copy_tile_chunks

    candidate = tmp_path/'calendar.h5'
    expected = np.arange(2*3*5, dtype='f4').reshape(2, 3, 5)
    with h5py.File(candidate, 'w') as ds:
        for name in REPLACED:
            ds.create_dataset(name, data=np.zeros_like(expected), chunks=(2, 3, 3) if legacy_chunks else (1, 2, 2),
                              compression='gzip', shuffle=True)
    tiles = []
    for y in range(0, 3, 2):
        for x in range(0, 5, 2):
            end, right = min(y+2, 3), min(x+2, 5)
            path = tmp_path/f'tile-{y}-{x}.h5'
            with h5py.File(path, 'w') as ds:
                for name in REPLACED:
                    ds.create_dataset(name, data=expected[:, y:end, x:right], chunks=(1, 2, 2),
                                      maxshape=(2, None, None), compression='gzip', shuffle=True)
            tiles.append((y, end, x, right, path))
    streamed = tmp_path/'streamed.h5'
    shutil.copy2(candidate, streamed)
    assert assemble_tiles(candidate, list(reversed(tiles))) == (24 if legacy_chunks else 48)
    with h5py.File(streamed, 'r+') as ds:
        assert sum(copy_tile_chunks(ds, tile) for tile in reversed(tiles)) == (24 if legacy_chunks else 48)
    with h5py.File(candidate) as a, h5py.File(streamed) as b:
        for name in REPLACED:
            for i in range(a[name].id.get_num_chunks()):
                offset = a[name].id.get_chunk_info(i).chunk_offset
                assert a[name].id.read_direct_chunk(offset) == b[name].id.read_direct_chunk(offset)
    with h5py.File(candidate) as ds:
        for name in REPLACED:
            np.testing.assert_array_equal(ds[name][:], expected)
    with pytest.raises(ValueError, match='ownership'):
        assemble_tiles(candidate, tiles+tiles[:1])
    with pytest.raises(ValueError, match='ownership'):
        assemble_tiles(candidate, tiles[1:])
