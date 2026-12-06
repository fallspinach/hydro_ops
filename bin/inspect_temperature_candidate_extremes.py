"""Locate exceptional anchor departures/jumps in the matched comparison."""
import argparse
import json

import numpy as np
import pandas as pd

from hydro_ops.forcing.temperature_candidates import correct_temperature


def main():
    from pathlib import Path
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--campaign", required=True, type=Path)
    args = p.parse_args()
    records = []
    for path in sorted((args.campaign / "inputs").glob("*.npz")):
        with np.load(path) as ds:
            b, lo, hi = ds["baseline"], ds["minimum"], ds["maximum"]
            days, basins, weights, cells = ds["days"], ds["basins"], ds["basin_weights"], ds["grid_indices"]
            halo = int(ds["halo_days"])
        out, _ = correct_temperature(b, lo, hi, "anchors")
        error = abs(out.min(axis=1)-lo)
        error[:halo] = -1
        error[-halo:] = -1
        d, c = np.unravel_index(np.argmax(error), error.shape)
        h = int(np.argmin(out[d, :, c]))
        records.append({"month": path.stem, "kind": "largest_minimum_departure",
            "day": str(days[d]), "hour_index_in_window": h, "grid_index": int(cells[c]),
            "basins": [str(basins[i]) for i in np.flatnonzero(weights[:, c])],
            "target_min_K": float(lo[d, c]), "candidate_min_K": float(out[d, h, c]),
            "baseline_minimum_hour_index": int(np.argmin(b[d, :, c]))})
        change = np.diff((out-b).reshape(-1, b.shape[-1]), axis=0)
        change[:halo*24-1] = 0
        change[(len(b)-halo)*24-1:] = 0
        t, c = np.unravel_index(np.argmax(abs(change)), change.shape)
        d0, h0 = divmod(t, 24)
        d1, h1 = divmod(t+1, 24)
        base0, base1 = float(b[d0, h0, c]), float(b[d1, h1, c])
        value0, value1 = float(out[d0, h0, c]), float(out[d1, h1, c])
        stamp = pd.Timestamp(str(days[d1]))-pd.Timedelta(hours=11)+pd.Timedelta(hours=h1)
        records.append({"month": path.stem, "kind": "largest_added_change",
            "time_utc": str(stamp), "grid_index": int(cells[c]),
            "basins": [str(basins[i]) for i in np.flatnonzero(weights[:, c])],
            "baseline_pair_K": [base0, base1], "candidate_pair_K": [value0, value1],
            "added_change_K": float(change[t, c]),
            "previous_is_baseline_extremum": bool(h0 in (np.argmin(b[d0, :, c]), np.argmax(b[d0, :, c]))),
            "next_is_baseline_extremum": bool(h1 in (np.argmin(b[d1, :, c]), np.argmax(b[d1, :, c]))),
            "previous_day_target_minmax_K": [float(lo[d0, c]), float(hi[d0, c])],
            "next_day_target_minmax_K": [float(lo[d1, c]), float(hi[d1, c])]})
    (args.campaign / "anchor-exceptions.json").write_text(json.dumps(records, indent=2))
    print(json.dumps(records, indent=2), flush=True)


if __name__ == "__main__":
    main()
