"""Collect matched thermal comparisons and plot basin curves; no publication."""
import argparse
import json
from pathlib import Path

import matplotlib
import numpy as np
import pandas as pd

matplotlib.use("Agg")
import matplotlib.pyplot as plt

from hydro_ops.forcing.temperature_candidates import (
    FAST_METHODS,
    METHODS,
    RANGE_METHODS,
    SOFT_METHODS,
)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--campaign", type=Path, required=True)
    p.add_argument("--include-soft", action="store_true")
    p.add_argument("--inputs-dir", type=Path)
    p.add_argument("--include-range", action="store_true")
    p.add_argument("--methods", nargs="+", choices=METHODS + SOFT_METHODS + RANGE_METHODS + FAST_METHODS)
    args = p.parse_args()
    methods = METHODS + SOFT_METHODS if args.include_soft else METHODS
    if args.include_range:
        methods += RANGE_METHODS
    if args.methods:
        methods = tuple(args.methods)
    rows = []
    for month in sorted((args.inputs_dir or args.campaign / "inputs").glob("*.npz")):
        reports = []
        for method in methods:
            folder = args.campaign / "results" / month.stem / method
            r = json.loads((folder / "report.json").read_text())
            assert r["status"] == "completed_comparison_only"
            reports.append(r)
            rows.append({"month": month.stem, "method": method,
                "tmin_mae_K": r["minimum_abs_error_K"]["mean"],
                "tmax_mae_K": r["maximum_abs_error_K"]["mean"],
                "tmin_max_error_K": r["minimum_abs_error_K"]["max"],
                "tmax_max_error_K": r["maximum_abs_error_K"]["max"],
                "tmin_undershoot_max_K": r.get("minimum_undershoot_K", {}).get("max"),
                "tmax_overshoot_max_K": r.get("maximum_overshoot_K", {}).get("max"),
                "optimizer_unsuccessful_cells": r["safeguards"].get("optimizer_unsuccessful_cells", 0),
                "regularized_hour_fraction": r["safeguards"].get("regularized_hour_fraction", 0),
                "extreme_error_gt_0_1K_fraction": r["cell_days_either_extreme_error_over_0_1K_fraction"],
                "added_change_p99_K": r["added_hourly_change_abs_K"]["p99"],
                "added_change_max_K": r["added_hourly_change_abs_K"]["max"],
                "boundary_added_change_p99_K": r["boundary_added_change_abs_K"]["p99"],
                "boundary_added_change_mean_K": r["boundary_added_change_abs_K"]["mean"],
                "boundary_added_change_max_K": r["boundary_added_change_abs_K"]["max"],
                "actual_hourly_change_max_K": r["hourly_change_abs_K"]["max"],
                "front_reversal_fraction": r["baseline_front_direction_reversed_fraction"],
                "algorithm_seconds": r["algorithm_seconds"]})
        assert len({r["inputs_sha256"] for r in reports}) == 1
    table = pd.DataFrame(rows)
    table.to_csv(args.campaign / "comparison.csv", index=False)
    for month, start, end in (("2003-01", "2003-01-29", "2003-02-01"),
                              ("2003-07", "2003-07-13", "2003-07-17"),
                              ("1991-10", "1991-10-24", "1991-10-28")):
        fig, ax = plt.subplots(figsize=(12, 5))
        for i, method in enumerate(methods):
            path = args.campaign / "results" / month / method / "basin-curves.npz"
            with np.load(path) as ds:
                basin = list(ds["basins"]).index("WWBC1")
                times = pd.date_range(pd.Timestamp(str(ds["days"][0]))-pd.Timedelta(hours=11),
                                      periods=len(ds["days"])*24, freq="h")
                selected = (times >= pd.Timestamp(start)) & (times < pd.Timestamp(end))
                if i == 0:
                    ax.plot(times[selected], ds["baseline"].reshape(-1, len(ds["basins"]))[selected, basin]-273.15,
                            label="Unconstrained baseline", color="0.55", lw=1)
                ax.plot(times[selected], ds["corrected"].reshape(-1, len(ds["basins"]))[selected, basin]-273.15,
                        label=method, lw=1.4)
        ax.set(title=f"WWBC1 thermal candidates — {month}", ylabel="Basin mean temperature (°C)", xlabel="UTC")
        ax.legend(ncol=2)
        ax.grid(alpha=.2)
        fig.autofmt_xdate()
        fig.tight_layout()
        fig.savefig(args.campaign / f"wwbc1-{month}.png", dpi=140)
        plt.close(fig)
    (args.campaign / "comparison.json").write_text(json.dumps({
        "status": "completed_comparison_only", "production_modified": False,
        "scientific_acceptance": False, "rows": rows,
        "note": "No winner automatically selected. Examine extrema departures as well as all-hour added changes; boundary smoothing can move artifacts."}, indent=2))
    print(table.to_string(index=False), flush=True)


if __name__ == "__main__":
    main()
