"""Isolated repair-benchmark calendar addressing and unchanged-payload audit."""
import json
from pathlib import Path

import h5py
import numpy as np

REPLACED = ('RAINRATE', 'T2D', 'Q2D', 'LWDOWN')


def source_baseline_root(root, directory):
    """Restrict source-built experiments to an isolated workspace."""
    directory = Path(directory).resolve()
    if directory == (Path(root)/'forcing/outputs/conus/baseline/hourly').resolve():
        from hydro_ops.forcing.nrt_aligned_cycle import live_commissioning_plan
        if live_commissioning_plan(root) is not None:
            return directory
    directory.relative_to((Path(root)/'forcing/work').resolve())
    return directory


def source_baseline_receipt(path):
    """Require the maintained baseline builder's identity-current acceptance."""
    from hydro_ops.forcing.nrt_cycle import identity

    path = Path(path)
    receipt = path.with_name(path.name+'.nrt-receipt.json')
    data = json.loads(receipt.read_text())
    if (data.get('status') != 'passed' or data.get('complete_day') is not True
            or data.get('published_identity') != identity(path)
            or data.get('hourly_primary_sources') != ['nldas2']*24):
        raise ValueError('Source-baseline pilot needs an accepted full NLDAS day')
    return receipt


def approved_target_reconstruction(day, stream):
    """Explicitly reviewed reuse failures; never silently rebuild arbitrary windows."""
    return stream in ('retro', 'nrt') and (
        str(day) in ('2026-03-12', '2026-03-13')
        or (stream == 'nrt' and str(day) == '2026-05-02'))


def legacy_rain_source(calendar):
    """Resolve immutable pre-retiming rain at a published batch boundary.

    Never interpret newly shifted 13--12 data as the original 12--11 totals.
    Bind both the live publication and retained original to transaction evidence.
    """
    from hydro_ops.forcing.combined_repair_release import POLICY
    from hydro_ops.forcing.rain_repair_writer import digest, fingerprint

    calendar = Path(calendar)
    manifest = Path(str(calendar)+'.manifest.json')
    if not manifest.exists():
        return calendar, None, ()
    m = json.loads(manifest.read_text())
    repair = m.get('combined_repair')
    if repair is None:
        return calendar, manifest, (manifest,)
    identity = dict(zip(('inode', 'bytes', 'mtime_ns'), fingerprint(calendar), strict=True))
    if (repair.get('status') != 'published' or repair.get('policy') != POLICY
            or m.get('published_identity') != identity
            or repair.get('published_identity') != identity):
        raise ValueError('Stale/unpublished combined calendar receipt')
    audit = Path(repair['candidate_audit'])
    day = m['day']
    plan_path = audit.parent/f'{day}.plan.json'
    old_manifest = audit.parent/f'{day}.original-manifest.json'
    plan = json.loads(plan_path.read_text())
    evidence = json.loads(audit.read_text())
    original = Path(plan['original_snapshot'])
    if (Path(plan['target']).resolve() != calendar.resolve()
            or plan.get('authorization') != 'audited-four-field-production-v1'
            or plan['new_sha256'] != repair['file_sha256']
            or digest(audit) != plan['audit_sha256']
            or evidence.get('status') != 'passed' or evidence.get('policy') != POLICY
            or list(fingerprint(original)) != plan['old_identity']
            or digest(original) != plan['old_sha256']):
        raise ValueError('Invalid retained original evidence')
    # The historical manifest refers to the old live name, not the snapshot path.
    return original, old_manifest, (manifest, plan_path, audit, old_manifest)


