import importlib.util
import json
import sys
from datetime import date
from pathlib import Path

import pytest


def load(monkeypatch):
    directory = Path(__file__).resolve().parents[1]/'bin'
    monkeypatch.syspath_prepend(str(directory))
    spec = importlib.util.spec_from_file_location('fullsize_trial', directory/'test_fullsize_repair_publication.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_link_refuses_duplicate_destination(tmp_path, monkeypatch):
    module = load(monkeypatch)
    source, target = tmp_path/'source', tmp_path/'nested/target'
    source.write_text('untouched')
    module.link(source, target)
    assert source.stat().st_ino == target.stat().st_ino
    with pytest.raises(FileExistsError):
        module.link(source, target)


def test_failed_gate_blocks_publication(tmp_path, monkeypatch):
    module = load(monkeypatch)
    gate = tmp_path/'forcing/work/repair-readiness-1/report.json'
    gate.parent.mkdir(parents=True)
    gate.write_text(json.dumps({'status': 'failed'}))
    monkeypatch.setenv('HYDRO_OPS_PROJECT_ROOT', str(tmp_path))
    monkeypatch.setenv('SLURM_JOB_ID', '2')
    monkeypatch.setattr(sys, 'argv', ['test', '--audit-job', '1'])
    with pytest.raises(AssertionError):
        module.main()
    output = tmp_path/'forcing/work/fullsize-repair-publication-2'
    assert json.loads((output/'report.json').read_text())['status'] == 'failed'
    assert not (output/'hourly').exists()


@pytest.mark.parametrize('directory', ['originals', 'hourly', 'cnrfc/hourly', 'ucrb/hourly', 'b120/hourly', 'yampa/hourly'])
def test_new_destinations_do_not_require_existing_files(tmp_path, monkeypatch, directory):
    module = load(monkeypatch)
    target = module.destination_path(tmp_path/directory, date(2026, 4, 9))
    assert target == tmp_path/directory/'2026/04/20260409.LDASIN_DOMAIN1'
    assert not target.exists()
    original = tmp_path/'original'
    original.write_bytes(b'calendar')
    module.link(original, target)
    assert target.read_bytes() == b'calendar'
