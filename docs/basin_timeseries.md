# Production basin time series

`timeseries/` owns derived products combining forcing and model data. It does
not replace their source archives or web exports. Keep domain, stream and basin
collection distinct:

```text
timeseries/static/cnrfc/forecast_basins/basins.gpkg
timeseries/static/cnrfc/forecast_basins/weights/
timeseries/outputs/cnrfc/retro/forecast_basins/basin_statistics.daily.nc
timeseries/outputs/cnrfc/retro/forecast_basins/basin_statistics.monthly.nc
timeseries/outputs/cnrfc/retro/forecast_basins/manifest.json
timeseries/outputs/cnrfc/retro/forecast_basins/assembly-audit.json
timeseries/work/                  publication locks and temporary work
```

Each NetCDF holds all 374 basin IDs and full available history. Float32 values
use explicit UTC time bounds. Precipitation is interval depth in mm (daily or
monthly total), temperature is K, and soil water and SWE are mm. Soil water is
depth-weighted across layers. Forcing averages use basin/grid overlap; model
averages use active-land overlap. Coverage diagnostics remain in the weights
manifest, not repeated in each time-series record. Preserve the verified
forcing/wrfinput geolocation policy recorded there.

The initial accepted collection covers daily January 2, 1979–April 16, 2026
and complete months February 1979–March 2026. Partial months are excluded.
Routing local inflows are not included pending separate validation. Future
accepted routing files can use `basin_local_inflow.{hourly,daily,monthly}.nc`.
NRT products will use a separate `nrt/forecast_basins/` directory.

## Audited promotion

Run from the project root:

```bash
source bin/project_environment.sh
"$HYDRO_OPS_PYTHON" bin/promote_basin_grid_history.py \
  nwm/work/basin-grid-history/20261117T014855Z
# After reviewing the dry-run, repeat with --execute.
```

Promotion requires the passed assembly audit, verified file/weight hashes,
matching basin IDs and record counts. It copies the repaired basin geometry,
reusable weights and two output files, verifies copied hashes, and exposes
each complete directory by atomic rename. A collection lock excludes duplicate
publishers. Existing output collections are never replaced by default. Interrupted
hidden staging directories are retained for inspection. Source work products
remain untouched; promotion does not authorize deleting them.

The publication manifest records version, provenance, checksums, basin IDs,
units and spatial/temporal reduction methods. Output/static paths in it are
project-relative; original source paths in historical evidence are retained.
Refreshes require the explicit version-checked replacement procedure below.
Promotion alone does not enable updates; the separate daily dependency
configuration described below controls operational execution.

Web-ready exports belong under `web/`, derived from these authoritative NetCDFs.

## Initial NRT extraction and daily-cycle integration

`bin/submit_cnrfc_basin_grid_nrt.py` inventories the common daily forcing/model
record (dry-run by default; `--submit` submits extraction and a dependent audit).
The initial single-year pilot uses the published static weights. It never mixes
Retro and NRT inputs or publishes automatically. The annual extractor accepts
`--stream nrt`; default Retro behavior is unchanged. Source identities are
checked during extraction and again before consolidation, so concurrent source
revisions block acceptance rather than create mixed-revision results.

Promote only after reviewing the NRT assembly audit using the same publisher;
the plan's stream selects the separate NRT output directory. Partial beginning
and current months have daily records only, not monthly estimates.

Daily automation runs after successful CNRFC daily NWM execution, which follows
the forcing/subset dependencies. Source summaries must already be available.
Compare input receipts for all existing dates, recompute changed/added dates
and affected complete months, and retain unchanged records. Do not append only:
the NWM rewind can revise earlier days. Publish staged complete files under a
collection lock after validation; leave the previous publication intact on
failure. Test both a no-change cycle and a revised-day cycle before adding the
dependency to the daily runner. The initial extractor currently fails closed
on changed cached months and requires a fresh work directory for those changes.

Revision-aware staging is available through
`bin/submit_cnrfc_basin_grid_nrt.py --reuse-from <accepted-campaign> --submit`.
It creates a fresh campaign, copies only verified unchanged month checkpoints,
and recomputes whole affected months when source size/mtime, day coverage, or
weights change. This handles daily revisions and monthly-source-only revisions;
missing or corrupt checkpoints are recomputed rather than reused. File
size/mtime are the revision signal: writers must not preserve both while
changing content. Neither append-only behavior nor a fixed lookback is used.

The first NRT collection is published under
`timeseries/outputs/cnrfc/nrt/forecast_basins/`. The isolated SLURM test
`slurm/test_cnrfc_basin_nrt_updates.sh` replays an unchanged cycle and simulates
one revised May 2026 input by changing a copied prior receipt (not live data).
It checks that only May is recomputed and all resulting values match the
publication. This tests invalidation/recomputation, not propagation of altered
scientific values. Extension and safe-publication tests subsequently passed in
5342457; operations are configured as described below.

## Version-checked publication replacement

`promote_basin_grid_history.py --execute --expected-manifest-sha256 <hash>`
allows replacement only if the existing manifest still has that SHA-256 under
the collection lock. Basin identities, geometry, starting date and nonshrinking
coverage are checked. Unexpected additional products in the directory block
replacement. Mutable source receipts are rechecked immediately before switching.

The publisher stages and checksums the complete new collection in a sibling
version directory, then atomically replaces a relative symlink at the canonical
collection path. New publications use this layout. Previous versions remain
at the path recorded as `retained_previous_directory` in the new manifest;
they are not deleted. Readers keep the same canonical file paths.

The initial live Retro/NRT collections were plain directories. Replacement
of such legacy directories attempts Linux `renameat2(RENAME_EXCHANGE)`, but the
cluster filesystem rejected this operation in test 5342452. It fails closed,
without a delete/rename fallback. Those live directories therefore require a
separate controlled one-time migration before routine replacement is enabled;
the isolated test did not migrate them. They have since been migrated under
their publication locks by `bin/migrate_basin_publications.py`, preserving data
and checksums. The one-time switch has a brief path gap with rollback on errors;
subsequent updates are atomic symlink replacements. Migration evidence is in
`timeseries/status/publication-layout-migration.json`.
This provides an atomic namespace switch, not a guarantee of persistence after
storage failure. Readers needing a multi-file snapshot should pin the directory
or verify the manifest/checksums, since separate opens may straddle an update.

