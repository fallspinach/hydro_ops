# Parallel temperature-constraint comparison

This is an isolated diagnostic campaign, **not an operational policy change**.
The three methods use the same reconstructed baseline and remapped PRISM targets,
with right-closed 13–12 UTC hourly sample membership. No production forcing,
model outputs, schedules or acceptance receipts are replaced.

## Methods

1. **Independent:** the existing daily affine adjustment, applied to the corrected
   sample set. This is the control, not the old 12–11 archive curve.
2. **Anchors:** identify each day's baseline minimum/maximum hours; linearly
   interpolate the additive correction between those extrema across day
   boundaries. Anchor values retain the existing affine range-scale safeguards.
   Near-flat days use one midpoint-correction anchor at the day center rather
   than contradictory minimum/maximum anchors at the same time. There is no
   post-interpolation clipping; extrema departures remain visible in the report.
3. **Transition:** blend adjacent daily affine correction functions over six
   hourly samples centered on each boundary (10–15 UTC). This blends corrections
   evaluated at the same baseline temperature, not neighboring temperature
   values. It preserves the baseline's temporal variations but can miss daily
   extrema. No hidden extrema correction or fallback is applied.

The experiment deliberately tests simple, bounded-cost implementations first.
A candidate is not accepted merely because it makes attractive curves. Exact
anchor matching does not guarantee exact daily extrema; a small boundary jump
does not prove that a large jump has not moved elsewhere.

## Matched inputs and scope

- Months: October 1991, January/July 2003, October 2021, May 2025.
- Basins: WWBC1, GYRC1, FOLC1, using all their intersecting forcing cells.
- Baseline: sampled NLDAS Tair with production bilinear weights, native terrain,
  NWM terrain and lapse-rate conversion. This reconstructs sampled temperatures,
  not all eight baseline variables or HRRR/GFS cases.
- Targets: PRISM Tmin/Tmax through the stored production bilinear operator and
  elevation adjustment.
- Two halo days on either side; only interior calendar labels are scored.
- Each month is prepared once. All three candidate jobs read the same exported
  NPZ and record/check its SHA-256. Input files are never edited by candidates.

## Comparison metrics

For every method/month, report cell-level Tmin/Tmax absolute errors (mean, p99,
maximum), fraction of cell-days with either error above 0.1 K, change in hourly
tendency relative to baseline (all hours and boundaries separately), maximum
hourly temperature change, and reversal rate for baseline tendencies of at least
2 K/hour. These are diagnostic measures, not automatic physical-validity gates.
Cell statistics pool unique sampled grid cells; plotted basin curves use area
weights. Mean temperature changes and range-clipping/flat-curve fractions are
also retained. Algorithm wall time excludes reading and preprocessing.

Plots show the baseline plus all three candidates at WWBC1 for winter,
summer and storm episodes. No winner is selected automatically. Q2D/LWDOWN
coupling, full-CONUS throughput, HRRR/GFS timing, missing-source handling and
model ingestion/restart checks remain later gates before production.

## Campaign 20261117-v1

Root: `forcing/work/temperature-candidates-20261117-v1/`.

| Stage | SLURM job | Resources/dependency |
|---|---|---|
| Shared baseline/target preparation | 5359042 array, five months | Five concurrent 16-CPU tasks |
| Parallel candidate comparisons | 5359047 array, 15 cases | Up to 15 concurrent 8-CPU tasks; after successful preparation |
| Comparison table and plots | 5359052 | Four CPUs; after all candidate tasks succeed |

Expected products: `inputs/YYYY-MM.npz`,
`results/YYYY-MM/<method>/report.json`, per-method basin curves,
`comparison.csv`, `comparison.json`, and `wwbc1-YYYY-MM.png` figures.
The report jobs distinguish successful execution from scientific acceptance.
The shared input preparation may finish first; candidate methods do **not**
depend on each other and are submitted to run concurrently.

Implementation: `temperature_candidates.py`,
`bin/audit_prism_temperature_window_targets.py --export-comparison-inputs`,
`bin/compare_temperature_candidates.py`, and
`bin/summarize_temperature_candidates.py`.
See [window alignment repair](prism_window_alignment_repair.md) for the broader
rainfall/thermal repair and publication gates.

