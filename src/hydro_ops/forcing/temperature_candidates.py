"""Isolated cross-day thermal candidates; no operational defaults are changed."""
import numpy as np
from scipy.linalg import solve_banded
from scipy.optimize import minimize

from hydro_ops.forcing.physics import adjust_temperature_range, temperature_at_elevation

METHODS = ("independent", "anchors", "transition")
SOFT_METHODS = ("soft_1", "soft_4", "soft_16")
RANGE_METHODS = ("range_4", "range_16", "range_64")
FAST_METHODS = ("fast_2", "fast_4", "fast_8", "fast_8_vectorized", "fast_8_stable")


def extrema_hours(base, tolerance=0.):
    """Earliest near-extremum, with exact legacy selection at zero tolerance."""
    if not np.isfinite(tolerance) or tolerance < 0:
        raise ValueError('Extrema tolerance must be finite and nonnegative')
    return ((base <= base.min(axis=1, keepdims=True)+tolerance).argmax(axis=1),
            (base >= base.max(axis=1, keepdims=True)-tolerance).argmax(axis=1))


def conflict_strength(gap, slope, smooth=False):
    """Optional continuous slope trigger; legacy threshold remains the default."""
    eligible = (gap > 0) & (gap <= 6)
    return eligible * (np.clip((slope-.9)/.2, 0., 1.) if smooth else (slope > 1.))


