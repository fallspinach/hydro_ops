"""Bounded aligned daily campaigns using the shared scheduler and accepted stages."""

import hashlib
import json
import os
import subprocess
from datetime import date, timedelta
from pathlib import Path

from hydro_ops.forcing.repair_transaction import atomic_json


def blocks(start, end):
    if not 0 <= (end - start).days < 31:
        raise ValueError("Aligned daily campaigns require 1–31 explicit days")
    while start <= end:
        stop = min(start + timedelta(days=2), end)
        yield start, stop
        start = stop + timedelta(days=1)


def monthly_targets(start, end):
    """Months whose last daily interval becomes complete in this hourly block."""
    result = []
    day = start - timedelta(days=1)
    while day < end:
        if (day + timedelta(days=1)).day == 1:
            result.append(day.replace(day=1))
        day += timedelta(days=1)
    return result


def accepted_prefix_hours(path):
    """Validate acceptance and exact midnight-prefix timestamps, including partial days."""
    from netCDF4 import Dataset, num2date

    from hydro_ops.forcing.nrt_cycle import identity, read_json

    receipt = read_json(Path(str(path) + ".nrt-receipt.json"))
    if receipt.get("status") != "passed" or receipt.get("published_identity") != identity(path):
        raise ValueError("NRT publication has stale acceptance")
    with Dataset(path) as ds:
        times = num2date(ds["time"][:], ds["time"].units, only_use_cftime_datetimes=False)
    day = date.fromisoformat(path.name[:8])
    if not 1 <= len(times) <= 24 or [(t.date(), t.hour, t.minute, t.second) for t in times] != [
        (day, h, 0, 0) for h in range(len(times))
    ]:
        raise ValueError("NRT publication is not a contiguous midnight prefix")
    return len(times)


def summary_end(root, last_day):
    """The final daily interval needs only next-day 00 UTC, not its full day."""
    from hydro_ops.forcing.nrt_cycle import day_path

    boundary = day_path(root / "forcing/outputs/conus/nrt/hourly", last_day + timedelta(days=1))
    if not boundary.exists():
        return last_day - timedelta(days=1)
    accepted_prefix_hours(boundary)
    return last_day


def latest_complete(root):
    paths = sorted((root / "forcing/outputs/conus/nrt/hourly").glob("*/*/*.LDASIN_DOMAIN1"))
    if not paths:
        raise ValueError("Aligned catch-up requires an accepted archive handoff")
    for path in reversed(paths[-2:]):
        day = date.fromisoformat(path.name[:8])
        if accepted_prefix_hours(path) == 24:
            return day
    raise ValueError("No complete accepted handoff day")


def submit(root, workspace, start, end, python, *, dry_run=False):
    root, workspace = Path(root).resolve(), Path(workspace).resolve()
    workspace.relative_to(root / "forcing/work")
    gate = root / "forcing/work/nrt-live-daily-20261203/review.json"
    if json.loads(gate.read_text()).get("status") != "passed":
        raise ValueError("Accepted bounded live cycle required before coordinator integration")
    tasks, permits = [], []
    previous = []
    for first, last in blocks(start, end):
        directory = workspace / first.isoformat()
        permits.append(
            (
                directory,
                {
                    "scope": "bounded_live_aligned_daily_cycle",
                    "start": str(first),
                    "end": str(last),
                    "cron_enabled": False,
                    "commissioning_report": "forcing/work/nrt-daily-runner-aligned-20261203/commissioning-review.json",
                },
            )
        )
        for stage, cpus, scratch, minutes in [
            ("sources", 8, 32, 120),
            ("publish", 64, 160, 240),
            ("downstream", 16, 64, 120),
            ("review", 1, 1, 10),
        ]:
            key = f"aligned-{first:%Y%m%d}-{stage}"
            tasks.append(
                {
                    "key": key,
                    "stage": stage,
                    "cpus": cpus,
                    "scratch_gb": scratch,
                    "minutes": minutes,
                    "required": previous,
                    "locks": ["conus-nrt-cycle"],
                    "command": [
                        "@python@",
                        "bin/run_aligned_daily_stage.py",
                        "--workspace",
                        str(directory.relative_to(root)),
                        "--stage",
                        stage,
                    ],
                    "retry_safe": False,
                    "acceptance": [
                        {
                            "path": str((directory / f"{stage}.json").relative_to(root)),
                            "equals": {"status": "passed", "cron_enabled": False},
                        }
                    ],
                }
            )
            previous = [key]
    plan = {
        "scope": f"Aligned daily coordinator {start} through {end}; no models or cron",
        "cpu_limit": 64,
        "max_retries": 0,
        "max_controller_seconds": 144000,
        "tasks": tasks,
    }
    if dry_run:
        return {
            "status": "planned",
            "start": str(start),
            "end": str(end),
            "tasks": len(tasks),
            "cpu_limit": 64,
            "workspace": str(workspace),
            "model_runs": False,
            "cron_enabled": False,
        }
    workspace.mkdir(parents=True, exist_ok=False)
    for directory, permit in permits:
        directory.mkdir()
        atomic_json(directory / "live-plan.json", permit)
    files = [
        root / "bin/run_aligned_daily_stage.py",
        root / "bin/update_nwm_forcing.py",
        *list((root / "src/hydro_ops/forcing").glob("*.py")),
        root / "config/nrt_gfs.toml",
        root / "config/prism_revision_policy.toml",
        *[directory / "live-plan.json" for directory, _ in permits],
    ]
    plan["pinned_files"] = {
        str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest() for p in files
    }
    atomic_json(workspace / "plan.json", plan)
    import shlex

    command = [
        "sbatch",
        "--parsable",
        "--partition=shared-128",
        "--qos=shared-128",
        "--account=cnt108",
        "--nodes=1",
        "--ntasks=1",
        "--cpus-per-task=1",
        "--mem-per-cpu=2G",
        "--time=40:00:00",
        f"--job-name=nwm-cycle-daily-aligned-{start:%Y%m%d}-{end:%Y%m%d}",
        f"--output={workspace}/controller-%j.out",
        "--wrap",
        "source bin/project_environment.sh; exec "
        + shlex.join(
            [
                python,
                "bin/run_forcing_campaign.py",
                "--plan",
                str(workspace / "plan.json"),
                "--state",
                str(workspace / "state.json"),
            ]
        ),
    ]
    job = (
        subprocess.check_output(
            command,
            cwd=root,
            text=True,
            env={k: v for k, v in os.environ.items() if not k.startswith("SBATCH_")},
        )
        .strip()
        .split(";")[0]
    )
    report = {
        "status": "submitted",
        "controller_job_id": job,
        "start": str(start),
        "end": str(end),
        "workspace": str(workspace),
        "cron_enabled": False,
        "model_runs": False,
    }
    atomic_json(workspace / "submission.json", report)
    return report