## First comparison results

All preparation, 15 candidate tasks, and aggregation completed successfully.
Metrics below are averages of the five monthly metrics (each month has 31 scored
days and the same cells); the percentile column averages the five monthly p99s,
not a pooled percentile. Temperature differences in kelvin equal differences in °C.

| Method | Tmin MAE (K) | Tmax MAE (K) | Cell-days with >0.1 K extrema error | Mean monthly p99 added hourly change (K) |
|---|---:|---:|---:|---:|
| Independent | 0.0021 | 0.0021 | 0.21% | 2.155 |
| Extrema anchors | 0.0719 | 0.0119 | 10.40% | 0.986 |
| Six-sample transition | 0.3884 | 0.0127 | 69.65% | 1.362 |

Independent residuals come from existing range/flat-curve safeguards. Anchors
provide the best initial balance of typical smoothness and extrema fidelity,
but **are not production-accepted**: maximum Tmin error reaches 6.19 K and
the October 2021 case retains a 13.25 K added hourly change at one cell.
The transition suppresses the largest jumps more strongly but misses Tmin
too often to be the preferred unmodified candidate.

Algorithm-only sampled-month runtimes were about 0.015 s independent, 0.420 s
anchors and 0.022 s transition. They are not whole-CONUS throughput estimates;
the first anchor implementation loops over cells and needs scaling assessment.
Input preparation took 30–62 s per month; candidate tasks ran concurrently and
completed in about two seconds each including startup and report writing.

Figures: `wwbc1-2003-01.png`, `wwbc1-2003-07.png`, `wwbc1-1991-10.png`
in the campaign root. `comparison.csv` retains every month/method result.
Job 5359088 inspects exact cells/timestamps of anchor exceptions; its report is
`anchor-exceptions.json`. The next scientific decision must address exceptional
extrema departures and tightly spaced conflicting anchors, not select on mean
errors alone. No new method has been enabled in daily or monthly cycles.

Exception inspection completed: the largest October 2021 added change occurs
at WWBC1 grid index 646523, 2021-10-11 13 UTC. The baseline changes from
275.13 to 274.01 K, but fixed extrema anchors force 267.14 to 279.27 K because
the previous day's baseline minimum and next day's baseline maximum occur one
hour apart. Linear interpolation cannot smooth two adjacent fixed anchors.
Separately, the worst January Tmin departure is an ending-noon value 6.19 K
below that day's PRISM minimum, introduced between neighboring anchors. These
are distinct failures: conflicting closely spaced extrema anchors versus an
interpolated correction producing a new, unanchored extreme. A production
candidate needs explicit handling of both rather than a longer generic blend.

### Discontinuity tradeoff

Define the added hourly change as
`abs((corrected[t] - corrected[t-1]) - (baseline[t] - baseline[t-1]))`.
This isolates the correction's effect on hourly tendency, not the total weather
change. It is a discontinuity diagnostic, not proof that every added change is
unphysical. Boundary statistics use the 12-to-13 UTC transition; all-hour maxima
also catch jumps displaced away from that boundary. Values below are °C per
one-hour step. P99 columns average monthly p99s, rather than pooling samples.

| Method | Boundary mean | Boundary mean monthly p99 | Boundary maximum | All-hour maximum |
|---|---:|---:|---:|---:|
| Independent | 1.404 | 5.456 | 13.250 | 13.250 |
| Extrema anchors | 0.368 | 2.936 | 13.250 | 13.250 |
| Six-sample transition | 0.340 | 1.248 | 2.516 | 4.634 |

Thus anchors improve typical boundary behavior substantially but do not bound
the worst case. The six-sample blend limits sampled extreme jumps much more,
at the cost of the Tmin errors reported above. At the worst anchor boundary,
the actual corrected warming is 12.13 °C while baseline cooling is 1.12 °C;
their difference gives the 13.25 °C added-change diagnostic.

### Operational pause

On 2026-11-17, after the user paused forcing/model cron cycles and authorized
cancellation, the running daily revision job 5358502 and its eleven pending
downstream jobs (5358503–5358509 and 5358511–5358514) were canceled. Downstream
jobs were canceled first, including the `afterany` retro subset job, to prevent
accidental execution. Observation schedules were left untouched. Cancellation
does not roll back any products already published by the daily cycle; future
repair planning must still inventory existing files and receipts.

