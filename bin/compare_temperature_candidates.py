"""Score one thermal candidate on identical frozen, sampled baseline inputs."""
import argparse
import hashlib
import json
import os
import time
from pathlib import Path

import numpy as np

from hydro_ops.forcing.temperature_candidates import (
    FAST_METHODS,
    METHODS,
    RANGE_METHODS,
    SOFT_METHODS,
    correct_temperature,
)


def stats(a):
    a = np.asarray(a)
    return {"mean": float(a.mean()), "p99": float(np.percentile(a, 99)), "max": float(a.max())}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--inputs", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--method", choices=METHODS + SOFT_METHODS + RANGE_METHODS + FAST_METHODS, required=True)
    args = p.parse_args()
    root = Path(os.environ["HYDRO_OPS_PROJECT_ROOT"])
    if not args.output.resolve().is_relative_to(root / "forcing/work"):
        p.error("Candidate outputs must be under forcing/work")
    args.output.mkdir(exist_ok=False, parents=True)
    with args.inputs.open("rb") as f:
        checksum = hashlib.file_digest(f, "sha256").hexdigest()
    with np.load(args.inputs) as ds:
        b, low, high = ds["baseline"], ds["minimum"], ds["maximum"]
        days, basins, weights = ds["days"], ds["basins"], ds["basin_weights"]
        halo = int(ds["halo_days"])
    assert halo >= 2 and np.isfinite(b).all()
    tick = time.perf_counter()
    out, diagnostics = correct_temperature(b, low, high, args.method)
    algorithm_seconds = time.perf_counter()-tick
    core = slice(halo, len(b)-halo)
    selected = out[core]
    minimum_error = selected.min(axis=1)-low[core]
    maximum_error = selected.max(axis=1)-high[core]
    assert np.isfinite(out).all()
    # Include each scored day's boundary at 13Z; do not score halo extrapolation.
    delta = np.diff(out.reshape(-1, b.shape[-1]), axis=0)
    native_delta = np.diff(b.reshape(-1, b.shape[-1]), axis=0)
    added = delta-native_delta
    valid_hours = slice(halo*24-1, (len(b)-halo)*24-1)
    boundary = np.arange(halo, len(b)-halo)*24-1
    front = abs(native_delta[valid_hours]) >= 2
    reversals = ((delta[valid_hours]*native_delta[valid_hours]) < 0) & front
    report = {"status": "completed_comparison_only", "scientific_acceptance": False,
        "production_modified": False, "method": args.method, "inputs_sha256": checksum,
        "inputs": str(args.inputs), "first_day": str(days[halo]), "last_day": str(days[-halo-1]),
        "cells": b.shape[-1], "days": len(b)-2*halo, "algorithm_seconds": algorithm_seconds,
        "minimum_abs_error_K": stats(abs(minimum_error)),
        "maximum_abs_error_K": stats(abs(maximum_error)),
        "minimum_undershoot_K": stats(np.maximum(-minimum_error, 0)),
        "maximum_overshoot_K": stats(np.maximum(maximum_error, 0)),
        "cell_days_either_extreme_error_over_0_1K_fraction": float(np.mean(
            (abs(minimum_error) > .1) | (abs(maximum_error) > .1))),
        "added_hourly_change_abs_K": stats(abs(added[valid_hours])),
        "boundary_added_change_abs_K": stats(abs(added[boundary])),
        "hourly_change_abs_K": stats(abs(delta[valid_hours])),
        "baseline_front_samples": int(front.sum()),
        "baseline_front_direction_reversed_fraction": float(reversals.sum()/front.sum()) if front.any() else None,
        "mean_temperature_change_K": float(np.mean(selected-b[core])),
        "safeguards": diagnostics,
        "scope": "Sampled CNRFC NLDAS-only thermal curves; not full-grid or coupled/model acceptance"}
    means = np.einsum("dhc,bc->dhb", out, weights)
    baseline_means = np.einsum("dhc,bc->dhb", b, weights)
    np.savez_compressed(args.output / "basin-curves.npz", corrected=means, baseline=baseline_means,
                        days=days, basins=basins, halo_days=halo,
                        minimum=np.einsum("dc,bc->db", low, weights),
                        maximum=np.einsum("dc,bc->db", high, weights))
    with args.inputs.open("rb") as f:
        assert hashlib.file_digest(f, "sha256").hexdigest() == checksum
    (args.output / "report.json").write_text(json.dumps(report, indent=2)+"\n")
    print(json.dumps(report), flush=True)


if __name__ == "__main__":
    main()
