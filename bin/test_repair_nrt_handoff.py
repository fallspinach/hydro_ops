"""Isolated mixed HRRR/GFS baseline and NLDAS arrival test; no activation writes."""
import json
import os
import shutil
from datetime import UTC, date, datetime
from pathlib import Path

from validate_nrt_gfs_cycle import check_reference_times

from hydro_ops.forcing import complete_day, nrt_cycle
from hydro_ops.forcing.source_selection import select_hourly_source


def main():
    root = Path(os.environ['HYDRO_OPS_PROJECT_ROOT'])
    job = os.environ['SLURM_JOB_ID']
    output = root/'forcing/work'/f'repair-nrt-handoff-{job}'
    output.mkdir(exist_ok=False)
    scratch = Path(f"/scratch/{os.environ['SLURM_JOB_USER']}/job_{job}")
    engine = nrt_cycle.RecentNrt(root, scratch, datetime.now(UTC),
                               output_root=output/'nrt', baseline_root=output/'baseline')
    day = date(2026, 8, 25)
    report = {'status': 'running', 'production_modified': False,
              'scope': 'baseline mixed-source and arrival integration; not repaired HRRR thermal equivalence'}

    def mixed(valid, nldas, hrrr):
        preference = ('hrrr',) if valid.date() == day and valid.hour >= 12 else ('nldas2', 'hrrr')
        return select_hourly_source(valid, nldas, hrrr, preference=preference)

    try:
        nrt_cycle.select_hourly_source = complete_day.select_hourly_source = mixed
        try:
            path, first = engine.baseline_day(day)
        finally:
            nrt_cycle.select_hourly_source = complete_day.select_hourly_source = select_hourly_source
        assert first['gfs_hours'] == 12
        assert first['hourly_primary_sources'] == ['nldas2']*12 + ['hrrr']*12
        check_reference_times(path, 12)
        shutil.copy2(path, output/'mixed-hour.LDASIN_DOMAIN1')
        report['mixed_hour'] = 'passed'
        path, replaced = engine.baseline_day(day)
        assert replaced['gfs_hours'] == 0
        assert replaced['input_fingerprint'] != first['input_fingerprint']
        check_reference_times(path, 0)
        report.update(status='passed_baseline_handoff', nldas_replacement='passed')
    except Exception as exc:
        report.update(status='failed', error=repr(exc))
        raise
    finally:
        (output/'report.json').write_text(json.dumps(report, indent=2)+'\n')


if __name__ == '__main__':
    main()