`slurm/test_cnrfc_basin_publication_update.sh` creates an isolated publication
through November 14, 2026, extends it through November 15, and compares all
variables against the accepted publication. It tests stale-version rejection,
an injected pre-switch failure, retry, and retention of the prior directory.
It uses existing archive dates as a replay; live products are never replaced
by this test. Review its report before enabling daily-cycle publication.

## Daily operational dependency

`config/basin_timeseries_daily.json` enables CNRFC gridded NRT updates. The model
submission scheduler adds `slurm/update_cnrfc_basin_timeseries.sh --publish`
with `afterok:<model-job>` and invalid-dependency cancellation. Submission is
deduplicated per model job; other domains are unchanged. Existing scheduled
model jobs are not modified retroactively. No separate cron line is needed.

The worker scans the full common record from the published starting date,
rejects gaps/regression, reuses unchanged month receipts, and recalculates
affected months. It supports year boundaries. No-change cycles validate the
publication and skip rewriting it. Changed cycles re-audit source identities,
coverage and output hashes before version-checked replacement. An independent
cycle lock prevents concurrent updates; failures leave the accepted publication
intact. Source updates preserving both size and mtime are outside the revision
detection contract. A running source revision can cause a safe failure requiring
the next cycle/retry rather than acceptance of mixed inputs.

Status and per-model submission receipts:
`timeseries/status/cnrfc/nrt/forecast_basins/`. Job-specific evidence and reusable
checkpoints remain under `timeseries/work/cnrfc-daily-<job>/`. Do not remove the
campaign referenced by the current publication manifest. Old retained versions
need explicit cleanup review; no automatic deletion is enabled. The live
no-change check 5343167 passed. Routing local inflow is not yet a daily product.

## Routing companions and combined publication

`bin/promote_cnrfc_local_inflow.py <accepted-campaign>` adds three audited routing
NetCDF files to each stream's versioned collection without changing its gridded
files. Run through `slurm/promote_cnrfc_local_inflow.sh` because the full hourly
archive is large. Routing weights are preserved under the collection's static
`routing_weights/` directory. Each stream is switched atomically; if one fails,
the successfully promoted stream remains accepted and a retry verifies/reuses it.

The main manifest retains `files` for gridded data and references
`routing-manifest.json` for routing files and their separate coverage, hashes,
source campaign and units. `routing-assembly-audit.json` preserves acceptance
evidence. Routing sources are rechecked for revision before publication.

The web default is **`total_local_inflow_unscaled`**, not the internally scaled
`total_local_inflow`. Publish the basin's `mapped_area_fraction` as metadata;
the scaled estimate and factor remain available internally. Daily/monthly local
inflow is a mean rate in m3/s, not precipitation depth or routed discharge.

Future gridded daily updates explicitly retain all accepted routing companions
using hardlinks between immutable versions rather than recopying the hourly
history. Companion names and size/mtime identities are checked; unexpected files
still block replacement. Therefore neither gridded nor routing data should ever
be edited in place. Routing coverage can lag gridded coverage until a separate
routing update is implemented; web consumers must use each product's recorded
coverage rather than assume the main manifest end date applies to everything.
This promotion does not upload a web collection or enable daily routing updates.

Promotion 5344264 completed both streams. The combined-layout regression test
5344272 passed: a gridded replacement retained the routing files with identical
inodes/checksums (no hourly-history recopy), preserved the unscaled web default,
and left the live publication untouched. The canonical collections are ready
to serve as sources for a combined basin web pilot.

## Combined gridded/routing daily rollout

`slurm/update_cnrfc_combined_timeseries.sh` is a separate runner; the already
queued gridded job is not altered. It stages the gridded update without
publication, scans routing input receipts, recomputes affected calendar months,
and then switches the complete collection once. A revision in a CHRTOUT
00–23 UTC file can affect its own UTC day and the preceding day's 00 UTC
endpoint; both months are invalidated when this crosses a month boundary.
New days invalidate their month as well. Hourly results are patched into the
existing NRT series; daily/monthly means are rebuilt from those hourly rates.
Both totals, the unscaled components, and coverage metadata are retained.
Small float32 rounding differences from the initial float64 reductions are
allowed within the tested 1e-6 relative / 1e-5 m3/s absolute tolerance.

Routing and gridded source identities are checked again immediately before
publication. A failed stage or changed publication leaves the live collection
untouched. The combined runner has its own cycle lock and uses the same final
publication lock/version check as the gridded path. Status is recorded in
`timeseries/status/cnrfc/nrt/forecast_basins/combined-latest.json` with immutable
job evidence under `timeseries/work/cnrfc-combined-<job>/cycle.json`.

The isolated routing replay test 5344458 passed no-change, stale-receipt
revision, and archived one-day extension cases without modifying sources.
First live job 5344464 depends on both that test and existing gridded job
5343418. `config/basin_timeseries_daily.json` pins this live acceptance and test
report. The scheduler selects the combined runner for future model submissions
only after both reports pass; until then it retains gridded-only behavior.
No existing SLURM dependencies or crontab entries were changed. No automatic
deletion of retained publication versions or source-receipt campaigns occurs.

## Combined basin web pilot

`bin/build_web_basin_pilot.py` exports accepted, version-pinned Retro and NRT
collections without changing their data or operational schedules. Submit with
`slurm/build_web_basin_pilot.sh --output web/publications/timeseries/<release>`.
The initial pilot (job 5344550) selects nine basins, including ZNRC1 and the four
basins with more than 5% unmapped routing area, from October 1, 2025 through
November 15, 2026. Its release is
`web/publications/timeseries/cnrfc-basins-pilot-v1-20251001-20261115/`.

The self-contained folder contains `catalog.json` and hourly/daily/monthly
layers, each with `collection.json`, basin polygons, and one gzip CSV per basin.
The `Basin` string key joins polygons to asset `featureId`; CSV rows use explicit
UTC interval bounds and a `stream` column. Streams must not overlap. The
exporter verifies accepted source hashes, units, matching gridded/routing bounds,
component sums, gzip roundtrips, and source stability before writing acceptance.
Only complete source periods are exported. April 2026 monthly values are absent
because neither stream contains that complete month; metadata enumerates this
gap and readers must not interpolate it. Daily/hourly records cross the handoff
without that monthly omission.