## Adaptive soft-anchor trial

Campaign `forcing/work/temperature-soft-anchors-20261117-v1/` reuses the frozen
five-month inputs above. Array 5359370 runs 30 cases (three controls plus three
soft-anchor strengths), up to 15 concurrent eight-CPU tasks. Summary job 5359371
depends on successful completion of the entire array. Submission is not
scientific acceptance; no operational files are changed.

The detector flags neighboring extrema anchors separated by at most six hours
whose additive corrections differ by more than 1 K per hour of separation.
This includes min/min and min/max conflicts without assuming PRISM supplies
extrema occurrence times. Thresholds are experimental, not physical limits.
Each conflict activates derivative regularization over its anchor interval plus
12 hours on either side. Overlapping neighborhoods merge. Outside these
neighborhoods the original anchor curve is unchanged.

For correction c, minimize `sum(w*(c-c_anchor)^2) + sum(lambda*(diff(c))^2)`.
Fidelity weights are four at integer-hour extrema anchors and one elsewhere;
derivative penalties are 1, 4 or 16 inside activated neighborhoods and zero
outside. A tridiagonal solve gives deterministic bounded computational cost.
Only the correction is smoothed, not native weather variations. These are soft
penalties, not a guaranteed maximum tendency or guaranteed daily extrema fit.
Flat-day midpoint handling is retained. This first trial does not separately
repair overshoots unrelated to detected anchor conflicts: actual daily extrema
errors, including newly created extrema, remain explicit comparison metrics.

Reports include intervention frequency (including halo days), Tmin/Tmax mean
and maximum errors, boundary and all-hour added changes, actual hourly changes,
front reversals and algorithm timing. Summary plots and tables compare all six
methods. Focused identity, localized-conflict, unchanged-remote-hours and
native-front tests pass; full-grid, coupled humidity/longwave and model tests
remain future acceptance gates.

All 30 array tasks and the summary completed successfully. Sampled results:

| Method | Tmin MAE (K) | Tmax MAE (K) | Boundary mean added change (K) | Worst all-hour added change (K) |
|---|---:|---:|---:|---:|
| Anchors | 0.0719 | 0.0119 | 0.368 | 13.250 |
| Soft penalty 1 | 0.1213 | 0.0285 | 0.314 | 9.110 |
| Soft penalty 4 | 0.1710 | 0.0561 | 0.261 | 5.170 |
| Soft penalty 16 | 0.2275 | 0.1072 | 0.221 | 4.510 |
| Six-sample transition | 0.3884 | 0.0127 | 0.340 | 4.634 |

All three strengths activate the same neighborhoods, covering 10.28% of sampled
hours including halos (mean over months). The moderate penalty improves the
tradeoff, but the unrelated 6.19 K maximum Tmin undershoot remains unchanged.
Therefore this is encouraging conflict-handling evidence, not acceptance of a
complete production method. Extrema-violation handling is still needed before
coupled-field and full-grid testing. See the campaign comparison.csv and PNGs
for month-level results and basin curves.

## Soft daily-range penalty trial

Campaign `forcing/work/temperature-range-penalty-20261117-v1/` adds `range_4`,
`range_16`, and `range_64`. Array 5359553 runs the nine methods for each of the
five frozen-input months (45 cases, up to 15 concurrent eight-CPU tasks).
Summary 5359554 depends on the entire array succeeding. Production is untouched.

These candidates retain moderate correction-slope penalty 4 and add squared
distance outside each day's actual PRISM Tmin–Tmax range, with weights 4, 16,
or 64. Conflicting-anchor neighborhoods are supplemented with 12-hour halos
around excursions in either the original anchor curve or moderate-smoothed
curve. The objective uses fidelity to the original anchor correction, the
correction's first differences, and soft range penalties. Native temperature
itself is not smoothed. Range penalties apply at all hours, including any new
excursions introduced by optimization. No post-solve clipping is performed.

