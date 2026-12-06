"""Scratch-only full calendar writer benchmark; never publish diagnostic rain."""
import argparse
import json
import os
import shutil
import sys
import time
from datetime import date, timedelta
from pathlib import Path

import numpy as np
from benchmark_prism_window_retiming import main as window_benchmark
from netCDF4 import Dataset, num2date

from hydro_ops.forcing.rain_repair_writer import fingerprint, verify_unchanged


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--day", type=date.fromisoformat, default=date(1991, 10, 26))
    day = parser.parse_args().day
    root = Path(os.environ["HYDRO_OPS_PROJECT_ROOT"])
    job = os.environ["SLURM_JOB_ID"]
    started = time.monotonic()
    windows = []
    reports = []
    for i in range(2):
        sys.argv = [sys.argv[0], "--day", str(day+timedelta(days=i)),
                    "--audit-current-prism", "--work-suffix", str(i)]
        path, report = window_benchmark()
        windows.append(path)
        reports.append(report)
    original = root / "forcing/outputs/conus/retro/hourly" / day.strftime("%Y/%m/%Y%m%d.LDASIN_DOMAIN1")
    pin = fingerprint(original)
    candidate = windows[0].parent / "calendar-diagnostic.LDASIN_DOMAIN1"
    phases = {}
    tick = time.monotonic()
    shutil.copy2(original, candidate)
    phases["copy_calendar_original"] = time.monotonic()-tick
    tick = time.monotonic()
    with Dataset(candidate, "r+") as out:
        for half, window in enumerate(windows):
            with Dataset(window) as src:
                hours = range(13) if half == 0 else range(13, 24)
                for hour in hours:
                    index = hour+11 if half == 0 else hour-13
                    assert num2date(out["time"][hour], out["time"].units) == num2date(
                        src["time"][index], src["time"].units)
                    out["RAINRATE"][hour] = src["RAINRATE"][index]
        out.prism_reconciliation_accepted = "false"
        out.diagnostic_only = "NLDAS-only timing prototype; DO NOT PUBLISH"
    phases["replace_precipitation"] = time.monotonic()-tick
    tick = time.monotonic()
    with Dataset(candidate) as out:
        for half, window in enumerate(windows):
            with Dataset(window) as src:
                for hour in (range(13) if half == 0 else range(13, 24)):
                    index = hour+11 if half == 0 else hour-13
                    a, b = out["RAINRATE"][hour], src["RAINRATE"][index]
                    np.testing.assert_array_equal(np.ma.getmaskarray(a), np.ma.getmaskarray(b))
                    np.testing.assert_array_equal(a.compressed(), b.compressed())
    phases["rain_readback"] = time.monotonic()-tick
    tick = time.monotonic()
    count = verify_unchanged(original, candidate)
    phases["unchanged_compressed_fields_audit"] = time.monotonic()-tick
    assert fingerprint(original) == pin
    report = {"status": "completed_benchmark_only", "production_modified": False,
              "scientific_acceptance": False, "windows": reports, "calendar_phases": phases,
              "unchanged_chunks_verified": count, "calendar_bytes": candidate.stat().st_size,
              "elapsed_seconds": time.monotonic()-started,
              "excluded_costs": ["permanent publication", "subdomains", "summaries", "multi-source timing"]}
    output = root / "forcing/work" / f"prism-retiming-calendar-{job}"
    output.mkdir(exist_ok=False)
    (output / "report.json").write_text(json.dumps(report, indent=2))
    print(json.dumps(report), flush=True)


if __name__ == "__main__":
    main()