Daily/monthly variables are precipitation depth (mm per interval), temperature
(K), column soil water and SWE (mm), and unscaled surface, groundwater and total
local inflow (m3/s). Hourly assets contain the three local inflow variables only.
Total local inflow is `qSfcLatRunoff + qBucket`, not routed outlet discharge.
`mapped_area_fraction` is polygon metadata for routing only; no inverse-coverage
correction is applied to published values. Scaled estimates remain internal.
CSV values have four decimal places; missing values must never be parsed as zero.

This is a new polygon adapter pilot following the hydromet-map feature-time-series
contract, not an assertion that the station adapter supports it unchanged.
`reference-records.json` provides sample records, transitions and gaps for review.
Local acceptance is separate from HTTPS/Globus transfer and browser validation.
The builder does not upload, replace existing web collections, or enable web cron
publication. Geometry, asset sizes/checksums, units, support and time semantics
travel together in the release for the map maintainer's review.

Pilot 5344550 completed in 24 seconds and passed the local acceptance checks.
Each basin has 9,864 hourly records, 411 daily records and 12 complete monthly
records. Hourly/daily coverage is continuous across the April 17 stream handoff;
the documented April monthly gap is the only internal monthly gap. The package
contains 27 gzip CSV assets and is approximately 19 MB including polygon geometry
repeated in the three self-contained layers. Largest hourly CSV gzip: 149 KB.
Browser integration and hosted transfer remain untested.

### Web pilot v2 refinements

The map-side v1 review independently checked all 27 assets and 92,583 rows.
V2 keeps the wide CSV layout and data definitions, but shares one minified
`features.geojson` across the three resolutions. No polygon coordinates are
simplified. `geometry.sha256` / `provenance.publishedGeometrySha256` identify
the published GeoJSON; `provenance.sourceGeometry` separately identifies the
internal GPKG. Manifest/configuration references have explicit project-relative
bases, hashes and `downloadable: false`. Basin names preserve the GPKG `Descript`
field; asset IDs are stable and `mediaType` is `text/csv` despite file gzip.

Physical checks run before rounding: precipitation, SWE, soil storage and local
runoff additions must be nonnegative; absolute air temperature must be positive.
Missing/nonfinite or out-of-range source values reject the release with a reason,
leaving the original NetCDF unchanged. No clipping or zero replacement occurs.
Local runoff's positive sign means addition into the channel, not signed routed
discharge. No universal upper bounds are imposed.

Metadata now describes spatial denominators precisely: gridded means divide by
finite grid/polygon intersection area in the full-grid or active-land support,
requiring at least 99% finite area of that support. They do not divide by the
entire polygon area regardless of missing/model-inactive cells. Routing uses a
weighted sum, not an area mean or coverage-corrected extrapolation. Temporal
reductions require complete intervals; monthly forcing uses its native summary
checked against daily reductions, while model monthly means use complete daily
series and routing means use complete hourly series.

The supplied local forecast areas are not expanded to total upstream watersheds;
individual incremental/full-upstream classification and nesting remain unverified.
`reader-examples.json` contains explicitly synthetic unit conversions, zero,
missing/invalid values, midnight endpoint assignment and expected line breaks.
Examples do not add synthetic records to published data. Build job 5344835 targets
`web/publications/timeseries/cnrfc-basins-pilot-v2-20251001-20261115/`;
its acceptance report is the local build gate, not browser/HTTPS acceptance.

V2 completed in 25 seconds with local acceptance passed. Independent inventory
checks verified all hashes/sizes and confirmed unchanged polygon coordinates.
The release is 3,556,911 bytes (about 3.6 MB), including 2,280,985 bytes of shared
geometry. Eleven focused tests passed. The source NRT publication advanced between
v1 and v2: changed CSV values are confined to November 9–15, 2026, while timestamps,
Retro records and monthly payloads are unchanged. Both source manifest identities
are retained in their respective releases; this is not a claim of byte-identical
data between the two pilots. V2 uses the newly accepted gridded/routing snapshot.

### V2 integration review and numerical release note

The map-side v2 review passed all 35 inventory hashes/sizes, nine valid polygons,
27 gzip CSVs and 92,583 records, including interval, join, coverage and reduction
checks. No further data-format revision is required before browser integration.
Hosted transport and independent scientific validation remain separate gates.

Numerical differences from v1 are a **source snapshot refresh**, not a new
basin weighting or web-export calculation. Gridded update 5343418 published a
recomputed November 2026 after the common record extended through November 16;
April–October checkpoints were reused. Combined update 5344464 then published
recomputed November routing series while reporting the gridded collection
unchanged. Their job-specific evidence is
`timeseries/work/cnrfc-daily-5343418/cycle.json` and
`timeseries/work/cnrfc-combined-5344464/cycle.json`.
The v2 pilot still ends on November 15, but contains the refreshed values within
that fixed range. This records the immediate publication lineage, not an
attribution of every numerical change to a particular upstream provider revision.

Across the nine pilot basins, changed records lie on November 9–15. Maximum
absolute serialized differences include daily precipitation 6.7449 mm,
temperature 1.9955 K, soil water 0.8583 mm, SWE 0.7436 mm, hourly total local
inflow 6.3595 m3/s and daily total local inflow 0.6181 m3/s. These are revisions,
not rounding tolerances. Monthly payloads, Retro records and timestamps are
unchanged. The respective release manifests retain the old/new source hashes.

Keep the existing caveats during integration: these are supplied local forecast
areas with unverified nesting/incremental-versus-full-upstream classification;
local inflow is not routed discharge at the basin outlet. Preserve v2 as the
reviewed artifact rather than modifying its checksummed contents in place.

V2 was uploaded unchanged to
`https://cw3e.ucsd.edu/hydro/hydro_ops/timeseries/cnrfc-basins/pilot-v2/catalog.json`.
Deployment receipt: `web/work/deployments/20261117T054339Z-803f70179f1b/`.
The ordered Globus deployment reached `published` after verifying all inventory
files against their public HTTPS bytes. No existing publication files were deleted.
Sample catalog, geometry and CSV-gzip responses returned HTTP 200 with CORS `*`;
gzip assets had no HTTP Content-Encoding (client-side file decompression applies).
Browser integration remains the next acceptance gate. Failure-only Globus email
notifications were retained; cron publication settings were not changed.

## Hourly basin precipitation and temperature

`bin/extract_cnrfc_hourly_basin_forcing.py` reads hourly CNRFC forcing and applies
the same validated `forcing.npz` area weights as daily/monthly extraction. It
creates `basin_forcing.hourly.nc` with all 374 basin IDs, precipitation depth
`precipitation_mm` (RAINRATE * 3600, mm per one-hour interval), and
`temperature_K`. It does not manufacture hourly detail from daily summaries.
Float64 calculations are serialized as compressed float32, with UTC time bounds.
At least 99% finite supported area is required for each variable and basin;
the denominator is finite intersected grid area, as in the existing means.