def receipt_acceptance_class(calendar, day, *, manifest=None, logical_calendar=None):
    """Recover a missing attribute only from an identity-current published receipt."""
    calendar = Path(calendar)
    manifest = Path(manifest) if manifest else calendar.with_name(calendar.name+'.manifest.json')
    m = json.loads(manifest.read_text())
    identity = m.get('published_identity')
    stat = calendar.stat()
    logical_calendar = Path(logical_calendar) if logical_calendar else calendar
    if identity is None:
        # Original rain-only publications bind the identity inside rain_repair;
        # later thermal refreshes use the top-level identity instead. Never fall
        # back from a present but stale top-level receipt.
        nested = m.get('rain_repair', {}).get('published_identity', {})
        if (not m.get('daily_file') or nested.get('inode') != stat.st_ino
                or nested.get('bytes') != stat.st_size or nested.get('mtime_ns') != stat.st_mtime_ns):
            raise ValueError('Stale/missing nested calendar identity')
        identity = {**nested, 'path': m['daily_file']}
    if (Path(identity['path']).resolve() != logical_calendar.resolve() or identity['bytes'] != stat.st_size
            or identity['mtime_ns'] != stat.st_mtime_ns):
        raise ValueError('Stale/unpublished calendar receipt')
    if 'rain_repair' not in m:
        from hydro_ops.forcing.rain_repair_writer import digest
        refresh = m.get('temperature_refresh', {})
        evidence = Path(refresh.get('candidate_audit', ''))
        publication = Path(refresh.get('publication_acceptance', ''))
        if (m.get('status') != 'passed' or not m.get('verified')
                or refresh.get('status') != 'passed' or not refresh.get('unchanged_nonthermal_payloads')
                or not evidence.is_file() or digest(evidence) != refresh.get('candidate_audit_sha256')
                or json.loads(evidence.read_text()).get('status') != 'passed_candidate_only'
                or not publication.is_file()
                or json.loads(publication.read_text()).get('status') != 'passed'
                or json.loads(publication.read_text()).get('rain_preserved') is not True):
            raise ValueError('Missing rain class without accepted thermal-refresh evidence')
        # Not an acceptance class: caller must independently revalidate spatial
        # totals against current PRISM, with unchanged strict/direct criteria.
        return 'requires_spatial_revalidation', (manifest, evidence, publication)
    if m['rain_repair']['status'] != 'published':
        rain = m['rain_repair']
        if m.get('forcing_stream') == 'nrt' and m.get('verified') and rain.get('status') == 'passed':
            from hydro_ops.forcing.rain_repair_writer import digest
            evidence = Path(rain['candidate_audit'])
            audit = json.loads(evidence.read_text())
            if (digest(evidence) != rain.get('candidate_audit_sha256')
                    or audit.get('status') != 'passed' or str(day) not in audit.get('windows', [])):
                raise ValueError('Stale/unaccepted NRT rain evidence')
            return 'requires_spatial_revalidation', (manifest, evidence)
        raise ValueError('Stale/unpublished calendar receipt')
    evidence = Path(m['rain_repair']['candidate_audit'])
    audit = json.loads(evidence.read_text())
    if audit['status'] != 'passed':
        raise ValueError('Rain acceptance receipt did not pass')
    if 'windows' not in audit:
        # Boundary reassembly receipts bind the published calendar to retained
        # accepted windows rather than repeating their acceptance-class list.
        # Historical windows may since have been retired: verify the persisted
        # assembly proof, then require independent current-PRISM validation.
        matches = [r for r in audit.get('files', [])
                   if Path(r.get('path', '')).name == logical_calendar.name]
        if len(matches) != 1:
            raise ValueError('Missing/ambiguous boundary reassembly file')
        row = matches[0]
        assembly = row.get('envelope_assembly', {})
        window_root = audit.get('reused_windows')
        windows = assembly.get('accepted_window_identities', {})
        expected_name = str(day).replace('-', '')+'.LDASIN_DOMAIN1'
        covered = [p for p in windows if Path(p).name == expected_name
                   and window_root and Path(p).resolve().is_relative_to(Path(window_root).resolve())]
        if (not m['rain_repair'].get('file_sha256')
                or row.get('sha256') != m['rain_repair']['file_sha256']
                or not row.get('unchanged_chunks_verified')
                or audit.get('adjacent_window_equal_inside_envelope') is not True
                or assembly.get('retained_window_rain_exact') is not True
                or assembly.get('original_windows_modified') is not False
                or len(covered) != 1 or not isinstance(windows[covered[0]], list)
                or len(windows[covered[0]]) != 3):
            raise ValueError('Unaccepted boundary reassembly evidence')
        return 'requires_spatial_revalidation', (manifest, evidence)
    matches = [r['acceptance_class'] for r in audit['windows'] if r['day'] == str(day)]
    if len(matches) != 1 or matches[0] not in ('accepted_strict', 'accepted_fallback'):
        raise ValueError('Missing/ambiguous window acceptance class')
    return matches[0], (manifest, evidence)


def timing_fractions(primary, fallback, threshold=.1):
    """Composite daily proportions, then NLDAS, then uniform for weak/dry inputs."""
    if primary.shape != fallback.shape or primary.shape[0] != 24:
        raise ValueError('Aligned 24-hour profiles required')
    result = np.full(primary.shape, 1/24, dtype='f8')
    codes = np.full(primary.shape[1:], 2, dtype='u1')
    for values, code in ((fallback, 1), (primary, 0)):
        total = values.sum(axis=0)
        good = np.isfinite(values).all(axis=0) & (values >= 0).all(axis=0) & (total >= threshold)
        result[:, good] = values[:, good]/total[good]
        codes[good] = code
    return result, codes