The objective is convex for fixed neighborhoods and uses L-BFGS-B, capped at
120 iterations per cell, with explicit solver-success and iteration diagnostics.
An unsuccessful solve remains a diagnostic trial result, not accepted forcing.
Finite outputs alone are insufficient for scientific acceptance. Reports now
separate Tmin undershoot and Tmax overshoot from absolute extrema errors.
In-range curves can still miss the target extrema; both metrics are necessary.
The test suite includes identity, progressive excursion reduction, and unchanged
disconnected valid hours. All 27 focused tests pass. Full-grid cost, coupled
humidity/longwave behavior and model checks remain untested.

## Fixed-pass speed trial

Campaign `forcing/work/temperature-fixed-pass-20261117-v1/`: array 5359809
compares `fast_2`, `fast_4`, `fast_8`, `soft_4`, and `range_64` on the same five
frozen monthly inputs. Summary 5359810 depends on all 25 tasks succeeding.
Resources remain eight CPUs per task with at most 15 concurrent tasks; BLAS
threads are limited to one for comparable algorithm timings.

The fast methods start from moderate soft anchors. Each of exactly 2, 4, or 8
passes computes the residual toward the daily Tmin–Tmax interval, distributes
it temporally with weights [0.25, 0.5, 0.25], then adds 80% of that increment.
Operations are vectorized across cells and hours. There is no range optimizer,
convergence loop, or final hard clipping. Only residual-derived corrections are
spread: native temperature is not directly averaged. Edge padding repeats the
endpoint, and halo days are excluded from scoring as before. Corrections may
introduce other extrema or jumps, so all existing error and tendency metrics
remain mandatory. Existing soft-anchor cell loops are still part of total cost;
this experiment optimizes the additional range treatment only.

Thirty-one focused tests pass, including identity, excursion reduction,
unchanged distant hours and cell independence. No production files or defaults
are changed. Submission/execution is not scientific acceptance or a CONUS
throughput estimate.

## Full-grid coupled trial

Array 5359892 runs January 15 and July 15, 2003 concurrently, each requesting
64 CPUs (for memory), 120 GB node scratch and two hours. The initial driver is
single-process with BLAS threads limited to one; it is not a 64-worker scaling
benchmark. `bin/trial_fullgrid_temperature.py` processes 16-row CONUS tiles,
reconstructs NLDAS-only temperature using stored bilinear weights and elevations,
and applies fast_8 with six noon-ending windows surrounding the output day.
The output remains a calendar-day 00–23 UTC collection.

Q2D and LWDOWN are updated from the archived relative humidity and emission
factor at fixed PSFC. Invariant checks verify RH and reversible longwave
coupling; serialized float32 thermal fields are read back and checked. The five
other forcing fields, QC and coordinates undergo unchanged compressed-payload
checks. Cells lacking complete baseline, PRISM or archived coupled fields remain
unchanged; this is not a new coverage-filling policy or a rainfall repair.

Reports and isolated candidate files are retained under
`forcing/work/thermal-fullgrid-YYYYMMDD-JOBID/`. Stage timings cover input/remap,
correction/coupling, writing/readback and unchanged-payload audit. No production
publication, source deletion or model run is authorized by this diagnostic.
Thirty-three focused temperature/window/coupling tests pass; candidate acceptance
and operational integration remain pending the full-grid results.

The initial array failed before processing tiles: sparse rows outside NLDAS
coverage yielded zero temperature before coverage filtering. The trial now
masks empty or non-unit-sum rows before elevation physics for both NLDAS and
PRISM. Supported rows with invalid physical temperatures still raise errors.
A regression test covers empty/partial rows and preserves that error check;
34 focused tests pass. Retry array: 5359904.

Completion checker 5359906 uses `afterany:5359904`, so it runs even on failure.
It resolves concrete array-task IDs through SLURM accounting, checks each
job-specific report, all 240 expected row tiles, positive corrected-cell count,
and retained candidate existence. Its durable report is
`forcing/work/thermal-trial-completion-5359904.json`; failure produces
`needs_attention` and a nonzero exit, not a silent retry or publication.
This is a persistent completion check, not an autonomous scientific-repair
agent: code fixes and scientific acceptance still require an active agent turn.

## Chunk-aligned parallel trial and concurrent precipitation track

