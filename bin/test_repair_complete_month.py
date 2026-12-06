"""Finish summary integration with a complete historical month, without publication."""
import json
import os
from datetime import date, timedelta
from pathlib import Path

from test_fullsize_repair_publication import destination_path, link

from hydro_ops.forcing.model_interval import load_forcing_reducers
from hydro_ops.forcing.rain_repair_writer import fingerprint
from hydro_ops.forcing.repair_transaction import atomic_json
from hydro_ops.forcing.temporal_summary import input_path, summarize, summary_path


def main():
    root = Path(os.environ['HYDRO_OPS_PROJECT_ROOT'])
    out = root/'forcing/work'/f'repair-complete-month-{os.environ["SLURM_JOB_ID"]}'
    out.mkdir(exist_ok=False)
    report = {'status': 'running', 'production_modified': False, 'scientific_acceptance': False,
              'scope': 'January 2003 mixed repaired/unchanged summaries; no repeated publication', 'daily': []}
    pins = {}

    def pin_link(source, target):
        pins[source] = fingerprint(source)
        link(source, target)

    try:
        gate = json.loads((root/'forcing/work/repair-readiness-5369836/report.json').read_text())
        assert gate['status'] == 'passed_ingestion_checks_scientific_review_pending'
        candidates = json.loads(Path(gate['candidate_report']).read_text())
        assert candidates['status'] == 'completed_diagnostic'
        archive = root/'forcing/outputs/conus/retro'
        month = date(2003, 1, 1)
        # Preflight all inputs before generating large outputs.
        for i in range(31):
            d = month+timedelta(days=i)
            assert summary_path(archive/'daily', d).is_file()
        for row in candidates['files']:
            path = Path(row['candidate'])
            d = date(int(path.name[:4]), int(path.name[4:6]), int(path.name[6:8]))
            pin_link(path, destination_path(out/'hourly', d))
        for d in (date(2003, 1, 9), date(2003, 1, 17)):
            pin_link(input_path(archive/'hourly', d), destination_path(out/'hourly', d))
        reducers, names, units = load_forcing_reducers(root/'config/forcing_daily_reducers.toml')
        for i in range(31):
            d = month+timedelta(days=i)
            target = summary_path(out/'daily', d)
            if date(2003, 1, 9) <= d <= date(2003, 1, 16):
                summarize(out/'hourly', target, d, d+timedelta(days=1), reducers, names, units,
                          domain='conus', stream='retro')
                report['daily'].append(str(target))
            else:
                pin_link(summary_path(archive/'daily', d), target)
            atomic_json(out/'report.json', report)
        target = summary_path(out/'monthly', month, monthly=True)
        summarize(out/'daily', target, month, date(2003, 2, 1), reducers, names, units,
                  from_daily=True, domain='conus', stream='retro')
        assert all(fingerprint(p) == identity for p, identity in pins.items())
        report.update(status='passed_summary_integration', monthly=str(target), source_identities_unchanged=True)
    except Exception as exc:
        report.update(status='failed', error=repr(exc))
        raise
    finally:
        atomic_json(out/'report.json', report)


if __name__ == '__main__':
    main()