def copy_tile_chunks(out, rectangle):
    """Copy a tile, decoding only when legacy chunks do not align with ownership."""
    start, stop, left, right, path = rectangle
    ny, nx = out['T2D'].shape[1:]
    if not (0 <= start < stop <= ny and 0 <= left < right <= nx):
        raise ValueError('Tile outside candidate')
    count = 0
    with h5py.File(path) as tile:
        for name in REPLACED:
            a, b = tile[name], out[name]
            if (a.shape != (b.shape[0], stop-start, right-left)
                    or a.dtype != b.dtype or a.chunks is None or b.chunks is None):
                raise ValueError('Tile shape/dtype/encoding mismatch')
            if (a.chunks != b.chunks or start % b.chunks[1]
                    or (stop != ny and stop % b.chunks[1])
                    or left % b.chunks[2]
                    or (right != nx and right % b.chunks[2])):
                key = (slice(None), slice(start, stop), slice(left, right))
                values = a[:]
                b[key] = values
                np.testing.assert_array_equal(b[key], values)
                # One verified decoded write; unrelated fields remain untouched.
                count += 1
                continue
            pa, pb = a.id.get_create_plist(), b.id.get_create_plist()
            if ([pa.get_filter(i) for i in range(pa.get_nfilters())]
                    != [pb.get_filter(i) for i in range(pb.get_nfilters())]):
                raise ValueError('Tile filter mismatch')
            for h in range(0, a.shape[0], a.chunks[0]):
                for y in range(0, a.shape[1], a.chunks[1]):
                    for x in range(0, a.shape[2], a.chunks[2]):
                        mask, data = a.id.read_direct_chunk((h, y, x))
                        offset = (h, start+y, left+x)
                        b.id.write_direct_chunk(offset, data, filter_mask=mask)
                        if b.id.read_direct_chunk(offset) != (mask, data):
                            raise ValueError('Tile chunk readback mismatch')
                        count += 1
    return count


def assemble_tiles(candidate, tiles):
    """Copy compressed tile chunks into a private calendar file, without recompression."""
    count = 0
    with h5py.File(candidate, 'r+') as out:
        ny, nx = out['T2D'].shape[1:]
        rectangles = sorted((row[0], row[1], 0, nx, row[2]) if len(row) == 3 else row
                            for row in tiles)
        cursor_y, cursor_x, row_stop = 0, 0, None
        for start, stop, left, right, path in rectangles:
            if (start != cursor_y or left != cursor_x or stop <= start or stop > ny
                    or right <= left or right > nx or (row_stop is not None and row_stop != stop)):
                raise ValueError('Incomplete or overlapping tile ownership')
            row_stop = stop
            count += copy_tile_chunks(out, (start, stop, left, right, path))
            cursor_x = right
            if cursor_x == nx:
                cursor_y, cursor_x, row_stop = stop, 0, None
        if cursor_y != ny or cursor_x:
            raise ValueError('Missing final tile')
    return count


def calendar_from_windows(windows, index):
    """Calendar 00–23 from right-closed 13–12 windows index and index+1."""
    if windows.shape[1] != 24 or not 0 <= index < len(windows)-1:
        raise ValueError('Two complete neighboring windows required')
    return np.concatenate((windows[index, 11:], windows[index+1, :11]))


def audit_unchanged(original, candidate):
    count = 0
    with h5py.File(original) as a, h5py.File(candidate) as b:
        if set(a) != set(b):
            raise ValueError('Dataset inventory changed')
        for name in a:
            if name in REPLACED:
                continue
            x, y = a[name], b[name]
            if x.shape != y.shape or x.dtype != y.dtype or x.chunks != y.chunks:
                raise ValueError(f'Changed encoding: {name}')
            if x.chunks is None:
                np.testing.assert_array_equal(x[()], y[()])
            else:
                if x.id.get_num_chunks() != y.id.get_num_chunks():
                    raise ValueError(f'Changed allocation: {name}')
                for i in range(x.id.get_num_chunks()):
                    offset = x.id.get_chunk_info(i).chunk_offset
                    if x.id.read_direct_chunk(offset) != y.id.read_direct_chunk(offset):
                        raise ValueError(f'Changed payload: {name}/{offset}')
                    count += 1
    return count
