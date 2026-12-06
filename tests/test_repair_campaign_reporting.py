import importlib.util
from pathlib import Path


def test_day_count_and_day_records_are_both_supported():
    path = Path(__file__).resolve().parents[1]/'bin/report_repair_readiness_campaign.py'
    spec = importlib.util.spec_from_file_location('campaign_report', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert not module.reports_live_changes({'days': 7})
    assert not module.reports_live_changes({'days': None})
    assert module.reports_live_changes({'production_modified': True, 'days': 7})
    assert module.reports_live_changes({'days': [{'publication': {
        'status': 'published', 'path': '/project/forcing/outputs/conus/retro/hourly/file'}}]})
    assert not module.reports_live_changes({'days': [{'publication': {
        'status': 'published', 'path': '/project/forcing/work/sandbox/file'}}]})
