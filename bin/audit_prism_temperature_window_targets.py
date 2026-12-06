"""Compare sampled published extrema to exact production-weight PRISM targets.

Read-only, using CDO's stored bilinear weights and the production DEM/lapse rate.
Includes neighboring target labels to detect date shifts, not just endpoint sensitivity.
"""
import argparse
import json
import os
from pathlib import Path

import numpy as np
import pandas as pd
from netCDF4 import Dataset
from scipy.sparse import coo_matrix, load_npz

from hydro_ops.forcing.physics import adjust_temperature_range, temperature_at_elevation


def field(ds, name, key=slice(None)):
    return np.ma.asarray(ds[name][key], dtype="f8").filled(np.nan)


def subset_operator(path, global_index):
    with Dataset(path) as ds:
        dst = np.asarray(ds["dst_address"][:], dtype="i8")-1
        selected = np.isin(dst, global_index)
        src = np.asarray(ds["src_address"][:], dtype="i8")[selected]-1
        factors = np.asarray(ds["remap_matrix"][:, 0])[selected]
        source_size = int(np.prod(ds["src_grid_dims"][:]))
        lookup = {int(g): i for i, g in enumerate(global_index)}
        target_rows = np.array([lookup[int(g)] for g in dst[selected]])
    result = coo_matrix((factors, (target_rows, src)),
                        shape=(len(global_index), source_size)).tocsr()
    np.testing.assert_allclose(np.asarray(result.sum(axis=1)).ravel(), 1, atol=1e-6)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--month", help="Audit all days in YYYY-MM instead of selected events")
    parser.add_argument("--replay-baseline", action="store_true",
                        help="Rebuild sampled NLDAS-only T2D and compare left/right adjustments")
    parser.add_argument("--export-comparison-inputs", action="store_true")
    parser.add_argument("--comparison-root", type=Path)
    args = parser.parse_args()
    if args.export_comparison_inputs and (not args.month or not args.replay_baseline):
        parser.error("Export requires --month and --replay-baseline")
    root = Path(os.environ["HYDRO_OPS_PROJECT_ROOT"])
    output = root / "forcing/work" / f"prism-temperature-window-targets-{os.environ['SLURM_JOB_ID']}"
    output.mkdir(exist_ok=False)
    cache = root / "timeseries/static/cnrfc/forecast_basins/weights"
    meta = json.loads((cache / "manifest.json").read_text())
    grid = np.load(cache / "grid.npz")
    all_weights = load_npz(cache / "forcing.npz")
    domain = json.loads((root / "nwm/static/domains/cnrfc/manifest.json").read_text())
    # Locate nested window without assuming the outer manifest schema.
    def find_window(value):
        if isinstance(value, dict):
            if "one_km_window" in value:
                return value["one_km_window"]
            for child in value.values():
                result = find_window(child)
                if result:
                    return result
        return None
    window = find_window(domain)
    basins = ["WWBC1", "GYRC1", "FOLC1", "TRFC1"]
    basins = [b for b in basins if b in meta["basins"]]
    rows = [all_weights.getrow(meta["basins"].index(b)) for b in basins]
    local = np.unique(np.concatenate([w.indices for w in rows]))
    y, x = np.unravel_index(local, grid["lat"].shape)
    gy, gx = y + window["south_north_start"], x + window["west_east_start"]
    with Dataset(root / "nwm/static/forcing_grid/nwm_conus_1km_elevation.nc") as ds:
        elevation = field(ds, "elevation")[gy, gx]
        nx = ds["elevation"].shape[-1]
    global_index = gy * nx + gx
    with Dataset(root / "nwm/static/forcing_grid/nwm_conus_1km_grid.nc") as ds:
        np.testing.assert_allclose(field(ds, "lat")[gy, gx], grid["lat"].ravel()[local], atol=1e-5)
    operator = subset_operator(root / "forcing/static/remapping/nwm_conus_1km/prism_bilinear.nc", global_index)
    with Dataset(root / "forcing/static/prism/prism_an_4km_elevation.nc") as ds:
        source_elevation = field(ds, "elevation").ravel()
    if args.replay_baseline:
        native_operator = subset_operator(root / "forcing/static/remapping/nwm_conus_1km/nldas2_bilinear.nc", global_index)
        with Dataset(root / "forcing/static/nldas2/NLDAS_elevation.nc4") as ds:
            native_elevation = field(ds, "NLDAS_elev").ravel()
        baseline_cache = {}

        def baseline(d):
            if d in baseline_cache:
                return baseline_cache[d]
            path = root / "forcing/inputs/nasa/nldas2/fora0125_hourly_v2.0" / d.strftime(
                "%Y/NLDAS_FORA0125_H.A%Y%m%d.020.nc")
            with Dataset(path) as ds:
                raw = field(ds, "Tair").reshape(24, -1)
                assert ds["Tair"].units == "K" and raw.shape[1] == native_operator.shape[1]
                from netCDF4 import num2date
                stamps = pd.DatetimeIndex(num2date(ds["time"][:], ds["time"].units,
                                                  only_use_cftime_datetimes=False))
                assert stamps.equals(pd.date_range(d, periods=24, freq="h"))
            reference = temperature_at_elevation(raw, native_elevation, 0.).astype("f4")
            result = temperature_at_elevation((native_operator @ reference.T).T, 0., elevation).astype("f4")
            # Only retain a few days rather than accumulating full-history fields.
            if len(baseline_cache) > 4:
                baseline_cache.pop(next(iter(baseline_cache)))
            baseline_cache[d] = result
            return result
    days = ["1981-12-29", "1989-09-29", "1991-10-26", "2003-01-15",
            "2003-07-15", "2015-04-01", "2021-10-25", "2025-05-15", "2026-04-12"]
    if args.month:
        start = pd.Timestamp(args.month + "-01")
        days = [str(d.date()) for d in pd.date_range(start, start + pd.offsets.MonthEnd(0))]
        if args.export_comparison_inputs:
            days = [str(d.date()) for d in pd.date_range(start-pd.Timedelta(days=2),
                start+pd.offsets.MonthEnd(0)+pd.Timedelta(days=2))]
    exported_baseline, exported_minimum, exported_maximum = [], [], []
    reports = []
    for label in days:
        day = pd.Timestamp(label)
        fields = []
        for d in (day-pd.Timedelta(days=1), day):
            path = root / "forcing/outputs/cnrfc/retro/hourly" / d.strftime("%Y/%m/%Y%m%d.LDASIN_DOMAIN1")
            with Dataset(path) as ds:
                # Read one bounding box; all samples verified against global coordinates above.
                a = field(ds, "T2D", (slice(None), slice(y.min(), y.max()+1), slice(x.min(), x.max()+1)))
                fields.append(a[:, y-y.min(), x-x.min()])
        t = np.concatenate(fields)
        targets = {}
        for delta in (-1, 0, 1):
            d = day+pd.Timedelta(days=delta)
            targets[delta] = []
            for name in ("tmin", "tmax"):
                path = root / "forcing/inputs/oregon_state/prism/an/4km/daily" / name / d.strftime(
                    f"%Y/%m/prism_{name}_us_25m_%Y%m%d.nc")
                with Dataset(path) as ds:
                    assert ds[name].units == "degC"
                    raw = field(ds, name).ravel()+273.15
                reference = temperature_at_elevation(raw, source_elevation, 0.0)
                targets[delta].append(temperature_at_elevation(operator @ reference, 0.0, elevation))
        replay = {}
        if args.replay_baseline:
            native = np.concatenate([baseline(day+pd.Timedelta(days=i)) for i in (-1, 0, 1)])
            if args.export_comparison_inputs:
                exported_baseline.append(native[13:37])
                exported_minimum.append(targets[0][0])
                exported_maximum.append(targets[0][1])
            for policy, first in (("left", 12), ("right", 13)):
                current = adjust_temperature_range(native[first:first+24], *targets[0])
                following = adjust_temperature_range(native[first+24:first+48], *targets[1])
                replay[policy] = (current, following)
        for basin, weights in zip(basins, rows, strict=True):
            positions = np.searchsorted(local, weights.indices)
            mean = lambda a, w=weights.data: float(np.sum(a*w)/w.sum())
            record = {"day": label, "basin": basin, "cells": len(positions)}
            for policy, subset in (("left_12_11", t[12:36]), ("right_13_12", t[13:37])):
                low, high = subset.min(axis=0), subset.max(axis=0)
                midpoint = (low+high)/2
                for delta in (-1, 0, 1):
                    target_midpoint = (targets[delta][0]+targets[delta][1])/2
                    record[f"{policy}_target_day{delta:+}_midpoint_mae_K"] = mean(
                        abs(midpoint-target_midpoint)[positions])
                for i, (name, actual) in enumerate((("min", low), ("max", high))):
                    record[f"{policy}_{name}_target_mae_K"] = mean(abs(actual-targets[0][i])[positions])
            record["noon_jump_K"] = mean((t[36]-t[35])[positions])
            if args.replay_baseline:
                left, left_next = replay["left"]
                right, right_next = replay["right"]
                record["replay_left_vs_published_mae_K"] = mean(np.mean(abs(left.temperature-t[12:36]), axis=0)[positions])
                # Both curves are newly constrained from the same unconstrained source.
                record["replay_right_minus_left_shared_hours_mae_K"] = mean(
                    np.mean(abs(right.temperature[:23]-left.temperature[1:]), axis=0)[positions])
                record["replay_left_jump_12_K"] = mean((left_next.temperature[0]-left.temperature[-1])[positions])
                record["replay_right_jump_12_K"] = mean((right.temperature[-1]-right.temperature[-2])[positions])
                record["replay_right_jump_13_K"] = mean((right_next.temperature[0]-right.temperature[-1])[positions])
                record["baseline_jump_12_K"] = mean((native[36]-native[35])[positions])
                record["baseline_jump_13_K"] = mean((native[37]-native[36])[positions])
                record["baseline_right_min_at_ending_noon_fraction"] = mean(
                    (np.argmin(native[13:37], axis=0) == 23)[positions])
                for policy, (adjusted, _) in replay.items():
                    low = adjusted.temperature.min(axis=0)
                    high = adjusted.temperature.max(axis=0)
                    record[f"replay_{policy}_midpoint_mae_K"] = mean(abs((low+high)/2-(targets[0][0]+targets[0][1])/2)[positions])
                    record[f"replay_{policy}_range_clipped_fraction"] = mean(adjusted.scale_was_clipped[positions])
            reports.append(record)
            print(json.dumps(record), flush=True)
    pd.DataFrame(reports).to_csv(output / "targets.csv", index=False)
    if args.export_comparison_inputs:
        basin_weights = np.zeros((len(rows), len(local)))
        for i, w in enumerate(rows):
            basin_weights[i, np.searchsorted(local, w.indices)] = w.data/w.data.sum()
        export = output / "comparison-inputs.npz"
        if args.comparison_root:
            if not args.comparison_root.resolve().is_relative_to(root / "forcing/work"):
                raise ValueError("Comparison exports must be isolated under forcing/work")
            args.comparison_root.mkdir(parents=True, exist_ok=True)
            export = args.comparison_root / f"{args.month}.npz"
        if export.exists():
            raise FileExistsError(export)
        np.savez_compressed(export, baseline=np.stack(exported_baseline),
            minimum=np.stack(exported_minimum), maximum=np.stack(exported_maximum),
            days=np.asarray(days), basins=np.asarray(basins), basin_weights=basin_weights,
            grid_indices=local, month=args.month, halo_days=2)
    (output / "report.json").write_text(json.dumps({"status": "completed",
        "production_modified": False, "baseline_replay": args.replay_baseline, "samples": reports,
        "interpretation": "Current PRISM targets; mismatch alone cannot distinguish historical source revisions."}, indent=2))


if __name__ == "__main__":
    main()
