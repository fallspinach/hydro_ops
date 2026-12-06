from hydro_ops.atomic_collection import exchange_directories, migrate_directory, switch_publication


def test_atomic_exchange_keeps_old_directory(tmp_path):
    old, new = tmp_path/'published', tmp_path/'staged'
    old.mkdir()
    new.mkdir()
    (old/'value').write_text('old')
    (new/'value').write_text('new')
    exchange_directories(new, old)
    assert (old/'value').read_text() == 'new'
    assert (new/'value').read_text() == 'old'


def test_version_pointer_preserves_both_generations(tmp_path):
    first, second, published = tmp_path/'v1', tmp_path/'v2', tmp_path/'current'
    first.mkdir()
    second.mkdir()
    (first/'value').write_text('old')
    (second/'value').write_text('new')
    switch_publication(first, published)
    assert published.is_symlink()
    assert (published/'value').read_text() == 'old'
    switch_publication(second, published)
    assert (published/'value').read_text() == 'new'
    assert (first/'value').read_text() == 'old'


def test_migrate_existing_directory(tmp_path):
    published = tmp_path/'published'
    published.mkdir()
    (published/'data').write_bytes(b'original')
    version = migrate_directory(published)
    assert published.is_symlink()
    assert (published/'data').read_bytes() == b'original'
    assert version == migrate_directory(published)
