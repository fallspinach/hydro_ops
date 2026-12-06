"""Idempotent dependent submission of CNRFC gridded basin updates."""
import fcntl
import json
import os
import subprocess

from hydro_ops.web.globus_transfer import atomic_json


def submit_web_after_extraction(root, extraction_job):
    """Independent, idempotent web follower; no duplicate extraction on retry."""
    config = root/'config/web_basins_daily.json'
    if not config.exists() or not json.loads(config.read_text()).get('enabled'):
        return {'status': 'disabled'}
    if not str(extraction_job).isdecimal():
        raise ValueError('Exact extraction job required')
    settings = json.loads(config.read_text())
    if settings.get('mode') not in ('publish', 'plan-only'):
        raise ValueError('Unsupported basin web publication mode')
    folder = root/'web/status/basins/submissions'/str(extraction_job)
    folder.mkdir(parents=True, exist_ok=True)
    with (folder/'submission.lock').open('a') as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        path = folder/'submission.json'
        if path.exists():
            return json.loads(path.read_text())
        args = ['sbatch', '--parsable', '--dependency=afterok:'+str(extraction_job),
                '--kill-on-invalid-dep=yes', '--chdir='+str(root),
                str(root/'slurm/update_web_basins.sh'), '--extraction-report',
                str(root/f'timeseries/work/cnrfc-combined-{extraction_job}/cycle.json')]
        if settings['mode']=='publish':
            args.append('--publish')
        report = {'status': 'submission_uncertain', 'command': args}
        atomic_json(path, report)
        result = subprocess.check_output(args, cwd=root, text=True,
            env={k:v for k,v in os.environ.items() if not k.startswith('SBATCH_')}).strip().split(';')[0]
        if not result.isdecimal():
            raise ValueError('Unexpected basin web job ID')
        report.update(status='submitted', job_id=result)
        atomic_json(path, report)
        return report


def command(root, model_job, combined_test_report=None):
    if not str(model_job).isdecimal():
        raise ValueError('Explicit successful model dependency required')
    args = ['sbatch', '--parsable', '--dependency=afterok:'+str(model_job),
            '--kill-on-invalid-dep=yes', '--chdir='+str(root),
            str(root/('slurm/update_cnrfc_combined_timeseries.sh' if combined_test_report else
                      'slurm/update_cnrfc_basin_timeseries.sh')), '--publish']
    if combined_test_report:
        args += ['--test-report', str(combined_test_report)]
    return args


def accepted_combined_test(root, config):
    """Do not change daily behavior until the explicitly selected live trial passes."""
    gate = config.get('combined', {})
    if not gate:
        return None
    try:
        live = json.loads((root/gate['acceptance_report']).read_text())
        test = root/gate['test_report']
        if (live.get('status') in ('published','unchanged')
                and live.get('job_id') == str(gate['acceptance_job'])
                and live.get('routing', {}).get('status') in ('unchanged','audit_passed')
                and json.loads(test.read_text()).get('status') == 'tests_passed'):
            return test
    except (OSError, ValueError, KeyError):
        return None
    return None


def submit_after_model(root, model_job):
    config = root/'config/basin_timeseries_daily.json'
    if not config.is_file():
        return {'status': 'disabled'}
    configuration = json.loads(config.read_text())
    if not configuration.get('enabled'):
        return {'status': 'disabled'}
    state = root/'timeseries/status/cnrfc/nrt/forecast_basins'
    state.mkdir(parents=True, exist_ok=True)
    with (state/'submission.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        path = state/f'submission-after-{model_job}.json'
        if path.exists():
            return json.loads(path.read_text())
        combined = accepted_combined_test(root, configuration)
        if configuration.get('combined') and combined is None:
            return {'status': 'disabled_pending_combined_acceptance'}
        args = command(root, model_job, combined)
        report = {'status': 'submitting', 'model_job': str(model_job), 'command': args}
        atomic_json(path, report)
        env = dict(os.environ)
        if env.get('USER') == 'mpan':
            env.pop('SBATCH_RESERVATION', None)
        try:
            job = subprocess.check_output(args, cwd=root, env=env, text=True).strip().split(';')[0]
            if not job.isdecimal():
                raise ValueError('Unexpected scheduler response')
            report.update(status='submitted', job_id=job)
        except BaseException as exc:
            report.update(status='submission_uncertain', error=str(exc))
            raise
        finally:
            atomic_json(path, report)
        try:
            report['web_publication'] = submit_web_after_extraction(root, job)
        except Exception as error:  # noqa: BLE001 -- do not discard accepted extraction submission
            report['web_publication'] = {'status': 'submission_failed', 'error_type': type(error).__name__}
        atomic_json(path, report)
        return report
