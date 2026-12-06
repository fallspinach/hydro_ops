#!/usr/bin/env python3
"""Read-only cell-level window sensitivity and rain-total reuse experiment.

NLDAS-only timing is a diagnostic, NOT the proposed multi-source archive policy.
No production data, receipts, or schedules are changed.
"""
import argparse
import json
import time
from pathlib import Path

import numpy as np
import pandas as pd
from netCDF4 import Dataset, num2date
from scipy.sparse import load_npz
from scipy.spatial import cKDTree


def values(variable, key):
    return np.ma.asarray(variable[key], dtype="f8").filled(np.nan)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--basins", nargs="+", default=["WWBC1", "GYRC1"])
    parser.add_argument("--month", help="Audit every day in YYYY-MM instead of --dates")
    parser.add_argument("--dates", nargs="+", default=[
        "1981-12-29", "1989-09-29", "1991-10-26", "2003-01-15",
        "2003-07-15", "2015-04-01", "2021-10-25", "2025-05-15", "2026-04-12"])
    args = parser.parse_args()
    if args.month:
        start = pd.Timestamp(args.month + "-01")
        args.dates = [str(d.date()) for d in pd.date_range(start, start + pd.offsets.MonthEnd(0))]
    root = Path.cwd()
    if not args.output.resolve().is_relative_to(root / "forcing/work"):
        parser.error("Output must be isolated under forcing/work")
    args.output.mkdir(parents=True, exist_ok=False)
    cache = root / "timeseries/static/cnrfc/forecast_basins/weights"
    metadata = json.loads((cache / "manifest.json").read_text())
    weights = load_npz(cache / "forcing.npz")
    grid = np.load(cache / "grid.npz")
    lat, lon = grid["lat"], grid["lon"]
    reports, series = [], []
    started = time.monotonic()
    for basin in args.basins:
        w = weights.getrow(metadata["basins"].index(basin))
        y, x = np.unravel_index(w.indices, lat.shape)
        ys, xs = slice(y.min(), y.max()+1), slice(x.min(), x.max()+1)
        for label in args.dates:
            tick = time.monotonic()
            day = pd.Timestamp(label)
            fields = {"RAINRATE": [], "T2D": [], "Rainf": [], "Tair": []}
            for d in (day-pd.Timedelta(days=1), day):
                archive = root / "forcing/outputs/cnrfc/retro/hourly" / d.strftime(
                    "%Y/%m/%Y%m%d.LDASIN_DOMAIN1")
                native = root / "forcing/inputs/nasa/nldas2/fora0125_hourly_v2.0" / d.strftime(
                    "%Y/NLDAS_FORA0125_H.A%Y%m%d.020.nc")
                for path, names in ((archive, ("RAINRATE", "T2D")),
                                    (native, ("Rainf", "Tair"))):
                    with Dataset(path) as ds:
                        stamps = pd.DatetimeIndex(num2date(ds["time"][:], ds["time"].units,
                                                         only_use_cftime_datetimes=False))
                        assert stamps.equals(pd.date_range(d, periods=24, freq="h")), path
                        if path == native:
                            gx, gy = np.meshgrid(ds["lon"][:], ds["lat"][:])
                            _, donor = cKDTree(np.c_[gx.ravel(), gy.ravel()]).query(
                                np.c_[lon.ravel()[w.indices], lat.ravel()[w.indices]])
                            assert ds["Rainf"].units == "kg m-2"
                        for name in names:
                            a = (values(ds[name], (slice(None), ys, xs))[:, y-y.min(), x-x.min()]
                                 if path == archive else values(ds[name], slice(None)).reshape(24, -1)[:, donor])
                            fields[name].append(a)
            fields = {k: np.concatenate(v) for k, v in fields.items()}
            rain = fields["RAINRATE"] * 3600
            old, correct = slice(12, 36), slice(13, 37)
            # Retain accepted per-cell spatial totals; change timing only.
            target = rain[old].sum(axis=0)
            native = fields["Rainf"][correct]
            total = native.sum(axis=0)
            valid = np.isfinite(native).all(axis=0) & (native >= 0).all(axis=0)
            supported = valid & (total >= .1)
            candidate = np.full_like(native, np.nan)
            candidate[:, supported] = native[:, supported] / total[supported] * target[supported]
            candidate[:, valid & ~supported] = target[valid & ~supported] / 24
            finite = np.isfinite(candidate).all(axis=0) & np.isfinite(target)
            residual = np.max(abs(candidate[:, finite].sum(axis=0)-target[finite]))
            mean = lambda a, weights=w.data: float(np.sum(a*weights) / weights.sum())
            report = {"basin": basin, "day": label, "cells": len(w.indices),
                      "reused_target_mm": mean(target), "old_noon_mm": mean(rain[36]),
                      "candidate_noon_mm": mean(candidate[-1]),
                      "preserved_total_max_error_mm": float(residual),
                      "uniform_timing_area_fraction": float(w.data[valid & ~supported].sum()/w.data.sum()),
                      "elapsed_seconds": time.monotonic()-tick}
            for name in ("T2D", "Tair"):
                t = fields[name]
                for reduction, op in (("min", np.min), ("max", np.max)):
                    delta = op(t[correct], axis=0)-op(t[old], axis=0)
                    report[f"{name}_{reduction}_shift_mean_K"] = mean(delta)
                    report[f"{name}_{reduction}_shift_max_abs_K"] = float(np.nanmax(abs(delta)))
                report[f"{name}_noon_jump_K"] = mean(t[36]-t[35])
                report[f"{name}_native_new_min_at_noon_fraction"] = float(
                    w.data[np.argmin(t[correct], axis=0) == 23].sum()/w.data.sum())
            reports.append(report)
            for i, stamp in enumerate(pd.date_range(day-pd.Timedelta(hours=11), periods=24, freq="h")):
                series.append({"basin": basin, "day": label, "time": str(stamp),
                               "old_mm": mean(rain[13+i]), "candidate_mm": mean(candidate[i]),
                               "native_mm": mean(native[i])})
            print(json.dumps(report), flush=True)
            (args.output / "report.json").write_text(json.dumps({
                "status": "running", "production_modified": False, "windows": reports}, indent=2))
    pd.DataFrame(reports).to_csv(args.output / "windows.csv", index=False)
    pd.DataFrame(series).to_csv(args.output / "profiles.csv", index=False)
    (args.output / "report.json").write_text(json.dumps({
        "status": "completed", "production_modified": False,
        "candidate_scope": "NLDAS-only diagnostic, not multi-source production acceptance",
        "elapsed_seconds": time.monotonic()-started, "windows": reports}, indent=2))


if __name__ == "__main__":
    main()