Records use interval-end semantics: day D uses D 01 UTC through D+1 00 UTC.
The extractor reads the next calendar-day forcing file for that closing endpoint,
while excluding the initial 00 UTC. Explicit timestamps must be complete, unique
and hourly. Forcing lat/lon must exactly match the accepted grid. Inputs are
checked for revisions before/after extraction; geometry/weight hashes are checked.
Daily sums of precipitation and means of temperature must match the pinned
accepted daily basin archive within 0.01 mm and 0.002 K. A mismatch fails closed
for investigation rather than changing either archive silently.

Pilots 5345199, 5345200 and 5345201 passed April 1–2, 2025 and both sides of
the April 17, 2026 stream handoff, taking 9–10 seconds each. Maximum differences
were 0.000001854 mm and 0.00001699 K. Pilot evidence is under
`timeseries/work/hourly-forcing-pilot-v1/`. Consolidation is also tested on these
bounded results (5345216).

Full-history extraction array 5345204 has 49 annual/stream tasks, at most eight
concurrent tasks with eight allocated CPUs each (64 CPUs maximum). Calculations
within a task are serial/bounded-memory; parallelism is across years. Coverage
matches the current basin archive: Retro January 2, 1979–April 16, 2026, and NRT
April 17–November 16, 2026. Campaign:
`timeseries/work/hourly-forcing-history-20261117T061033Z/`.
The dependent audit/consolidation 5345214 verifies source receipts, hashes,
units, basin order and complete time continuity, then writes one hourly file
per stream under the campaign's `time-series/` directory.

These jobs are staged extraction, **not live publication**. Existing daily/monthly
gridded and hourly routing archives remain untouched. Once consolidation passes,
add hourly forcing as a preserved companion in atomic archive publication and
the revision-aware daily runner, then expose these two additional hourly columns
in the web export. Until those integrations are verified, neither operational
hourly-forcing updates nor web publication are enabled. An accepted audit alone
must not be reported as an archive/web cutover.

The initial history array passed 48 of 49 shards. Retro 2021 had a maximum
temperature difference of 0.0010487541 K, narrowly exceeding the initial 0.001 K
gate; precipitation passed. The user accepted this magnitude. The temperature
gate is now 0.002 K, with the 0.01 mm precipitation gate unchanged. This is an
approved acceptance tolerance, not a claim that the discrepancy's physical or
numerical cause has been diagnosed. New reports record the applied thresholds.
The failed report and original plan are retained; a separate retry campaign
reuses all 48 accepted shards and recomputes only 2021 before consolidation.

The 2021 retry 5353387 passed. Consolidation 5353388 completed the Retro portion
but stopped on a changed NRT receipt for November 17, 2026, whose 00 UTC record
closes November 16. The other hours in that calendar file are outside this
extraction. `bin/refresh_cnrfc_hourly_basin_endpoint.py` provides a bounded repair:
verify the prior output hash and unchanged weights/grid, other input receipts and
daily reference; recompute the single closing record; require exact equality to
the stored float32 basin values. If equal, retain the data by hardlink in a new
candidate and update only the verified receipt, preserving the prior report.
Any actual value difference or additional source revisions triggers full NRT
re-extraction, not an unchecked receipt refresh. Missing/invalid endpoints or
changes during verification fail closed.

Refresh 5353523 confirmed both precipitation and temperature are float32-identical
for all 374 basins; no NRT recomputation was necessary. Consolidation 5353524
follows in `timeseries/work/hourly-forcing-endpoint-refresh-20261117T185027Z/`.
This reuses the accepted Retro shards and does not switch live publications.
Consolidation 5353524 passed in 30 seconds: 414,528 Retro hourly records
(532,727,885 bytes) and 5,136 NRT hourly records (5,868,384 bytes), for all
374 basins. The Retro checksum matches the previously completed Retro portion.
These are accepted staged products; companion promotion, revision-aware daily
integration and hourly web-export expansion remain separate steps.

## Hourly archive promotion and daily integration

Promotion 5353568 added `basin_forcing.hourly.nc` to both canonical stream
collections, with `hourly-forcing-manifest.json` and `hourly-forcing-audit.json`.
Both streams' accepted gridded statistics and routing files were preserved by
hardlink in a new immutable generation. Previous generations are retained.
Initial promotion checks source receipts, weights, basin order, file hashes and
agreement of hourly/daily coverage before switching each stream atomically.
The grids remain authoritative for the same 374 CNRFC forecast basins; no
recalculation of existing daily/monthly products is implied.

`src/hydro_ops/basin_hourly_archive.py` stages incremental hourly forcing updates.
It checks receipts for new/revised forcing files and invalidates both sides of
a midnight boundary. It re-extracts affected months, also including months
revised by the gridded updater, and compares reductions against the *staged*
daily gridded candidate (not a stale live version). Unchanged months are copied
from accepted basin series, without rereading the grids. Missing timestamps,
insufficient coverage, changed weights or mismatched daily reductions fail closed.

The combined daily runner stages gridded, routing and hourly forcing candidates
before one version-checked publication switch. The gridded publisher preserves
hourly companions even when the hourly updater is disabled, and rechecks hourly
source receipts when a new candidate is provided. Dedicated incremental replay
and companion-preservation reports gate enablement via `hourly_forcing` in
`config/basin_timeseries_daily.json`. No separate cron line is needed: the existing
CNRFC model-success dependency submits the combined updater.

Test 5353569 exercises no-change, simulated stale-receipt revision and archived
one-day extension, with exact comparison to accepted float32 series, followed
by an isolated gridded-publication replacement verifying routing/hourly companions
remain unchanged. Replay tests never mutate source grids or live publications.
The full historical Retro/NRT hourly series remain internal products. The v3
web pilot publishes hourly data from October 2025 (including both streams), as
described below; this supersedes the earlier NRT-only working preference.

