"""Accepted aligned daily stages, scheduled by the shared campaign controller."""

import argparse
import fcntl
import json
import os
import subprocess
import sys
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

from hydro_ops.forcing.aligned_daily_plan import monthly_targets, summary_end
from hydro_ops.forcing.aligned_nrt import snapshot
from hydro_ops.forcing.nrt_aligned_cycle import native_baseline_latest, targets
from hydro_ops.forcing.nrt_cycle import RecentNrt, baseline_plan, day_path, read_json, run_cycle
from hydro_ops.forcing.repair_transaction import atomic_json
from hydro_ops.forcing.temporal_summary import next_month, summary_path

ROOT = WORK = LIVE = START = END = None


def scratch():
    p = Path(f"/scratch/{os.environ['SLURM_JOB_USER']}/job_{os.environ['SLURM_JOB_ID']}")
    p.mkdir(parents=True, exist_ok=True)
    return p


def invoke(*args):
    subprocess.run([sys.executable, *map(str, args)], cwd=ROOT, check=True)


def gate(name):
    r = read_json(WORK / f"{name}.json")
    if r.get("status") != "passed":
        raise ValueError(f"{name} prerequisite not accepted")
    return r


def execute(mode):
    report = {
        "status": "running",
        "stage": mode,
        "job_id": os.environ["SLURM_JOB_ID"],
        "cron_enabled": False,
    }
    try:
        if mode == "sources":
            from hydro_ops.config import load_settings
            from hydro_ops.download.nldas2 import Nldas2Downloader
            from hydro_ops.forcing.recent_observations import refresh_recent_observations

            e = RecentNrt(ROOT, scratch(), datetime.now(UTC))
            report["observations"] = []
            # Current precipitation acquisition: unavailable optional products retain
            # their explicit degraded status; required coverage is checked below.
            for i in range((END - START).days + 1):
                d = START + timedelta(days=i)
                report["observations"].append(
                    {"day": str(d), "refresh": refresh_recent_observations(ROOT, d, 23)}
                )
            import requests

            from hydro_ops.download.prism import PrismDownloader

            try:
                PrismDownloader(load_settings()).download_range(
                    START - timedelta(days=2),
                    min(END + timedelta(days=3), datetime.now(UTC).date() - timedelta(days=1)),
                    ("ppt", "tmin", "tmax"),
                )
                report["prism_acquisition"] = "passed"
            except requests.RequestException as error:
                report["prism_acquisition"] = {
                    "status": "degraded",
                    "error_type": type(error).__name__,
                }
            from hydro_ops.forcing.prism_maturity import pin_nrt_day

            queue = ROOT / "forcing/status/prism-revisions"
            queue.mkdir(parents=True, exist_ok=True)
            with (queue / "queue.lock").open("a") as selection_lock:
                fcntl.flock(selection_lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                for i in range(-2, (END - START).days + 4):
                    pin_nrt_day(ROOT, START + timedelta(days=i), datetime.now(UTC).date())
            records = []
            paths = []
            report["as_of"] = datetime.now(UTC).isoformat()
            e.as_of = datetime.fromisoformat(report["as_of"])
            prism = {
                str(START + timedelta(days=i)): targets(e, START + timedelta(days=i))
                for i in range((END - START).days + 1)
            }
            from hydro_ops.download.gfs import GfsDownloader
            from hydro_ops.download.hrrr import HrrrDownloader
            from hydro_ops.forcing.nrt_cycle import utc_hours

            nldas = Nldas2Downloader(load_settings())
            for i in range((END - START).days + 1):
                d = START + timedelta(days=i)
                try:
                    nldas.download_day(d, aggregate_complete=True, allow_unpublished=True)
                except requests.RequestException as error:
                    report.setdefault("nldas_acquisition_errors", []).append(
                        {"day": str(d), "error_type": type(error).__name__}
                    )
                try:
                    selections, record = baseline_plan(d, e.layout, e.config, latest=True)
                except (FileNotFoundError, ValueError):
                    hrrr = HrrrDownloader(load_settings())
                    for hour in range(-5, 24):
                        hrrr.download_hour(utc_hours(d)[0] + timedelta(hours=hour))
                    selections, record = baseline_plan(d, e.layout, e.config, latest=True)
                for selection in selections:
                    if selection.product == "hrrr":
                        bundle = GfsDownloader(e.cache, e.work).hour(
                            selection.valid_time, as_of=e.as_of
                        )
                        cycle = datetime.fromisoformat(bundle.attrs["cycle"])
                        lead = int(bundle.attrs["lead"])
                        paths.append(e.cache / f"{cycle:%Y%m%d%H}/f{lead:03}.nc")
                        if any(b - a > 1 for a, b in json.loads(bundle.attrs["windows"]).values()):
                            paths.append(e.cache / f"{cycle:%Y%m%d%H}/f{lead - 1:03}.nc")
                records.append(record)
                paths.extend(Path(row["path"]) for row in record["files"])
                if prism[str(d)]:
                    for offset in range(-3, 4):
                        context = d + timedelta(days=offset)
                        if context >= e.as_of.date():
                            continue
                        nldas.download_day(context, aggregate_complete=True, allow_unpublished=True)
                        try:
                            _, record = baseline_plan(context, e.layout, e.config)
                        except FileNotFoundError:
                            continue
                        except ValueError as error:
                            if not str(error).startswith(
                                "Missing precipitation candidates at required hours:"
                            ):
                                raise
                            continue  # execution uses the approved native fallback
                        paths.extend(Path(row["path"]) for row in record["files"])
            # Re-resolve selections after acquisition; do not change them mid-build.
            prism = {
                str(START + timedelta(days=i)): targets(e, START + timedelta(days=i))
                for i in range((END - START).days + 1)
            }
            records = []
            for i in range((END - START).days + 1):
                _, record = baseline_plan(
                    START + timedelta(days=i),
                    e.layout,
                    e.config,
                    latest=native_baseline_latest(e, START + timedelta(days=i)),
                )
                records.append(record)
                paths.extend(Path(row["path"]) for row in record["files"])
            paths.extend(p for group in prism.values() for p in group)
            paths.extend(Path(row["path"]) for row in e.assets)
            # Pin the upstream model handoff and accepted numerical test evidence.
            previous = day_path(e.output, START - timedelta(days=1))
            sys.path.insert(0, str(ROOT / "bin"))
            from backfill_forcing_summaries import audited

            audited(previous, "nrt")
            from netCDF4 import Dataset, num2date

            with Dataset(previous) as ds:
                times = num2date(ds["time"][:], ds["time"].units, only_use_cftime_datetimes=False)
                if [(t.date(), t.hour) for t in times] != [
                    (START - timedelta(days=1), h) for h in range(24)
                ]:
                    raise ValueError("Incomplete model handoff day")
            paths.extend([previous, Path(str(previous) + ".nrt-receipt.json")])
            final_daily = summary_end(ROOT, END)
            months = monthly_targets(START, final_daily + timedelta(days=1))
            if final_daily == END:
                boundary = day_path(LIVE / "hourly", END + timedelta(days=1))
                paths.extend([boundary, Path(str(boundary) + ".nrt-receipt.json")])
            for month in months:
                day = month
                while day < START - timedelta(days=1):
                    daily_path = summary_path(LIVE / "daily", day)
                    with Dataset(daily_path) as ds:
                        if (
                            getattr(ds, "aggregation_algorithm", "") != "utc_endpoint_summary_v2"
                            or getattr(ds, "aggregation_sample_count", 0) != 24
                        ):
                            raise ValueError(f"Incomplete monthly prerequisite: {day}")
                    paths.append(daily_path)
                    day += timedelta(days=1)
            report.update(
                sources=records,
                prism_counts={k: len(v) for k, v in prism.items()},
                pins=snapshot(paths),
                summary_days=[
                    str(START + timedelta(days=i - 1))
                    for i in range((final_daily - START).days + 2)
                ],
                monthly_targets=[str(d) for d in months],
                deferred={
                    "daily": [str(END)] if final_daily < END else [],
                    "monthly": [END.strftime("%Y-%m")] if END.replace(day=1) not in months else [],
                },
                accepted_limitations="Unselected/missed PRISM release uses native sources; no private target substitution",
            )
        elif mode == "publish":
            pre = gate("sources")
            if snapshot(pre["pins"]) != pre["pins"]:
                raise ValueError("Source snapshot changed after preflight")
            os.environ["HYDRO_OPS_ALIGNED_LIVE_PLAN"] = str(WORK / "live-plan.json")
            r = run_cycle(
                ROOT,
                scratch(),
                START,
                END,
                datetime.fromisoformat(pre["as_of"]),
                pipeline="aligned_v1",
            )
            if r["status"] != "passed":
                raise ValueError(r["errors"])
            files = [
                day_path(LIVE / "hourly", START + timedelta(days=i))
                for i in range((END - START).days + 1)
            ]
            pins = snapshot([*files, *[Path(str(p) + ".nrt-receipt.json") for p in files]])
            repeat = run_cycle(
                ROOT,
                scratch(),
                START,
                END,
                datetime.fromisoformat(pre["as_of"]),
                pipeline="aligned_v1",
            )
            if repeat["status"] != "passed" or any(
                x["status"] != "unchanged" for x in repeat["days"]
            ):
                raise ValueError("Live unchanged repeat was not unchanged")
            if snapshot(pins) != pins or snapshot(pre["pins"]) != pre["pins"]:
                raise ValueError("Inputs or accepted repeated outputs changed")
            report.update(cycle=r, repeat=repeat, pins=pins)
        elif mode == "downstream":
            accepted = gate("publish")
            pre = gate("sources")
            daily_dates = [date.fromisoformat(d) for d in pre["summary_days"]]
            months = [date.fromisoformat(d) for d in pre["monthly_targets"]]
            boundary = day_path(LIVE / "hourly", daily_dates[-1] + timedelta(days=1))
            boundary_pins = snapshot([boundary, Path(str(boundary) + ".nrt-receipt.json")])
            for path, value in boundary_pins.items():
                if path in pre["pins"] and pre["pins"][path] != value:
                    raise ValueError("Daily boundary changed since preflight")
            if snapshot(accepted["pins"]) != accepted["pins"]:
                raise ValueError("Published inputs changed")
            args = [
                "bin/backfill_forcing_summaries.py",
                "--stream",
                "nrt",
                "--input-root",
                LIVE / "hourly",
                "--output-root",
                LIVE,
                "--start",
                START - timedelta(days=1),
                "--end",
                daily_dates[-1],
                "--complete-months-only",
                "--workers",
                "2",
            ]
            invoke(*args)
            daily = [summary_path(LIVE / "daily", d) for d in daily_dates]
            before = snapshot(daily)
            invoke(*args)
            if snapshot(daily) != before:
                raise ValueError("Daily unchanged repeat rewrote data")
            sys.path.insert(0, str(ROOT / "bin"))
            from backfill_cnrfc_forcing import digest, identity, process

            monthly = []
            if months:
                from hydro_ops.forcing.model_interval import load_forcing_reducers
                from hydro_ops.forcing.temporal_summary import summarize

                reducers, names, units = load_forcing_reducers(
                    ROOT / "config/forcing_daily_reducers.toml"
                )
                for month in months:
                    output = summary_path(LIVE / "monthly", month, monthly=True)
                    from backfill_forcing_summaries import publication_locks

                    with publication_locks(LIVE, month, next_month(month) - timedelta(days=1)):
                        summarize(
                            LIVE / "daily",
                            output,
                            month,
                            next_month(month),
                            reducers,
                            names,
                            units,
                            from_daily=True,
                            domain="conus",
                            stream="nrt",
                            skip_existing=True,
                            replace_stale=True,
                        )
                    monthly.append(output)
            files = (
                [
                    day_path(LIVE / "hourly", START + timedelta(days=i))
                    for i in range((END - START).days + 1)
                ]
                + daily
                + monthly
            )
            report["subsets"] = []
            for source in files:
                for domain in ("cnrfc", "ucrb", "b120", "yampa"):
                    mask = ROOT / f"nwm/static/domains/{domain}/parameters/domain_masks.nc"
                    destination = ROOT / f"forcing/outputs/{domain}/nrt" / source.relative_to(LIVE)
                    task = (source, destination, mask, digest(mask), scratch(), identity(source))
                    result = process(task)
                    if result["status"] not in ("published", "skipped"):
                        raise ValueError(result)
                    before = identity(destination)
                    if process(task)["status"] != "skipped" or identity(destination) != before:
                        raise ValueError("Subset repeat rewrote accepted data")
                    receipt = read_json(Path(str(destination) + ".subset.json"))
                    if (
                        receipt.get("status") != "passed"
                        or not receipt.get("retained_values_exact_match")
                        or receipt.get("missing_active_values") != 0
                    ):
                        raise ValueError("Subset acceptance failed")
                    report["subsets"].append(
                        {"domain": domain, "source": str(source), "output": str(destination)}
                    )
            if (
                snapshot(accepted["pins"]) != accepted["pins"]
                or snapshot(boundary_pins) != boundary_pins
            ):
                raise ValueError("Hourly inputs changed")
            report.update(
                summary_repeat_unchanged=True,
                boundary_pins=boundary_pins,
                pins=snapshot([*daily, *monthly, *[Path(r["output"]) for r in report["subsets"]]]),
            )
        elif mode == "review":
            pre, pub, down = [gate(x) for x in ("sources", "publish", "downstream")]
            if snapshot(pub["pins"]) != pub["pins"] or snapshot(down["pins"]) != down["pins"]:
                raise ValueError("Acceptance identities stale")
            if snapshot(down["boundary_pins"]) != down["boundary_pins"]:
                raise ValueError("Daily boundary acceptance changed")
            expected = 4 * (
                (END - START).days + 1 + len(pre["summary_days"]) + len(pre["monthly_targets"])
            )
            if len(down["subsets"]) != expected:
                raise ValueError("Expected all four domains at both resolutions")
            report.update(
                scope="bounded live source refresh, canonical runner, summaries and subsets",
                hourly_through=f"{END}T23:00:00Z",
                daily_through=pre["summary_days"][-1],
                deferred=pre["deferred"],
                prism_counts=pre["prism_counts"],
                monthly_completed=pre["monthly_targets"],
                next_gate="Review coordinator catch-up acceptance before unattended cron activation",
                model_runs_started=False,
            )
        else:
            raise ValueError(mode)
        report["status"] = "passed"
    except BaseException as exc:
        report.update(status="failed", error=str(exc))
        raise
    finally:
        atomic_json(WORK / f"{mode}.json", report)


def main():
    global ROOT, WORK, LIVE, START, END
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, required=True)
    parser.add_argument(
        "--stage", choices=("sources", "publish", "downstream", "review"), required=True
    )
    args = parser.parse_args()
    ROOT = Path(os.environ["HYDRO_OPS_PROJECT_ROOT"]).resolve()
    WORK = args.workspace.resolve()
    WORK.relative_to(ROOT / "forcing/work")
    permit = read_json(WORK / "live-plan.json")
    START, END = date.fromisoformat(permit["start"]), date.fromisoformat(permit["end"])
    LIVE = ROOT / "forcing/outputs/conus/nrt"
    with (WORK / "writer.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if args.stage != "publish":
            with (ROOT / "forcing/status/nrt-gfs/cycle.lock").open("a") as shared:
                fcntl.flock(shared, fcntl.LOCK_EX | fcntl.LOCK_NB)
                execute(args.stage)
        else:
            execute(args.stage)


if __name__ == "__main__":
    main()