def vectorized_soft_anchors(b, lo, hi, *, block_cells=2048, extrema_tolerance=0., smooth_conflicts=False):
    """Same soft_4 math, batched across cells; bound memory by cell blocks.

    Anchor lookup and the Thomas tridiagonal solve loop over time, not cells.
    Duplicate midpoint anchors on flat days have equal values and no penalty.
    """
    if block_cells < 1:
        raise ValueError('Positive cell block required')
    days, _, cells = b.shape
    hours = days*24
    result = np.empty_like(b, dtype='f8')
    counts = {'conflicting_anchor_pairs': 0, 'regularized_hours': 0, 'clipped': 0, 'midpoint': 0}
    for start in range(0, cells, block_cells):
        end = min(cells, start+block_cells)
        base = b[:, :, start:end]
        n = end-start
        adjustment = adjust_temperature_range(base, lo[:, start:end], hi[:, start:end], axis=1)
        if extrema_tolerance == 0:
            low_h, high_h = base.argmin(axis=1), base.argmax(axis=1)
        else:
            low_h, high_h = extrema_hours(base, extrema_tolerance)
        knot_h = np.stack((np.minimum(low_h, high_h), np.maximum(low_h, high_h)), axis=1)
        values = np.take_along_axis(adjustment.temperature-base, knot_h, axis=1)
        knot_t = knot_h.astype('f8')+np.arange(days)[:, None, None]*24
        flat = adjustment.used_midpoint_only
        knot_t = np.where(flat[:, None, :], np.arange(days)[:, None, None]*24+11.5, knot_t)
        values = np.where(flat[:, None, :], adjustment.midpoint_shift[:, None, :], values)
        knot_t, values = knot_t.reshape(-1, n), values.reshape(-1, n)
        columns = np.arange(n)
        pointer = np.zeros(n, dtype='i8')
        correction = np.empty((hours, n))
        for h in range(hours):
            while True:
                next_pointer = np.minimum(pointer+1, len(knot_t)-1)
                advance = (pointer < len(knot_t)-1) & (knot_t[next_pointer, columns] <= h)
                if not advance.any():
                    break
                pointer += advance
            right = np.minimum(pointer+1, len(knot_t)-1)
            left_t, right_t = knot_t[pointer, columns], knot_t[right, columns]
            fraction = np.divide(h-left_t, right_t-left_t, out=np.zeros(n), where=right_t > left_t)
            fraction = np.clip(fraction, 0, 1)
            correction[h] = values[pointer, columns]+fraction*(values[right, columns]-values[pointer, columns])
        gap = np.diff(knot_t, axis=0)
        slope = np.divide(abs(np.diff(values, axis=0)), gap, out=np.zeros_like(gap), where=gap > 0)
        strength = conflict_strength(gap, slope, smooth_conflicts)
        bad = strength > 0
        k, c = np.nonzero(bad)
        delta = np.zeros((hours, n), dtype='f8' if smooth_conflicts else 'i4')
        first = np.maximum(0, np.floor(knot_t[k, c]).astype(int)-12)
        last = np.minimum(hours-1, np.ceil(knot_t[k+1, c]).astype(int)+12)
        np.add.at(delta, (first, c), strength[k, c])
        np.add.at(delta, (last, c), -strength[k, c].astype(delta.dtype))
        cumulative = np.cumsum(delta, axis=0)[:-1]
        edges = (np.clip(cumulative, 0., 1.) if smooth_conflicts else cumulative > 0)*4.
        weight = np.ones((hours, n))
        k, c = np.nonzero(knot_t == np.floor(knot_t))
        weight[knot_t[k, c].astype(int), c] = 4.
        diagonal = weight.copy()
        diagonal[:-1] += edges
        diagonal[1:] += edges
        rhs = weight*correction
        # Eliminate the lower diagonal, then back substitute, independently per cell.
        for h in range(1, hours):
            factor = -edges[h-1]/diagonal[h-1]
            diagonal[h] += factor*edges[h-1]
            rhs[h] -= factor*rhs[h-1]
        rhs[-1] /= diagonal[-1]
        for h in range(hours-2, -1, -1):
            rhs[h] = (rhs[h]+edges[h]*rhs[h+1])/diagonal[h]
        result[:, :, start:end] = base+rhs.reshape(days, 24, n)
        touched = np.zeros((hours, n), dtype=bool)
        touched[:-1] |= edges > 0
        touched[1:] |= edges > 0
        counts['conflicting_anchor_pairs'] += int(bad.sum())
        counts['regularized_hours'] += int(touched.sum())
        counts['clipped'] += int(adjustment.scale_was_clipped.sum())
        counts['midpoint'] += int(flat.sum())
    info = {'conflicting_anchor_pairs': counts['conflicting_anchor_pairs'],
            'regularized_hour_fraction': counts['regularized_hours']/b.size,
            'scale_clipped_fraction': counts['clipped']/(days*cells),
            'midpoint_only_fraction': counts['midpoint']/(days*cells),
            'penalty_strength': 4., 'detector_max_gap_hours': 6,
            'detector_added_slope_K_per_hour': 1., 'neighborhood_halo_hours': 12,
            'diagnostics_include_halo_days': True, 'cell_block_size': block_cells}
    return result, info


def remap_reference_temperature(operator, reference, elevation):
    """Mask unsupported destination rows before applying temperature physics.

    Reference is (time,source); missing source values propagate through supported
    rows. Invalid physical temperatures in supported rows still raise errors.
    """
    supported = np.isclose(np.asarray(operator.sum(axis=1)).ravel(), 1., atol=1e-6, rtol=0)
    remapped = (operator @ np.asarray(reference).T).T
    remapped[:, ~supported] = np.nan
    return temperature_at_elevation(remapped, 0., elevation)


def fixed_pass_range_pull(temperature, lower, upper, passes):
    """Pull toward the allowed range with smoothed increments, never final clipping.

    Arrays are (time,cell). Each pass spreads 80% of the range residual using
    a three-hour [1/4,1/2,1/4] kernel. No cell-wise iterative optimizer is used.
    Boundary padding repeats the endpoint; callers score only interior days.
    """
    out = np.array(temperature, dtype="f8", copy=True)
    for _ in range(passes):
        residual = np.maximum(lower-out, 0)-np.maximum(out-upper, 0)
        increment = .5*residual
        increment[1:] += .25*residual[:-1]
        increment[:-1] += .25*residual[1:]
        increment[0] += .25*residual[0]
        increment[-1] += .25*residual[-1]
        out += .8*increment
    return out


