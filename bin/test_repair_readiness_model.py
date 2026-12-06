"""Isolated cold prelude and option-1 warm continuation on audited repair subsets."""
import argparse
import json
import os
import shutil
from datetime import datetime, timedelta
from pathlib import Path

from prepare_cnrfc_hu18_test import digest, identity
from test_cnrfc_hu18_model import integration


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--audit-job', type=int, required=True)
    args = p.parse_args()
    domain = ('cnrfc', 'ucrb')[int(os.environ['SLURM_ARRAY_TASK_ID'])]
    root = Path(os.environ['HYDRO_OPS_PROJECT_ROOT'])
    job = os.environ['SLURM_JOB_ID']
    audit = json.loads((root/'forcing/work'/f'repair-readiness-{args.audit_job}'/'report.json').read_text())
    assert audit['status'] == 'passed_ingestion_checks_scientific_review_pending'
    records = audit['domains'][domain]['files']
    assert len(records) >= 2
    start = datetime.fromisoformat(records[0]['day'])
    scratch = Path(f"/scratch/{os.environ['SLURM_JOB_USER']}/job_{job}/repair-model")
    scratch.mkdir(parents=True, exist_ok=False)
    result = root/f'nwm/outputs/{domain}/retro/tests'/f'repair-readiness-{job}'
    result.mkdir(exist_ok=False, parents=True)
    forcing = scratch/'forcing'
    report = {'status': 'running', 'production_modified': False, 'scientific_acceptance': False,
              'domain': domain, 'audit_job': args.audit_job}
    executable = root/'external/wrf_hydro_nwm_public-v5.4.0/build-intel/Run/wrf_hydro_NoahMP.exe'
    exe_hash = digest(executable)
    try:
        for offset in (-1, 0, 1):
            day = start+timedelta(days=offset)
            suffix = day.strftime('%Y/%m/%Y%m%d.LDASIN_DOMAIN1')
            src = (root/f'forcing/outputs/{domain}/retro/hourly'/suffix if offset < 0 else Path(records[offset]['path']))
            expected = digest(src) if offset < 0 else records[offset]['sha256']
            before = identity(src)
            assert digest(src) == expected
            dst = forcing/suffix
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)
            assert digest(dst) == expected and identity(src) == before
            dst.with_name(dst.name+'.subset.json').write_text(json.dumps({
                'status': 'passed', 'missing_active_values': 0, 'output_identity': identity(dst),
                'kind': 'isolated_snapshot_checked_again_by_model_integration', 'sha256': expected})+'\n')
        parameters = root/f'nwm/static/domains/{domain}'
        report['prelude'] = integration(root, parameters, forcing, start-timedelta(days=1), start,
                                         result/'prelude', scratch/'prelude')
        initial = result/'prelude/restarts'/start.strftime('%Y/%m')
        report['warm'] = integration(root, parameters, forcing, start, start+timedelta(days=1),
                                      result/'warm', scratch/'warm', initial=initial)
        assert digest(executable) == exe_hash
        report.update(status='passed_ingestion_not_hydrologic_validation', executable_sha256=exe_hash)
    except Exception as exc:
        report.update(status='needs_attention', error=repr(exc))
        raise
    finally:
        (result/'report.json').write_text(json.dumps(report, indent=2)+'\n')


if __name__ == '__main__':
    main()