Replay/preservation job 5353569 passed all checks: no-change 0.07 seconds,
May revision 94.6 seconds, and November one-day extension 47.4 seconds. Both
changed candidates exactly matched accepted hourly float32 values. An isolated
gridded replacement preserved all routing and hourly-forcing companion inodes
and checksums. `hourly_forcing.enabled` is now true, with both job-specific test
reports required by the combined runner. Live combined commissioning 5353594
uses the same runner and publication gate as daily operations. No crontab
installation or web upload is part of this change.
Live commissioning 5353594 completed in 3 seconds, reporting all three products
unchanged through November 16, 2026. It exercised the enabled operational path
without unnecessary publication. Changed-source behavior is covered by the
isolated replay tests, not by this no-change commissioning run.

## Combined web pilot v3: bounded history, no year partitions

The pilot exporter now includes hourly precipitation depth (mm per hour) and
temperature (K), alongside the three unscaled local-inflow rates. Daily and
monthly retain the seven existing variables. Each basin has exactly one gzip
CSV per resolution; years and Retro/NRT streams are not separate files.
Default publication windows are hourly from 2025-10-01, daily from 2015-10-01,
and monthly over the full available archive. `--end` is an inclusive UTC day;
`--start` optionally overrides all three lower limits for small tests.
The internal NetCDF archives are not trimmed. Explicit bounds, row-level stream
provenance, overlap rejection and gap metadata are retained. April 2026 monthly
data remain absent rather than combining incomplete source-stream months.

Sizing experiment 5353991 measured nine representative basins: hourly from
October 2025 is 124–200 KB gzip per basin, daily from October 2015 is 87–125 KB,
and full-history monthly is 16–20 KB. Full-history hourly would be 5.4–8.7 MB
gzip (36–37 MB decoded), so the bounded web window avoids that browser burden.
The pilot keeps the same nine basins as v2, with accepted source hashes checked
including the newly promoted hourly-forcing manifest. Export does not upload,
replace the hosted v2 collection, or enable automatic web publication.

```bash
source bin/project_environment.sh
sbatch slurm/build_web_basin_pilot.sh \
  --output web/publications/timeseries/cnrfc-basins-pilot-v3-20261116 \
  --end 2026-11-16
```

Build 5354101 completed in 42 seconds and passed source-hash, bounds, stream
overlap, component-sum, CSV round-trip and source-stability checks. The local
release above contains nine basins, 27 gzip CSVs and 5,032,872 total bytes.
Per basin: 9,888 hourly records (124–199 KB gzip), 4,065 daily records
(86–124 KB), and 572 monthly records (16–20 KB). An independent metadata/hash
check confirmed continuous hourly/daily coverage and the exact Retro/NRT
handoff; the known April 2026 monthly gap remains explicit. Upload and browser
validation of v3 are still pending; hosted v2 is unchanged.

The subsequent authorized v3 upload completed through deployment
`web/work/deployments/20261117T200428Z-df2bf14e7b27/`. All 36 published files
were verified over HTTPS against their accepted hashes, with payloads before
metadata and catalog. The public entry point is
`https://cw3e.ucsd.edu/hydro/hydro_ops/timeseries/cnrfc-basins/pilot-v3/catalog.json`.
Hosted v2 was not modified and no remote files were deleted. Globus notifications
remain failure-only. Browser integration feedback for v3 is still pending.

## Alternative hourly basin-forcing comparisons

`bin/compare_basin_hourly_forcing.py` compares an alternative gzip CSV with
`Date`, `T2D` (Celsius), and `PREC` (hourly depth in mm) against accepted
`basin_forcing.hourly.nc` snapshots. Use
`slurm/compare_basin_hourly_forcing.sh --alternative <csv.gz> --output <new-dir>
--basin GYRC1` for the historical read. This is diagnostic only: neither the
archives nor web publications are modified.

The initial comparison assumed alternative timestamps were UTC interval-end
labels. The user subsequently confirmed that the GYRC1 alternative labels the
start of the hour: use `--alternative-labeling start` to add one hour before
joining, grouping, or fitting trends. Our series uses the explicit upper time
bound and converts K to Celsius. The default `end` remains available for other
files already labeled at interval ends.
The exporter rejects duplicate timestamps, pairs common hours, excludes missing
or invalid values, and uses fully complete common October–September water years
for climatologies and trends. Alternative temperatures outside -100 to 70 C and
negative precipitation are flagged invalid, not clipped. A missing precipitation
hour excludes its water year from both variables' annual/climatological sample,
keeping the comparison sample consistent. The report includes excluded years.

Outputs include matched hourly CSV, monthly and annual statistics, seasonal and
diurnal climatologies, timestamp-shift diagnostics, descriptive OLS/Theil–Sen
trends, and four PNG figures. All differences are ours minus alternative.
Hourly correlations are also tested after adding residual shifts of -12 to +12
hours *after* the declared timestamp normalization; these tests do not silently
change the main comparison. Updated cycle plots contain only the two aligned
source series and their single difference, with no third diagnostic series.
The corrected GYRC1 figures and statistics are in
`timeseries/work/gyrc1-alternative-forcing-20261117-aligned/`; these supersede
the unaligned diagnostic plots in the earlier comparison directories.
Trend slopes are descriptive, not significance
tests or climate attribution, and equivalent historical basin geometry/weighting
is not assumed solely from matching basin IDs.

### WWBC1 noon precipitation diagnostic (2026-11-17)

**Unresolved scientific issue, not an extraction defect:** inspection of the
aligned WWBC1 comparison found a one-hour PRISM precipitation window mismatch.
`prism_support_production.py` selects endpoint labels D-1 12 through D 11 for
the PRISM product ending at D 12. With backward-accumulated precipitation,
the physical PRISM day instead requires D-1 13 through D 12. The same selection
appears in the NRT support adapter and multiple window callers/assemblers;
fixing one assertion alone would not fix the workflow. Existing constraint
audits validate the selected (misaligned) windows and do not detect this issue.

Read-only jobs 5358095/5358097 decomposed the historical noon peak and traced
four events to native NLDAS and published CNRFC grids. Job 5358095 wrote the
numerical diagnostics but its initial plot failed; 5358097 reran that diagnostic
with the plotting error fixed and completed the source trace. The recomputed
basin means agree with the rounded comparison CSV to within 0.000005 mm.
There are 53 noon values above 10 mm in complete WY1980–2023. The largest day
accounts for only 1.5% of all noon rain; the largest 100 account for 38.5%.
The noon excess is strongest before 1996 but later examples also occur.