def range_penalized_correction(reference, initial, weight, edges, lower, upper, strength):
    """Convex squared range-excursion penalty; never hard-clip the result."""
    def objective(c):
        error = c-reference
        difference = np.diff(c)
        excursion = np.minimum(c-lower, 0)+np.maximum(c-upper, 0)
        value = .5*(np.sum(weight*error**2)+np.sum(edges*difference**2)
                    + strength*np.sum(excursion**2))
        gradient = weight*error + strength*excursion
        gradient[:-1] -= edges*difference
        gradient[1:] += edges*difference
        return value, gradient
    result = minimize(objective, initial, jac=True, method="L-BFGS-B",
                      options={"maxiter": 120, "ftol": 1e-12, "gtol": 1e-6})
    return result.x, bool(result.success), int(result.nit)


def correct_temperature(baseline, minimum, maximum, method, *, transition_hours=6):
    """Correct contiguous noon-ending days, shaped (day, 24, cell).

    Anchor corrections interpolate linearly in time between each day's baseline
    extrema. Anchor targets retain the existing scale/flat-curve safeguards.
    Transition blends adjacent affine correction functions across six samples
    centered on the boundary. Neither smoothing method silently clips its final
    curve to daily extrema: any resulting departures must remain visible in QC.
    Callers must supply halo days and exclude edge extrapolation from scoring.
    """
    b = np.asarray(baseline, dtype="f8")
    lo, hi = np.asarray(minimum, dtype="f8"), np.asarray(maximum, dtype="f8")
    if b.ndim != 3 or b.shape[1] != 24 or lo.shape != b.shape[::2] or hi.shape != lo.shape:
        raise ValueError("Expected baseline (day,24,cell) and targets (day,cell)")
    if method not in METHODS + SOFT_METHODS + RANGE_METHODS + FAST_METHODS or not all(np.isfinite(a).all() for a in (b, lo, hi)):
        raise ValueError("Unknown method or nonfinite trial inputs")
    if transition_hours < 2 or transition_hours > 24 or transition_hours % 2:
        raise ValueError("Transition width must be even, between 2 and 24")
    if method in FAST_METHODS:
        if method in ('fast_8_vectorized', 'fast_8_stable'):
            stable = method == 'fast_8_stable'
            initial, info = vectorized_soft_anchors(b, lo, hi,
                extrema_tolerance=.001 if stable else 0., smooth_conflicts=stable)
        else:
            initial, info = correct_temperature(b, lo, hi, "soft_4")
        passes = int(method.split("_")[1])
        out = fixed_pass_range_pull(initial.reshape(-1, b.shape[-1]),
                                    np.repeat(lo, 24, axis=0),
                                    np.repeat(hi, 24, axis=0), passes).reshape(b.shape)
        info.update(fixed_range_passes=passes, range_pull_fraction=.8,
                    range_kernel=[.25, .5, .25],
                    range_changed_hour_fraction=float(np.mean(abs(out-initial) > 1e-10)))
        return out, info
    adjustment = adjust_temperature_range(b, lo, hi, axis=1)
    independent = adjustment.temperature
    info = {"scale_clipped_fraction": float(adjustment.scale_was_clipped.mean()),
            "midpoint_only_fraction": float(adjustment.used_midpoint_only.mean())}
    if method == "independent":
        return independent, info
    nday, _, ncell = b.shape
    flat = b.reshape(-1, ncell)
    if method == "anchors" or method in SOFT_METHODS + RANGE_METHODS:
        out = np.empty_like(flat)
        clock = np.arange(len(flat))
        conflicts = 0
        affected = 0
        failed_solves = 0
        max_iterations = 0
        for cell in range(ncell):
            times, corrections = [], []
            for d in range(nday):
                if adjustment.used_midpoint_only[d, cell]:
                    times.append(d*24+11.5)
                    corrections.append(adjustment.midpoint_shift[d, cell])
                    continue
                for h in (np.argmin(b[d, :, cell]), np.argmax(b[d, :, cell])):
                    times.append(d*24+int(h))
                    corrections.append(independent[d, h, cell]-b[d, h, cell])
            order = np.argsort(times)
            times = np.asarray(times)[order]
            corrections = np.asarray(corrections)[order]
            correction = np.interp(clock, times, corrections)
            if method in SOFT_METHODS + RANGE_METHODS:
                reference = correction.copy()
                smooth_strength = 4. if method in RANGE_METHODS else float(method.split("_")[1])
                # Flag uncertain tightly spaced anchors, not genuine native fronts.
                gap = np.diff(times)
                bad = (gap <= 6) & (abs(np.diff(corrections))/gap > 1.)
                conflicts += int(bad.sum())
                edges = np.zeros(len(clock)-1)
                for k in np.flatnonzero(bad):
                    start = max(0, int(np.floor(times[k]))-12)
                    stop = min(len(clock)-1, int(np.ceil(times[k+1]))+12)
                    edges[start:stop] = smooth_strength
                # Minimize sum w*(c-c_anchor_curve)^2 + sum lambda*(diff c)^2.
                # Native T is never smoothed. Zero edge weights isolate untouched
                # hours exactly; connected conflict neighborhoods merge naturally.
                weight = np.ones(len(clock))
                integer = times[times == np.floor(times)].astype(int)
                weight[integer] = 4.
                band = np.zeros((3, len(clock)))
                band[1] = weight + np.r_[edges, 0] + np.r_[0, edges]
                band[0, 1:] = -edges
                band[2, :-1] = -edges
                correction = solve_banded((1, 1), band, weight*correction)
                if method in RANGE_METHODS:
                    lower = np.repeat(lo[:, cell], 24)-flat[:, cell]
                    upper = np.repeat(hi[:, cell], 24)-flat[:, cell]
                    # Add neighborhoods for excursions, including those newly
                    # introduced by conflict smoothing. Bounds apply at all hours.
                    bad_hours = ((correction < lower) | (correction > upper)
                                 | (reference < lower) | (reference > upper))
                    for h in np.flatnonzero(bad_hours):
                        edges[max(0, h-12):min(len(edges), h+12)] = smooth_strength
                    correction, success, iterations = range_penalized_correction(
                        reference, correction, weight, edges, lower, upper,
                        float(method.split("_")[1]))
                    failed_solves += not success
                    max_iterations = max(max_iterations, iterations)
                affected += int(np.count_nonzero(np.r_[edges, 0] + np.r_[0, edges]))
            out[:, cell] = flat[:, cell] + correction
        if method in SOFT_METHODS + RANGE_METHODS:
            info.update(conflicting_anchor_pairs=conflicts,
                        regularized_hour_fraction=affected/flat.size,
                        penalty_strength=smooth_strength,
                        detector_max_gap_hours=6, detector_added_slope_K_per_hour=1.,
                        neighborhood_halo_hours=12,
                        diagnostics_include_halo_days=True)
        if method in RANGE_METHODS:
            info.update(range_penalty_strength=float(method.split("_")[1]),
                        optimizer_unsuccessful_cells=int(failed_solves),
                        optimizer_max_iterations=max_iterations,
                        optimizer_iteration_limit=120)
        return out.reshape(b.shape), info
    # Each day's correction is c_d(T) = intercept_d + (scale_d-1)*T.
    base_mid = (b.min(axis=1)+b.max(axis=1))/2
    scale = adjustment.range_scale
    intercept = (lo+hi)/2-scale*base_mid
    out = independent.reshape(-1, ncell).copy()
    half = transition_hours//2
    for d in range(1, nday):
        start, stop = d*24-half, d*24+half
        fraction = np.linspace(0, 1, transition_hours)[:, None]
        t = flat[start:stop]
        left = intercept[d-1]+scale[d-1]*t
        right = intercept[d]+scale[d]*t
        out[start:stop] = (1-fraction)*left+fraction*right
    return out.reshape(b.shape), info
