# Basin local-inflow extraction pilot

The pilot `bin/pilot_cnrfc_spatialweight_runoff.py` tests nine CNRFC basins
against April 2025 routing output. It does not modify production model data or
parameters. Submit through `slurm/pilot_cnrfc_spatialweight_runoff.sh`; results
and review reports are job-specific under `nwm/work/basin-spatialweight-pilot/`.
The script currently references the earlier polygon-audit and three-basin pilot
artifacts explicitly; it is an experiment, not a general production runner.

## Method

Use NWM's `spatialweights.nc` instead of requiring every model reach to have a
matching USGS NHDPlusV2 catchment polygon. In particular, NWM contains Mexican
reach IDs not represented by that polygon service's IDs.

For each basin, intersect its polygon with routing-grid cells. A reach's basin
fraction is the sum of `weight * basin_cell_area_fraction` over its mapping
records. Here `weight` is the fraction of the catchment in a routing cell;
`regridweight` is the fraction of the cell in the catchment and is used for the
separate mapped-area coverage diagnostic. This assumes uniform allocation
within boundary cells (approximately 250 m), not exact catchment geometry.
Do not renormalize fractions to fill unmapped areas.

Sum weighted `qSfcLatRunoff + qBucket` in m3/s. Neither routed `streamflow` nor
`qBtmVertRunoff` is added. Daily and monthly results are time means of complete
hourly interval-end records; April uses April 1 01 UTC through May 1 00 UTC.
Missing contributing values fail the pilot rather than being silently ignored.
Calculations use float64; combined basin/time NetCDF products use float32 and
explicit time bounds.

## Coordinate safeguards

The pilot found that interpreting spatialweight indices using the cropped
CNRFC Fulldom geolocation displaces a checked catchment by roughly 7 km.
It instead reconstructs global indices using the subset manifest and reads
the original CONUS routing-grid x/y and CRS. Three reference catchments have
exactly matching source/subset indices and weights after offset adjustment.
Each tested basin also checks routing-cell locations against known matching
USGS polygons and rejects the opposite j-index orientation.

This is an extraction-coordinate workaround, not a diagnosis of consequences
for existing model simulations. No static parameter files are changed.
Further production generalization must retain these alignment checks.

## Review before expansion

Review the job-specific report for completion, mapped coverage, incomplete
catchments, geometry/orientation checks and flow differences relative to the
polygon pilot. Successful execution alone is not acceptance of all basins.
Remaining unmapped areas must stay explicit; do not manufacture inflow there.
The next scale-up is an all-basin weight/coverage audit before full-history
routing extraction.

## All-basin audit

`slurm/audit_cnrfc_spatialweights.sh` divides the 374 basins into 16 disjoint
shards, each allocating 32 CPUs (512 maximum concurrently) for memory headroom.
The geometry calculations within each shard are serial; parallelism is across
the 16 shards, not 512 independent geometry workers. Each shard loads the
mapping once, reads cached polygon references without new USGS requests, and
writes its own report and weights beneath
`timeseries/work/cnrfc-spatialweights-<array-job>/shards/`.

Submit `slurm/assemble_cnrfc_spatialweights.sh` with an `afterok` dependency on
the full array and the campaign path as its argument. Consolidation verifies
all 374 IDs exactly once, matching source identities, hashes and finite bounded
weights, then writes a sparse basin/reach/fraction table. Reports explicitly
list coverage below 99% and incomplete catchments for review. This stage does
not publish production weights or start full-history flow extraction.

## Accepted coverage policy and history extraction

The all-basin audit 5342388 completed all 374 basins. Eight have coverage below
99%; four have more than 5% missing (WWHN2, FTCN2, PITC1, MMCC1). After reviewing
that distinction, the user approved inverse-coverage scaling for **all** basins,
with raw totals and coverage metadata preserved. This overrides the pilot's
no-extrapolation policy for the final total, not for catchment weights.

`total_local_inflow = total_local_inflow_unscaled / mapped_area_fraction`.
Also retain `surface_local_inflow_unscaled`, `groundwater_local_inflow_unscaled`,
and one-dimensional `mapped_area_fraction` and `coverage_adjustment_factor`.
All flow variables are m3/s; daily/monthly values are means, not volumes.
The assumption is equal runoff per unit area in mapped and unmapped portions;
it may be inaccurate for lakes or endorheic terrain. No routed streamflow or
qBtmVertRunoff is added, and scaled component variables are not implied by the
explicitly unscaled component names. Areas with zero coverage fail rather than
being extrapolated.

`bin/submit_cnrfc_local_inflow_history.py` submits a two-day all-basin acceptance
gate and a dependent 49-entry Retro/NRT stream/year array (16 concurrent tasks,
32 CPUs each). `bin/extract_cnrfc_local_inflow_year.py` reads each calendar-day
CHRTOUT once, uses sparse basin/reach weights, and verifies endpoint-hour
coverage, units, source stability and finite contributing values. Temporary
year files are audited, not immediately published. The consolidation entry
point `slurm/assemble_cnrfc_local_inflow_history.sh` verifies annual hashes,
source identities, cross-year time continuity, scaling and basin metadata,
then writes bounded-memory full-history NetCDFs per stream/resolution under
the campaign's `time-series/` directory. Review before adding routing products
to canonical publications; the gridded publisher currently rejects unexpected
extra files rather than discarding them.
