"""Local channel inflow aggregation, explicitly excluding routed discharge."""
import numpy as np


def local_inflow(surface, groundwater, fractions):
    """Float64 weighted sums; any missing contributing reach invalidates that basin/hour.

    Inputs are hourly samples (time, reach), fractions are (basin, reach).
    No renormalization: fractions allocate catchment totals, not spatial means.
    """
    surface = np.ma.asarray(surface, dtype=float).filled(np.nan)
    groundwater = np.ma.asarray(groundwater, dtype=float).filled(np.nan)
    fractions = np.asarray(fractions, dtype=float)
    if surface.ndim != 2 or surface.shape != groundwater.shape or fractions.ndim != 2:
        raise ValueError('Expected time/reach arrays and basin/reach fractions')
    if surface.shape[1] != fractions.shape[1] or not np.all(np.isfinite(fractions)):
        raise ValueError('Invalid fraction shape or values')
    if np.any((fractions < 0) | (fractions > 1)) or np.any(fractions.sum(axis=1) <= 0):
        raise ValueError('Fractions must be in [0,1] with nonempty basin support')
    results = []
    for field in (surface, groundwater):
        valid = np.isfinite(field)
        result = np.where(valid, field, 0) @ fractions.T
        missing = (~valid).astype(float) @ (fractions > 0).T.astype(float) > 0
        result[missing] = np.nan
        results.append(result)
    return {'surface_local_inflow': results[0], 'groundwater_local_inflow': results[1],
            'total_local_inflow': results[0]+results[1]}


def temporal_means(hourly, hours_per_period):
    """Complete equal-duration hourly records only; missing samples propagate."""
    values = np.asarray(hourly, dtype=float)
    if values.ndim != 2 or hours_per_period <= 0 or len(values) % hours_per_period:
        raise ValueError('Incomplete hourly period')
    return values.reshape(-1, hours_per_period, values.shape[1]).mean(axis=1)


def allocate_catchment_fractions(node_index, catchment_weight, basin_cell_fraction, node_count):
    """Approximate catchment/basin intersections from cell overlaps, without renormalizing.

    Each record is one catchment/cell intersection. Its unknown subcell location
    is approximated as uniform within the cell. Fully inside/outside cells are exact.
    """
    index = np.asarray(node_index, dtype=np.int64)
    weight = np.asarray(catchment_weight, dtype=float)
    fraction = np.asarray(basin_cell_fraction, dtype=float)
    if index.shape != weight.shape or weight.shape != fraction.shape:
        raise ValueError('Mapping arrays differ in shape')
    if np.any(index < 0) or np.any(index >= node_count):
        raise ValueError('Invalid catchment index')
    if not np.isfinite(weight).all() or not np.isfinite(fraction).all():
        raise ValueError('Missing mapping weights')
    if np.any(weight < 0) or np.any((fraction < 0) | (fraction > 1)):
        raise ValueError('Invalid mapping weights')
    result = np.bincount(index, weights=weight*fraction, minlength=node_count)
    if np.any(result > 1+1e-6):
        raise ValueError('Catchment fraction exceeds one')
    return np.clip(result, 0, 1)


def coverage_adjustment(coverage):
    """User-approved extrapolation: preserve raw totals and store this factor separately."""
    coverage = np.asarray(coverage, dtype=float)
    if not np.isfinite(coverage).all() or np.any(coverage <= 0) or np.any(coverage > 1+1e-6):
        raise ValueError('Coverage must be positive and at most one')
    return 1/np.minimum(coverage, 1)