The retry completed both full-grid days in about 46 minutes each: approximately
22 minutes correction/coupling, 19 minutes writing/readback and five minutes
remapping. Both preserved 98,280 unchanged payload chunks. Peak RSS was about
3 GB. The 16-row writer was updating 256-row storage chunks repeatedly.

Array 5360487 assigns four disjoint, 256-row-aligned stripes to each of the same
two days, up to eight 64-CPU tasks (512 allocated CPUs). Each is still a serial
worker with memory headroom and 120 GB scratch. It retains its own isolated
calendar copy; no two processes write the same HDF5 file. This deliberately
trades temporary copies for safe parallelism. Persistent candidate copies are
diagnostic artifacts, not replacements for production.

After-any job 5360488 checks all stripe tasks and complete ownership, assembles
each day by transferring compressed T2D/Q2D/LWDOWN chunks directly, verifies raw
chunk readback and unchanged nonthermal payloads, and writes
`forcing/work/thermal-parallel-trial-5360487/report.json`. A failed stripe blocks
its day's assembly; the other day can still be assessed. There is no blind retry
or scientific acceptance based solely on job completion.

In parallel, precipitation array 5360489 tests four early NLDAS-era calendar
days (1982-01-15/16 and 1982-07-15/16), using the existing diagnostic retiming
writer and current-PRISM spatial checks. Four 16-CPU tasks can run independently
of thermal tests. After-any collector 5360490 writes
`forcing/work/rain-parallel-trial-5360489/report.json`, including strong-support
reuse exceptions. This does not approve spatial-total reuse or apply NLDAS-only
timing to radar eras; coverage outside PRISM and multi-source timing remain
separate acceptance work. It does not publish any live forcing.

Both dependent jobs run without an interactive agent/session. They advance
successful tasks through assembly/audit or flag failure with job-specific reports.
They cannot autonomously diagnose and edit code. Full end-to-end model ingestion,
rain-plus-thermal assembly, summaries and subsets remain later gates.

## Equivalent vectorized anchor implementation and matched control

The sampled full-month independent correction was about 0.015 seconds versus
roughly 0.9 seconds for fast_8. This is an algorithm-only comparison, not a
whole-workflow slowdown factor; no matched full-grid control had yet been run.

`fast_8_vectorized` keeps the soft_4 objective, conflict detector, extrema
safeguards and eight range-pull passes unchanged. It constructs anchors in
arrays and performs interpolation and a batched Thomas tridiagonal solve across
2048-cell blocks. Loops are over time rather than individual grid cells. Blocks
bound temporary memory without introducing spatial averaging. Flat-day midpoint
anchors are represented as identical duplicates with zero penalty between them.
Thirty-eight focused tests pass, including three block sizes and direct numerical
equivalence with the reference implementation at 1e-10 K absolute tolerance.

Gate 5361561 compares independent, fast_8 and fast_8_vectorized on all five frozen
monthly samples, both six-day and full-month lengths, with three timing repeats.
Any failed equivalence check prevents matched CONUS array 5361562 from running.
That array compares independent and vectorized methods on the same January/July
days, with identical 256-row I/O and coupled-field audits, four 64-CPU allocations
and one compute process each. After-any collector 5361563 writes a durable
`forcing/work/thermal-vectorized-5361563.json` report. These are isolated trials;
old independent adjustment is a performance control, not the selected new method.

Precipitation spatial reuse is verified for the six tested early-era windows
under their original strict or conservative-fallback acceptance classes. The
repair as a whole still requires later source-era timing, outside-PRISM handling,
combined rain/thermal assembly, downstream products and model-ingestion gates.

Gate 5361561 passed and automatically released all four matched CONUS tasks.
Mean median timings across the five samples were 0.00155/0.36977/0.04496 seconds
for independent/reference fast_8/vectorized fast_8 on six-day inputs, and
0.00900/0.89051/0.33613 seconds on 35-day inputs. Vectorization accelerated the
new method by 8.2x and 2.65x respectively; maximum numerical differences were
below 1.8e-13 K. It remains 29–37x the independent algorithm's very small compute
cost on these samples. These figures exclude remapping, coupling and I/O and
must not be used as end-to-end slowdown factors.