On 1991-10-26, native nearest-donor basin rainfall decreases from 16.96 mm at
11 UTC to 15.75 mm at 12 UTC, while published rainfall jumps from 5.65 to
46.60 mm. Its effective adjustment switches from roughly 0.33 to 2.96 at the
misassigned window boundary. The aligned alternative has 4.49 mm at noon.
A basin-level timing diagnostic retaining the inferred PRISM target total but
using the correct native 13–12 endpoint window yields 4.44 mm at noon; analogous
diagnostics give 0.80 vs published 25.71 mm on 1989-09-29 and 0.18 vs 17.08 mm
on 1981-12-29. These are diagnostic estimates, NOT accepted spatial production
replays or repaired products. Old source-window NetCDFs have been retired;
retained production diagnostics establish the source/PRISM-date lineage.

Evidence, ranked dates, source traces and figures:
`timeseries/work/wwbc1-noon-diagnosis/`. No operational code, forcing, model
output, schedules or publications were changed during this diagnosis.
Next work needs a coordinated endpoint-aware precipitation-window correction,
tests of neighboring days and calendar assembly, and a scoped spatial replay
before deciding the archive repair extent. Do not simply clip noon values or
shift already-constrained files; other hours' allocation changes as well.

Authoritative conventions:
[NASA NLDAS README, Table 3 and hourly backward accumulation](https://hydro1.gesdisc.eosdis.nasa.gov/data/NLDAS/NLDAS2_README.pdf),
[PRISM day-ending 12 UTC definition](https://data.prism.oregonstate.edu/PRISM_datasets.pdf).

## Aligned forcing/model archive refresh — December 2026

The November 17 basin archives predate the forcing-window repair and aligned
model reruns. Rebuild all 374 basins with the existing validated sparse weights:
daily/monthly precipitation, temperature, column soil water and SWE; hourly
precipitation/temperature; and hourly/daily/monthly local inflows. Retain both
scaled and unscaled local inflows, with unscaled values the web default.
Explicit model roots select `aligned_fourfield_retro_v1` and
`aligned_fourfield_nrt_v1`; do not read the superseded canonical Retro outputs.

Scope: Retro January 2, 1979–April 17, 2026 and NRT April 18–November 17, 2026.
The old archive handed over on April 17. Its removed NRT day must be covered
by the newly accepted Retro archive before shifting the NRT start. Complete
calendar months only remain the monthly policy; the split April month remains
absent rather than being represented by an incomplete monthly average.

Acceptance is defined before processing: continuous accepted model segments;
required daily/hourly sources including terminal midnight; unchanged geometry
and weights; existing finite-value, area-coverage, units, time-bound and
hourly/daily/monthly consistency checks; source identities unchanged through
consolidation; all three companion products updated together at promotion.
Keep old collections until atomic compare-and-swap publication succeeds.
Existing coverage/scaling limitations remain accepted; no new basin geometry
or hydrologic calibration is part of this refresh.

Campaign: `timeseries/work/aligned-model-refresh-20261203/`. Use the maintained
bounded controller, at most 256 extraction CPUs, independently resumable year
shards, 44-hour controller budget and no automatic correctness retries. A failed
gate stops dependent publication, preserves accepted work and records its
blocker. Assemble and promote automatically after acceptance; keep cron paused.

Controller **5622850** manages 153 bounded stages (49 stream/year shards per
product, source preflight, four consolidations, and combined promotion). Grid
workers request 16 CPUs per year with eight month workers; routing requests
four CPUs per year; hourly forcing requests eight CPUs per year. Each type is
limited to eight concurrent jobs within the shared 256-CPU ceiling. Publication
updates all companions together, first Retro then NRT, and requires explicit
accepted Retro coverage for the shifted handoff. The web raster refresh runs
independently because it reads accepted gridded model output directly.

The first controller stopped before extraction: preflight 5622856 passed, but
SLURM removed that completed job from its live queue before controller 5622850
polled it. This site's `squeue -j <expired-id>` returns an error, preventing the
controller from using the successful `sacct` result. The shared controller now
queries the live queue without the job filter and retains only requested IDs.
Live/requeued states still override terminal accounting; genuinely missing jobs
remain unknown, and real scheduler outages still block submissions. Focused
regression tests cover all three cases. Controller **5625831** resumes the
unchanged campaign/state and accepted preflight, without repeating numerical
work or weakening publication acceptance.

Controller 5625831 successfully recovered SLURM accounting, but all 98 grid/
routing workers failed during imports because its generic Python interpreter
lacks GeoPandas. No numerical work or publication occurred. The maintained
basin SLURM scripts already use the Miniforge base interpreter, which has the
required geospatial stack; the corrected campaign explicitly uses that same
interpreter for every basin task rather than installing or changing packages.

`campaign-v2.json` / `state-v2.json` retain the passed source preflight and keep
the original failed state as evidence. A compute-node environment gate imports
the extraction and assembly modules before work starts. NRT 2026 grid and
routing extractions gate all remaining years, preventing another full sweep
of common startup failures. The existing numerical acceptance checks remain.
Controller **5627285** requests eight hours, fitting before the maintenance
cutoff. Guarded continuation **5627286** is eligible after December 4, 2026,
09:00 local time and its predecessor ends; it does nothing if already complete
and refuses to retry a campaign requiring correctness review. This follows the
actual SLURM maintenance reservation (December 3 09:00–December 4 09:00).

The environment gate caught an unnecessary import in the check itself:
`repair_transaction.atomic_json` pulls HDF5 writer dependencies absent from the
basin environment. The check now uses the same lightweight JSON writer as the
basin tasks and imports the complete campaign action module too. Controllers
5627285/5627286 were superseded before extraction; their gate failure remains
recorded. The authoritative restart uses `campaign-v3.json` / `state-v3.json`;
current controller IDs are in `submission.json` under `environment_fixed_v3`.
No dependencies were installed and no global Python environment was changed.

### Accepted archive and hosted CSV refresh (December 3, 2026)

Controller 5627290 completed all 154 stages and published both internal streams.
The authoritative receipt is
`timeseries/work/aligned-model-refresh-20261203/publication.json`.
Retro ends April 17, 2026; NRT begins April 18 and extends through November 17.
The redundant maintenance continuation 5627291 was cancelled after completion.

Job 5642373 refreshes the existing nine-basin hosted CSV collection at its
unchanged `timeseries/cnrfc-basins/pilot-v3/` URL. Hourly coverage starts
October 1, 2025, daily coverage starts October 1, 2015, and monthly coverage
retains the full available archive. It does not expand basin membership or
activate operational cron. Reader metadata derives the stream boundary from
the accepted NRT archive rather than the previous hardcoded April 17 date.

Scope and acceptance: rebuild compressed CSVs from the accepted archives,
validate source identities, time bounds, component sums and round-trip values,
require unchanged asset membership with no coverage regression, then publish
payloads before metadata/catalog and verify the hosted files. Partial monthly
intervals remain omitted rather than fabricating a complete month. The job uses
8 CPUs on shared-128 with a one-hour budget; transfer polling stops after
45 minutes, retaining the deployment state for resumption. No numerical archive
work is repeated. Job-specific results and the resumable deployment reference
are under `web/work/basin-aligned-refresh-20261203/`; submission alone is not
proof of remote publication. The publication folder is
`web/publications/timeseries/cnrfc-basins-aligned-refresh-20261203/`.

Publication completed in retry **5642386**. The first attempt had accepted the
CSV data but stopped before transfer because the upload inventory omitted the
acceptance report itself; the retry reused the accepted collection and included
that report. Deployment `20261203T151039Z-ce63997a9f24` reached `published` after
payload, metadata and catalog transfers, public HTTPS verification and owned
cleanup. The release contains 36 files (5,035,838 bytes), including 27 gzipped
basin CSVs. Hourly/daily coverage ends at November 18 00 UTC (November 17 data);
monthly coverage ends at November 1 (October data), with April 2026 explicitly
absent because the stream handoff divides that month. No old online release
folder was added. Thirteen focused exporter tests and Ruff passed.

### WWBC1 diurnal confirmation after aligned repair (December 3, 2026)

Read-only diagnostic 5642413 compared the accepted hourly basin archive against
the preserved pre-repair comparison on the same 385,704 interval-end timestamps
(WY1980–2023). Time labels were derived from the upper time bound, not the
NetCDF midpoint. Mean 12 UTC precipitation fell from 0.191576 to 0.097167 mm/hour;
its ratio to the mean of 11/13 UTC fell from 2.087 to 1.012. Overall mean hourly
precipitation changed by only -0.0019%. The former 1991-10-26 noon spike fell
from 46.59754 to 4.44733 mm (aligned alternative: 4.4909 mm).
Separate 1981–2001, 2002–2020, 2021–2025 and 2026 profiles show no analogous
12 UTC peak. The 1979–1980 monthly-constrained period still has a noon feature;
it predates daily PRISM and was intentionally left outside the daily-window
repair. This basin diagnostic confirms removal of the identified diurnal
artifact, not uniform verification of every grid cell or individual storm.
Evidence and comparison figure:
`timeseries/work/wwbc1-diurnal-recheck-20261203/`.

### All-basin V3 expansion and daily hook recommissioning (December 5, 2026)

The accepted internal Retro/NRT archives already contain all 374 basins. Expand
the existing V3 hosted collection to that complete membership without changing
its variables, coverage fractions, unscaled local-flow default, four-decimal
CSV serialization, gzip encoding, or history limits (hourly October 2025 onward,
daily October 2015 onward, all complete monthly records). Job 5674127 builds
and transfers the expanded pilot at the existing pilot-v3 destination, retaining
all nine prior basin IDs and requiring no coverage regression. It uses accepted
history through November 17; the separate catch-up does not delay this expansion.
Workspace: `web/work/basins-all-20261205/`; output:
`web/publications/timeseries/cnrfc-basins-all-v3-20261205/`. Transfer remains ordered
payload/metadata/catalog with HTTPS verification and owned cleanup.
`bin/build_web_basin_pilot.py --all-basins` selects matching membership from both
accepted stream manifests rather than maintaining a second basin list.

The daily model launcher already has the CNRFC combined-extraction dependency.
Recommission it using `timeseries/work/daily-recommission-20261205/`: catch-up
5674125, dependent repeat 5674126, and automatic activation review 5674130.
The hook is temporarily disabled until catch-up publication and unchanged repeat
pass. Preserve all existing numerical checks, atomic combined publication, and
routing/hourly-forcing companions. No separate cron row is added. A missing
configured combined gate now defers submission rather than silently falling back
to gridded-only extraction.

One necessary revision-detection correction redirects receipts referencing the
promoted `aligned_fourfield_nrt_v1` model campaign to canonical NRT output paths.
Recorded sizes/timestamps are retained, so changed canonical files trigger
recomputation; the preserved campaign copies cannot hide a new revision. Reused
grid checkpoint receipts are written with the canonical paths, and routing
receipts follow the same policy. New extraction already reads canonical files.
Focused tests: 19 passed. Catch-up/repeat request 32 CPUs each on shared-128,
two-hour ceilings; all-basin web expansion requests 16 CPUs/two hours. No
reservation. Failure leaves extraction disabled with evidence retained; no
unbounded retries or model reruns. Routine basin CSV web publication is distinct
from the daily internal extraction hook and is not enabled by this trial.

Full regression suite for this integration: 1,389 passed, 4 skipped; Ruff and
diff checks passed. Catch-up 5674125's gridded stage passed through December 3,
reusing April–October and recomputing only November/December. Final combined
publication and repeat acceptance remain job-gated, not inferred from that
intermediate result.

### Station display points and on-demand basin geometry (December 5, 2026)

The supplied forecast-point inventory is archived at
`timeseries/static/cnrfc/forecast_basins/fcst_points.csv`, with URL, retrieval
stamp and checksum in `fcst_points.source.json`. Its 408 rows contain 397 unique
IDs: 359 match the 374 published basins, 38 are excluded, and 11 duplicate rows
have identical coordinates/reach IDs. Preserve provider name variants; conflicting
coordinates/reaches fail rather than arbitrarily choosing a row.

Missing station IDs: CMCC1, DRYC1, HNEC1, KELO3, LEWC1, LKMC1, LRRC1, MRWC1,
MSYC1, OLKC1, PLGC1, RADC1, RRGC1, WHWC1, WIPC1. Do not invent outlet locations
or remove these basins/time series. They remain accessible through their polygons.

Each collection adds optional `additionalGeometries` while retaining the original
`geometry` contract for existing readers:

- `stationPoints`: `../stations.geojson`, 359 Point features, stable string `Basin`
  key, longitude/latitude in OGC:CRS84, provenance/hash/size and `missingFeatureIds`.
  Provider points are display anchors, not observations or a conversion of basin
  estimates into routed station discharge.
- `basinPolygons`: `../basins/{featureId}.geojson` for all 374 original polygons,
  plus `../basin-geometries.json` with per-basin size/checksum entries. Paths in
  this index are relative to the index URL. Load only the selected/hovered basin;
  coordinates and spatial support are unchanged.

The app must opt into these supplementary references to gain the loading benefit;
its old reader will still fetch `features.geojson`. Join station/polygon/series
by Basin, not row order. Polygon-only basins need a selectable list or other
explicit fallback UI. No fabricated point is supplied. No app code is modified
by this publication change.

Job 5685301 in `web/work/basin-station-geometry-20261205/` augments the accepted
all-basin V3 release and transfers to the existing V3 URL. Acceptance requires
unchanged checksums for all 1,122 CSV assets, exact per-feature polygon coordinates,
valid unique point joins, and ordered deployment/HTTPS checks. Source time-series
extraction is not repeated. Budget: 4 CPUs, 8 GB, one hour on shared-128; stop on
any mismatch, retain resumable transfer evidence. Fifteen focused tests and Ruff
passed. Future basin exports include the supplement when the archived station
inventory is available.

Geometry publication 5685301 stopped before any transfer: a local deployment
inventory variable shadowed the imported file-inventory function. Retry 5686015
uses an unambiguous function name and resumes the existing generated folder.
Before acceptance it checks every CSV checksum against the prior release and
every individual polygon against the unchanged combined geometry. Partial local
work is retained; no basin extraction is repeated. Fifteen focused tests passed.

### Operational collection promotion (December 2026)

Promote the browser-accepted 374-basin V3 collection, including its 359 station
points and per-basin polygons, to the stable catalog URL:
`https://cw3e.ucsd.edu/hydro/hydro_ops/timeseries/cnrfc-basins/catalog.json`.
Configuration: `config/web_globus_basins.json`. Metadata has `pilot: false`,
`publicationStatus: operational`, and processing version `basin-web-v1`.
Collection/series IDs and the historical reader schema identifier remain
unchanged for compatibility; the word `pilot` in that schema name is not the
collection's operational status. Future exports use the maintained exporter
with `--operational --all-basins`.

Scope/acceptance: metadata and location promotion only; all CSV and geometry
checksums must match the accepted source release. Preserve its published history
limits and known missing station locations/monthly gap. Transfer and verify the
new production collection before changing the old URL. Then replace the old
pilot-v3 catalog with a tiny compatibility catalog pointing at the operational
collections and remove only files owned by its preceding deployment manifest.
Existing app catalog URLs keep working; no duplicate pilot payload is retained
on the server. Local accepted evidence is retained.

Workspace `web/work/basin-operational-promotion-20261206/` records resumable
production and compatibility deployments independently. Any failure stops the
next stage; the pilot remains intact if production verification fails. Budget:
4 CPUs/8 GB on shared-128, two-hour ceiling, bounded 45-minute polling per
deployment. Sixteen focused tests and Ruff passed. Daily internal basin
extraction remains enabled; automatic basin CSV web refresh is a separate,
not-yet-enabled stage and is stated explicitly in operational metadata.

### Daily basin CSV web follower (December 2026)

The daily chain is CNRFC model acceptance → combined basin extraction/publication
→ basin CSV export and Globus publication. The existing model/extraction hook is
retained. `config/web_basins_daily.json` separately gates the new web follower;
no additional cron entry is needed. `bin/update_web_basins.py` and
`slurm/update_web_basins.sh` reuse the accepted exporter and ordered deployment
engine, targeting `config/web_globus_basins.json`.

Each combined extraction receipt now records the resolved published collection,
three companion-manifest checksums, and coverage endpoint. Web publication must
match that exact accepted receipt and all three companions. It includes all 374
basins, both streams, the approved history limits, station points and lazy
polygons. Source manifest/static-input/exporter fingerprints allow an unchanged
cycle to skip export and transfer entirely. Changed cycles build an immutable
release and use checksum-based incremental transfers; unchanged monthly CSVs
and geometry are not resent. Publication remains independent of extraction,
with per-extraction submission deduplication and a shared web lock. A failed web
submission never discards the submitted extraction job.

To resume an interrupted transfer, invoke `bin/update_web_basins.py` with the
same `--extraction-report`, `--work`, and `--publish`; accepted export and deployment
records are reused. Changed/superseded sources require a fresh reviewed work
request rather than silently accepting mismatched results. Unknown failures are
not automatically retried. Only completed publication updates the authoritative
`web/status/basins/accepted.json`; job-specific reports remain under the work dir.

Commissioning: `web/work/basin-daily-commission-20261206/`. Jobs 5686612 (accepted
extraction), 5686613 (live web refresh), 5686614 (unchanged repeat and conditional
activation) run in sequence. The web flag remains disabled until successful live
publication and repeat. Extraction uses 32 CPUs/two hours; web export uses 16
CPUs/32 GB/two hours on shared-128, and repeat has a 30-minute ceiling. Transfer
polling is bounded to 45 minutes. Scope: bring hosted data to the accepted archive
endpoint and validate unchanged-cycle reuse; no model reruns, no retro rebuild,
no changes to basin science or geometry. Twenty-one focused tests passed.

Full integration regression suite: 1,395 passed, 4 skipped; Ruff and diff checks
passed. Live publication and unchanged-repeat acceptance remain required before
the web follower flag is automatically enabled.

## Accepted model readers and retired historical launchers

Grid and local-inflow extraction now share the model-root policy in
`hydro_ops.basin_statistics.model_directory`: Retro defaults to
`nwm/outputs/cnrfc/retro/aligned_fourfield_retro_v1`, while NRT uses the live
`nwm/outputs/cnrfc/nrt` archive. Explicit unqualified Retro roots are rejected.
Grid weight preparation uses the selected model root too; reusable validated
weights remain supported. Saved grid configurations always pin the model root,
so an old checkpoint cannot silently resume against a different default.
Routing extraction records the resolved root in its job report and newly
submitted routing plans pin it explicitly.

The old `submit_cnrfc_basin_grid_history.py` launcher and the three
`pilot_cnrfc_basin_statistics.py`, `pilot_cnrfc_basin_runoff.py`, and
`pilot_cnrfc_spatialweight_runoff.py` entry points now exit with retirement
instructions. Their imported numerical/serialization helpers remain available.
Use the maintained grid/year and local-inflow/year extractors with accepted
source roots; do not rerun old pilot campaigns or reuse old validated-year
results as acceptance of current model history.
