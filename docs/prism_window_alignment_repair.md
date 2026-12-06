# PRISM window alignment: investigation and archive repair plan

## Acceptance contract: readiness before expensive work

User-approved December 1: acceptance is defined at campaign start, rather than
assembled from discoveries during finalization. This section is the governing
completion contract for the remaining NRT recovery. It is a design requirement;
the existing controllers do **not yet implement all readiness checks below**.
Do not describe a scheduled or ingestion-accepted stage as a completed product.

### Scope and dependency closure

Target is a complete, published NRT archive through November 18, 2026, with
CONUS and CNRFC/B120/UCRB/Yampa hourly products and consistent daily/monthly
summaries. Declare the exact first available production record, terminal hour,
partial-month policy, model restart handoff and accepted scientific limitations
before creating the work graph. List context-only days separately from published
days. Derive requirements from the maintained builders/reducers, not an
independent simplified source-presence check.

For every target block, inventory all source hours and variables, precipitation
candidate coverage and accumulation endpoints, thermal smoothing context,
PRISM 13–12 interval-end windows, calendar boundaries, GFS northern support
for HRRR hours, summary 01–00 intervals, subsets, and finalizer inputs. Include
adjacent context even when it falls outside the requested production period.
A valid primary meteorological source alone does not establish precipitation
readiness. Source paths alone do not establish usable timestamps, fields,
quality, masks or complete temporal support.

### Resolve, freeze, build, release

1. Produce the complete required-product list and dependency graph first,
   including all inputs the finalizer and model reader will request.
2. Classify dependencies as current/accepted, stale, missing or unavailable.
   Within the authorized period, download missing inputs, refresh stale inputs
   according to the declared revision policy, and build missing boundary/context
   products. Recheck readiness after each bounded repair. Use existing acquisition
   and production tools; do not add a separate numerical engine.
3. If a preferred input is unavailable, select the documented fallback and
   verify its support. NRT does not wait for PRISM or MRMS Pass 2. If no valid
   fallback exists, report the specific unresolved requirement before starting
   expensive dependent work; independent ready blocks can continue.
4. Freeze the resolved source versions/identities and reuse decision. Reuse
   existing numerical products only when their evidence, dependencies and policy
   match this snapshot. Otherwise rebuild from native sources once. Later source
   arrivals belong to a subsequent revision cycle, not a moving campaign target.
5. Run accepted numerical work, join checks, transaction-safe publication,
   summaries/subsets and finalization through the existing resumable controller.
   Recheck pinned identities before publication. A changed input invalidates its
   dependent products only; a failed summary does not invalidate accepted hours.
6. Check the complete delivered product and run the bounded model warm-start /
   continuation and update-repeat tests. Publish one completion report linking
   the stage evidence and explicitly listing any accepted limitations.

### Definition of done

| Gate | Acceptance |
| --- | --- |
| Input readiness | Complete required hours/variables/context; approved fallbacks; current pinned evidence; no unresolved required dependency |
| Numerical archive | Correct time bounds/units/grid/masks; required active-cell coverage; physical and PRISM-window checks within settled tolerances |
| Boundary completeness | Every required context product exists; all real joins pass; explicit first/last-record semantics shared by builder, reducer and finalizer |
| Publication | Accepted CONUS and four subsets; consistent daily/monthly products under declared partial-period policy; finalized receipts and no unresolved required pending flags |
| Model use | Published forcing works from the accepted paired restart, including warm-restart continuation |
| Repeatability | Unchanged repeat is a no-op; a controlled revision refreshes the affected hours, summaries and subsets without unrelated work |

The final verification remains mandatory. Readiness checks prevent foreseeable
failures; they cannot guarantee that runtime or newly detected correctness errors
will never occur. Once these gates pass, close the bounded campaign. Do not reopen
accepted scientific approximations without materially new evidence. Put minor
nonblocking discoveries in the backlog. Retain the existing resource/time caps
unless explicitly revised; bounded infrastructure retries must not mask errors.

### Parallel operational checks — December 2

While November publication 5614901 owns live NRT writes, isolated checks use
`forcing/work/nrt-parallel-acceptance-20261202/` and the maintained full-size
sandbox publication test. No live forcing, model state, queue or cron writes:

| Job | Bounded purpose |
| --- | --- |
| 5616372 | Copy accepted April22 native baseline into private storage; two unchanged baseline calls must preserve identity and source; four hours, 64 CPUs |
| 5616373 | Read-only November19 through yesterday UTC primary/precipitation/context and PRISM availability inventory; no acquisition, GFS availability remains separately required; two hours, two CPUs |
| 5616374 | Planner/recovery/orchestration tests plus accepted aligned-retro April18 bootstrap check for all four domains; one hour, four CPUs |
| 5616375 | Existing two-day September source-built publication sandbox: replacement interruption/recovery, idempotent repeat, four subsets, daily and monthly summaries; four hours, 16 CPUs |

The September sandbox uses retained audit 5564889 and existing accepted
candidates, not another numerical rebuild. Native inputs and live September
products must remain unchanged. Acceptance reports are job-specific; no scientific
acceptance is inferred from transport. Fixed stopping rule: finish these bounded
checks or report a specific blocker, preserving their evidence. Combined child
allocation is 86 CPUs, independent of the live publication controller.

Code inspection found an operational integration gap: `RecentNrt.window`
continues to invoke `produce_prism_constrained_daily.py` with legacy-window
output, and the older isolated revision replay test explicitly uses that path.
These must be traced/verified against the aligned 13–12/fast8stable production
contract before a full daily-cycle commissioning or cron activation. Do not
claim the baseline-repeat or transport test validates the complete corrected
numerical revision cycle. Reuse existing maintained components for integration;
do not commission obsolete experiments as the new numerical path. The pending
model revision/rewind acceptance also requires the eventual new NRT catch-up
state, rather than silently using old NRT simulation checkpoints.

### November publication launch correction — December 2

Controller 5601740 passed publication readiness, then stopped before boundary
assembly because its workspace script could not import repository `bin` modules.
No live publication occurred. Both boundary scripts now explicitly add the
configured project `bin` directory to their import path. Import-only execution
of both scripts passed in separate configured Python processes; numerical code
and acceptance checks are unchanged. Controller **5614901** resumes through
`november-publication-v2/`, retaining the verified readiness evidence and original
attempt history. It reuses the original publication destinations and candidates;
no duplicate controller is active. The existing time budget and gates remain.

### Warm-start acceptance and November release — December 2

Spring controller **5598778** completed in 12m16s: all seven March 1–April 18
releases report `published_all_products_current`, with no derived pending flags.

The maintained startup tester now supports `--nrt-handoff`, reusing its restart
screening, full active-cell forcing checks, model integration, output validation
and continuous/resumed comparison. It uses each domain's accepted aligned retro
April 18 checkpoint, records its current checksum before use, and verifies it
unchanged afterward (the monthly acceptance names the pair but contains no
historical restart checksum). No spin-up rerun or model production is launched.
April 18–20 continuous and April 19–20 resumed tests all passed:

| Domain | Job | MPI ranks | Wall time |
| --- | --- | --- | --- |
| CNRFC | 5601715 | 96 | 3m05s |
| UCRB | 5601716 | 64 | 1m50s |
| B120 | 5601717 | 32 | 1m06s |
| Yampa | 5601718 | 32 | 27s |

All archived records passed verification. Compared land/routing restart fields
are equal except negligible channel-flow differences below 3.2e-39.
Job-specific acceptance is under each domain's
`nwm/outputs/<domain>/tests/repaired-retro-start-<job>/acceptance.json`;
submission evidence is `nwm/status/aligned-nrt-handoff-20261202/submission.json`.

November controller **5601740**, under
`forcing/work/nrt-next-release-20261201/november-publication/`, has 19 gated
stages. It inventories the October summary inputs and November candidate
coverage before writes; prepares an isolated October 31 precipitation-only halo
for the November 1 window; verifies its unchanged other fields/hours, full
conservative joins and envelope; publishes that halo; rechecks live joins;
prepares and publishes the three accepted November blocks; refreshes October
and daily summaries through November 17 plus all subsets; then checks and
finalizes using the same declared product scope. Existing originals remain.
Publication and finalization are serialized under the existing locks.

The declared last hourly collection is November 18. No November 19 production
file exists. The boundary checker can explicitly declare this NRT endpoint,
recording the absent successor; it still audits any successor that exists and
all real joins. Finalization requires matching accepted missing-successor
evidence. November 18 daily and the incomplete November monthly product are
explicitly deferred, not mislabeled complete; October monthly remains required.
This is normal partial-period semantics, not a waiver of missing in-scope data.
The published Nov18 collection supplies the midnight endpoint for runs ending
Nov18 00 UTC. Later operation must extend forcing before running further.

All November regional extrema excursions are below 0.33 K; maximum absolute
midnight jump is 4.53 K, not an added correction. Full-grid physical and all
window direct-conservative audits passed. Preserve the settled approximation.
32 focused publication/boundary/transaction checks and Ruff passed. Budget:
64 child CPUs, 20 controller hours, bounded infrastructure retries; no cron
activation, model production, or deletion. Completion remains conditional on
all release gates, not on submission.

### Serialized spring completion — December 2

Spring readiness controller 5595995 stopped because its read-only checks still
acquire the global exclusive publication lock: two passed, five failed on lock
contention, and no finalization ran. Controller **5598778** resumes through
`spring-publication-v4/`, preserving identity-verified accepted checks 3 and 7.
All remaining checks and finalizers share one scheduler lock and concurrency is
one (two child CPUs). The five failed checks are retried once under corrected
scheduling; original attempts remain recorded. All seven checks must pass before
serialized finalization. No scientific kernel, acceptance tolerance, published
payload or numerical build is changed. Existing filesystem locks remain intact.
Readiness planning must include lock compatibility as well as data availability.
The revised plan passed graph validation and all pinned code/evidence checks.

November controller 5595996 completed all four stages in 51m10s: complete input
readiness, November 21 baseline, November 15–18 constraints and full-grid audit.
November 1–18 is prepared/audited, not yet accepted as a live published archive.

### Implementation and bounded resumption — December 1

The two known readiness gaps now have fixes and targeted regressions. Full suite:
**1,339 passed, 5 skipped**; focused release/readiness checks and Ruff passed.

- Shared `require_precipitation_support` is called by NRT baseline planning and
  complete-day execution **before** nonprecipitation remapping, as well as the
  precipitation processor. It rejects missing candidates with exact timestamps,
  including the next midnight required by the 30-hour CNRFC context interval.
  No numerical formula or source preference changed. November 22 NLDAS input
  acquisition/aggregation **5595944** completed successfully.
- Finalization accepts the declared first NRT calendar day only when matching
  passed boundary evidence proves the predecessor absent, and the predecessor
  remains absent in CONUS and every subset. It still requires every in-scope
  daily/monthly summary and verifies their lineage. This is a product-scope
  correction, not a missing-file exception or authorization to discard a real
  predecessor. The March archive begins March 1; February summaries are not
  products of that archive. Existing internal and trailing checks remain.
- `--check-finalization` evaluates the exact same hourly/subset/summary checks
  without changing live manifests or receipts. Spring controller **5595995**
  runs this across all seven blocks before any finalization. It reuses all
  published hours and refreshed summaries, then closes the seven releases.
  Budget: 16 child CPUs, four readiness workers, six controller hours.
- November controller **5595996** first validates complete primary and
  precipitation support (including next midnight) for November 12–21 and PRISM
  context. Only then does it rebuild November 21 and constrain/audit November
  15–18. All other accepted baselines and the first two November blocks remain
  intact. Budget ceiling remains 512 CPUs, though this dependency chain needs
  only one 64-CPU builder at a time; twelve controller hours. No new publication
  is inferred from these isolated audits.

Plans, transitions and job-specific state are in the `spring-publication-v3/`
and `november-preparation-v3/` directories under
`forcing/work/nrt-next-release-20261201/`. Earlier evidence remains intact.
No model jobs, cron activation, or deletion is included. These changes close the
identified gaps; remaining full-product/model/repeatability gates are still
required before declaring the entire NRT recovery complete.

### Known gaps to close before the next dependent release

- Spring controller 5587484 published all seven blocks and refreshed derived
  products, but finalization requested the absent February 28 daily summary.
  The checker-only archive-start change was insufficient: readiness, reduction
  and finalization must share one declared boundary/product scope. Materialize
  any genuinely required boundary input/product before resuming; do not merely
  suppress a missing-file exception. Reuse the accepted published interiors.
- November controller 5587483 stopped at November 21 context precipitation,
  despite complete primary-source availability. Its readiness inventory must
  include the precipitation builder's complete hour range and candidates.
  Acquire/build that required support before restarting the affected branch;
  retain accepted baselines and the first two audited constraint blocks.

Cron/model activation remains separately gated. Do not restart these campaigns
merely on the strength of this documentation update; implement and verify the
shared readiness/scope behavior first.

### Spring boundary correction and November capacity increase

Follow-up controllers **5587484** (spring) and **5587483** (November) use
explicit v2 plans/states under `forcing/work/nrt-next-release-20261201/`.
Prior plans and attempts remain intact. Spring's first check failed before any
publication because it expected a February 28 NRT file; this archive starts
March 1. The boundary checker now accepts an explicit `--archive-start` only
when it matches the first NRT candidate. Only a nonexistent predecessor can be
omitted; an existing predecessor, every interior join, and the trailing April
handoff remain mandatory. Retro behavior is unchanged. The report records the
absent edge instead of claiming it was numerically checked. Summaries refresh
March–April, not the nonexistent February NRT month. Fourteen focused checks
passed; Ruff and diff checks passed. No tolerances or scientific kernels changed.

November capacity increases from 192 CPUs/three builders to **512 CPUs/eight
builders**, retaining 64 CPUs and 160 GB scratch per builder on shared-128.
Controller 5586681 was stopped before transferring its state; its three running
November 15–17 builders and all accepted results are preserved. This changes
concurrency, not the resource allocation of already-running tasks. The new
controller can start remaining baselines and ready constraints concurrently.
The 20-hour cumulative controller budget and bounded infrastructure retries
remain. Spring can use another 64 child CPUs; actual occupancy depends on queue
availability and remaining dependencies. No duplicate controller or writer is
left active; no model/cron activation or cleanup is included.

### Spring publication and November preparation — December 1, 2026

Recovery controller 5573170 completed all ten stages: April 19–30 source-built
NRT files, April 18/May 1 precipitation boundary corrections, summaries and all
four subsets are current. Web cutover 5573226 passed afterward. These completed
steps supersede the pending wording in the historical notes below.

User-authorized next scope is recorded under
`forcing/work/nrt-next-release-20261201/`. Spring controller **5586665** reuses
seven accepted candidate/audit blocks covering March 1–April 18. Regional extrema
deviations are below 0.19 K; absolute midnight jumps are below 3 K (not added
jumps). All eight fields passed physical checks and all rainfall windows passed
the existing direct-conservative gate. These are accepted under the settled
smoothness/spatial compromise; there is no new scientific tuning. Full
inter-block and live archive-edge checks must pass before any publication.
Metadata preparation precedes serialized transactional publication; affected
February–April summaries/subsets refresh once, followed by finalization. Originals
and evidence remain protected. Any boundary failure blocks publication without
rebuilding accepted interiors. Budget: 64 child CPUs, 20 controller hours,
bounded infrastructure retries only.

In parallel, source inventory **5586664** checks October 29–November 21 context
for the November 1–18 target interval. It found NLDAS ends November 13, PRISM
ends November 16, and HRRR becomes incomplete November 18. Source backfills
**5586677** (NLDAS November 14–21) and **5586678** (PRISM November 17–21)
run before refreshed inventory **5586679**. Controller **5586681** then resumes
isolated native baselines and three constraint/audit
blocks (7, 7 and 4 days). Original controller 5586670 was stopped after the
missing-input finding; its three already-running October context builders
5586674, 5586675 and 5586680 are retained. The continuation preserves their
state and rechecks source eligibility; it does not waive failed input checks. Budget: 192 child CPUs, three concurrent 64-CPU builders,
20 controller hours. Combined child budget with spring is 256 CPUs. Baselines
use the maintained NRT engine, including required GFS fallback for HRRR hours.
The validated source-built constraint reader currently requires full NLDAS
reference days; block eligibility explicitly stops any unsupported HRRR/missing
context or PRISM gap instead of silently using that reader. Independent valid
blocks can proceed. November outputs remain isolated pending scientific and
boundary review; successful ingestion alone does not authorize publication.

Stopping rule: accepted spring publication plus reusable November candidates,
or an explicit correctness/source blocker with accepted work retained. Reuse
prior numerical/transaction tests; no new kernels or general workflow framework
were introduced. Model runs and cron stay paused. Once November publication is
accepted, daily-cycle and incremental-repeat commissioning remain required before
restoring operations; those tests are not claimed as already scheduled.

### Batched April release and remaining spring NRT preparation

December 1 publication recovery: isolated boundary assembly **5572819** and
full-window/static-envelope gate **5572820** passed. Both neighboring files
retain all other variables and all hours outside the repaired half-window;
reconstructed interior halves match the accepted candidates exactly. All three
joins pass unchanged conservative tolerances with zero failed cells.

Recovery controller **5573170** runs after cancelled renderer 5573161 exits.
The corrected order is forcing recovery → replacement web rebuild/deployment
**5573226** → cleanup **5572708**. The first renderer was stopped before transfer. Tests: **1,331 passed, 5 skipped**; Ruff and diff checks passed.
Cleanup 5572708 waits for replacement web job 5573226 to finish.

The ten-stage recovery plan under
`forcing/work/nrt-june-oct-production-20261130/april-boundary-publication/`
runs before the replacement web rebuild, so its completed outputs are the
web renderer’s frozen input snapshot. It publishes
only the April 18 (13–23 UTC) and May 1 (00–12 UTC) rain corrections, reruns the
boundary gate against the actual live files, prepares/publishes the accepted
April 19–30 blocks, refreshes April and May daily/monthly summaries plus all
four subsets, then finalizes every receipt. No numerical rebuild is needed.
The source-only March 1–April 18 candidates remain separate pending publication;
this rain-only April 18 correction is not a full temperature/source rebuild.

`bin/publish_forcing_boundary_halos.py` reuses the existing transaction and
subset writers. NRT rain-only transactions require the explicit passed boundary
proof, file hashes, unchanged-hour evidence and all-field envelope readback.
Publication metadata is prepared without changing field/time payloads. Original
CONUS/subset files and receipts are preserved; an interrupted publication can
resume through its pinned plan. New NRT rain receipts are checked through the
full audit chain by summary readers; legacy receipts retain their existing
handling. Derived pending flags clear only after both months and all subsets
are current. Budget remains 256 child CPUs/20 controller hours; correctness
failures stop descendants. No model or cron activation, Retro writes, or changes
to the scientific acceptance thresholds.

December 1 boundary follow-up: 5567598 completed baseline/constraint building,
but April publication stopped at the unchanged April 18 half of the April 19
PRISM window. Preserve the gate and accepted interior candidates. Read-only
diagnosis 5572815 measures all three joins. Test isolated precipitation-only
halo candidates for April 18 hours 13–23 and May 1 hours 00–12, using the same
source-baseline timing and direct-conservative target kernel as the accepted
April candidates. Preserve every other hour and variable. Require unchanged
inputs, matching already accepted window halves, and the existing full-window
conservation gate; no tolerance changes. These are sandbox candidates only,
not authorization to substitute an unreviewed archive file. Budget: two windows,
16 CPUs, three hours, no repetition of accepted interior numerical work. Stop
on a correctness failure and retain diagnostics. Cleanup 5572708 is temporarily
held while follow-up consumers were registered, then released with dependencies
on the original controller, halo assembly **5572819**, and automatic join audit
**5572820**. Diagnosis **5572815** confirmed the interior April 24/25 join
passes; mixed archive joins have covered-volume errors of -2.3747% (April 19)
and -0.00810% (May 1). The follow-up gate must pass all three joins unchanged.

Controller 5565615 completed all 25 stages without retry. September 29–30 NRT
source-built replacements, summaries and all four subsets are current. April
19–30 candidates (5566482/5566659; audits 5566798/5566827) passed full-grid
physical/coverage checks. Regional Tmin undershoot/Tmax overshoot are at most
0.22 K; largest regional absolute midnight jump is 2.57 K (not an added jump).
Maximum absolute covered precipitation-volume fraction error is 2.05e-6.
These are accepted within the settled smoothness/direct-conservative policy;
do not reopen the temperature algorithm for these minor discrepancies.

Next controller scope: check the April 18/19, April 24/25 and April 30/May 1
rainfall joins before releasing either block. Source-built target-support checks
use the accepted filled baseline and 13–12 interval-end records, not legacy
12–11 archived targets. Record absolute temperature jumps at the joins for
review. Failures block publication, without discarding accepted candidates.
On success, reuse the September transaction rehearsal, prepare final metadata,
publish the two six-day blocks serially, refresh April daily/monthly summaries
and all four subsets, and finalize both releases. Retain original files/receipts;
do not start model jobs or enable cron.

In parallel, prepare March 1–April 18 NRT from native sources in seven seven-day
blocks. The February 26–April 21 source-context preflight passed: 49 baseline
days to create and six accepted April baselines reused. These are isolated
candidates and full-grid audits only; their scientific review/publication is not
automatically inferred from ingestion acceptance. Share the existing April
baseline root, with exclusive per-day writes and receipt/identity checks.

Budget: 256 child CPUs, four concurrent builders, two bounded infrastructure
retries, 20-hour controller. Independent preparation continues if a publication
gate fails; correctness failures are reported, never silently retried or waived.
Plan, reviews and state: `forcing/work/nrt-june-oct-production-20261130/april-release-controller/`.
Controller **5567598** was submitted with **71 stages**: eight gated April
release/derived stages, 49 new baseline days, seven constraint blocks and seven
full-grid audits. Six accepted context days are reused. Focused boundary-source,
transaction and release checks passed (21 tests); Ruff and diff checks passed.
Retro, NRT May–October (except the already accepted September pilot), current
climatology work, cleanup execution and November source selection are outside
this batch's write scope.

Status: **Retro hourly repair complete through April 18, 2026; NRT May–October recovered. Source-built September 29–30 numerical checks passed; bounded publication rehearsal is next** (2026-11-30).

### Source-built publication rehearsal (2026-11-30)

**Rehearsal passed:** controller 5565004 finished in 28m06s. Transport 5565005
passed in 18m23s (16 CPUs); final-metadata rehearsal 5565266 passed in 8m14s
(8 CPUs). Both stages advanced without intervention and changed no live files.

**Next bounded release:** publish only September 29–30 NRT source-built files,
retaining old CONUS/subdomain files and receipts. Reuse the accepted numerical
and transport evidence. Require a matching scientific review, unchanged prepared
payload hashes, all-eight-field physical audit and a fresh candidate static-mask
readback. Use explicit `audited-source-built-nrt-v1` authorization; do not claim
four fields remain identical to the replaced archive. NRT provenance comes from
the new baseline and constraint evidence; do not retain the old input fingerprint.
Refresh affected daily summaries, September monthly and all four domain subsets;
finalize only after identity/lineage checks. No model jobs or cron changes.

After that release passes, automatically prepare April 19–30 NRT from native
sources in two six-day blocks, sharing the April 16–May 3 baseline context.
These new April candidates remain isolated pending their scientific review;
publication approval is not inferred from ingestion acceptance. Cap the controller
at 256 child CPUs, four concurrent baseline builders, two infrastructure retries
and 20 hours. Stop on correctness failures with accepted intermediate work intact.
Reuse maintained builders, publisher, reducers, subsetting and controller rather
than adding another production engine. Remaining March/early-April and November
work is outside this bounded release.

Controller **5565615** now owns these 25 acceptance-gated tasks. Its plan/state
are in `forcing/work/nrt-june-oct-production-20261130/source-live-controller/`.
Native source-selection preflight found all 24 NLDAS hours for each of the 18
April 16–May 3 context dates. Publication/summary consumers share the same
eight-field acceptance contract; source-built releases remain NRT-only.
Validation: **1,314 passed, 5 skipped** in the full suite, with focused tests for
evidence mismatch rejection, all-field scope, interrupted replacement/retry,
metadata-only payload preservation and downstream summary acceptance.

Controller **5565004** owns the two-stage rehearsal. Its immutable plan and
job-specific state are under
`forcing/work/nrt-june-oct-production-20261130/source-publication-controller/`.
Focused transaction/publication/metadata tests: **25 passed**.

Reuse accepted candidate 5564787, full-grid audit 5564889 and scientific review
5564893; do not repeat the numerical build. The isolated test covers both days,
replacement interrupted after rename, idempotent retry, four domain subsets,
three affected daily summaries and September monthly summary. The monthly
summary deliberately mixes unchanged archived days with the two new days; it
is transport evidence, not a new scientific validation of the entire month.
Then prepare final metadata and verify all eight payloads and timestamps remain
unchanged. The controller advances to that step only after transport acceptance.

Budget: at most 16 child CPUs, two four-hour stages and a nine-hour controller.
Stop after accepted metadata/retry evidence or a reported correctness failure;
only bounded infrastructure retries are automatic. No live files, cron settings
or model runs change. Four unchanged constraint fields are checked against the
new source baseline, not against the old archive. All eight fields may differ
from that archive, so the existing four-field live release authorization must
not be used for these candidates. Source-built metadata explicitly identifies
its baseline and NRT stream. A separate all-eight-field live acceptance contract
is needed before actual replacement.

### NRT recovery and source-driven production reset (2026-11-30)

The user authorized fixing the remaining NRT failures and replacing the
legacy-dependent workflow. Do not restart the accepted retrospective archive.
Keep cron paused and existing model extensions untouched.

**Bounded recovery scope:** finish the June–October campaign, retaining its
accepted candidates, audits and publications. The 32 missing daily NLDAS files
(August 18–September 18) have all 768 hourly inputs locally; consolidate them
without deleting originals or downloading again. Check native daily inputs,
including the thermal halo, before precipitation remapping. Support historical
chunk layouts with exact decoded tile readback when compressed copying cannot
preserve tile ownership. The four untouched fields retain their original bytes.

For PRISM windows September 29 onward, explicitly reconstruct precipitation
targets from current PRISM with the already validated direct-conservative
fallback instead of requiring obsolete acceptance-class receipts. Pass the same
window cutoff to every rebuilt block so shared windows agree. This changes the
target inside supported PRISM coverage; outside it, the existing field remains
the fallback. It is a recovery mode, **not yet a source-only production path**.
Do not weaken current-PRISM, active-cell, physical, unchanged-field or adjacent
window gates. First validate September 22 (chunk compatibility) and October 22
(including the October 26 reuse failure), then automatically release remaining
dependent recovery stages only on success. Preserve all failed-attempt evidence.

**Production reset:** build from normalized external inputs, not previous
published forcing. Reuse the maintained baseline builder, cached remapping,
approved 13–12 PRISM constraint science, coupled T/Q/LW adjustments, static
envelope, calendar assembler and transactional publisher. Old output is only a
comparison or rollback artifact. Do not add another receipt compatibility layer
or reimplement the scientific algorithms.

The maintained workflow should have four resumable stages: inventory/preflight,
build, audit/publish, and derived products. Preflight must resolve the entire
requested interval plus halos, timestamps, units, grid and encoding before
fanout. Record source identities and policy once; use one explicit state record
per owned block. Allow bounded retries for transient infrastructure failures;
scientific failures stop publication with a concrete report. Independent blocks
continue, and summary/subset failures never restart accepted numerical work.

Start with an isolated September 30 all-eight-field baseline from native sources
using the existing maintained builder. This is the first foundation/timing test,
not a complete replacement workflow. Next connect the validated corrected
constraint kernels and run one bounded multi-day release/retry test. Acceptance:
correct units and interval windows, full active-cell coverage, finite physical
fields, PRISM basin-scale checks under the documented fallback, calendar 00–23
records, deterministic source pins and safe publication/retry. No new smoothness
criteria, scientific tuning or archive-wide rerun is part of this reset.

Recovery retains the existing 768-CPU schedule (below the approved 1024-CPU
forcing ceiling); two initial 64-CPU build/audit gates precede broad retries.
The source-only baseline pilot has a separate 64-CPU, four-hour ceiling. Stop
after one bounded retry wave if a new correctness failure appears; report it
instead of recursively inventing fixes. Once the clean path passes the bounded
release gates, consolidate it into the routine runner and retire the legacy
repair entry points from operational use.

Recovery submission is recorded in
`forcing/work/nrt-june-oct-production-20261130/recovery-20261130.json`.
Native consolidation **5558454 completed in 54 seconds**, without deleting
hourly originals. Initial build/audit pairs are **5558455/5558456** and
**5558457/5558458**; dependent remaining stages are scheduled through finalizer
**5558528**. The isolated source-only baseline pilot is **5558529**. After-any
report **5558532** records terminal outcomes even if a gate rejects a candidate.
Submission is not numerical acceptance or proof that live publication finished.
The source-only pilot report lives under the campaign's
`source-baseline-5558529/report.json`. Focused validation: 36 tests passed;
changed Python files passed Ruff. Full-sized checks are the scheduled gates.

The recovery subsequently finalized all 25 June–October blocks as
`published_all_products_current` (153 days, including summaries and subsets).
The separate source-baseline job 5558529 failed because multiprocessing spawn
re-imported unguarded pilot startup code, attempting to create the same workspace.
The pilot now runs only under a main guard and writes its initial status before
building. Normal-import and child-import checks passed without filesystem side
effects. Retry **5562978** retains the same 64-CPU/125-GiB-memory/160-GiB-scratch
allocation; after-any report **5562979** compares its stage timings with the
accepted September 29–30 repair (5558465). The comparison explicitly excludes
any claim of an end-to-end speedup: the source baseline has not yet received
PRISM constraints. Retry evidence is in
`forcing/work/nrt-june-oct-production-20261130/source-baseline-retry-submission.json`.

The retry passed: all eight baseline fields for September 30 took 901 seconds
on 64 CPUs. The existing two-day repair reference took 1,315 seconds (658 per
day), already including constraints; baseline-only construction is not a speedup.

**Next bounded gate: source-built September 29–30.** Reuse the accepted native
September 30 baseline and build September 28, September 29 and October 1 as
independent 64-CPU jobs **5564499–5564501**. These provide the two owned days and
rain context. Constraint job **5564502** uses the existing stable thermal/coupling
kernels and current-PRISM direct-conservative targets. Its timing input points
to exact hourly records in the accepted source-built calendars, avoiding another
precipitation remap. No legacy operational forcing or repair receipts enter the
numerical build. Source baselines must have identity-current full-day NLDAS
acceptance, and the supplied root must be isolated under `forcing/work`.

Full-grid/basin audit **5564503** checks the resulting two days, comparing coupled
RH and longwave invariants against their new baselines rather than legacy output.
After-any comparison **5564504** reports failures as well as successful timings.
Its cold cost includes all four baseline days, including the reused September 30
day; distinguish parallel wall time, CPU cost and boundary-context amortization.
Publication, summaries and model runs are outside this pilot. The budget is
192 CPUs peak for three baseline jobs, 64 for constraints, eight for auditing;
four-hour build bounds and a two-hour audit bound. Do not publish or scale up
until the existing numerical gates pass. Native/PRISM halo presence and
spawn-safe imports were checked before submission; 37 focused tests passed.
Submission and comparison records are
`forcing/work/nrt-june-oct-production-20261130/source-constraint-submission.json`
and `source-constraint-comparison.json` in that directory.

The source-built two-day test completed: three new baselines ran concurrently in
about 14.7 minutes, corrected assembly took 13.2 minutes, and full-grid/basin audit
took 5.7 minutes (about 34 minutes from first new baseline to audit completion).
All ingestion, physical, current-PRISM precipitation and coupling gates passed.
Cold baseline-plus-constraint stage time is 72 minutes including four baseline
days, or 36 per owned day; this is a sum of stage times, not parallel wall time.
The repair reference remains about 11 minutes per day before its external audit.
The source-built path is independent of old products, but is not a speedup.

Scientific review found an additional localized CNRFC extrema discrepancy:
the maximum Tmin undershoot is 8.41 K near 37.922 N, 122.616 W, while 0.026% of
evaluated cells exceed 0.5 K and 99.9% are within approximately 0.051 K. The
corresponding repair diagnostic had a smaller exceptional maximum; UCRB
diagnostics agree. Do not label this fully scientifically accepted or publish
automatically until the bounded one-cell eligibility check classifies the cause.
No new smoothness optimization is authorized by this finding.

The user approved acceptance-gated campaign automation. The maintained runner
is `bin/run_forcing_campaign.py`, reusing the existing ready-task scheduler.
Live controller validation uses **5564735** (checkpoint), **5564736** (resume),
**5564737** (intentional rejection/independent branch), and after-any reviewer
**5564738**. It also schedules the one-cell check as an isolated child. Plans,
state and the final review are under
`forcing/work/campaign-controller-validation-20261130/`.
The deliberate rejection must block its descendant without preventing the
independent branch from finishing, and restart must not duplicate submissions.
Full regression: **1309 passed, five skipped**. Controller/scheduler focused
tests: 25 passed. This controller validation has no forcing publication or cron
authority. Once accepted, subsequent approved stages should use this runner,
not another date-specific submission loop.

Live controller review **5564738 passed**: checkpoint/resume produced no duplicate
jobs, intentional acceptance rejection blocked its descendant without retry,
and the independent branch finished. This complements unit tests of two bounded
infrastructure retries, accounting ambiguity and resource/lock preservation.

The bounded coastal check **5564740** identified the temperature discrepancy:
PRISM targets were finite throughout the stencil, but the remapped raw NLDAS
reference contained missing values. The baseline itself had valid donor-filled
temperatures; the repair-oriented eligibility check therefore left those valid
baseline cells entirely uncorrected. This is not a new smoothing issue. For the
source-built branch, apply the unchanged correction kernel to the actual filled
baseline temperatures at target elevation. Keep raw-native reconstruction only
for the existing legacy repair path. This also avoids inheriting an uncorrected
coastal baseline merely because the historical repair assumed it was constrained.

Controller **5564752** is running the bounded follow-up automatically, with a
256-CPU child ceiling, at most two infrastructure retries and a 12-hour controller
budget. It builds four missing thermal-context days (September 26–27, October
2–3), reuses the four accepted source baselines, constrains September 29–30,
audits the full grid and basin behavior, and emits the comparison report. Plan,
state and submission evidence are in
`forcing/work/nrt-june-oct-production-20261130/filled-source-controller/`.
The controller has no live publication, cleanup, model-run or cron authority.
The extra context is necessary for the existing thermal stencil and reusable
across neighboring blocks; report its cost rather than hiding it in comparisons.
The new regression test supplies missing raw reference values alongside valid
baseline temperatures and verifies that correction still runs and tiled results
agree. After this change, 56 focused scheduler, controller and numerical tests
passed. Existing default repair behavior remains unchanged.

### Final retro endpoint and NRT continuation (2026-11-29)

#### April terminal recovery (2026-11-30)

April 1–7 and 8–14 candidates/full-grid audits completed. April 15–18 stopped
while interpreting April 18's historical acceptance receipt: the successful
envelope reassembly recorded `reused_windows` and per-file assembly proof instead
of a repeated `windows` acceptance-class list. The receipt reader must recognize
this format rather than fail with `KeyError('windows')` or invent an acceptance
class.

Compatibility checks require a current calendar identity, a passed publication
receipt, a unique matching file/hash, verified unchanged chunks, exact retained
window rainfall, unchanged original windows, matching requested-window identity
evidence and the adjacent-window consistency proof. Old window files need not be
recreated after authorized cleanup. This evidence yields only
`requires_spatial_revalidation`: unchanged current-PRISM checks must still pass.
No numerical target, tolerance or mask policy is changed by this fix.

Retry only the failed four-day block and canceled downstream stages; preserve
the two completed candidate/audit pairs. Restore April publication/subsets,
March and April derived products, terminal finalization, and January–March
finalization after the April 1 boundary becomes accepted. Existing terminal
limitations remain explicit: hourly through April 18, daily through April 17,
April monthly deferred. A failed gate stops dependents; no blind numerical
retries or model extension is part of this recovery. Use the established 64-CPU,
160G-scratch builder and existing eight-hour stage limits.

Recovery ledger: `forcing/work/retro-april-terminal-20261129/recovery-20261130.json`.
Builder **5556888**, audit **5556889** and boundary gate **5556890** precede
preparation/publication **5556891–5556896**. Derived products follow in
**5556897–5556900**; April terminal finalization **5556901** and January–March
closure **5556902** feed report **5556903**. The two accepted earlier
candidate/audit pairs are reused. Forty-three focused tests, Ruff and the actual
April 18 receipt check passed; numerical/publication acceptance awaits the jobs.

#### June–October NRT campaign (2026-11-30)

Authorized scope: **153 calendar days, June 1–October 31, 2026**, in 25
month-contained blocks. Current file identities still match the inventory's
complete, NLDAS-selected, PRISM-constrained classifications, including the
November 1 read-only boundary. This classification is not scientific acceptance;
every block retains the current-PRISM, full-grid, unchanged-field and cross-block
checks before publication. The existing direct-target exception is limited to
previously reviewed dates; a new rejected reuse window stops its dependent work.

Use the existing NRT planner/publication path, immutable bounded-live-release gate,
64-CPU builds, two precipitation cache/four thermal workers, 160G scratch requests
and 128-GiB guards. This campaign has a **768-CPU cap**, leaving headroom for the
May recovery within the 1,024-CPU combined forcing budget. Stages retain their
eight-hour limits and use shared-128 without NRTRES. Publish accepted blocks and
subset all four domains, then refresh complete-month daily/monthly products.
Successful blocks remain reusable independently of failures elsewhere.

All new jobs depend on May recovery scientific gate **5551461**. Only the first
builder additionally waits for May pilot finalization **5551471**: May 31's context
manifest is pinned during the June 1–7 build and must not change underneath it.
This also ensures the new campaign's May-boundary summary refresh happens after
May's own summary/finalization work, avoiding duplicate writers and stale lineage.
Other builders can proceed without waiting for the May summaries.

The campaign refreshes May's summaries again after repairing June 1. October 31's
reduction initially uses the existing accepted November 1 midnight; repairing that
November boundary later must refresh October 31 and its monthly derivative again.
November repair is outside this campaign: its partial month and newest
unconstrained/HRRR–GFS dates require separately scoped handling. Cron and model
refresh remain paused. Do not claim all NRT dates repaired from this submission.

Plan, header-inventory reference and submission ledger:
`forcing/work/nrt-june-oct-production-20261130/`. Dry-plan checks verified all
stream paths, unique workspaces, stage resource bounds and explicit boundary gates;
no numerical algorithm or acceptance tolerance changed for this submission.
All **120 stage jobs** were submitted. First builder **5552288** has both gates;
builder **5552289** demonstrates the scientific-gate-only dependency for other
blocks. Finalization is **5552408**, followed by after-any report **5552409**.
Dependency arguments were checked after submission. Eighteen focused scheduling/
release-policy tests passed. Submission is complete; execution and publication
acceptance remain pending behind May recovery.

#### May NRT production expansion

Recovery (2026-11-30): the May 1–7 builder stopped at the **May 2 PRISM
window**, whose old spatial total failed both reuse criteria. The remaining four
builders and full-grid audits passed; May 17–31 publication/subsets completed.
Do not rerun those accepted stages or weaken reuse tolerances. Reconstruct only
the NRT May 2 target from current PRISM using the already tested direct conservative
fallback, preserving the existing policy outside supported PRISM targets, then
allocate its 13–12 UTC hours with the operational timing fractions. All existing
current-PRISM, full-grid, unchanged-field and publication checks still apply.
The scope does not authorize reconstruction of arbitrary additional dates.

Retry the failed May 1–7 builder and canceled dependent jobs only; reuse the
accepted May 8–14 candidate/audit and completed May 17–31 releases. Restore
April/May summaries, subsets, finalization and the pilot monthly closure behind
success dependencies. Preserve the original submission ledger and record retry
IDs separately. Stop on any further failed gate; no automatic correctness bypass.
Resources and eight-hour stage bounds are unchanged. Expected remaining execution
is approximately two to three hours plus queue time, conditional on passing checks.

Recovery ledger: `forcing/work/nrt-may-production-20261129/recovery-20261130.json`.
Builder **5551459** runs on 64 CPUs; audit/gate **5551460–5551461** follow,
then preparations/publications **5551462–5551465**, April/May derived products
**5551466–5551469**, finalization **5551470**, pilot closure **5551471** and
after-any report **5551472**. Fifteen completed stages were verified from their
job-specific reports and reused. Thirty-nine focused tests plus Ruff/diff checks
passed, including rejection of target reconstruction for adjacent dates and
the retro May 2 window. Execution/publication acceptance is still pending.

The bounded live release completed all stages: replacement/retry, hourly subsets,
daily May 14–16 summaries/subsets and current-lineage finalization. Its monthly
pending state is intentional. Next production scope is **May 1–31, 2026**, excluding
already accepted May 15–16: **29 new days in five blocks**. All 33 calendar headers
from April 30 through June 1 were checked for complete 24-hour NLDAS selection and
PRISM constraint acceptance. Header checks select candidates; payload/scientific
acceptance remains the responsibility of each full-grid audit and PRISM gate.

Use the same numerical path and existing planner, extended with explicit NRT
paths and a passed bounded-live-release prerequisite. Cross-block checks reject
mixed streams. Each block retains original files, passes current-PRISM/full-grid
and adjacent-block checks, then publishes transactionally and subsets all four
domains. May 15–16 remain untouched numerically; their retained originals supply
old-window context when adjacent repair blocks need it. Monthly summary completion
also clears the pilot's pending flag using the ordinary finalizer.

Regenerate May daily/monthly summaries and four-domain subsets after hourly
publication; refresh the affected April summary boundary through the existing
month-based summary runner. This keeps derivative lineage current but does **not**
claim April NRT hourly files have been repaired. June 1 remains the existing
accepted boundary input; its later repair must refresh May 31's daily/monthly
summary again. Remaining NRT months and the eight separately classified newest
days are outside this batch.

Resources: five 64-CPU builds (320 CPUs), two precipitation-cache/four thermal
workers each, 160G requested scratch/128-GiB guard, eight-hour stage limits,
shared-128 without NRTRES. Existing gates stop dependent stages on failure;
no numerical tolerances are relaxed and no new thermal tuning is included.
The 1,024-CPU scheduling ceiling remains in effect. Reuse accepted numerical
work on retry; keep cron and model refresh paused. Forty-five focused tests,
Ruff and dry-plan stream/path checks passed; full regression gates submission
of the computational stages. Ledger and header inventory are under
`forcing/work/nrt-may-production-20261129/`.

Regression **5549213** gates builds **5549223–5549227** and the dependent audit,
publication and summary chain. May summary/subsets are **5549247–5549248**;
batch finalization **5549249**, report **5549250**, and pilot monthly-lineage
closure **5549261**. The passed bounded-live report is snapshotted in
`bounded-live-release-gate.json` with its source hash so later pilot finalization
does not mutate the evidence used for batch acceptance.

#### Bounded live NRT release

Sandbox **5548597** passed in 17m07s with both May 15–16 calendars,
all four subsets, daily May 14–16 summaries, interrupted replacement recovery
and idempotent retry. Original source identities remained unchanged. The three
PRISM windows passed the established hard-target spatial tolerances; the candidate
retains the accepted `fast_8_stable` thermal policy and unchanged four-field checks.
Previously accepted thermal smoothness limitations remain unchanged; this release
does not reopen scientific tuning or authorize HRRR-only cases.

Next scope is live **NRT May 15–16 only**, reusing candidate 5548415 and audit
5548596. The shared publication path now carries an explicit stream through
destination checks, original snapshots, transactions, subset paths and finalization.
Retro remains the default for existing campaigns. NRT release additionally requires
matching sandbox/recovery evidence. Existing NRT receipts are preserved before
replacement and refreshed with the new identity, checksum and four-field evidence;
summary readers verify that evidence rather than accepting a stale receipt.

Acceptance: full regression gate, metadata-only payload equality, safe live
replacement/retry, current identities for four subsets, and regenerated daily
May 14–16 summaries/subsets. The May monthly summary remains explicitly pending
until the remaining month is repaired; finalization must report
`published_hourly_daily_current_monthly_pending`. Originals and old daily products
are retained for recovery. Cron and model refresh remain paused. Stop at the first
failed gate, retain completed work, and do not expand beyond these two days until
the live checks pass. Use shared-128, at most 64 CPUs per stage, 120G scratch for
publication and 40G for summaries; four-hour stage limits (one hour for regression).
No additional numerical candidate run is required.

Live-trial ledger: `forcing/work/nrt-live-pilot-20260515-16/submission.json`.
Regression **5548761** gates publication/retry **5548762**, then daily summaries
**5548763**, four-domain daily subsets **5548764**, finalization **5548765** and
after-any report **5548766**. The release report is under
`forcing/work/nrt-live-pilot-20260515-16/release/live/report.json`.
Forty-five focused tests and Ruff passed before submission; the full suite runs
in the regression job before live writes. Twenty-seven pre-existing daily data/
metadata artifacts were hardlinked into the trial's `original-daily/` directory,
with their identities recorded in `original-daily.json`.

Scope: repair the existing **April 1–18, 2026** retro calendars using the accepted
four-field algorithm, retaining the other four variables. Three blocks run on
64 CPUs each with two precipitation-cache workers and four thermal workers;
builds request 160G scratch with the established 128-GiB guard. No additional
scientific tuning is included. Each stage has an eight-hour limit. Full-grid,
unchanged-field, current-PRISM, adjacent-block, transactional publication and
derived-lineage checks remain mandatory. Failed gates stop dependent work;
accepted stages are retained rather than rebuilt.

The last window needs April 19 context, but no April 19 retro calendar exists.
An explicit, read-only **NRT April 19** calendar supplies that context (verified
24-hour NLDAS-selected input), with source identities pinned. Its PRISM target is
reconstructed from current PRISM using the previously accepted direct conservative
fallback, not inherited from the NRT precipitation total. This narrowly scoped
option cannot publish April 19 or substitute NRT files elsewhere.

The terminal policy is explicit: hourly products and four subdomain subsets end
April 18; daily summaries end April 17; the incomplete April monthly summary is
deferred. Terminal finalization records these outstanding reductions in manifests
and reports `published_available_products_current_terminal_deferred`, rather than
claiming all products are current. Normal full-month finalization is unchanged.
March summaries/subsets are refreshed after April 1 publication, supplying the
previously missing audited midnight boundary. January–March finalization then
closes without repeating accepted hourly numerical work.

Submission ledger: `forcing/work/retro-april-terminal-20261129/submission.json`.
Builds **5548599–5548601**; publication **5548609–5548611**;
March summaries/subsets **5548612–5548613**; April summaries/subsets
**5548614–5548615**; terminal finalization **5548616**, report **5548617**.
January–March finalization recovery **5548618** follows successful March subsets;
its explicit ledger is `forcing/work/retro-april-terminal-20261129/march-finalization-recovery.json`.
Controller 5546924's historical failed summary is retained as evidence, not
relabelled successful. The repair does not alter running model chains or cron.

The NRT candidate **5548415** completed. Its original audit compared against a
hard-coded retro path; the audit now selects the candidate's declared stream.
Retry **5548596** completed its ingestion checks; sandbox publication/retry,
subsetting and daily-summary test **5548597** is running on the same candidates.
No live NRT files have been replaced. Live NRT publication still requires the
stream-aware release path and a successful sandbox review. Thirty-eight focused
tests, Ruff and diff checks passed for these changes, including explicit terminal
deferrals and rejection of arbitrary endpoint exceptions.

### Parallel NRT inventory and isolated pilot (2026-11-29)

The user authorized starting NRT repair preparation while retro finishes.
**5548414** inventories all CONUS NRT calendar headers/manifests: file identity,
timestamp completeness, declared source, PRISM acceptance and GFS-QC presence.
This is not a per-cell source/coverage audit; ambiguous files remain separately
classified. Errors are retained per file rather than silently dropped.
Report: `forcing/work/nrt-repair-inventory-5548414.json`.

Pilot dates **2026-05-15–16**, with May 14/17 boundary context, have complete
24-hour NLDAS-declared, PRISM-constrained headers. Regression **5548413** gates
candidate **5548415**, then full-grid audit **5548416**, then sandbox
publication/retry/subset/daily-summary test **5548418**. Monthly summaries are
explicitly excluded from this two-day pilot. No live files are replaced and no
cron is enabled. Failure cancels dependent stages; scientific review remains
required before scaling or live NRT publication.

The existing numerical runner now accepts an explicit stream (retro default),
propagated through rainfall windows and sandbox transport. NRT execution is
limited to full-day NLDAS-labelled PRISM-constrained context; HRRR/GFS-only,
mixed and unconstrained cases are not silently processed as retro. NRT legacy
rain receipts with hashed passed audits and the requested window are supported,
but require independent current-PRISM spatial acceptance. The live release
preparation rejects NRT candidates explicitly until its stream-aware adapter
is validated. No copied numerical workflow or live-path aliases are introduced.

Build: 64 CPUs, two precipitation cache workers/four thermal workers, 160G
scratch request with 128-GiB guard. Audit: 8 CPUs; sandbox transport: 64 CPUs.
Stages are success-dependent and use shared-128/cnt108, never NRTRES. The
bounded pilot plus remaining retro stages fits the 1,024-CPU forcing cap.
Thirty-one focused tests and Ruff passed; full regression runs before the pilot.

### Remaining complete-month archive: 2022–March 2026 (2026-11-28)

Envelope follow-up: the March 12–13 targets passed both spatial checks and
their seven-day candidate completed. Controller 5546334 instead stopped on the
March 29–31 publisher: March 29–30 committed successfully, but March 31 lacked
an explicit static-envelope record after historical thermal refresh.

Recovery **5546924** retries that publisher transactionally and resumes all
unfinished stages, retaining completed numerical work and snapshots. Missing
envelope provenance now requires actual all-eight-field, all-24-hour readback
of both the original and prepared candidate against the canonical keep/active
mask: no finite values outside, no missing active values, correct dimensions,
and unchanged input identities. Evidence is bound to the old/new checksums and
retained separately; original manifests are not rewritten. Failure of the actual
mask still stops publication. Twenty-nine focused tests and Ruff/diff checks
passed, including rejection of offshore values and active-cell gaps.

Model readiness **5546923** is now independent of this March/summary recovery.
It scans accepted hourly lineage through January 1, 2026 before submitting
2021–2025 runs. This replaces canceled 5546335; no partial-2026 runs are included.

Target reconstruction follow-up: receipt recovery 5545134 stopped on the March
12 spatial reuse audit; the missing receipt fix itself worked. All other submitted
children completed. March 12 is a separately replayed/thermally refreshed legacy
calendar, whose spatial totals do not pass either reuse criterion. Do not weaken
those criteria. The user authorized rebuilding this target.

Controller **5546334** retries only the March 8–14 build, reconstructing PRISM
windows **2026-03-12 and 2026-03-13**, the two windows touching that calendar.
It reuses the existing direct-conservative target construction (already used for
the archive-start boundary), with date-specific PRISM inputs, unchanged hard
support/weak-support eligibility and unchanged outside-target totals. The routine
still requires the same direct-conservative spatial audit and calendar/full-grid
publication gates. This is explicitly target reconstruction, not acceptance-class
inference or a numerical tolerance change. All other dates retain their original
repair method. Forty-four focused tests and changed-file Ruff/diff checks passed.

Completed stages are retained, all original jobs must be terminal, and only the
single diagnosed spatial-reuse failure is eligible for retry. Previous failure
attempts and report snapshots are retained. Model readiness **5546335** depends
on successful finalization of 5546334, replacing canceled readiness 5545136.
It will verify hourly lineage and predecessor restarts before annual submission.

Recovery update (2026-11-29): dispatcher 5532380 stopped after 15h32m09s
on a March receipt-schema exception. Five March builders failed; all other
submitted children finished. Years 2022–2024 (1,096 days) finalized and 257
additional 2025 days were published hourly. No completed stages are repeated.

The legacy rain-only receipts store identity under `rain_repair`, unlike later
thermal refresh receipts with top-level identity. The reader now validates
either schema, requiring inode/size/mtime and logical path for nested records;
a present stale top-level receipt cannot fall back to the nested one. Existing
passed rain-audit/window checks remain required.

March 12 has a different accepted thermal-refresh receipt with no rain class.
Its current identity, hashed candidate evidence and passed rain-preserving
publication are checked, then the rain window must independently pass the
existing strict PRISM fit or direct-conservative audit. This is explicitly
recorded as spatial revalidation, not fabricated historical acceptance. An
unclassified window cannot proceed without the current-PRISM audit. Twenty-four
focused tests and Ruff passed; 62 original March/boundary receipt-window checks
passed, with the March 12 cases requiring the runtime spatial checks.

Recovery controller **5545134** verifies all original jobs are terminal, retains
the original report/failed attempts, retries only the five diagnosed builds and
continues unfinished downstream stages. It rechecks completed stage receipts,
accepting the already-finalized publication status as a valid later state.
An earlier recovery controller 5545119 was canceled during preflight before new
child submission when the March 12 case was discovered.

Replacement model readiness **5545136** depends on 5545134, verifies forcing
and the existing 2020 predecessor ledger, and submits 2021–2025 chains only on
success. Original readiness 5532382 was canceled by its failed dependency.
The completed 5532381 dependency had expired from SLURM, so it is not repeated;
its ledger is retained and each model predecessor is checked independently.

2021 finalized all 365 days/278 stages in 5h43m36s: 63.8 fully published
days/hour. Peak reserved child CPUs were 920; sampled mean reserved allocation
was about 521 (not CPU utilization).

The user authorized the remaining retro repair and model extensions. Dispatcher
**5532380** covers **2022-01-01 through 2026-03-31 (1,551 days)**, retaining the
validated 64-CPU/two-cache-worker builders, 12-builder limit, 1,024-CPU child
cap, scratch safeguards and month locks. Per-year finalizer acceptance now checks
only that year's owned blocks, matching the existing planner's per-year gates;
other years need not be finalized first. All scientific methods remain unchanged.
Forty-one focused forcing/model tests, Ruff and diff checks passed.

Scope includes full-grid and boundary audits, hourly replacement, four-domain
subsets, affected December 2021–March 2026 summaries and final lineage checks.
Allocation remains 48 hours with a 44-hour dispatch budget and stop-on-failure.
At 2021's rate the work is approximately 24 hours, not a guaranteed completion
estimate for later sources or queue conditions.

**April 1–18, 2026 remains explicitly outstanding and is not submitted here.**
The retro archive ends April 18: a complete April monthly summary is unavailable,
and April 18's UTC-day summary requires April 19 outside this retro archive.
The current finalizer requires every affected monthly/daily product; it must not
silently label incomplete products complete. Handle this terminal span separately
without blocking the bulk repair. April 1 remains the current unchanged terminal
input to March summaries; its repair must refresh those summaries.

Report: `forcing/work/ready-production-2022-202603-20261127/report.json`.
Model readiness **5532381** extends all domains through 2020 immediately after
hourly/restart checks. **5532382**, dependent on 5532380 and 5532381, verifies
forcing through January 1, 2026 before submitting annual 2021–2025 extensions.
These are readiness/submission jobs, not claims of finished model simulations.

### Ready-dispatch batch: 2021 (2026-11-28)

October–December memory recovery 5527260 finalized all 92 days and 73 stages
in 4h02m04s, preserving seven completed original builders. The 64-CPU/two-cache-
worker canary 5527261 completed in 46 minutes and all remaining retries passed.
This recovery elapsed time excludes previously completed work and is not a
fresh end-to-end throughput benchmark.

Dispatcher **5529716** covers **2021-01-01 through 2021-12-31 (365 days)**.
Builders use the validated **64 CPUs, two cache workers, four thermal workers**;
at most 12 builders share the **1,024-CPU** child cap with downstream stages.
The planner exposes the cache-worker count explicitly, retaining previous
defaults for other callers. Scratch reservations/guards, source selection,
numerical methods, audits, publication locks and recovery-original retention
are unchanged. The controller requires accepted October–December completion.

Scope includes hourly repair/publication, four-domain subsets, affected December
2020–December 2021 summaries and final lineage acceptance. January 1, 2022 is
an unchanged terminal summary input; its later repair must refresh December.
The 48-hour allocation and 44-hour dispatch budget remain, with stop-on-failure;
general autonomous recovery has not been enabled by this submission. No later
batch or model extension is submitted automatically. Existing NWM runs continue.
Seventeen focused tests and Ruff/diff checks passed.
Report: `forcing/work/ready-production-2021-20261127/report.json`.

### Ready-dispatch batch: October–December 2020 (2026-11-28)

Memory recovery: dispatcher 5527047 stopped after a build OOM. All fifteen
initial builders are now terminal: seven completed, five OOM, three failed with
terminated cache workers. Nothing was published. Recovery **5527260** reuses
the same plan/workspaces and all seven successful candidates, verifies original
jobs are terminal, and retains failed attempts plus an exclusive pre-recovery
report snapshot. No successful numerical work is repeated.

Retry builders request **64 CPUs / 125 GiB requested memory**, with **two**
precipitation cache workers instead of four and unchanged four thermal workers.
The 128-GiB scratch guard/160G request remains. First, only the failed December
1–7 block is retried. Its successful candidate receipt unlocks the remaining
stages automatically; a further failure stops dispatch, with no automatic second
retry. The builder limit is 12 under the unchanged 1,024-CPU total cap. Audits,
reader prerequisites, month locks, original retention and final publication
checks are unchanged. Fifteen focused scheduler/cache tests and Ruff/diff checks
passed. Allocation/runtime confirmation remains pending on the live canary;
requested memory is not asserted to be actual peak use. No model jobs changed.

July–September dispatcher 5523614 finalized all 92 days and 73 stages in
**3h23m25s** (27.1 fully published days/hour), with peak reserved allocation
480 CPUs. All affected summaries and four-domain subsets passed acceptance.

Dispatcher **5527047** covers **2020-10-01 through 2020-12-31 (92 days)**.
The existing composite precipitation discovery includes MRMS/HRRR when available
and retains the CNRFC six-hour policy. Temperature reconstruction remains
NLDAS-selected under the existing equivalence gate, not HRRR-only reconstruction.
No scientific-method change is introduced. The planner ceiling now ends at
December 2020; source masks outside the cached bank retain the original fallback.

The batch retains the 1,024-CPU cap, 24 32-CPU builder limit, month publication
locks, scratch safeguards, full-grid/boundary audits, atomic replacement and
four-domain subsetting. Affected September–December summaries are regenerated.
January 1, 2021 remains an unchanged terminal summary input; later repair must
refresh December. This batch alone does not authorize a 2020 model extension
using an unrepaired January 1 terminal forcing hour.

All 17 focused scheduler/cache/mask/era tests and Ruff/diff checks passed.
The preceding batch must be finalized before dispatch. The controller retains
its 48-hour allocation, 44-hour budget and stop-on-failure behavior; no following
batch is automatically launched. Existing NWM runs remain untouched.
Report: `forcing/work/ready-production-202010-202012-20261127/report.json`.

### Ready-dispatch batch: July–September 2020 (2026-11-28)

February–June dispatcher 5518603 finalized all 151 days and 120 stages in
**4h37m46s** (32.6 fully published days/hour). Peak reserved child allocation
was 776 CPUs. All affected summaries and four-domain subsets passed acceptance.

The next authorized batch, dispatcher **5523614**, covers **2020-07-01 through
2020-09-30 (92 days)**. The planner ceiling is extended only through September,
before the October MRMS transition. Existing operational precipitation replay
applies the CNRFC six-hour policy; no numerical policy or temperature method
changes. The exact-mask bank retains its existing fallback for unmatched masks.
Prior July-era validation is reused rather than repeating the scientific campaign.

Resources remain a 1,024-CPU child cap, at most 24 32-CPU builders, 32 publisher
slots subject to month locks, and the 128-GiB scratch guard/160G builder request.
Scope is audited hourly replacement, four-domain subsets, affected June–September
summaries and their subsets, then final lineage acceptance. October 1 remains an
unchanged terminal summary input and its later repair must refresh September.
Existing NWM runs and paused cron settings are untouched. The controller stops
dispatch on failure or uncertain submission; its allocation/budget remain 48/44
hours. No subsequent batch is automatically launched.

Seventeen focused scheduler/cache/mask/era tests, Ruff and diff checks passed.
Report: `forcing/work/ready-production-202007-202009-20261127/report.json`.
The recipe retains its creation-date suffix for continuity; this batch was
submitted November 28.

### Ready-dispatch batch: February–June 2020 (2026-11-27)

January production trial **5517320** passed all 27 stages and finalized all
31 days in **2h35m39s**. Its month-level publication lock serialized about
76 minutes of publishing; this bounded single-month result is not a multi-month
throughput estimate. The accepted January 1 boundary released all four 2019
model extensions.

The next authorized batch covers **2020-02-01 through 2020-06-30 (151 days)**,
stopping before the July CNRFC policy transition. Regression **5518600** gates
dispatcher **5518603**. The same dispatcher now selects either the original January
trial or this explicitly bounded batch; it reuses the existing production
planner and numerical stages without a second implementation.

All child stages share a **1,024-CPU cap**, at most **24 builders of 32 CPUs**
and 32 publisher slots. Month locks still restrict actual publication to one
writer per month, permitting independent months concurrently. Builders retain
the 128-GiB scratch guard and 160G reservation. Pending allocations count against
the cap; downstream ready stages have priority. No NRTRES is requested.

Scope includes audited hourly replacement, four-domain subsets, affected
January–June summaries and their subsets, and final lineage acceptance.
July 1 hourly forcing remains unchanged as the terminal summary input; later
repairs must refresh the affected June summary. Existing model jobs are untouched.
The controller has a 48-hour allocation and 44-hour dispatch budget; it stops on
failure rather than silently retrying or accepting incomplete publication.
Report: `forcing/work/ready-production-202002-202006-20261127/report.json`.
Thirteen focused scheduler tests, changed-file Ruff and diff checks passed;
full regression is required before dispatch. No following batch is auto-submitted.

### Ready-dispatch production trial: January 2020 (2026-11-27)

The uninterrupted arms both passed all 26 stages and sampled exact comparisons.
Static/ready wall times were **2h28m / 2h06m**, a **14.6% elapsed reduction**
(17.1% throughput increase), not the much larger optimistic replay gain.
The user authorized a bounded end-to-end production trial, not archive-wide
scheduler cutover.

Regression **5517319** gates dispatcher **5517320**, repairing **2020-01-01
through 2020-01-31 (31 days)**. The dispatcher consumes task definitions from
the existing production planner; it does not rebuild the scientific workflow.
The planner now exports prerequisites and locks, and accepts a 32-CPU builder
override. Existing default allocations and static submission remain unchanged.
All stages share a **256-CPU cap**, at most four 32-CPU builders, with the
128-GiB scratch guard retained. Pending jobs reserve resources; completed-job
acceptance, not an expired SLURM dependency, unlocks successors.

Scope includes full-grid/boundary audits, preparation, live atomic replacement,
four-domain hourly subsets, affected December 2019/January 2020 summaries and
their subsets, and final per-block lineage acceptance. The terminal February 1
hourly input remains unchanged. Original-data reader prerequisites, month-level
publication locks and summary lanes are retained exactly from the planner.
Each published replacement preserves its recovery original. Model jobs/cron
are not changed. No January target was already accepted under this repair policy
at preflight; the preceding 2017–2019 campaign is fully finalized.

The controller stops dispatch on any failure or uncertain submission and records
owned jobs; it does not retry or cancel children automatically. Final success
requires every block `published_all_products_current`. Assess accepted days/hour,
allocation, waits and publication correctness after this one month; no automatic
next-batch launch is authorized by this trial. The working report is
`forcing/work/ready-production-202001-20261127/report.json`; submission ledger:
`forcing/work/ready-production-202001-submission-20261127.json`.
Thirteen focused scheduler tests passed, including exported reader dependencies
and publication lock preservation; full regression gates execution.

### Bounded live scheduling trial (2026-11-27)

The recovered arms completed all 26 stages each; comparison **5512904** passed
both sampled exact four-field/time checks. As intended, the report contains no
speedup estimate for interrupted timing. The user authorized one uninterrupted
matched repeat: static **5515072**, ready **5515073**, automatic comparison
**5515074**. Both use fresh job-owned workspaces, the same 56-day workload and
128-CPU per-arm budget, fixed dependency handling, unchanged numerical methods
and scratch safeguards. No production publication or scheduling changes are
enabled. Ledger: `forcing/work/dispatch-trial-uninterrupted-20261127.json`;
final report: `forcing/work/dispatch-trial-comparison-5515074.json`.
This is the planned timing comparison, not another scientific-method campaign.

Recovery update: both original controllers stopped on `sbatch` dependency
rejection when referring to completed audits no longer present in SLURM's
dependency table. All 16 submitted builds and all submitted audits completed;
no numerical failure or live publication occurred. The dispatcher already
requires verified acceptance before selecting a successor, so it now omits
the redundant SLURM dependency on those completed jobs. Scientific readiness
remains mandatory inside the dispatcher and the receiving stage's own checks.

Recovery controllers **5512902/5512903** resume the original static/ready
workspaces, recheck completed child acceptance, and submit only remaining work.
The two rejected submissions were checked against queue/accounting before
explicit retry; no accepted job is blindly repeated. A nonblocking controller
lock protects each workspace and pre-recovery reports are retained. Comparison
**5512904** follows both recoveries, including exact payload checks, but reports
**no wall-time speedup** because these runs were interrupted. Recovery ledger:
`forcing/work/dispatch-trial-recovery-20261127.json`. Twelve focused scheduler
tests, Ruff and diff checks passed. Production remains unchanged.

The matched resource probes passed exact four-field/time comparisons. Winter
64/32-CPU jobs took 33m21s/35m28s; summer 34m05s/34m00s. Reported step memory
was about 22–23 GiB, while sampled scratch peaked near **80 GiB**. Thus the
trial adopts **32 CPUs per builder**, but retains **128-GiB scratch admission**
and 160G placement requests. A 64-GiB scratch budget is not safe for these jobs.

Regression **5511854** gates two live arms: static ordering **5511855** and
ready-task dispatch **5511856**. Each arm owns eight seven-day blocks (February
and May 2020, starting on days 1/8/15/22), a **128-CPU cap**, at most four
builders, identical scientific methods, full-grid audits, adjacent-block gates
and isolated publication preparation. The inputs do not overlap the active
2017–2019 repair writers. No arm invokes live publication or summary updates.
Both arms run concurrently (256 child CPUs combined, plus two controller CPUs)
and share storage contention. This is a scheduling comparison, not a test of
new numerical science or a guarantee of full-archive speedup.

The ready selector preserves scientific prerequisites and only removes static
resource-ordering edges. Queued jobs count against reserved capacity, accounting
lag does not release reservations, and successful job-specific acceptance is
required before successors are submitted. Exclusive controller directories and
submission-intent records prevent blind retries; uncertain submission/failure
stops dispatch and preserves the job ledger for inspection. The controller has
a 20-hour work budget within a 24-hour SLURM allocation; there are no automatic
retries. Production continues under the existing scheduler, unchanged.

Comparison **5511857** runs after both controllers terminate. It requires every
trial stage accepted and compares complete four-field payloads/time coordinates
for February 8–14 and May 8–14 across arms. The report records elapsed speedup;
interpret CPU use and waits using the child job ledger. This wave stops after
that report. A meaningful improvement (roughly 15% or more, without failures)
warrants a bounded downstream publication trial, not automatic production
cutover. Otherwise retain the simpler validated production path and reassess.

Submission ledger: `forcing/work/dispatch-trial-submission-20261127.json`.
Arm reports: `forcing/work/dispatch-trial-5511855/report.json` and
`forcing/work/dispatch-trial-5511856/report.json`. Comparison:
`forcing/work/dispatch-trial-comparison-5511857.json`.
Eleven scheduler tests, changed-file Ruff and diff checks passed before
submission; full regression remains a prerequisite for both arms.

### Continue production while evaluating concurrency (2026-11-27)

The next scope is **2017–2019 (1,095 days)**, deliberately stopping before the
2020 CNRFC-policy transition. Inventory jobs **5507380–5507382** feed exact-mask
weight generation **5507383**, then readiness/automatic submission **5507384**.
The preceding batch's final reports were checked before submission; the launch
job checks them again. Production retains the validated 1,024-CPU ceiling,
16-builder/32-publisher maxima, existing resource/scientific dependencies,
scratch admission, output checks and transactional publication. Ledger:
`forcing/work/stage4-next-batch-2017-2019-20261127.json`; production ledger:
`forcing/work/balanced-2017-2019-20261127.json` (created after readiness).

Independent, nonpublishing experiments use settled February/July 2014 inputs:
64/32-CPU matched builders **5507431/5507432** and **5507434/5507435**, followed
by exact four-field comparisons **5507433/5507436**. Both allocations retain
four workers and the **128-GiB scratch guard**, with high-water sampling; a
112-GiB sampled rollout threshold fails the probe if exceeded. This tests
memory/CPU reservation changes, not yet denser per-node scratch packing.
Any scratch reduction requires separate measured headroom and contention checks.
Resource-test ledger: `forcing/work/stage4-resource-tests-20261127.json`.

Offline scheduling replay **5507437** compares static resource dependencies with
ready-task dispatch using completed 2012–2016 stage durations, unchanged CPU
and stage limits, month locks and scientific dependencies. It does not model
extra I/O contention or node scratch placement and is not a live speedup claim.
Report: `forcing/work/scheduling-replay-20261127.json`. No experimental scheduler
controls production; no publication acceptance gates are weakened. Changed-file
Ruff passed. These tests are separate jobs from the production CPU-cap planner.

### Completed 2012–2016 batch (2026-11-27)

All 1,827 days report `published_all_products_current`; all 1,391 production
and reporting jobs completed. Execution ran from 2026-11-26 01:36:53 to
23:10:34 in cluster accounting time: **21h33m41s**, approximately **84.7 days/hour**.
This excludes the preceding mask inventory/weight preparation. On the same
production-stage basis, 2007–2011 took 27h48m07s (65.7 days/hour), so this
batch used **22.4% less elapsed time** and achieved **28.9% higher throughput**.
Different years are not a controlled performance comparison. Concurrency
improvements beyond the 1,024-CPU cap remain deferred for later work.

### Next batch: 2012–2016, 1,024-CPU ceiling (2026-11-26)

The user authorized an increased repair cap, separate from model allocations.
Five annual mask inventories (5491337–5491341) wait for the preceding batch's
2011 finalizer **5474547** to succeed. Common-weight generation **5491342**
depends on all inventories; archive verification/submission **5491343** then
checks every preceding block is `published_all_products_current` before
inventorying replacement ownership and automatically submitting production.
No prior batch is canceled or overlapped by this repair chain.

The nominal scope is 2012-01-01 through 2016-12-31 (1,827 days). The unchanged
64-CPU builder reservation allows up to **16 builders** instead of 12;
publisher concurrency rises from 24 to **32**. All stages share the 1,024-CPU
ceiling; those maxima are not additive. Memory/scratch per job, four-worker
numerics, exact-mask remapping fallback, audits, boundary gates and atomic
publication remain unchanged. Ordinary shared-128/cnt108 is used, never NRTRES.
Monthly summaries and four-domain subsets remain part of completion.

Preparation ledger: `forcing/work/stage4-next-batch-2012-2016-20261126.json`.
Production ledger, created after readiness:
`forcing/work/balanced-2012-2016-20261126.json`.
Nine scheduler tests passed, including 1,024-CPU/16-builder/32-publisher limits
under inaccurate runtime estimates. A 33% higher CPU cap does not establish
33% higher throughput: filesystem contention and scheduler availability remain
limiting factors. Compare accepted end-to-end throughput after execution.

### Mask-cached production: 2007–2011 (2026-11-24)

The exact-mask trial passed both full-grid four-field comparisons and 1,267
regression tests (four skipped). February build time fell from 62.9 to 46.1
minutes; July from 44.9 to 41.1 minutes. The sampled 2003 source archive had
39 exact masks; the four cached masks covered 223 of 347 available Stage-IV
hours. CDO diagnostics confirmed repeated weight generation on the ordinary
path and no generation in cached-mask groups. These sample counts should not
be generalized to later years.

The user authorized using inventories and cached weights in the next repair
batch. The next bounded period is **2007-01-01 through 2011-12-31**, following
the accepted 2002–2006 campaign. Five independent annual inventory jobs
**5472906–5472910** scan exact normalized masks. **5472911** merges successful,
compatible inventories and generates at most **32** matrices for masks seen
in at least **24 hours**. The bank records expected cache coverage and remains
frozen during production. Other masks retain ordinary remapping. This bounds
generation/storage cost without approximating masks or changing science.

After successful weight generation, **5472912** inventories existing hourly
originals, excludes only current accepted four-field replacements with current
subsets, and invokes the existing balanced production planner. Missing originals
or stale previously accepted repairs stop submission for inspection. All
candidate audits, cross-block boundary gates, atomic replacement, four-domain
hourly subsetting, summary refresh/subsetting and finalization remain intact.
The production ledger is created only when the controller submits:
`forcing/work/balanced-2007-2011-20261124.json`. Preparation ledger:
`forcing/work/stage4-next-batch-2007-2011-20261124.json`. Mask bank:
`forcing/work/stage4-mask-bank-2007-2011-20261124/bank.json`.

Builders use the validated two-day cache layout, four cache/four thermal workers,
scratch-only lightweight intermediates and the frozen mask bank. The initial
production allocation is **64 CPUs / 128,000 MiB memory / 160G scratch placement**
per builder with a **128-GiB guarded budget**, up to 12 builders sharing the
768-CPU campaign cap with downstream work (up to 24 publishers). Two such
builders fit a shared-128 node; this avoids allocating four jobs while only two
can acquire scratch slots. It is conservative placement, not 64-way numerical
parallelism. Rightsize further only from measured grouped-remapping scratch
usage; do not assume the previous non-grouped 40-GiB peak applies. All jobs use
ordinary shared-128/cnt108, never NRTRES. Existing NWM chains are untouched.

Twelve focused mask/cache/scratch/scheduling checks, Ruff and syntax checks
passed. Production defaults outside this campaign are unchanged. Accepted
publication rather than scheduler completion remains the success criterion.
The submission recipe schedules an after-any final campaign report; failed
stages remain blocked rather than bypassing scientific acceptance.

### Exact-mask Stage-IV weight trial (2026-11-24)

The user identified four recurring valid-pixel counts: 415,963; 474,490;
507,526; 590,556. Counts are inventory labels, not sufficient cache keys.
The isolated trial hashes the complete normalized validity mask and shape,
inventories both test weeks including cache halos, and generates conservative
weights for at most the four most frequent exact masks. It verifies each
generated `src_grid_imask` against the example's normalized mask. The frozen
bank is bound to the original weights, destination grid, CDO version and
CDO/remapping environment. Changed identities fail closed; unregistered masks
retain the original remapping weights/path, not a nearest-mask approximation.

Only the opt-in `--stage4-mask-bank` benchmark path groups hours by mask, applies
the matching weight matrix and merges results chronologically. Production
defaults remain unchanged. Remapper diagnostics and per-group durations are
retained to test the repeated-weight-generation hypothesis, not assume it.
The validated scratch-I/O option is used in both arms. No published forcing,
mask definition, source preference or PRISM constraint is changed.

Ten focused tests and Ruff passed. Regression **5472010** gates inventory/
generation **5472011**; successful generation enables winter reference/cached
jobs **5472012/5472013** and summer **5472015/5472016**. Exact full-grid four-field
and timestamp comparisons **5472014/5472017** follow. Builders use 32 CPUs each,
at most 128 combined, and 128-GiB guarded scratch budgets. Each job has a bounded
four-hour limit; no automatic retries or production publication. Ledger:
`forcing/work/stage4-mask-comparison-20261124.json`; frozen trial bank:
`forcing/work/stage4-mask-bank-20261124/bank.json`.

Stopping rule: accept this added machinery only if full comparisons pass and
measured remapping/build savings are substantial; otherwise keep the existing
path. These sampled masks do not establish whole-archive mask frequencies.
Broader use requires coverage measurements and retained fallback accounting.

### Scratch I/O experiment (2026-11-24)

The three-day cache layout passed exact comparisons but was slower than the
two-day reference: February 69.2 versus 66.7 minutes; July 54.5 versus 45.7
minutes (internal build times, excluding guard waiting). Do not adopt larger
chunks. Fresh eight-variable baseline-only builds took 146.7 minutes in
February and 94.9 minutes in July, before corrected PRISM constraints or
downstream publication. They do not establish full fresh-build throughput.

New experiment `--scratch-optimized` retains the two-day plan and numerical
settings. It reuses opened source collections during native batch preparation,
loads the active grid once per batch, omits repeated coordinates from explicitly
scratch-only precipitation intermediates, and disables compression for their
rain/source/confidence/QC fields. Timing-source fields and required provenance
remain present. Production output defaults and compression remain unchanged.
Six-hour Stage-IV constraints before the July 2020 policy start are neither
discovered nor remapped in this experimental path. Later applicable six-hour
constraints are not removed. Geolocation still comes from the same target grid.

Per-cache reports now separate native preparation, each product's remapping,
compositing/target reads, intermediate writing, and six-hour reconciliation.
Concurrent product remap durations must not be summed as elapsed batch time.
Source/static identities and final candidate audits remain mandatory.

Thirteen focused tests and changed-file Ruff passed. Full regression **5471793**
gates reference/optimized winter builds **5471794/5471795** and summer builds
**5471797/5471798**, all isolated 32-CPU jobs with 128-GiB scratch guards.
Exact comparisons **5471796/5471799** follow successful builders. Ledger:
`forcing/work/stage4-io-comparison-20261124.json`. These tests do not publish,
alter masks, change precipitation selection, or authorize production rollout.

### Stage-IV completion and strategy comparison (2026-11-24)

All 291 block reports for 2002–2006 reached `published_all_products_current`
(1,784 repaired days; 42 prior accepted days retained). All 1,102 stages in the
rightsized continuation completed. Total campaign wall time, including failed
attempts and scheduling transitions, was 38.83 hours (45.9 repaired days/hour).
The continuation alone ran 15.79 hours, but reused 263 stages and must not be
quoted as a full fresh-batch throughput measurement. Across 143 seven-day
continuation reports, median composite preparation was 24.8 minutes and total
candidate build 47.9 minutes. Audit/publication median job times were 23.4/18.1
minutes; these overlapping stages cannot simply be added into batch elapsed.

The bounded comparison uses February 8–14 and July 8–14, 2003 (winter/summer
cases; inspect actual rainfall before calling them representative wet/dry
conditions). Reference jobs **5469650/5469654** retain five two-day caches;
candidates **5469651/5469655** use three three-day caches. This reduces ten
prepared calendar days to nine, with fewer repeated halo/setup operations.
Cache preparation already supports three days; production defaults remain two.
Both arms retain four cache workers, four thermal workers and identical science.
Exact full-grid four-field/time comparisons **5469652/5469656** require both
builders to succeed. No candidate is automatically published.

Fresh-baseline probes **5469653/5469657** independently build all eight baseline
variables for the same seven days in isolated directories. They use 16/8/8
assembly/precipitation/native-repair workers. They do **not** apply corrected
PRISM constraints, publish production files, create summaries or subsets;
their results are component costs, not end-to-end fresh-build timings. A fair
full fresh-build comparison remains a subsequent gate. All six builders request
32 CPUs and 128-GiB guarded scratch budgets for this unproven chunk layout;
CPU maximum is 192 before comparison jobs. Queue/guard waits must be separated
from internal processing times. The eight-job ledger is
`forcing/work/stage4-strategy-comparison-20261124.json`. Two focused tests and
changed-file Ruff passed. Do not roll out the new batching merely because jobs
complete: require exact comparison and useful measured savings.

### Measured-resource correction and throughput comparison (2026-11-23)

The 96-CPU recovery below was an overly conservative placement workaround,
not a demonstrated throughput improvement. The isolated four-worker test
5450900 finished in 77.2 minutes with 40.4 GiB sampled peak scratch; two-worker
5450901 took 124.5 minutes with 38.9 GiB. Comparison 5450902 passed exact
four-field/time agreement. Keep four cache workers. Scratch samples every
15 seconds are observed peaks, not enforced upper bounds.

After preserving nine running stages and canceling 1,102 pending stages,
validation **5453868** tests a wet seven-day block (2003-02-08 through 14) with
32 CPUs, 64,000 MiB memory and a 64-GiB scratch-guard budget. It requests 96G
scratch placement and must remain at or below 56 GiB sampled usage for rollout.
The guard now assigns explicit budgets proportionally to 64-GiB slots rather
than taking every slot for any explicit budget; the default remains unchanged.
Four such builders can fit a 128-CPU node, subject to available memory and
scratch headroom. Other users' scratch remains outside this coordination.

Controller **5453869** waits for that validation to pass and all nine old
writers to stop. It reuses successful stages and submits only unfinished work
at up to 24 builders within the shared 768-CPU ceiling; downstream stages share
that ceiling. No candidates, originals or model results were deleted.
Transition: `forcing/work/stage4-rightsize-transition-20261123.json`;
effective source ledger: `forcing/work/stage4-rightsize-source-20261123.json`;
new continuation ledger (created on submission):
`forcing/work/stage4-rightsize-recovery-20261123.json`.

Do not extrapolate archive completion from isolated builder times. Measure
accepted hourly publication separately from complete daily/monthly summaries
and four-domain subsets. Report wall-clock days/hour, allocated CPU-hours per
day, actual concurrency and wait time; distinguish the recovery's reused work
from newly completed work. Retain failed-attempt cost when reporting the total
campaign, and report the rightsized continuation separately.

A fresh-build comparison is still pending, not established by these tests.
Use identical dates, sources, corrected 13–12 UTC PRISM windows and acceptance
criteria, then include audits, publication, summaries and subsets for both
paths. The legacy fresh PRISM path cannot be used unmodified merely to obtain
a faster number: it still contains the old window selection. Baseline-only
timings are a component measurement, not an end-to-end fresh-build result.
Choose the simpler/faster validated path from measured results, without
reopening accepted scientific compromises or repeating successful repairs.

### Stage-IV recovery and bounded optimization (2026-11-23)

The first Stage-IV batch exposed a scheduling mismatch, not a new scientific
failure. At inspection, 38 builds had failed only after the four-hour scratch
slot wait. For 70 completed seven-day blocks, median cache preparation was
50.0 minutes, candidate calculation/writing 21.6 minutes, and additional
elapsed time (mostly guarded scratch waiting) 64.4 minutes; median job elapsed
was 134.8 minutes. These independent medians need not sum. SLURM packed multiple
24-CPU jobs onto nodes while the guard admitted only one large-cache builder.

The user authorized correction. All 729 then-pending stages of this campaign
were canceled after a temporary hold, while 24 running stages were preserved.
No accepted candidates, originals, published forcing or NWM jobs were removed.
Transition record: `forcing/work/stage4-recovery-transition-20261123.json`.

Automatic controller **5450881** runs after any termination of those old writers
and the isolated cache tests below. It reads terminal accounting, reuses every
successful stage, reconstructs scientific dependencies using the existing
resource planner, and submits only unfinished stages. Its submission ledger is
`forcing/work/stage4-recovery-20261123.json`; the one-shot recipe is
`forcing/work/recover-stage4-20261123.py`. An interrupted submission is recorded
and must not be blindly duplicated. After-any dependencies only govern this
recovery transition; scientific dependencies in the new chain remain afterok.

Replacement builders request **96 CPUs / 192,000 MiB memory / 280G scratch** on
shared-128. Two such builders cannot fit the partition's 257,000-MiB nodes.
This is placement/resource isolation, not 96-way numerical parallelism: cache
and thermal workers remain four each. The repair ceiling stays 768 CPUs, at most
eight builders, with downstream work sharing that budget and existing month
ownership. Existing scratch locks/headroom remain a safety backstop. Other
users' scratch is not reserved by this mechanism; observe actual waits.

Isolated same-week tests **5450900** (four cache workers) and **5450901** (two)
rebuild January 8–14, 2002, with identical resources and numerical settings.
Job-local allocated scratch usage is sampled every 15 seconds; reports are
`forcing/work/stage4-profile-<job>.json`. Comparison **5450902** requires exact
time/four-repaired-field agreement; no live publication occurs. The comparator
now derives expected cache-hour counts from block length instead of assuming
the historical two-day experiment. These tests do not automatically change the
production worker setting. The recovery controller waits after-any for their
completion to avoid overlapping the repair budget, not to adopt an unreviewed
optimization. Nine focused scheduler/scratch tests and changed-file Ruff pass.

Stopping rule: restore safe throughput first, measure cache concurrency/scratch,
then adopt a smaller footprint only with numerical equivalence and measured
benefit. Do not reopen accepted PRISM science or repeat successful publication.

## Stage-IV continuation: 2002–2006 (2026-11-22)

The 1996–2001 batch passed all 356 final publication reports (2,192 dates),
including summaries/subsets. All 1,665 stages completed; elapsed time was
12.44 hours, or 176.2 days/hour. No forcing repair writers from that batch remain.

The next five-year inventory has 1,784 unrepaired days, 42 already repaired
days and no missing hourly files/manifests. The preserved days have current
combined-repair output identities, no derived products pending and current
source/output identity receipts for all four subsets. Their payloads are not
recomputed. Inventory: `forcing/work/repair-inventory-2002-2006-20261122.json`.

Ledger: `forcing/work/balanced-2002-2006-20261122.json`, 291 blocks and 1,365
stages, jobs **5437362–5438728** (noncontiguous), after-any report **5438734**.
Every stage depends on regression gate **5437347**, which passed 1,262 tests
with four skips. Nine focused scratch/scheduling tests and Ruff passed too.

This uses the validated `benchmark_repair_era.py` composite precipitation
preparation (four cache workers), then four thermal workers with
`fast_8_stable`, full-grid audits, boundary checks and the existing transactional
publication/summary/subset/finalization sequence. Month/gap tails now allow
one through seven days. The recipe's explicit `--stage4-era` mode is bounded to
2002 through June 2020; later CNRFC/HRRR/MRMS eras need their own reviewed scope.
No NLDAS-only precipitation shortcut is used for these dates.

The shared repair ceiling remains 768 CPUs, with at most 32 builds and 24
publishers, and two month lanes per year for summaries/subsets. Builds request
24 CPUs, 48,000 MiB memory and 280G scratch on shared-128/cnt108. No NRTRES.
The 280G placement request fits the partition's 300,000-MiB advertised scratch;
a 300G request would exceed it. The composite wrapper holds **all shared repair
scratch slots on its host**, requires 256 GiB free budget plus 20 GiB headroom,
and cleans only its regenerable modern-timing/combined-repair/retiming scratch
directories on exit. The bounded wait remains four hours; the job limit is
eight hours. This coordinates our guarded builders, not arbitrary other users.

Initial observation: six builders acquired slots while 26 waited on shared
nodes. Allocated build CPUs therefore are not equivalent to active computation.
Do not extrapolate early-era throughput to this larger-cache phase; examine
actual slot waits and processing throughput before increasing concurrency.
Numerical work has started, but no completion/publication claim is made at
submission. NWM reruns continue unchanged, and routine forcing/model cron
remains paused.

## 1996–2001 continuation (2026-11-22)

All 296 workspaces from 1991–1995 report `published_all_products_current`
(1,826 days); the final report job 5420710 completed. No prior repair jobs
remain active. This allows another independent batch without doubling the
repair resource budget or overlapping publication ownership.

The next inventory contains **2,192 unrepaired days**, no missing hourly
files/manifests, covering 1996-01-01 through 2001-12-31. It stops before the
Stage-IV era: 2002 onward requires the validated composite precipitation timing
path rather than this NLDAS-era recipe. The ledger is
`forcing/work/balanced-1996-2001-20261122.json`; inventory is
`forcing/work/early-repair-inventory-1996-2001-20261122.json`.

Use the unchanged four-worker numerical method, full-grid and boundary gates,
transactional hourly replacement/subsetting, then daily/monthly summaries and
final publication checks. Resources remain 768 repair CPUs, up to 32 numerical
jobs, 24 publishers and two monthly summary/subset lanes per year. The 1,665
stage jobs plus 52 new model startup/annual jobs fit below the 2,000-job QOS
submission limit. All use shared-128/cnt108, without NRTRES. Model chains have
their own maximum 224 CPUs. The previous batch has finished, so no shared
boundary writer is active; preceding-December summaries are refreshed normally.

Submission/execution state is recorded incrementally in the ledger. Submission
does not imply publication acceptance; per-workspace final reports remain the
authoritative completion checks. Ordinary cron cycles remain paused.
Submission completed: 1,665 stage jobs **5429995–5431661** (noncontiguous IDs),
plus after-any year-finalizer report **5431664**. All 356 blocks are queued;
the numerical stage began with 32 running jobs/512 allocated CPUs.

## 1991–1995 batch and downstream concurrency trial (2026-11-21)

The next inventory contains 1,826 unrepaired dates and no missing hourly files
or manifests. Five years keeps the 1,385-stage submission below the shared-QOS
2,000-job submission limit alongside the four model chains. This campaign uses
the same numerical method, 16-CPU/four-worker builds, full-grid audits and
transactional publication as the completed early-era batch.

Ledger: `forcing/work/balanced-1991-1995-20261121.json`; inventory:
`forcing/work/early-repair-inventory-1991-1995-20261121.json`. The ledger records
partial versus complete submission. All jobs require full-suite test gate
5419323, in addition to their ordinary scientific and resource dependencies.
Submission completed: stage jobs 5419324–5420709 (IDs are not contiguous),
with after-any final report 5420710. Test gate 5419323 has been released; its
success is required before any production stage executes. No jobs from the
completed preceding campaign were canceled by this submission.

The shared repair CPU ceiling remains 768, with up to 32 numerical jobs and
**24 publishers**, increased from 16 as a production concurrency trial. Review
aggregate publication throughput and scratch/I/O contention before retaining
24 as a permanent default. Numerical memory/scratch requests and acceptance
checks are not reduced. Model jobs have separate allocations.

Monthly summaries and summary subsets opt into `--parallel-months`: they hold
shared year locks and exclusive month locks, while older year-wide writers
retain exclusive year locks. This prevents both same-month overlap and
conflicts with legacy jobs. The submission plan uses two month lanes per year
for summaries and their subsets. Requests spanning multiple months are rejected
in this mode. Each month still waits for all hourly writers through the next
midnight, and preceding-month summaries are refreshed when the first day's
hourly file changes. Month concurrency is an ownership/scheduling change, not
a scientific or reduction-method change. Twenty-three focused scheduling,
ownership and summary tests passed before submission; full-suite validation
gates execution. Root/year/month exclusion is tested in both directions.

Future batches should overlap the numerical stage with this batch's downstream
tail only under a coordinated shared CPU budget and explicit boundary-day
dependencies. No independent second 768-CPU repair campaign is authorized by
this submission.

## Early-era balanced production (2026-11-21)

### January 1981 archive-edge follow-up

The complete 1981-01-01 through 1986-01-01 manifest inventory found only
January 1–2, 1981 unrepaired; all 1,827 daily subset receipts exist and report
passed for each of the four domains. This metadata check is not a new payload
audit. The five spin-up gap finalizers have completed successfully.

An isolated two-day candidate is submitted as 5417570, with full-grid audit
5417571 and after-any report 5417572. Ledger:
`forcing/work/prism-start-edge-19810101-20261121.json`. No publication is scheduled
until its edge diagnostics are reviewed, including the handoff to January 3.

Explicit `--prism-start-edge` mode is restricted to January 1/2, 1981 in the
combined tiled runner. It omits unavailable pre-1981 PRISM targets and applies
the existing thermal method to the contiguous available target windows starting
January 1. Earlier halo windows retain NLDAS-derived baseline temperatures;
they are not manufactured PRISM observations. The first available window uses
the existing method's one-sided edge behavior. Rain repair, coupled humidity/
longwave adjustment, unchanged-field checks and publication gates remain in
place. Ordinary dates take the unchanged path. Eleven focused tests passed,
including exact equivalence of the ordinary path and the available-window
suffix against the existing solver. The candidate remains unaccepted until
the full-grid and archive-edge diagnostics finish.

The initial candidate stopped before thermal processing: the first rain window
straddles monthly-constrained December 1980, so its daily acceptance receipt and
reusable daily spatial target do not exist. The explicit archive-start mode now
reconstructs only the January 1 window using the existing direct conservative
PRISM fallback and NLDAS hourly proportions, with the usual independent direct
depth/volume audit. It does not relax the reuse gates for other dates. Only the
1981 portion is proposed for publication; the December 1980 portion remains
unchanged, so the cross-era window must not be advertised as fully reconciled
in the live archive. Twenty-four focused tests passed. Retry job IDs are recorded
in the same ledger under `retry_jobs`; live publication is still withheld.

The successful retry (5417574) and full-grid audit (5417575) now feed the
conditional release chain in
`forcing/work/prism-start-edge-publication-20261121.json`:
handoff review 5419238 → preparation 5419239 → hourly/four-domain publication
5419240 → December 1980 and January 1981 summaries/subsets 5419241–5419244 →
final lineage check 5419245. December summaries must refresh because their
ending midnight is in the repaired January 1 file; December hourly data are
not modified. The summary subset selector now supports the historical archive
from 1979, using the same bounded-month behavior. Twenty-five focused tests
passed. Archive-edge limitations are retained explicitly in prepared NetCDF
metadata and hash-bound evidence.

The handoff uses the already accepted January 3 live file and retained original
rainfall targets; it checks the full cross-boundary rainfall total on the verified
PRISM footprint. Temperature jumps are reported, with finite/physical active-cell
checks, not a new requirement for perfectly smooth temperatures. The readiness
gate 5417587 is no longer manually held: it depends on successful finalization
5419245 and independently checks all five spin-up years before model jobs start.

The metadata inventory found 1,823 remaining repairable days through 1990:
60 gaps in 1981–1985, followed by 1,763 days in 1986–1990. Already repaired
dates are excluded. January 1–2, 1981 remain explicitly excluded because the
thermal halo requires unavailable pre-1981 daily PRISM; this batch must not be
reported as complete spin-up readiness while those dates remain unresolved.

All 1,454 production-stage submissions completed (5413031–5414489, with gaps
in IDs); the after-any reporting job is 5414491. The first 32 numerical jobs
started with 16 allocated CPUs each (512 total); no jobs were held at this check.
The authoritative ledger is
`forcing/work/early-balanced-20261121.json`; its `status` distinguishes partial
submission from a fully submitted campaign. The inventory and dependency plan
are `forcing/work/early-repair-inventory-20261121.json` and
`forcing/work/early-balanced-plan-20261121.json`. The plan has 303 disjoint,
month-contained blocks and 1,454 jobs, including acceptance, publication,
monthly summaries, four-domain subsets and final lineage checks. Eighty old
pending 1987–1988 jobs were superseded; their existing artifacts are retained.

The shared CPU ceiling is 768, with at most 32 numerical jobs (16 CPUs/four
workers each) and 16 publishers. Audits and downstream stages share the same
budget. Resources are on `shared-128`, without NRTRES. Short boundary blocks
use the existing numerical path for one to six days and the same full-grid
acceptance checks; seven-day and shorter streamed jobs retain the measured
64-GiB scratch admission budget. Twenty-six focused tests passed for the
planner, short-block scratch admission, tiles, batch handling and subsetting.

Monthly summaries begin as their complete input month and next midnight become
ready; they no longer wait for all repairs in a year. Publication remains gated
on audits, boundary checks and completion of neighboring original-data readers.
Final lineage checks—not SLURM completion alone—establish published products
as current. Cron and model operations remain paused.

## Completed-batch review and next scheduling preparation (2026-11-21)

The 1,232-day batch finished all products in 14.79 hours (83.3 archive days/hour).
Accounting across original and replacement stages shows 154 mean allocated CPUs,
416 peak, only 26 minutes at 400+, and 9.86 hours below 160 CPUs. This scope
excludes unrelated jobs and the preceding recovery tranche. Measured evidence:
`forcing/work/ready-performance-20261121.json`. The major tail was publication
followed by annual summaries (about 221 minutes per affected year). All 176
numerical reports had sampled scratch peaks of 30–32.2 GiB. Accounting MaxRSS
is not aggregate process-pool memory; do not downsize numerical memory based on
the roughly 2-GiB step samples. The larger numerical request remains 16 CPUs,
32 GB, four workers. The first extra publishers at a 16-job limit retained
approximately 17-minute seven-day runtimes.

`hydro_ops.forcing.repair_schedule` now provides a pure dependency planner for
the next campaign, not another runtime controller. A shared CPU-slot budget
allows downstream work to use slots released by earlier stages. Scientific
edges remain `afterok`; CPU slots, publication limits and lock ordering use
`afterany`. The limit is enforced through completion dependencies, not assumed
elapsed time, so slower jobs cannot exceed the budget. Publisher month locks
and summary/subset year locks remain mutually exclusive. All existing acceptance
gates and scratch admission still apply. A future submission recipe must consume
the plan in its returned order and preserve both edge types.

Monthly summary readiness includes all writers covering the month **and the
next day's midnight**, including December/January. Updates on a month's first
day also dirty the preceding daily/monthly summary. Existing boundary inputs
outside the campaign still need an audited coverage preflight. Summary subsetting
now accepts a bounded start date, preserving January-1 defaults for older callers,
so monthly completion does not repeatedly subset the whole year. Same-year
summary writers remain serialized under the existing locks; different years can
progress concurrently. No live archive was modified by these planner changes.

The dry-run replay is `forcing/work/repair-scheduling-replay-20261121.json`.
Using measured stage times gives idealized durations of 9.6 hours at 512 CPUs,
8.6 hours at 768 CPUs/16 publishers, and 8.1 hours at 768 CPUs/24 publishers.
These exclude queue delays, failures, scratch waits and additional I/O contention;
they are ordering comparisons, **not production ETAs or validated 24-publisher
performance**. They also show that raising the ceiling alone has diminishing
returns for a finite five-year tranche. Start with 16 publishers; use a bounded
24-publisher production wave only after reviewing aggregate throughput.
Fifteen focused planner/subsetting tests passed, including variable-runtime CPU
limits, lock exclusion, failure-isolated capacity edges and leap/year boundaries.
Full-suite validation job 5412671 passed: 1,251 tests passed, four skipped.
The next production submission is recorded above.

## Rolling queue recovery (2026-11-21 UTC)

The user subsequently authorized a **768-CPU campaign ceiling** (six 128-CPU
node equivalents) for the next batch, not an exclusive-node allocation. Continue
using shared-128. Re-evaluate actual throughput before submission; do not simply
increase numerical jobs and accumulate an unbounded publication backlog.
A starting allocation to evaluate is 24 numerical jobs × 16 CPUs, 20 audits ×
8 CPUs, 16 publishers × 8 CPUs, six preparation/gate slots × 8 CPUs, and a
48-CPU pool for summaries/subsets/finalization: 768 CPUs total. These are stage
budgets, not a newly submitted campaign or a measured optimum. Account for all
stages in the cap, retain four numerical workers, 32-GB numerical allocations
and 64-GiB scratch admission, and carry forward month-aware publication ordering
and failure-isolated capacity dependencies. Preserve actual data dependencies.

The first five additional publishers at the ten-job limit finished in
16.9–17.5 minutes versus the earlier 16.8-minute median. On user authorization,
the current batch's limit was increased to **16 publishers / 128 CPUs**, using
the same dependency-only reorder with a new evidence ledger:
`forcing/work/publication-sixteen-lanes-20261121.json`. Running jobs remain
unchanged. Compare aggregate publication throughput and per-job elapsed times
after the expanded wave before adopting a larger limit; the tail may have fewer
independent months available. No next batch is submitted by this change.

After all 176 builds/audits/preparations and 46 boundary gates completed, the
publication drain was reordered into ten month-safe lanes. Chronological
cross-month blocks had inadvertently coupled successive months, reducing useful
publication concurrency to five. The new order favors independent single-month
blocks, schedules crossing blocks only after their overlapping writers, and
retains a ten-job cap through `afterany` lane dependencies. It changes only
pending publisher dependencies, not job IDs, accepted candidates, running jobs,
locks or annual completion dependencies. All scientific prerequisites were
verified `COMPLETED/0:0` before removing their satisfied edges. Exact updates and
the overlap/concurrency-checked plan are in
`forcing/work/publication-ten-lanes-20261121.json`; the recovery ledger commands
are synchronized. This is a publication-drain optimization, not permission to
remove reader dependencies while numerical work is still active.

The earlier recovery finished: all 60 seven-day workspaces (420 days) report
`published_all_products_current`. The rolling queue increased numerical
throughput (151 seven-day candidates completed in about twelve hours), but three
publishers collided on nonblocking month locks. Two numerical jobs were marked
out-of-memory; a third exited 119 without a Python traceback, so its cause is
not established. Capacity-only `afterok` chains amplified these few failures
into unrelated cancellations. These are resource/scheduling failures, not a new
scientific acceptance policy.

The recovery ledger is `forcing/work/spinup-ready-recovery-20261121.json`.
It preserves 461 completed/running stages and replaces 307 failed/canceled or
pending stages. Only pending jobs were canceled; running jobs and accepted
artifacts were retained. Replacement numerical jobs request 16 CPUs/32 GB with
four tile workers and the same 64-GiB scratch admission budget. This is a bounded
retry, not a claim that exit 119 has been diagnosed.

Publishers serialize by every calendar month they own, including crossing
blocks. Already-running publishers precede replacements in those months.
Capacity-only lane and month-order dependencies use `afterany`; actual candidate,
audit, boundary, halo-reader and completion dependencies remain `afterok`.
The publication lock helper additionally permits a bounded 900-second wait,
without weakening exclusive locks, identities or acceptance checks. Tests cover
timeout, successful acquisition after contention, and unchanged immediate-failure
behavior for other callers. Annual summaries and finalization are resubmitted
with replacement IDs. The ledger records a final status-report job and a full
test-suite job. No weather-source rebuild, science change, cleanup or cron/model
restart is part of this recovery.

## Throughput simplification: pipeline and consume tiles (2026-11-20)

The recovery chain remained unnecessarily serialized: a new round's numerical
work waited for prior summaries and finalization, even after hourly publication
was complete. On user direction, 36 pending numerical jobs now depend on the
previous round's last hourly publisher instead. Nine pending first publishers
explicitly retain the prior finalization dependency. This overlaps numerical
work with derived-product completion without racing a publication against the
earlier summary/finalization audit. Active ledger commands and
`pipelined_dependencies` record the changes. The update does not claim all
remaining spin-up dates have been queued.

The parallel writer no longer accumulates all 270 spatial tiles before assembly.
It keeps at most one outstanding task per worker, copies completed compressed
chunks directly into the open private candidates, verifies exact encoded
readback, and deletes only the consumed scratch tile files. Expected spatial
ownership is checked for duplicates and omissions. The existing final
conservation, untouched-variable and full-grid audits remain. A common chunk-copy
helper serves both the legacy assembly checks and the streamed path; there is no
new scientific method or competing production mode. Candidate reports record
`streamed_tiles` and sampled allocated scratch bytes across the job workspace.
Per-tile file paths in reports are historical intermediates, not retained files.

Focused checks cover exact compressed equivalence including partial-edge tiles
and out-of-order assembly, plus bounded worker-queue consumption. Full-suite
validation is job 5397673. Useful production block 1985-01-01–07 starts with
5397664, followed automatically by audit/gate/preparation 5397665–67, publication
5397668, summaries/subsets 5397669–71 and finalization 5397672. Its publication
waits for queued 1985 rounds to finalize, avoiding a race with their cumulative
January–April summaries. The owned January block needs the December 31 daily
summary, so December/January summary lineage is refreshed too. Ledger:
`forcing/work/spinup-streamed-19850101-20261120.json`.

The measured seven-day streamed jobs use approximately 31–32 GiB of scratch.
The guard now budgets 64 GiB for explicitly selected seven-day combined runs
with four or eight tile workers, permits at most four slots per node, and retains
20 GiB free-space headroom. Other configurations require two slots (128 GiB).
This is admission control, not a cluster-wide reservation; unrelated users can
still consume scratch. Focused tests cover both slot budgets.

The next spin-up tranche uses a rolling queue of 40 numerical/audit lanes for
May–December 1981–1985, plus January 1–7, 1986. Numerical lanes wait for the
previous lane's audit, not publication or summaries. Overlapping adjacent-block
gates protect every boundary within the tranche; publication waits for all gates
and numerical halo readers touching its owned dates. Ten preparation and ten
publication lanes bound downstream concurrency. Existing January–April work
finishes without cancellation. Existing January 1985 publication also waits for
the December 1984 numerical halo reader. Annual summaries/subsets follow hourly
publication, with the December 1985/January 1986 reduction boundary coordinated.
Submission state and exact dependencies are recorded in
`forcing/work/spinup-ready-20261120.json`; an interrupted submission must be
inspected, not rerun blindly. This tranche is not a claim of complete spin-up
coverage: January and late-April gaps still require reconciliation, including
the unresolved January 1–2, 1981 archive-start halo.

Preserve accepted repairs; rebuilding weather data would not solve these
scheduling/storage bottlenecks. No outputs or recovery originals were discarded,
and no model runs or cron cycles were restarted.

## Sustained-chain recovery (2026-11-20)

The first sustained tranche stopped: 16 numerical jobs reported scratch ENOSPC,
one lost a process-pool worker, and the next 1981 round failed on a legacy receipt
`path` lookup. Slurm canceled 310 dependent stages. February 1–28 in 1981, 1987,
and 1988 did finish publication, subsets and summaries (84 days); other years
must not be inferred complete from candidate existence. The earlier throughput
projection is provisional until this failure mode is controlled.

Two bounded operational fixes, with no change to the accepted numerical method:

- Initially, `run_repair_scratch_guard.py` limited early-era repair writers to
  at most two per node (fewer on smaller disks), with a 120-GiB task budget,
  20-GiB free-space headroom and a four-hour bounded wait. It holds a host-keyed
  advisory lock through computation and cleanup of this job's regenerable scratch
  directories. `--tmp` remains a placement constraint, not a reserved capacity.
  Other users/jobs do not honor these locks, so this is not a cluster-wide disk
  guarantee. Publication originals and accepted candidates remain on permanent
  storage. Modern cache preparation needs equivalent guarding before ramp-up.
- At repaired/unrepaired boundaries, rain-target extraction resolves the retained
  **pre-retiming original** and historical acceptance evidence, bound to the live
  publication/transaction and original SHA-256. Merely accepting the new receipt
  schema would incorrectly sum newly shifted data over the old 12–11 window.
  Missing/stale evidence fails closed; original conservation and PRISM checks stay.

Twenty-four focused tests and changed-file Ruff checks passed. Full-suite job
5396981 passed **1,239 tests, four skipped**. First guarded attempts failed before
processing because `/scratch/<user>` is scheduler-owned. Host-keyed lock files now
live under `forcing/work/.repair-scratch-slots/<hostname>-<uid>/`, independent of
job-private scratch or `/tmp` namespaces. Compute-node preflight 5397023 passed.
The stopped first recovery ledger remains historical evidence, not the active
job list. Production handoff retry **5397088** (1981-03-01–07) was observed
running with its scratch slot acquired; it is not yet claimed accepted.
Active recovery ledger:
`forcing/work/spinup-fourfield-recovery-20261120-v2.json`; it maps all 300 stages
for 1981–1985 to preserved or replacement job IDs. There are 267 new downstream/
retry submissions (5397121–5397399, not a contiguous range) plus the separately
submitted handoff job; completed stages
are reused. Expired successful Slurm dependencies are omitted only after sacct
confirms success; their artifact IDs remain in audit/preparation arguments.
The afterok chains still require audits, publication, summaries and finalization.
After-any status collection is job 5397472; it does not confer acceptance itself.
No 1986–1988 continuation is released. No new spin-up year is declared complete,
and model/cron operations remain paused. Next stopping rule: pass the real
sequential handoff and observe scratch-bounded retries, then continue production
without another scientific-method benchmark campaign.

## Sustained production tranche

**Priority update:** finish the spin-up forcing for 1981–1985, plus
1986-01-01, before expanding later-year production. On user direction, the 24
pending numerical roots for rounds 2–3 of 1986–1988 were placed on user hold;
their dependent chains remain intact. Already running first-round work and its
publication chain are allowed to finish, preserving invested processing. The
submission ledger records the exact held IDs under `spinup_priority`. Do not
release them merely because a queue slot opens: first complete and audit the
spin-up coverage, including January gaps and the 1981 PRISM-start edge case.
Current 1981–1985 queued rounds cover only February through late April, not
complete years; remaining spin-up dates are the next submission priority.
Model readiness requires hourly CONUS/subdomain acceptance and continuous
coverage through the ending boundary, not simply successful candidate jobs.
Do not automatically resume old model chains or cron from this scheduling change.

All 16 early-era blocks and the integrated 2004-02-01–07 block finalized as
`published_all_products_current`, with no derived products pending. This is
119 published calendar days, including all four subsets and affected summaries.
Early-era elapsed wall time was about 2h50m for 112 days (one seven-day candidate
was reused); the modern block took 2h05m end to end, including 62m38s numerical
processing. No memory failures occurred in this wave.

User authorized sustained production. The next tranche owns **672 days**:
84 consecutive days starting February 1 in each year 1981–1988 (through April
25, or April 24 in leap years). These are not complete repaired years. January
and subsequent dates remain separately tracked; January 1–2, 1981 still needs
the explicit PRISM-start boundary treatment.

Submission ledger: `forcing/work/sustained-fourfield-20261119.json`. The one-off
submission recipe beside it uses only the existing validated runners. Jobs
5389668–5390147 form eight independent year lanes, each with three automatic,
success-dependent 28-day rounds. Each round has four seven-day candidates,
individual full-grid audits, an adjacent-block gate, serialized live publication,
CONUS summary refresh, four-domain summary subsets and final lineage checks.
A failed prerequisite stops its dependent work rather than publishing unchecked
data. A submission ledger is not evidence of completed publication.

Initially 32 numerical jobs were observed running, each with eight CPUs: **256
CPUs total**. Four thermal workers per job, 16,000 MiB, 120 GB scratch placement
request; shared-128 and no reservation. Summary tasks use 16 CPUs. Next rounds
start after their own year's finalization, without waiting for other years or
another manual launch. Original snapshots are retained; cron/model runs remain
paused. No science or shared production scripts changed for this submission.

Whole-archive planning estimate: roughly 7–10 processing days at an effective
512-CPU allocation if measured early/modern rates scale adequately; allow roughly
10–20 calendar days for queues, I/O contention and repairs. This is an extrapolation,
not a deadline or a measured 512-CPU rate. The current tranche starts at 256 CPUs
to measure sustained contention before increasing further. The estimate covers
forcing repair and downstream products, not NWM reruns. The 1979–1980 monthly-PRISM
period is separate from this daily-PRISM repair campaign.

## Optimized production wave

Memory-bounded runs 5387699/5387701/5387703 all passed exact all-eight-field
payload comparisons against the accepted full-strip reference. Runtime was
25m47s (8 CPUs/4 workers), 23m20s (16 CPUs/4 workers), and 18m48s (16 CPUs/8
workers), versus 23m34s at 64 CPUs previously. Individual worker peaks were
about 3.4 GiB. Full regression job 5387706 passed 1,236 tests with four skips.
Adopt 8 CPUs/4 workers for early-era throughput; no numerical compromises.

The new production wave owns **Jan 3–30 in each of 1981, 1982, 1983 and 1984**:
16 seven-day blocks, 112 calendar days. Accepted candidate 5387699 is reused for
1981-01-03–09, leaving 15 new repairs. Source existence checks passed; publication
still binds original/candidate identities and full-grid acceptance. Workspaces
are `forcing/work/combined-release-YYYYMMDD-scale16-v1`.

| Year | Numerical jobs | Audit jobs | Boundary gate | Preparation / live publication pairs | Summaries / subsets / finalization |
| --- | --- | --- | --- | --- | --- |
| 1981 | reused 5387699; 5387794, 5387796, 5387798 | 5387793, 5387795, 5387797, 5387799 | 5387800 | 5387801/02, 5387803/04, 5387805/06, 5387807/08 | 5387809 / 5387810 / 5387811 |
| 1982 | 5387812, 5387814, 5387816, 5387818 | 5387813, 5387815, 5387817, 5387819 | 5387820 | 5387821/22, 5387823/24, 5387825/26, 5387827/28 | 5387829 / 5387830 / 5387831 |
| 1983 | 5387832, 5387834, 5387836, 5387838 | 5387833, 5387835, 5387837, 5387839 | 5387840 | 5387841/42, 5387843/44, 5387845/46, 5387847/48 | 5387849 / 5387850 / 5387851 |
| 1984 | 5387852, 5387854, 5387856, 5387858 | 5387853, 5387855, 5387857, 5387859 | 5387860 | 5387861/62, 5387863/64, 5387865/66, 5387867/68 | 5387869 / 5387870 / 5387871 |

After-any report: **5387872**. Numerical tasks, audits, preparation and publication
request 8 CPUs/16,000 MiB on shared-128; numerical/publication scratch is 120 GB.
Summaries request 16 CPUs. No NRTRES. Each audit depends only on its candidate;
each year has its own four-block boundary gate. Publication is serialized within
that month but independent years proceed concurrently; summary year locks do not
overlap. Final metadata is set during preparation, enabling the tested immutable
hard-link publication shortcut. Each year refreshes January summaries (including
the affected Jan 2 interval-end day) and all four domain subsets automatically.
All 15 new numerical jobs plus the reused-candidate audit were observed running
simultaneously, with 128 CPUs allocated in total.

The optimized modern path is also scheduled, without another manual launch:
**5387876** repairs Feb 1–7, 2004 using four precipitation-cache processes and
four bounded thermal workers (24 CPUs/48,000 MiB, 280 GB scratch). It waits for
the early-era numerical jobs to terminate, not the whole publication chain, to
avoid stacking its large scratch demand on those jobs. Gates are audit **5387877**,
hash-bound release gate **5387878**, preparation **5387879**, publication **5387880**,
Jan/Feb summaries **5387881**, subsets **5387882**, finalization **5387883**, and
after-any report **5387884**. This single-block gate checks candidate/original
identities; cross-block pairs are empty, not claimed as a new interface test.
The already tested temporal method and internal conservation checks remain.

These are real repairs with accepted publication, not a new method experiment.
Outer dates remain mixed old/new until neighboring dates are repaired. January
1–2, 1981 remains an explicit PRISM-start edge case; this wave does not claim
complete January coverage or complete spin-up years. Preserve original snapshots
and keep model/cron operations paused. Measure end-to-end aggregate throughput
before increasing slots further or issuing a revised whole-archive ETA. Scratch
requests are placement constraints, not proof that simultaneous jobs have isolated
physical disk capacity; watch actual shared-node pressure when increasing slots.

## Throughput reset (2026-11-19)

### Memory-bounded thermal workers

Timing preparation 5385856/5385857 completed in 8,524/3,057 s (2.79x faster),
with all 240 hourly numeric payloads identical (5385858). Publication staging
5385862 saved a 35.9 s legacy copy/rewrite/check for a 4.38 GB file, replacing
it with a 0.020 s immutable link; required hashes/transaction/subsets remain.
The 24-CPU/48,000 MiB job 5385859 lost a worker and failed; its 64-CPU reference
5385860 completed in 23m34s and reported 66,614,720 KiB peak RSS. Memory pressure
is the likely cause, not a confirmed Slurm OOM report. Comparison 5385861 canceled
on dependency failure; no resource reduction was accepted from that attempt.

Workers formerly materialized 256 rows across the entire CONUS width, including
full time-window temperature arrays and coupling intermediates. They now own
256x256 spatial chunks. Chunk-aligned 2-D assembly preserves compressed payloads
without recompression and validates complete, nonoverlapping coverage. Existing
full-width tile records remain readable by the assembler. Rain selection slices
both spatial dimensions; neither science nor temporal halo length changes.
Each worker records peak RSS. More temporary tile files live on node scratch,
not in the published archive. Actual memory and runtime must be measured before
declaring this production-ready.

| Seven-day 1981-01-03 benchmark | Candidate | Exact reference check |
| --- | --- | --- |
| 4 workers, 8 CPUs / 16,000 MiB | 5387699 | 5387700 |
| 4 workers, 16 CPUs / 32,000 MiB | 5387701 | 5387702 |
| 8 workers, 16 CPUs / 32,000 MiB | 5387703 | 5387704 |

All three use 120 GB scratch on shared-128, no NRTRES, private candidates only;
reference is successful full-strip run 5385860. After-any report: **5387705**.
Full regression suite: **5387706**. Forty-nine focused tests and Ruff pass,
including coupled-field/precipitation equivalence on rectangular tiles, partial
edge chunks, missing/overlapping ownership, and the legacy strip assembler.
If accepted, 8–16 CPU jobs offer 32–64 theoretical slots in a 512-CPU budget;
scratch availability and filesystem throughput still limit useful concurrency.
Do not launch all such slots blindly or infer linear scaling from the CPU count.

At user direction, jobs **5385793–5385829** were canceled while still pending;
the 1981 wave changed no production files. Do not resubmit the archive-scale
campaign using the prior phase-barrier/64-CPU-per-task arrangement. The earlier
3–5-week extrapolation is a projection of that inefficient arrangement, not a
required scientific cost or a validated production deadline.

Measured bottlenecks: radar-era job 5382182 spent 8,355 s preparing precipitation
timing versus 1,331 s in combined repair. The repair's thermal/writer phase was
587 s. Its 161-minute total consumed 188 CPU-minutes (about 1.2 CPUs on average).
Early-era job 5367631 took 17m22s and 48 CPU-minutes; a 64-CPU live publisher
5385464 took 19m46s and 17m45s CPU time. CPU accounting/RSS can underrepresent
short-lived child processes; verify allocation and throughput, not just averages.

The next bounded optimization wave keeps the accepted numerical method unchanged:

| Purpose | Jobs |
| --- | --- |
| Seven-day radar-era timing preparation: serial vs four spawned processes | 5385856 / 5385857 |
| Exact per-hour/per-variable payload digest comparison | 5385858 |
| Seven-day early-era candidate: 24 vs 64 allocated CPUs, four tile workers | 5385859 / 5385860 |
| Exact all-eight-field compressed payload comparison | 5385861 |
| One full-size prepared-file staging: legacy copy vs immutable hard link | 5385862 |
| After-any timing/status collection | 5385863 |

All jobs use shared-128, no reservation, private work/scratch outputs, and do not
publish live data. Concurrent primary requests total 176 CPUs. Cache workers use
separate processes/directories (no shared NetCDF handles), the same two-day batches,
same remapping operators and source policy. The timing-only mode saves numeric
payload digests before scratch cleanup so its dependent comparison is automatic.

The release optimization writes final candidate metadata during the existing
preparation rewrite and payload verification. Live staging can then hard-link the
immutable prepared file instead of repeating a scratch copy, metadata edit,
payload scan and permanent copy. Source hashes, audited transaction, old-original
checks, locks and atomic publication remain. Old prepared workspaces retain the
legacy path. A candidate's attributes alone are never evidence of live publication.
This shortcut is under full-size benchmark, not yet adopted for a production wave.

Seventeen focused metadata/transaction/cache/digest/reporting tests pass. The user permits
relaxing smoothness if needed, but no scientific rollback is made yet: the dominant
measured costs are elsewhere. Next rollout must pipeline independent work and
parallelize independent publication months, retaining overlap locks; avoid further
method experiments unless these targeted changes leave a material bottleneck.

## Archive production launch: 1981 first

February's four completion reports are `published_all_products_current` with
derived pending flags cleared. The shared-128 replacement publishers used exactly
64 CPUs and took 18m46s–22m; summaries took 23m35s, subsets 1m26s, finalization 12s.

The first production wave owns **1981-01-03 through 1981-02-27**, eight adjacent
seven-day blocks. Input existence preflight passed. No competing jobs were
running at submission. Frozen `fast_8_stable`, four tile workers, native NLDAS
timing (pre-radar era), and all existing acceptance/publication gates are retained.
Each numerical task requests shared-128, 64 CPUs, 2000 MiB/CPU, 280 GB scratch,
eight hours. Eight concurrent tasks total 512 CPUs; audit/preparation phases wait
for predecessors so this wave does not exceed that CPU budget. Large scratch
requests may limit placement independently of CPU availability. No NRTRES.

| Stage | Job IDs |
| --- | --- |
| Candidate blocks, starts Jan 3/10/17/24/31 and Feb 7/14/21 | 5385793–5385800 |
| Full-grid output audits | 5385801–5385808 |
| Adjacent-block conservation/hash gate | 5385809 |
| Metadata preparation | 5385810–5385817 |
| Serialized live hourly publication and four-domain subsets | 5385818–5385825 |
| January/February daily and monthly refresh | 5385826 |
| Summary subsets | 5385827 |
| Current-lineage finalization | 5385828 |
| After-any report | 5385829 |

Summary refresh includes Jan 2, whose next-midnight input changes. Products at
outer boundaries remain mixed old/new until adjacent blocks are repaired, and
are not advertised as fully repaired constraint windows. Original files remain
protected. Model and cron cycles remain paused. This is the first 56-day wave,
not a submission of all five spin-up years or the full archive.

Priorities: finish 1981–1985 plus 1986-01-01, then advance chronologically while
subdomain spin-ups/reruns can overlap accepted forcing production. Jan 1–2, 1981
need a separate archive-edge treatment: the frozen thermal stencil requests
PRISM before its 1981-01-01 start. Do not synthesize unavailable PRISM targets
silently. Keep 1979–1980 monthly-constrained history out of this daily repair.

Planning estimate at 512 CPUs: roughly **3–5 weeks of processing**, excluding
queue delays/retries, for the daily-constrained archive through 2026. This is an
extrapolation, not a measured campaign ETA: early-era numerical work was about
17–22 minutes per seven days, radar-era replay plus repair 2h19m–2h41m, with
additional audits, metadata, publication, summaries and subsetting. The estimate
assumes rolling parallel work and publication across independent months, not
one archive-wide publication lock. Refine using aggregate production throughput;
do not promise linear CPU scaling on a shared filesystem.

## February publication chain (2026-11-19)

Resource policy: prefer `shared-128` for the release controller, retaining 64
CPUs, 2000 MiB memory per CPU and 120 GB scratch. `compute-128` is exclusive
whole-node allocation (128 CPUs), regardless of the smaller CPU request; scratch
does not itself cause that allocation. The January live pilot reported about
1.8 GiB peak RSS. Pending February publication jobs 5382852–5382854 are moved
in place, preserving IDs/dependencies; running 5382851 is left uninterrupted.
The pending jobs' NRTRES association is removed under the mpan account policy.
Moving partitions in place retained `OverSubscribe=NO` on 5382852–5382854;
5382852 then encountered `QOSMaxCpuPerJobLimit`. Shared-128 QoS caps jobs at
127 CPUs, below an exclusive 128-CPU node, making the inherited exclusivity
the likely cause despite a 64-CPU request. Attempting to clear that setting
with `OverSubscribe=yes` was denied by Slurm. The jobs remain pending; a fresh
submission directly to shared-128 with downstream dependencies rewired is the
recommended recovery, not a QoS-limit bypass. The reason later changed to
Priority before replacement, so exclusivity is a suspected cause, not a proven
scheduler diagnosis.

Recovery: fresh shared-128 jobs **5385464–5385466** replace 5382852–5382854.
All were verified `OverSubscribe=OK`, 64 CPUs, 125 GiB memory, 120 GB scratch,
and no NRTRES reservation. Completed predecessor 5382851 had a successful
job-specific hourly/subset publication report; it was already purged from the
controller, so the first replacement uses that completed gate rather than an
invalid dependency on the purged job. The new blocks retain serial afterok
dependencies. Summary job 5382855 now depends on 5385466; 5382856 and 5382857
retain their chain. Those downstream jobs were submitted directly to shared-128
and already had the correct sharing settings. New after-any report **5385467**
tracks the replacement IDs. Obsolete pending jobs 5382852–5382854 and 5382858
were canceled only after the replacement chain was installed and checked.

All four February repairs and their output audits passed: core repair 21.6–22.4
minutes per seven days, total with precipitation preparation 2h19m–2h41m, audits
20–21 minutes. Collector 5382190 failed because `days` is an integer in numerical
reports and a list in publication reports. The collector now supports both, with
a focused regression test. Replacement collector **5382835** completed.

Adjacent-block check **5382838** binds all 28 candidates to the candidate hashes
in the accepted subset receipts, records candidate/original identities and audit
hashes, and checks the three shared 13–12 UTC precipitation windows against the
accepted legacy spatial totals on the same PRISM-connected mask. This is an
output conservation gate, not a new method experiment. An initial check 5382834
stopped immediately on a report-field lookup: the candidate hash lives in the
subset receipt, not its summary row. The lookup was corrected before the retry;
no numerical repair reran. Outer month interfaces remain mixed old/new until
adjacent calendar dates are repaired; they are not claimed as complete repaired
constraint windows by this three-interface check.

The established release controller can now prepare directly from accepted audits
plus this boundary gate. It preserves originals and rewrites/verifies metadata,
but does not repeat sandbox transactions, model runs or test subsets per block.
Live replacement still uses the validated four-field transaction authorization
and existing month/subset locks. Eighteen focused reporting, transaction, metadata
and assembly tests passed; Ruff and diff checks passed.

| Stage | Jobs |
| --- | --- |
| Boundary acceptance | 5382838 |
| Parallel metadata preparation, Feb 1/8/15/22 blocks | 5382847–5382850 |
| Serialized live hourly publication/subsets | 5382851–5382854 |
| Stale daily/monthly summary refresh | 5382855 |
| Four-domain summary subsets | 5382856 |
| Current-lineage verification and pending-flag closure | 5382857 |
| After-any report | 5382858 |

All four preparations must pass before live publication begins. Live blocks are
serialized because they share the February lock. Summary refresh covers January
and February so January 31's interval-end summary and January monthly values are
updated too; current unaffected summaries are skipped. Dependent jobs cancel on
invalid prerequisites. Original files remain preserved, and model/cron operations
remain paused. These are scheduled steps, not a completed-publication claim.

## February scale-up and pilot closure (2026-11-19)

The January live chain passed: hourly publication/subsets 19m04s, stale summaries
7m18s, summary subsets 33s. Current lineage checks verified seven CONUS manifests,
28 hourly subsets, eight affected CONUS daily summaries, January monthly summary
and all 128 January summary subsets (36 refreshed, 92 skipped). The controller's
`--finalize-live` repeats only metadata/identity checks and clears pending flags
in the seven live manifests and `live/report.json`. Historical job reports remain
as-at-execution evidence. The collector no longer defaults to falsely claiming
production was unchanged: it reports true when live publication evidence exists,
otherwise unknown. Twelve focused release/transaction tests passed.

Next work is production candidate generation, not another method experiment:

| Calendar ownership | Repair job | Success-dependent output audit |
| --- | --- | --- |
| 2003-02-01–07 | 5382182 | 5382183 |
| 2003-02-08–14 | 5382184 | 5382185 |
| 2003-02-15–21 | 5382186 | 5382187 |
| 2003-02-22–28 | 5382188 | 5382189 |

Four independent 128-CPU/280G-scratch jobs run the frozen `fast_8_stable` repair
path, four thermal workers each. Existing era/combined entry points are reused;
their names/statuses still say diagnostic and do not imply publication acceptance.
Each normal output audit checks CONUS active coverage, timestamps and regional
coupling/ingestion properties. Collector **5382190** runs after all terminate;
invalid dependent audits are cancelled rather than stranded indefinitely.

No February publication is submitted yet: all four blocks must finish against
the same unchanged originals before shared-boundary review and release. Reuse
the accepted numerical/model/transport tests; do not repeat sandbox publication
rehearsals for each production block. Originals remain retained and cron/model
operations remain paused. Scale beyond this month after reviewing throughput,
resource use and the batch results, not after additional method tuning.

## First bounded live release (2026-11-19)

Metadata rehearsals 5381709/5381710 passed all seven days each in 25m32s/26m00s.
Regression 5381711 passed 1,228 tests, skipped four and failed one scratch mock:
the test rejected every `/scratch/` directory, including pytest's own fallback.
The mock now rejects only its intended fake SLURM directory. No production
scratch behavior changed. Fifteen focused scratch, transaction and metadata tests
pass, including four-field transaction interruption/recovery and current-identity
manifest acceptance by the existing summary reader; stale outputs are rejected.

The existing release controller now offers explicit `--publish-live` only after
a passed, at-most-seven-day rehearsal. A separate four-field authorization in
the existing transaction helper requires the frozen policy and scoped acceptance
flags. The summary reader follows the matching plan/audit/transaction hashes and
current published identity; it does not mislabel this as a rain-only repair.
Publication keeps CONUS originals, original manifests, and old subset inodes and
receipts. Current manifests mark summaries pending and point to historical
metadata rather than inheriting stale rain-only acceptance. NetCDF precipitation
acceptance is finalized on a private copy, with unchanged eight-field payloads
verified before replacement. Global/month locks and existing subset publication
code are reused. No scientific method changes or new general framework.

- **5382074**: focused gate on a compute node, including scratch-resident pytest.
- **5382075**: after that gate, live hourly replacement and four-domain subsets
  for **2003-01-10 through 2003-01-16 only**, using the passed January workspace.
- **5382076**: after publication, existing January summary backfill with explicit
  stale replacement; includes January 9 because hour 00 belongs to that interval.
  Unchanged current summaries are skipped; the complete monthly summary is rebuilt.
- **5382077**: after summaries, existing four-domain January summary subsetting.
- **5382078**: after all terminate, collect results. Failed prerequisites stop
  downstream publication; inspect dependency status if the collector cannot run.

These are submissions, not completed publication. April remains untouched.
Forcing/model cron remains paused; no NWM reruns, original deletion or archive-wide
activation is authorized by this chain. Manifest derived-pending flags remain
conservative until the post-chain review confirms summary freshness.

## Release preparation and bounded controller (2026-11-19)

All jobs 5375110–5375116 completed. Both seven-day candidates passed all-eight-
field CONUS active coverage/time checks, regional RH/longwave preservation,
precipitation-window and protected-payload checks, sandbox transaction recovery,
four-domain subsetting and daily summaries. January's full monthly summary passed;
April's full month was explicitly outside scope. CNRFC/UCRB cold prelude and warm
continuation passed ingestion, not independent hydrologic validation. Local
extrema departures remain part of the accepted smoothing compromise (largest
sampled Tmin undershoot 4.4 K); these are distinct from reconstruction-path error.

`bin/prepare_combined_repair_release.py` implements a bounded, resumable
**sandbox-only** release controller. It requires the full-grid audit, tested
candidate hash, successful transport evidence and the frozen thermal method.
It refuses a changed live original; caps a run at seven days; locks its workspace;
prepares private metadata-only copies; preserves inherited attributes in JSON;
retires inherited PRISM timing/QC variables under `historical_`; verifies all eight
field compressed payloads and time; exercises interruption recovery and repeated
publication; writes explicit manifest/derived-refresh lists; and subsets all four
domains. A changed 00 UTC record invalidates the preceding summary day as well.
Partial or unreceipted artifacts fail closed for inspection. It never deletes
originals or modifies the source archive. The existing rain-only production
authorization is deliberately not repurposed for four-field replacement.

Parallel jobs **5381709** (January 2003) and **5381710** (April 2026) test the
controller on the already audited seven-day samples, requesting 64 CPUs and
120G scratch each; SLURM actually allocated 128 CPUs/249208 MB per node.
**5381711** runs the full pytest suite independently;
**5381712** gathers the job-specific reports after all terminate. Initial focused
metadata/transaction tests: 19 passed; changed Python passed Ruff. Candidate
workspaces are `forcing/work/combined-release-20030110-16-v1` and
`forcing/work/combined-release-20260409-15-v1`. Reuse the same workspace for an
explicit retry; never point this controller at a live directory.

After success, review production manifest consumer compatibility (including
static-envelope and lineage expectations), add a separate four-field production
authorization, and enable a bounded live batch with originals retained. Summaries,
subsets and model runs must not be considered current merely because hourly
replacement succeeded. No live publication or model resumption is scheduled by
these rehearsal jobs.

## Final assembled-candidate gates (2026-11-18)

After the explicit numerical-sensitivity acceptance below, freeze the optional
`fast_8_stable` candidate: float64 working arrays, earliest extrema within
0.001 K, smooth conflict trigger, eight range-pull passes, float32 storage.
Defaults for other callers remain unchanged. Integrated-method equality with
the validated diagnostic implementation is covered by a unit test.

- **5375110**, two concurrent 128-CPU tasks: seven-day January 2003 and April
  2026 combined repairs using that explicit option, with four thermal workers
  each. Recheck right-closed precipitation totals and protected payloads.
- **5375111/5375112**, success-dependent audits: every CONUS active cell,
  all eight variables and all 00–23 timestamps; existing CNRFC/UCRB coupling,
  extrema, basin and subset checks also run.
- **5375113/5375114**, success-dependent sandbox publication, injected failure
  recovery, idempotency, four-domain subsetting and daily summaries. January
  includes a complete-month summary; April explicitly omits the unavailable
  complete-month archive rather than failing on missing April 18–30 inputs.
- **5375115**, two concurrent model tasks after April audit: CNRFC/UCRB cold
  prelude and option-1 warm continuation, without replacing the executable.
- **5375116** collects after the dependent jobs terminate. A failed upstream
  may leave success-dependent jobs pending; inspect dependency state as well
  as the collector. No automated production promotion is configured.

These assembled trials remain NLDAS-selected. HRRR/GFS reconstruction evidence
is the separate diagnostic campaign, not a new end-to-end HRRR assembly claim.
Candidates retain explicit diagnostic-only metadata; sandbox transport success
does not authorize inherited production lineage or live archive publication.
Production manifest integration must be reviewed before broad activation.
Focused checks: 40 thermal tests and 54 combined thermal/transaction/assembly
tests passed (overlapping sets), changed Python passes Ruff and batch syntax
checks. No cron or live forcing/model outputs changed.

## Next parallel readiness wave (2026-11-18)

The previous campaign collector 5368897 reports completed jobs, with scientific
review still required. No candidate has replaced production forcing.

| Job | Isolated scope |
| --- | --- |
| 5369835, tasks 0–1 | Seven-day combined repairs starting 2003-01-10 and 2026-04-09; four thermal workers, 128 reserved CPUs per task |
| 5369836–5369837 | Success-dependent physical checks, CNRFC/UCRB subsets and basin diagnostics for the wet-week candidates |
| 5369760–5369762 | Re-audit accepted diagnostic candidates from January 2003, July 2020 and April 2026; quantify Tmin undershoot frequency, quantiles and worst-cell location |
| 5369758 | Actual mixed-hour HRRR/GFS baseline followed by NLDAS arrival, entirely under an isolated work directory |
| 5369759 | Publication/retry, summary and GFS regression contracts: **52 tests passed** |
| 5369838 | After-any campaign report, including failed or cancelled dependencies |

The two wet-week jobs reserve 280 GiB scratch each. An initial 480 GiB request
was rejected before submission because compute-128 nodes advertise 300,000 MiB;
no duplicate wet-week jobs were created. The successful submissions request no
reservation. The previous two-day runner's default remains unchanged; seven-day
tests include the additional next-day precipitation window and thermal halos.

The handoff test does not activate production, write an activation receipt, or
establish repaired HRRR thermal equivalence. The publication tests exercise
contracts with fixtures, not full-size four-field live publication. These remain
explicit limitations rather than implied production acceptance. Detailed
temperature diagnostics report absolute errors/jumps, not added jumps.

Final report: `forcing/work/repair-readiness-campaign-5369838.json`.

### Additional concurrent gates (2026-11-18)

#### Bounded closure policy and final candidate

The user explicitly prioritizes completing repair over eliminating every local
artifact. Separate correctness failures from scientific compromises:

- Hard blockers: missing/nonphysical active-cell forcing, incorrect timestamps
  or windows, changed protected payloads, precipitation conservation/acceptance
  failures, inconsistent coupled humidity/longwave, or unsafe publication/retry.
  A missing intermediate longwave factor must not be silently converted into a
  final active-cell hole. Test final assembled files, not just common finite
  support in the reconstruction diagnostic.
- Numerical target remains 0.001 K, but the user explicitly accepted the rare
  reconstruction-path sensitivity after reviewing jobs 5374764/5374762:
  488/7,495,370 and 483/7,468,770 cells exceed that target; maximum hourly
  disagreements are 4.99 and 6.72 K. These are differences between two corrected
  paths, not observation errors or consecutive-hour jumps. This supersedes the
  earlier proposed 0.1 K ceiling. Keep float64 working precision and float32
  storage; do not add a canonical fallback or further tune anchor thresholds.
  This waiver does not waive physical, coverage, coupling or conservation gates.
- Local PRISM-extrema undershoot/overshoot and small discontinuities are recorded
  with frequency, location and basin impact. They need not block production if
  physical, coverage and basin-scale checks pass; strict exact extrema matching
  is not an objective of the already-agreed smoothing compromise.
- Freeze one candidate, reuse successful wet-week/calendar/model/publication/
  summary evidence, complete full-grid numerical checks, then one bounded
  concurrent production rehearsal with correct metadata and final coverage.
  Further experiments should address a failed hard gate, not cosmetic artifacts.

Saved-curve job **5374342** tested 261 retained examples. With earliest extrema
within 0.001 K and a continuous conflict-strength ramp from slopes 0.9 to 1.1 K/h,
maximum corrected disagreement fell from 11.479 K to **0.000103 K**; all examples
were below 0.001 K. This is selected-example evidence, not archive acceptance.
The ramp remains opt-in and preserves the original zero-tolerance/hard-trigger
defaults. **5374356** tests the single candidate over both full-grid source cases;
**5374357** collects results. 38 focused tests and Ruff passed before submission.

The stable validation uses CDO reference temperature restored to target elevation
as the temperature oracle, rather than the temperature after joint thermodynamic
masking. Joint-state missingness is counted separately as excluded coupling cells.
This prevents mislabeling valid temperature reconstruction as a temperature-mask
error, but does **not** certify donor filling or final active-cell completeness.
Diagnostic completion is not scientific acceptance. No production data changed.

Next diagnosis: **5373953** tests deterministic earliest near-extrema selection
on the saved curves at tolerances 0, 0.0001, 0.0003, 0.001, 0.003 and 0.01 K.
It retains the actual temperatures (no rounding) and reports equivalence,
change from the previous correction, extrema fit and hourly jumps. This optional
argument is experimental; the production/default tolerance remains exactly zero.
**5373954** repeats both source cases with mask diagnostics that count mismatched
samples, active-cell involvement and missing remapped thermodynamic components.
Diagnostic mode continues on common finite support, explicitly records the
excluded mismatches, and cannot grant equivalence acceptance. Strict mode still
rejects every mask disagreement. **5373955** collects both results after any exit.
37 focused tests and Ruff passed before submission; live data remain untouched.

The preceding diagnostic array 5373145 saved evidence of extrema-hour flips
caused by approximately 0.00003052 K baseline differences. The scalar and
vectorized correction agreed on the inspected examples. It subsequently stopped
on finite-mask disagreements, so its approximately 1.2 million examined cells
are only partial-domain coverage. Production's reference-state and target-state
functions use joint thermodynamic validity, whereas sparse reconstruction uses
temperature alone; this is a hypothesis to test against the remapped component
diagnostics, not grounds to discard the coverage gate. Monthly integration
**5373146 passed in 28m50s** and does not need repeating for this investigation.

Follow-up investigation: **5373145** is a two-task diagnostic array for HRRR-only
and mixed-source cases. Unlike acceptance mode, it scans beyond the first
corrected-temperature discrepancy and records the affected-cell count plus
representative worst-cell coordinates, all four window curves/targets, selected
extrema hours, scalar-versus-vectorized differences, and rounded-input sensitivity
experiments. Rounded inputs are diagnostics only; the production correction and
acceptance thresholds are unchanged. Successful execution is explicitly labeled
`diagnostic_complete_not_acceptance`.

The preceding retries 5371963 had baseline differences of at most
0.00003052 K before stopping at corrected differences of 0.302 K (HRRR-only)
and 1.447 K (mixed). These were first-failure observations, not domain maxima.
The working hypothesis is extrema/anchor sensitivity to floating-point rounding;
it is not yet an established cause.

Publication trial **5371964** completed seven sandbox calendar publications,
interrupted-replacement recovery, idempotent retries, four-domain subsetting and
eight daily summaries. It then stopped because April 18–30 Retro daily summaries
were unavailable for a complete April monthly product. **5373146** therefore
tests summary integration using the completed January 2003 candidates and a
preflight-verified complete January daily archive. It regenerates the eight
affected daily intervals and constructs a full monthly summary; it does not
repeat the successful publication steps or fabricate missing April inputs.
**5373147** is the after-any report for both investigations. Focused checks:
47 tests passed, Ruff and shell syntax checks passed. No production data changed.

Retry update: original HRRR array 5369862 stopped on an empty-tile maximum,
before it could establish repaired-temperature equivalence. Publication job
5369863 stopped while constructing a new backup path with an input-only lookup;
it did not publish any production files. The temperature harness now checks
finite-mask equality even for empty tiles, records zero samples there, and
requires positive comparison counts for every hour at completion. Publication
uses a separate destination-path constructor for backups, calendars, subsets
and boundary inputs; existing input lookups still fail on missing inputs.

Focused verification: **60 tests passed**, including empty/mismatched tiles,
per-hour counts, new destinations for all four domains, and existing transaction
and thermal safeguards. Ruff and diff checks passed. Retries:
**5371963** (HRRR-only/mixed array, 128 CPUs each), **5371964** (64-CPU isolated
publication using the completed April candidates and audit 5369837), and
after-any collector **5371965**. No wet-week reconstruction is repeated.

Before large-scale live repair, require successful numerical and full-size
transport gates, scientific review of basin rain timing/totals and localized
thermal extrema, and a bounded concurrent campaign rehearsal with final
four-field provenance/receipts, dependency-aware summaries/subsets and restart
after interruption. The current candidates retain diagnostic metadata; sandbox
transport success alone does not authorize their use as production replacements.
Previously passed model ingestion, year-boundary/leap-day and source-era tests
need not all be repeated unless their relevant code or scientific policy changes.

- **5369862**, array tasks 0–1: five real calendar days, 2026-08-23 through
  2026-08-27, with HRRR-only and mixed NLDAS/HRRR selection. Each task reserves
  128 CPUs and 280 GiB scratch. Compare sparse temperature reconstruction with
  the CDO/reference-state path, include the established GFS northern geometry,
  then apply `fast_8_vectorized` to four corrected 13–12 windows and score only
  the two interior windows. Limits are 0.001 K for baseline/repaired temperature,
  1e-6 kg/kg for coupled humidity and 0.05 W/m2 for longwave differences.
  These are numerical equivalence tolerances, not PRISM extrema-fit thresholds.
  The test does not certify nearest-donor hole filling. GFS is historical
  valid-hour replay, not reconstruction of historical release availability.
- **5369863**: full-grid sandbox publication, dependent on **5369837** passing.
  Uses all seven April candidate calendars, verifies the unchanged four-field
  payloads, injects an interruption after atomic replacement, retries without
  rewriting already-published files, and extracts all four subdomains. Regenerates
  affected CONUS daily summaries, including the preceding day, and one full
  calendar-month summary using unchanged daily summaries outside the repaired
  interval. The mixed repaired/unrepaired month is an integration test, not a
  scientifically accepted monthly product. Candidates retain diagnostic markers;
  no production authorization is issued by this sandbox transport test.
- **5369864**: expanded after-any collector covering both these jobs and the
  preceding wave. Final report is
  `forcing/work/repair-readiness-campaign-5369864.json`.

These submissions do not resume cron or publish to operational directories.
The publication dependency is `afterok` with invalid-dependency cancellation;
the collector uses `afterany` so failures remain visible. Local verification:
48 existing focused tests plus two new sandbox-gate tests passed; changed Python
files passed Ruff, entry points compiled, and shell scripts passed syntax checks.

## Early-era reuse audit correction (2026-11-18)

The four-day 1982 calendar trial (5360489, collector 5360490) completed in
2.7–2.9 minutes per day, but the initial reuse flag applied strict PRISM-grid
round-trip residuals to every acceptance class. Archive attributes show that
1982-01-16/17 and 1982-07-15/17 were deliberately `accepted_fallback`;
1982-01-15 and 1982-07-16 were `accepted_strict` and passed strict tolerances.
The fallback's local round-trip deviations are not alone evidence of corruption.

The diagnostic now requires agreeing per-window acceptance classes from both
calendar contributors. Strict windows retain the original strong-support gate.
Fallback windows are independently checked against direct conservative totals
recomputed from current PRISM on the same strong-support footprint, including
the existing per-cell tolerance and covered-volume check (`audit_direct_depth`).
Unknown, inconsistent and unsupported classes remain ineligible. No tolerance
is relaxed and no archived rain is rewritten by this audit change.

Verification array 5361085 and after-any collector 5361086 repeat the four days
with class-aware checks. The collector reports spatial reuse eligibility only;
outside-PRISM timing, source-version identity and final production publication
remain separate gates. The 22 focused safeguard/window tests pass.

Verification completed: all four calendar tests and the automatic collector
passed. All six unique windows are spatially reusable under their recorded
classes. Each of the four fallback windows has zero failed NWM cells against
the independently reconstructed conservative target; covered-volume relative
errors are at most 2.1e-11. The apparent strict-grid failures were the expected
round-trip behavior of the accepted conservative fallback, not an additional
precipitation defect. The 13–12 UTC timing repair is still necessary.

## Combined multi-day repair benchmark (2026-11-18)

Candidate-only chain: 5362049 (sample batch-equivalence gate) -> 5362050 array
(seven-day separate/combined comparison starting 1982-01-15) -> 5362051
(after-any numerical comparison and timing report) -> 5362052 (conditional
14-day combined run) -> 5362053 (after-any completion report). There is no live
publication, model execution, cleanup of existing data, or automatic retry.
Failed numerical gates prevent the next expensive stage from starting.

`bin/benchmark_combined_repair.py` generates each right-closed precipitation
window once with class-aware spatial reuse verification. Both modes share this
rain-window cache, native-input preload and batched remapping, so the separate
control is already more efficient than rerunning independent old commands.
It is a conservative comparison of the extra thermal/window and writer savings,
not a reproduction of every historical redundant I/O step.

The separate mode corrects six thermal windows independently for each output
day, writes thermal fields, then copies that scratch file once more for rainfall.
The combined mode corrects the entire block with two halo labels on either side
of the required windows and replaces RAINRATE/T2D/Q2D/LWDOWN in one calendar
copy. Both write 256-row-aligned chunks and retain PSFC/U2D/V2D/SWDOWN plus
other datasets as unchanged raw compressed payloads. Intermediate files live
on job scratch; only isolated diagnostic candidates/reports are retained.

Rainfall is changed only in cells connected to the verified strong-support PRISM
footprint. Same-hour original rainfall is retained elsewhere. Serialized fields
are checked immediately; interior noon-ending rainfall windows are reconstructed
from calendar files and checked against reused totals. Coupling checks preserve
relative humidity and the longwave emission factor. All original calendar and
thermal source identities are checked before retaining the candidates. Inherited
lineage/QC is explicitly marked diagnostic-only, not certified production metadata.

The numerical gate requires exact rainfall and finite-mask equality between modes,
with maximum differences <=0.01 K T2D, 1e-5 kg/kg Q2D and 0.5 W/m2 LWDOWN.
These conservative experimental consistency gates do not replace scientific
acceptance. Sample preflight checks both 7- and 14-day halo sensitivity on five
existing monthly datasets. Fifty-three focused tests pass, including calendar
addressing and four-variable unchanged-payload checks.

Reports are `forcing/work/combined-repair-JOBID/report.json` for each worker and
`forcing/work/combined-repair-check-JOBID.json` for gates. Timings include window
preparation, thermal correction/coupling, writes/readback, final window/payload
audits and retaining diagnostic files. Peak RSS is recorded. Main workers request
64 CPUs for memory, 120 GB scratch and three hours, with one compute process;
these are not 64-way compute tests. Daily/monthly summaries, subsetting, radar-era
reconstruction and model ingestion remain excluded and require later tests.
No operational forcing, model output, receipts, cron schedule or shared production
selector has been changed by this investigation. Cron remains enabled; isolate
candidates and pin all inputs before any future publication. An earlier accepted
spatial-total audit does not validate physical hourly window membership.

**Subsequent endpoint decision (2026-11-17):** following the user's request to
include an ending-noon Tmin correctly, adopt D−1 13 through D 12 sampling for
temperature too, in the coordinated repair/new-production path. This is an
explicit day-ending sampling convention, not evidence that PRISM mandates a
particular hourly discretization. Live activation is pending baseline replay and
coordinated implementation. The earlier extrema agreement verified application
under the old convention; it did not independently validate that convention.

## Findings and temporal contract

[PRISM's documentation](https://data.prism.oregonstate.edu/PRISM_datasets.pdf)
defines noon-to-noon days with the ending date as the label.
[NASA's NLDAS definitions](https://hydro1.gesdisc.eosdis.nasa.gov/data/NLDAS/NLDAS2_README.pdf)
distinguish instantaneous Tair from backward-accumulated Rainf.

| Product | Samples for PRISM day D | Consequence |
|---|---|---|
| Precipitation, current incorrect selection | D−1 12 through D 11 UTC | Includes the preceding day's last interval, excludes this day's last interval |
| Precipitation, corrected selection | D−1 13 through D 12 UTC | Covers physical interval (D−1 12, D 12] |
| Temperature, current sampling convention | D−1 12 through D 11 UTC | Instantaneous samples in [D−1 12, D 12); not the precipitation accumulation error |
| Temperature, selected repair convention | D−1 13 through D 12 UTC | Ending-noon sample belongs to day D; still instantaneous |
| Production storage | 00–23 UTC | Unchanged; never publish noon-grouped production files |
| Daily reductions | 01–00 UTC interval ends | Unchanged; summaries must be regenerated from corrected rain |

Corrected rain calendar assembly takes **13 hours from window D and 11 from
window D+1**, while legacy temperature takes 12 and 12. The selected thermal
repair also takes 13 and 11 after recomputation from baseline. Do not shift all
fields, retimestamp existing rainfall, or merely change a shared selector.
`prism_time_windows.py` is a tested candidate contract, not yet wired into operations.

### Precipitation evidence

Cell-level extraction reproduces published WWBC1 basin time series; the problem
is upstream of basin averaging. In the 1991-10-26 event, the next PRISM day's
factor amplifies the rain ending at noon. Reusing the existing per-cell total
but distributing it with native NLDAS over the correct window gives:

| WWBC1 noon endpoint | Published mm | Candidate mm |
|---|---:|---:|
| 1981-12-29 | 17.0762 | 0.1852 |
| 1989-09-29 | 25.7145 | 0.7985 |
| 1991-10-26 | 46.5975 | 4.4473 |
| 2021-10-25 | 32.2282 | 7.2722 |

These are cell-first, area-averaged diagnostics, not accepted production repairs.
The candidate preserves each old window's cell total to floating-point precision.
NLDAS-only timing after radar products become available is **not** an approved
replacement for the existing source-selection/CNRFC policy.

### Temperature evidence and disposition

Exact stored CDO bilinear weights, production elevation files and production
lapse-rate function reproduce the intended PRISM day midpoint in 27 selected
basin/date cases and 186 additional January/July 2003 basin/day cases. The largest
basin-weighted midpoint absolute error is below 0.000015 K. Neighboring PRISM
date labels generally fit substantially worse. Extrema can differ when the
existing range-scale safeguards clip the adjustment; midpoint agreement does
not prove every extreme matches exactly.

There is **no demonstrated whole-day temperature-label error** in these samples.
There are sizeable noon discontinuities from independently adjusted daily curves:
WWBC1 falls 4.38 K at noon on 2003-01-15 versus a nearby native NLDAS increase
of 0.15 K; January's largest sampled basin jump is 7.76 K. A one-hour shift of
already adjusted temperatures does not solve that design problem.

Do not silently shift existing temperature values. The selected endpoint repair
must **recompute the thermal constraint from baseline** on the new sample set,
with coupled Q2D/LWDOWN. Treat continuous daily thermal adjustment as a separate candidate
comparison: original-source curve, current affine constraint, and a continuous
cross-day correction; assess extrema, hourly tendencies and PRISM tolerances
together. If adopted, recompute Q2D/LWDOWN consistently with T2D using existing
coupling, then combine those writes with rain to avoid rewriting the same files
twice. Boundary smoothing alone must not be presented as exact Tmin/Tmax fitting.

The repair scope now includes T2D/Q2D/LWDOWN where the shifted sample selection
changes the correction. Rebuilding all eight baseline variables is not inherently
required: reconstruct the unconstrained temperature curve with existing source
selection, elevation and weights, then use the established RH/longwave-factor
preserving coupling. Verify against full-baseline replay before choosing this
optimization. For the first replay, rebuild sampled NLDAS-only curves in winter
and summer, compare both freshly applied constraints, and examine both 12 UTC
and 13 UTC jumps: moving the coefficient boundary can move a discontinuity
rather than remove it.

### Reconstructed-baseline endpoint replay (5358138 array)

The next isolated phase compares independent, extrema-anchored and short-transition
corrections in parallel; see [temperature smoothing comparison](temperature_smoothing_comparison.md).

January and July 2003 were replayed at WWBC1/GYRC1/FOLC1 cells using native
NLDAS Tair, the stored production bilinear weights, source/target elevations,
and existing affine safeguards. This reconstructs only sampled thermal curves,
not a complete model-ready baseline. Legacy left-window replay agrees with
published temperatures to a maximum basin/day mean absolute error of 0.000044 K,
supporting the reconstruction's applicability in these cases.

In July, the ending-noon sample is the right-window minimum for 85.46% of
area-weighted cell-days at WWBC1, 80.03% at GYRC1 and 64.06% at FOLC1. The
newly applied right-window constraint changes the 23 common hours by mean
absolute amounts of 0.454, 0.470 and 0.519 K respectively. January differences
are smaller (0.083, 0.055, 0.057 K). Both freshly applied conventions reproduce
the intended PRISM midpoint; that property alone cannot choose between them.

Right-closed sampling therefore addresses a material endpoint choice, not just
a metadata preference. It is adopted for the repair. It is **not a smoothing
fix**: the largest January basin boundary jump remains about 7.76 K, now at
13 UTC; the largest sampled July jump grows from 4.71 to 6.23 K. Assess boundary
behavior explicitly before full-scale repair, without promising that a window
change removes independent daily-coefficient discontinuities.

Reports: array January task uses actual job 5358139, July uses 5358138 under
`forcing/work/prism-temperature-window-targets-<job>/report.json`. Synthetic
ending-noon minimum, leap-day and unique-endpoint tests are included in
`tests/test_prism_time_windows.py`. Live selectors are still legacy pending the
coordinated rain/thermal cutover; no archive replacement occurred in this replay.

## Fastest safe repair design

1. **Freeze an inventory and source signatures.** Classify each Retro/NRT day as
   daily constrained, monthly constrained, unconstrained, or unknown. Resolve
   unknowns before mutation. Record policy version, actual hourly timestamps,
   PRISM release, previous acceptance class, envelope and parent identities.
2. **Reuse accepted spatial totals when independently verified.** Recover the
   per-cell total from the *old* 12–11 window; audit it against the intended
   PRISM target with the original strong/weak-support and bounded-fallback rules.
   Reuse only eligible, source-consistent totals. Refit only failures or genuinely
   revised targets. This can avoid almost all expensive spatial optimization.
3. **Recover trustworthy timing, not an already distorted curve.** Prefer retained
   verified preconstraint precipitation. Otherwise build precipitation-only
   source composites with existing cached weights, per-hour selection and CNRFC
   six-hour policy. Do not rebuild the seven meteorological variables. Batch
   native remapping over contiguous days and reuse static operators/donor maps.
   Early NLDAS-only years are the first fast-path candidates. Use existing
   NLDAS/uniform weak-support fallbacks; preserve dry totals and provenance.
4. **Allocate on corrected physical windows.** Preserve eligible per-cell target
   totals, non-negativity and the static envelope. Outside PRISM coverage keep
   unconstrained precipitation rather than treating every finite old total as a
   PRISM target. Explicitly handle source availability and interval definitions
   for NLDAS, Stage-IV, MRMS and HRRR.
5. **One final calendar-file rewrite.** Read consecutive windows once, write
   00–23 output with timestamp-driven addressing, copy unchanged compressed
   payloads, verify all changed rain, verify unchanged fields, and publish through
   existing locks/identity checks/atomic transactions. The general calendar locator
   already uses timestamps; it need not be replaced with hard-coded halves.
6. **Fuse downstream work.** Accumulate precipitation-only daily/monthly sums
   while processing hourly rain; preserve other summary variables. Subset accepted
   CONUS parents into CNRFC/UCRB, then B120/Yampa. Update basin series and web
   products after corresponding archives pass; model-driven products remain tied
   to their model-generation identity until simulations are rerun.
7. **Bounded waves and retries.** Start with full dry/wet months, then one month
   per source era (pre-2002, Stage-IV, July–October 2020, MRMS/HRRR, NRT fallback).
   Test interruption/retry and adjacent-month ownership. Scale to eight workers
   with up to 512 CPUs only after measuring aggregate I/O; CPU allocation alone
   does not accelerate a serial compression writer. Assign calendar days to one
   writer and allow read-only overlap of neighboring windows. Retry rejected
   days only. Retain originals until acceptance and downstream completion, then
   use an audited deletion manifest.

### Boundary and downstream scope

- Primary scope is daily-constrained precipitation from 1981 onward, including
  NRT days already constrained. New unconstrained NRT hours do not need a PRISM
  retiming repair.
- The first corrected 1981-01-01 window touches 1980-12-31 13–23 UTC: explicitly
  own this transition; do not overwrite the entire monthly-constrained 1979–1980
  tier. Separately audit monthly period boundaries before declaring that tier
  unaffected by every possible timing issue. Preserve the partial 1979-01-01.
- A calendar day needs the next noon-ending PRISM target for its late hours.
  At the live edge, preserve the established unconstrained fallback; do not delay
  latest-hour publication for a missing PRISM day.
- Revisions change physical UTC-day/month totals at boundaries even when all
  PRISM-day totals are preserved. Include summary boundary halos and stream
  seams, not only files whose date labels equal the repaired window labels.
- Do not delete/rerun model history during diagnostics. Once forcing acceptance
  is complete, quantify rerun scope and prioritize the four small domains.

## Required implementation surface and acceptance gates

Split precipitation and temperature selection in `produce_prism_constrained_daily.py`
and the operational NRT adapter; update support validators, rain-only trials,
receipts, audits and scheduling dependencies. Update temperature refresh scripts
to the selected right-closed convention in the same coordinated release, after
baseline replay; no implicit migration of existing temperature-only receipts.
Version **all** window/cache keys and receipts to reject legacy windows. Preserve
source-change detection, duplicate-writer locks and current PRISM maturity policy.

Tests must independently assert physical interval coverage, noon ownership,
13/11 calendar assembly, midnight/year/leap-day boundaries, unequal P/T sample
sets, missing-hour rejection, and idempotent retries. Scientific gates include
actual PRISM-window totals, accepted spatial-fit tolerances, basin totals,
diurnal patterns, no negative rain, complete active cells, no new offshore fill,
unchanged non-rain payloads, and a small-domain model ingestion/restart test.
Do not reuse the same incorrect helper for both production and its audit.

## Completed diagnostics and measured costs

| Job | Scope | Outcome |
|---|---|---|
| 5358108 | 18 basin/event cell-level rain/temperature cases | Completed; no production changes |
| 5358111 | 27 exact-weight temperature-target cases | Intended day midpoint matched |
| 5358113 array | January/July 2003, 186 basin/day target checks | Completed; intended day midpoint matched |
| 5358114 | October 1991, 62 basin/day timing checks | Completed; preserved target totals |
| 5358112 | One CONUS rain-window prototype, 32 CPUs allocated | 43 seconds; about 1 GiB observed RSS |
| 5358116 array | 1991/2021 CONUS reuse plus current-target checks | 43–45 seconds per window |
| 5358118 | Two windows plus full calendar copy/change/audit | Passed benchmark-only in 131 seconds |
| 5358120 array | Eight concurrent calendar I/O benchmarks across source eras | Submitted; 256 CPUs allocated at full concurrency |

The 43-second benchmark comprises ~0.3 s native read, 37.6 s
read/allocation/compression, and 5.1 s readback. It is a single-process tiled
prototype, **not 32-core compute**. It excludes multi-source reconstruction,
full calendar-file copying, permanent publication, subsetting and summaries.
The two current-target checks find covered-volume relative differences of order
1e-8, but 137/276 target cells exceed strict pointwise tolerance before applying
weak-support eligibility. These exceptions require classification, not a blanket
reuse approval. Per-cell float32 retiming conservation errors were below 0.00001 mm.

Follow-up 5358118 classified the 1991-10-26 and 1991-10-27 exceptions:
all 480,285 strong-support targets pass existing tolerance on both days. The
137/89 exceptions are confined to weak support. This supports the reuse route
for those days, not unconditional reuse across all releases/source eras.

Do not quote a whole-archive completion time from these component tests. Measure
end-to-end days/hour at 1, 4 and 8 concurrent workers, then estimate remaining
days divided by accepted/published days/hour, with separate downstream timing.
The first benchmark used scratch candidates only; operational files were untouched.

The full-calendar test 5358118 built two windows in 87.6 seconds, copied a
4.50 GB calendar collection in 8.3 seconds, replaced rain in 13.8 seconds,
read back rain in 10.6 seconds, and verified 45,360 unchanged compressed chunks
across the other seven fields in 10.9 seconds. Total was 131.1 seconds with
32 CPUs allocated and a serial tiled writer. Adjacent calendar days can share
their common window; this single-day benchmark cannot realize that reuse.
Permanent publication, source-composite reconstruction, subsets and summaries
are still excluded. The eight-worker benchmark is deliberately diagnostic-only
and uses scratch output so it cannot publish NLDAS-only timing over radar eras.

Reports live under `forcing/work/prism-window-membership-20261117/`,
`prism-membership-month-199110/`, `prism-temperature-window-targets-<job>/`,
`prism-window-retiming-<job>/` and `prism-retiming-calendar-<job>/`.
Array task report directories use the actual SLURM job ID, not array-index text.
Initial temperature diagnostic 5358109 is explicitly invalidated by `INVALID.json`
because of its diagnostic lapse-sign error; use 5358111 and later reports only.
# Parallel thermal tiles benchmark (2026-11-18)

## Concurrent readiness campaign, 2026-11-18

**April chain update:** 5368818/5368819 stopped because the calendar files lack
`prism_acceptance_classes`, not because the strict numerical PRISM check failed.
For April 12, hard-support violations were zero (maximum error 0.00448 mm).
Current calendar manifests point to the retained passed acceptance receipt
`forcing/work/prism-rain-pipeline/5174006_63/acceptance.json`; all three windows
April 12–14 are `accepted_strict`. Both contributors' current published file
identities and unambiguous window classes were verified. The diagnostic reader
now resolves missing attributes via these receipts, pins the evidence, and still
requires the existing independent numerical checks. Stale/ambiguous/unpassed
receipts fail closed; no tolerance or live metadata is changed. Receipt resolver
and safeguard tests: 18 passed.

Replacement April jobs: **5368892/5368893**, exact comparator **5368894**,
physical/subset gate **5368895**, conditional CNRFC/UCRB models **5368896**.
The canceled 5368874/5368877 chain never executed. Current final campaign summary
is **5368897**, at `forcing/work/repair-readiness-campaign-5368897.json`.
5368882 remains a record of the original failed dependency chain, not the current
completion verdict. Other tracks below were already running independently when
the missing-class compatibility fix was made; failures there must be inspected
using their own reports rather than assumed resolved by the April retry.

The user authorized parallel readiness work, prioritizing CNRFC before flood
season. This is an isolated test campaign, not authority to replace the archive,
restart broad model production, or re-enable cron. Existing April integration
jobs and their source files were left unchanged.

| Track | Jobs | Scope/gate |
|---|---|---|
| Modern thermal equivalence | 5368833, 5368837 | **Passed:** 96 full-grid hours; max error 0.0000305176 K; matching masks. NLDAS-selected production scope only. |
| Source eras | 5368866 array (2 concurrent) | Two-day January 2003 Stage-IV and July 2020 pre-MRMS/CNRFC cases, 4 thermal workers each, operational precipitation replay. |
| Batch boundaries | 5368867 array (2 concurrent), 5368873 | Independent two-day batches starting 1999-12-31/2000-01-01 and 2000-02-28/29. Shared Jan 1 and Feb 29 must match in masks/time, exactly in rain and within 0.001 K/1e-6 kg kg-1/0.05 W m-2 in T/q/LW. |
| Recent NRT | 5368868 | Last 12 archived 2026 NRT days: active-cell completeness, actual source IDs, GFS flags, plus GFS regression tests. **Inventory/regression, not HRRR/GFS repair equivalence.** |
| April physical/subset gate | 5368874 | After 5368820; also reads completed temperature gate 5368837. Physical ranges, RH/emission-factor consistency, exact CNRFC/UCRB subsetting and active coverage. |
| Era physical/subset gates | 5368878, 5368879 | After respective source-era tasks; same checks and diagnostics. |
| Model ingestion | 5368877 array (CNRFC/UCRB) | After 5368874 only: archived one-day cold prelude, then repaired one-day option-1 warm continuation. Daily land and hourly/daily channel outputs; paired restart/state checks. |
| Campaign report | 5368882 | After any exit of test/gate/model tracks; aggregates job-specific receipts, including failures, without certifying scientific acceptance. |

Source/boundary tasks allocate 128 CPUs each for memory, using four thermal
processes; source tasks request 240G scratch and boundary tasks 120G. With both
arrays at concurrency two and the earlier April tests still running, peak CPU
reservation can exceed 512. Audit tasks request 32 CPUs; each model test uses 64
MPI ranks, 120G scratch, three hours. No NRTRES. All subsetting/model tests write
new test directories, never canonical domain products or restarts.

The audit records CNRFC forecast-basin hourly/window rain, operational-domain
rain/temperature statistics, old/new hourly temperature jumps, cross-midnight
jumps, and PRISM Tmin/Tmax error/undershoot/overshoot on corrected 13–12 windows.
These scientific diagnostics require review; the automatic gate proves only
physical consistency and model-ingestion readiness. No visual/diurnal-climatology
or basin scientific acceptance is implied by successful execution. Final PRISM
total checks remain in each candidate's class-aware window and assembly audits.

Reports: `forcing/work/repair-readiness-<audit-job>/report.json` with candidate
subsets under its domain subdirectories; model results under
`nwm/outputs/<domain>/retro/tests/repair-readiness-<actual-job>/`; final summary
`forcing/work/repair-readiness-campaign-5368882.json`. Runtime and internal audit
plus subset costs are retained to evaluate concurrent end-to-end throughput;
this is not yet a controlled multi-node scaling benchmark or publication test.

Remaining gates after this campaign include live HRRR/GFS repair equivalence,
review of scientific diagnostics (including noon rainfall behavior), complete
replacement metadata/lineage, guarded publication, and chronological model
campaign planning. Prioritize CNRFC; do not restart an entire historical model
campaign before these pass. New scientific methods should be frozen before
archive-wide work; subsequent optimization must preserve accepted results.

Focused repair/time-window/temperature/GFS tests: 61 passed. New Python entry
points pass Ruff/compilation; batch launchers pass shell syntax checks. SLURM
could not depend on the older completed 5368837 record after it aged out of its
active job cache, so audits explicitly validate its retained job-specific JSON
receipt instead; the still-active April comparison uses a scheduler dependency.

**Result:** 5367631 completed seven days in 1,039 seconds (17.3 minutes,
2.5 minutes per day). Thermal/coupling/tile writing took 605 seconds, compressed
assembly 12 seconds, and internal audits 250 seconds. Collector 5367633 passed
exact four-field/timestamp agreement against 5363743; its independent comparison
took another 8m15s. Overall repair throughput improved 2.75x, without changing
production files. Parent/SLURM RSS figures do not establish the full simultaneous
worker memory peak and must not be used alone to reduce memory reservations.

## Summer and modern-source follow-ups

Results: the July four-worker trial completed in 1,263 seconds versus 3,073
seconds for the one-worker control; 5367752 passed exact comparison. The modern
precipitation replay 5367749 passed exact hourly value/QC/time agreement across
all three modes. Processing times for three days were 1,946 seconds (daily/one
remapper), 1,344 seconds (daily/two), and 887 seconds (three-day/two); remapping
calls fell from 21 to 7.

### Concurrent modern temperature equivalence validation

Array **5368833** independently tests all 24 hours of 2021-10-25, 2025-05-15,
2026-04-12 and 2026-04-13. Four tasks reserve 64 CPUs/120G scratch each, with
two-hour limits; collector **5368837** runs after any exit. Each task uses the
actual daily `_load_source_day`/`_write_native_batch` pathway, production CDO
weights and `finalize_target_state`, then compares the fast sparse-operator
temperature reconstruction across the full grid at every hour. Both receive
the production grid-active mask. The gate requires identical finite masks and
maximum absolute error <=0.001 K, reporting operational active-cell coverage
separately. Missing cells before donor filling are reported, not silently filled.
Source/static/archive identities are pinned and rechecked.

Code inspection clarifies terminology: `produce_complete_day` selects a primary
NLDAS or HRRR source and does not invoke HRRR anomaly blending. The separate
hourly `produce_seven_field_hour` pathway supports hybrid weights, which default
to zero. The April 12, 2026 archive declares `forcing_source=nldas2`. The new
validation requires NLDAS source selection and archive provenance on every test
date. It does **not** validate nonzero hybrid weights, HRRR/GFS fallback hours,
post-PRISM extrema, or donor-filled cells. Passing therefore resolves baseline
reconstruction equivalence only for the demonstrated NLDAS-selected scope.

Reports: `forcing/work/modern-temperature-equivalence-<actual-task-job>.json`
and `forcing/work/modern-temperature-equivalence-check-5368837.json`. No existing
repair job or production file is changed. Related numerical/hybrid tests: 39
passed; new entry points pass Ruff/compilation and launcher syntax checks.

### Modern combined integration pilot

Jobs **5368818** (one thermal worker) and **5368819** (four) test April 12–13,
2026. Each reserves 128 CPUs, 240G scratch and four hours. **5368820** performs
an after-any exact comparison; incomplete runs fail the gate. Each independently
rebuilds two two-day operational precipitation caches with six-hour halos,
preserving MRMS quality, source discovery and CNRFC six-hour handling. The three
PRISM windows use 13–12 UTC composite proportions, then native NLDAS proportions
when the composite is invalid or below 0.1 mm, then uniform proportions if both
are unusable. Existing spatial totals must pass their original class-aware
current-PRISM check. Calendar files remain 00–23 UTC; outside the verified PRISM
footprint the original same-hour values remain unchanged.

Source/static identities are checked after assembly. The internal audits retain
noon-window totals, unchanged compressed payloads, time alignment, and RH/LW
coupling checks. The final comparison checks all four changed fields exactly.
Reports: `forcing/work/modern-combined-<job>.json`,
`forcing/work/combined-repair-<job>/report.json`, and
`forcing/work/parallel-rain-check-5368820.json`. The modern report includes
precipitation replay plus full elapsed time; the inner report excludes the
initial precipitation replay, so use the outer timing for end-to-end cost.

**Scientific limitation:** this tests modern precipitation integration with the
NLDAS reference thermal reconstruction. It does not establish equivalence to a
modern HRRR/NLDAS hybrid thermal baseline, and does not authorize publication.
Inherited production lineage/QC is not valid for these candidates. No live data
are replaced, and no summaries/subsets/model simulations are launched. Focused
tests: 59 passed, including composite/NLDAS/uniform profile selection; Ruff,
Python compilation and shell syntax checks passed.

- **5367747:** July 15–21, 1982 combined control, one thermal worker and four rain
  workers, 64 allocated CPUs/120G scratch.
- **5367748:** same dates, four thermal workers, 128 CPUs/120G scratch.
- **5367752:** after-any exact numerical/timestamp comparison of those two runs;
  fails closed if either candidate is incomplete.
- **5367749:** April 11–13, 2026 precipitation-source replay, 128 CPUs/240G
  scratch, four-hour cap. Compares daily batches with one/two remapping workers
  and a three-day batch with two workers, retaining actual source discovery,
  quality fields and CNRFC six-hour constraints. Source identities and hourly
  discovery are recorded. All hourly variable payloads (including quality and
  timestamps) must agree exactly across batching modes.

The modern replay is a prerequisite, **not a modern combined-repair test**. It
does not retime PRISM totals, rebuild thermal fields, or publish forcing. Its
report is `forcing/work/precipitation-multiday-benchmark/job_5367749/summary.json`.
The NLDAS-only repair shortcut remains blocked for dates from 2002 onward.
Summer reports use the normal `combined-repair-<job>/report.json` paths and
`parallel-rain-check-5367752.json`. Focused numerical tests: 54 passed; additional
precipitation-day/cache tests: 4 passed. All new trials are isolated, with no
automatic promotion, downstream summaries, subsets, or model runs.

The seven-day parallel-rain experiment 5363743 completed in 2,858 seconds;
5363744 passed an exact comparison of all four repaired variables against the
serial-rain combined control (3,853 seconds). Rain preparation alone fell from
354 to 88 seconds. Unchanged phases also ran faster, so not all of the total
26% reduction is attributable to rain concurrency. Thermal/coupling/writing
still took 2,422 seconds. The prior separate-write control took 5,760 seconds;
the 14-day serial-rain combined run took 6,288 seconds and passed internal checks.

Follow-up **5367631** processes the identical seven days using four dynamically
scheduled thermal workers and four rain-window workers in sequential phases.
Thermal workers own separate 256-row files containing only the four changed
variables. The parent copies compressed chunks into private calendar candidates,
checks chunk readback, checks unchanged fields and noon-window totals, then
retains diagnostic files. No concurrent writers share a NetCDF file. Native
inputs are staged once as scratch arrays; workers reopen them read-only.
This remains NLDAS-era diagnostic code, not radar-era production code.

The job has one 128-CPU node, allocated 249208 MB memory, 120G requested scratch,
and a three-hour limit. Only four thermal processes compute concurrently; the
additional CPU reservation supplies memory headroom. Collector **5367633** runs
after any exit and requires exact four-field and timestamp agreement with
5363743. Reports: `forcing/work/combined-repair-5367631/report.json` and
`forcing/work/parallel-rain-check-5367633.json`. Child memory is not included in
the parent's reported peak RSS. No production publication or automatic adoption
is performed. Focused tests: 54 passed, including compressed tile assembly and
ownership checks; changed Python passed Ruff/compilation and the launcher passed
shell syntax checking.

# Queued parallel precipitation-window experiment (2026-11-18)

Job **5363743** waits for the seven-day numerical gate **5362051** to pass.
It repeats the combined seven-day 1982-01-15 trial with four independent
precipitation-window producer processes. The thermal calculation and final
writer remain serial; this is not yet concurrent thermal/rain production.
Each producer owns a distinct scratch window, and the parent is the sole
calendar-file writer. The existing benchmark scripts are unchanged.

The request is 64 CPUs (125G requested memory), 120G local scratch and three
hours, without NRTRES. The four producers do not imply 64-way computation.
Afterany collector **5363744** compares all four repaired fields and timestamps
exactly against array 5362050's combined control, records phase timings, and
reports missing/failed candidates as `needs_attention`. Parent RSS excludes
child-process memory; use SLURM accounting when assessing resource cost.
Reports are `forcing/work/combined-repair-5363743/report.json` and
`forcing/work/parallel-rain-check-5363744.json`.

The already queued 14-day combined experiment remains independent of this
follow-up after the shared seven-day gate. No live archive publication, summary
regeneration, subsetting or model simulation is authorized by these diagnostic
jobs. Dependency failure stops the optimized trial; no unattended code fixes or
automatic promotion are attempted. Focused numerical tests: 53 passed; new
Python entry points passed compilation/Ruff and batch scripts passed syntax checks.

# Float64 working-precision follow-up (2026-11-18)

Array **5374762** runs HRRR-only and mixed NLDAS/HRRR full-grid diagnostics
concurrently (128 allocated CPUs and 280G scratch per task). Stable-candidate
correction now explicitly promotes its working arrays to float64, consistent
with the existing `correct_temperature` entry point. Native/remapped storage
remains float32. Three real tiles include warmed, alternating-order paired
float32/float64 kernel timings; total correction and workflow times are also
reported. These are diagnostic runs, not publication or automatic acceptance.
Collector **5374765** runs after either outcome and combines the reports.

Parallel saved-curve diagnostic **5374763** completed in six seconds. Float64
passes the 0.001 K comparison for 254 of 255 retained examples. The remaining
HRRR example at CONUS [2512,4047] differs by 0.77964 K: near-minimum anchor
selection chooses hour 15 versus 13 in its second window. This confirms a
remaining discrete-anchor ambiguity, not a general float64 failure. Full-grid
results must establish its prevalence before choosing a bounded canonical
fallback. Coupling-hole/active-coverage assembly acceptance remains separate;
the diagnostic excludes unavailable reference coupling values explicitly.
Focused tests: 39 passed; changed Python passes Ruff. No production settings,
archives, cron schedules or shared model executable changed.


## Parallel NRT input and numerical-path integration preparation (2026-12-02)

Scope: acquire external inputs for November 22–December 1, discover newer
NLDAS-2 hours, and inventory required GFS bundles after provider jobs finish.
The ongoing November publisher uses earlier dates; its numerical code, pinned
inputs, candidate files and live publication settings remain unchanged.
Independently compare the operational PRISM window selector with the accepted
13–12 UTC interval-end repair and run existing repair regression tests.

Acceptance: provider completion is not source readiness. Record missing hours,
PRISM availability and required GFS acquisition separately. No final forcing or
model publication is authorized by these input reports. The operational legacy
12–11 UTC numerical selector is a release blocker for resuming cycles; a passing
repair regression suite does not certify operational integration. Reuse accepted
repair science instead of launching another broad scientific campaign.

Budget/stopping rule: five independent provider jobs, eight CPUs and six hours
each; one four-CPU/two-hour comparison; one eight-CPU/six-hour post-acquisition
inventory/GFS job. Each runs once, preserving failures for review; no unbounded
retries. Missing preferred products may be normal latency, but required fallback
coverage must pass before any subsequent numerical test. Workspace and job IDs:
`forcing/work/nrt-operational-integration-20261202/submission.json`.

### Aligned daily integration, bounded candidate trial

November controller 5614901 completed all 19 stages in 2h26m. November1–18
hourly CONUS/four-subdomain publications and daily summaries through November17
are finalized; November18 daily and open November monthly remain explicitly
deferred. Acquisition 5616585–5616591 completed; November22–30 source planning
and required GFS succeeded. December1 needs the December2 midnight precipitation
context. Comparison confirmed legacy daily-cycle timing; 13 repair tests passed.

Next scope: acquire December2 precipitation context and recheck source readiness;
independently build November22–23 source candidates with November19–26 baseline
context. The maintained `build_aligned_nrt_candidate.py` extracts the already
accepted source constraint wrapper into a reusable, dependency-keyed interface.
It pins baseline receipts, all PRISM context targets, numerical code and fixed
assets. Unchanged repeats must preserve candidate/receipt identities; changed
inputs must invalidate reuse. It deliberately returns a candidate, never scientific
acceptance or permission to publish. The legacy daily runner is not activated.

The existing campaign controller schedules baseline preparation, constraints,
independent full-grid audit and an unchanged repeat without user handoffs. Maximum
256 child CPUs; baseline/build jobs have 64 CPUs/160G scratch/four hours, audit
8 CPUs/120G/three hours; controller bounded to 12 hours with one infrastructure
retry. Unit tests cover halo closure, changed-target invalidation and missing
context. This does not yet demonstrate a numerical revision or the full routine
cycle; those remain the next integration gate. No live forcing, model or cron
changes. Plan/state/submission are under
`forcing/work/nrt-aligned-integration-20261203/` (campaign identifier).

### Controlled target revision test

The November22–23 source-candidate chain passed all 11 stages (56 minutes),
including physical coverage checks and a 1.9-second unchanged repeat. This is
candidate evidence, not full daily-runner or scientific publication acceptance.
Next, frozen PRISM snapshots are routed explicitly through the existing rain,
thermal and audit paths. Live downloaded PRISM files remain untouched. A seed
and revised two-day build reuse the same accepted eight-day baseline context.
Private revised precipitation is multiplied by 1.1, and Tmin/Tmax raised by 1 K.
The test requires cache invalidation, changed four-field outputs, unchanged
other four fields, full-grid audit against the revised snapshot and a subsequent
no-op repeat. This is a synthetic sensitivity/update test, not a provider revision.
No production publication or cron changes. Existing bounded campaign controller
runs seed, revision, audit and comparison automatically; 64 CPU ceiling, four
hours per build, three hours audit/comparison, 12-hour controller budget, no
automatic numerical retries. Workspace: `forcing/work/nrt-controlled-revision-20261203/`.
Daily runner activation, summary/subset revision propagation and latest-hour
fallback integration remain separate gates; this test does not certify them.

### April–October model continuation and downstream refresh

User authorized December3: continue aligned daily-runner integration, verify
April–October forcing, and rerun the four small domains and downstream products
where accepted forcing permits. Target model interval is April18 00UTC through
November1 00UTC (October31 complete UTC day). November1 forcing is the endpoint
context; its explicitly deferred November monthly summary does not block model
use. This means latest **accepted repaired** forcing, not a claim that every
provider has been refreshed today.

Reuse passed April18–20 warm-continuation tests 5601715–18 and their matched
aligned-retro April18 restart pairs. Preflight checks identity-current CONUS
aligned repair evidence (including rain-only boundary patches inheriting accepted
four-field parents), all four subset receipts and hourly calendars, domain
parameters and restart hashes. No rerun starts if preflight fails. The maintained
monthly model runner gets an isolated `aligned_fourfield_nrt_v1` campaign, bounded
to this interval. Preserve old output until accepted replacements can be promoted.
CNRFC96/UCRB64/B12032/Yampa32 MPI ranks, monthly sequential checkpoints per domain,
four domains in parallel, daily LDASOUT and hourly+daily CHRTOUT. No numerical
model settings or executable changes. Monthly job limits 12h (CNRFC/UCRB), 6h
(B120/Yampa); ordinary shared-128, no reservation. No cron activation.

In parallel, synthetic revised candidates from 5619408/5619617 undergo private
publication/retry/subset/daily-summary propagation with explicit baseline context
(job5620012; preliminary5620011 canceled before use because live Nov21/24 context
was not published). This tests daily summaries only, not an incomplete November
monthly summary. Downstream real model time-series/web consumers must switch only
after model acceptance/promotion; old canonical NRT files must not be mistaken
for these reruns. Model plan/jobs are recorded under
`nwm/status/aligned_fourfield_nrt_v1/`.

Submitted preflight5620016, monthly model chains CNRFC5620017–23,
UCRB5620024–30, B1205620031–37, Yampa5620038–44 (224 MPI ranks maximum
concurrently). Each chain starts only after preflight succeeds and advances only
after its previous month succeeds. Review5620167 collects monthly acceptances
and downstream source locations after model completion. Consumer promotion,
time-series regeneration and web transfer are authorized follow-up work, but are
not yet submitted; review must prevent stale canonical model files or old later
NRT days from being selected. Focused runner tests19 passed; full suite1345 passed,
5 skipped. Ruff and syntax checks passed. Shared model executable unchanged.

### Aligned NRT runner startup correction

Preflight5620016 passed, but April jobs5620017/24/31/38 failed before model
execution because two JSON-deserialized path strings were passed into a
Path-only digest helper. Both calls now normalize to Path. Regression tests
exercise the actual runner entry point through the model handoff for April and
May in all four domains, and verify changed restart hashes still block execution;
20 focused tests passed, Ruff passed. No forcing or restart repair is required.

Retries: CNRFC5620559, UCRB5620560, B1205620561, Yampa5620562. Existing May jobs
5620018/25/32/39 were rewired to these predecessors; later monthly jobs and
review5620167 retain their existing dependencies. The completed preflight aged
out of SLURM's dependency cache, so retries rely on its persisted passed receipt
and the runner's fresh identity/hash checks instead of an obsolete afterok ID.
Original failed attempts remain recorded in the submission journal.

### Maintained daily-runner aligned integration

`run_cycle` now dispatches `aligned_v1` to the accepted source-built rain and
fast8stable thermal kernels, followed by independent physical checks and the
existing atomic calendar transfer/receipts. The default configuration selects
this route; it is **sandbox-only until commissioning passes**, so a paused cron
cannot accidentally resume legacy 12–11 constraints. No live activation occurs.
Latest/native output still uses the maintained HRRR/GFS path and never waits for
PRISM. Already constrained valid output is retained if context is unavailable.
The validated constrained branch currently requires NLDAS-selected thermal
context; it does not silently extrapolate the NLDAS validation to HRRR constraints.

Central targets use the frozen maturity-policy selections. Thermal halo labels
prefer validated selections and may use newer available PRISM only for the
context outside those central windows, with identities pinned through publication.
Missing PRISM context defers the constraint, not native-source extension. Test
snapshots are explicit and restricted to forcing/work. Both targets and baseline
context participate in repeat/revision fingerprints. Derived products are marked
pending for the existing downstream stages. Candidate task keys are separate
from actual SLURM IDs, retaining scratch under the real allocation directory.

Bounded commissioning: actual run_cycle first publication + unchanged repeat
for November22–23, then a private +0.5K/+5% PRISM revision + repeat; independently
December1 native HRRR/GFS extension + repeat. Reuse accepted baselines where
current. No live products, cron, or NWM runs changed. Existing campaign controller
submits dependent stages automatically; maximum128 CPUs,64 per worker,160G
scratch,6h per stage,20h controller budget, no correctness retries. Workspace:
`forcing/work/nrt-daily-runner-aligned-20261203/`. Previous publication/subset/
summary tests remain valid transport evidence, not a substitute for this actual
runner test. Future live activation and monthly propagation remain separate gates.

### Accepted NRT model cutover and bounded November continuation

The 28 accepted April–October segments for CNRFC, UCRB, B120 and Yampa
have been promoted. Canonical `nwm/outputs/<domain>/nrt/{hourly,daily}` and
`nwm/restarts/<domain>/nrt/2026` now point to the accepted
`aligned_fourfield_nrt_v1` campaign directories. This preserves acceptance
receipt paths and lets subsequent accepted continuation output appear at the
same canonical locations. Superseded canonical directories are retained under
`superseded_before_aligned_fourfield_nrt_v1` beside the campaign, outside the
normal consumer paths; no old data were deleted. The explicit cutover journal
is `nwm/status/aligned_fourfield_nrt_v1/promotion.json`.

November continuation is bounded to November 1 00 UTC–November 18 00 UTC
(17 full model days). Published November 18 forcing supplies the terminal
midnight; its deferred daily summary and the incomplete November monthly
summary do not block this interval. Other pending derived products still fail
the gate. Separate November preflight pins preserve the earlier April–October
evidence. Job 5622779 checks current forcing identities, subset acceptance and
timestamps, domain parameters and the tested initialization. Continuations
5622780–5622783 run CNRFC/UCRB/B120/Yampa at 96/64/32/32 ranks, respectively,
after successful preflight, retaining paired restart and normal output audits.
Each continuation also requires its accepted October predecessor.

Cron remains paused. Canonical model promotion does not itself refresh basin
time series or transfer new web rasters; those remain distinct downstream
publication tasks after the November acceptance report.

Preflight 5622779 stopped before any model run because the November 15–18
publication group carries the same deferred November 18 daily-summary entry
on all four manifests. The gate now recognizes this exact out-of-interval
summary across that group; deferrals for November 17 or earlier still block.
Retry 5622787 replaces the preflight dependency for the existing four jobs.
Completion review 5622784 follows all four accepted continuations and records
model completion separately from downstream publication.

### Aligned daily runner: latest fallback and downstream commissioning

Initial constrained November 22–23 production and private PRISM revision passed
(31 and 29 minutes, respectively); unchanged repeats took 22 and 18 seconds.
Keep that accepted evidence. The December 1 native/GFS test failed because its
campaign launcher executed at import time: multiprocessing workers reentered
the cycle and collided with its lock. The launcher now has a main guard; importing
it as `__mp_main__` performs no work. Latest-only retry **5629296** preserves the
first/revision results and uses the same scientific production code.

After that retry succeeds, **5629308** exercises the actual summary entry point
and maintained atomic subset publisher using runner-produced files, including
all four domains and unchanged-repeat identity checks. It also recomputes a
complete October monthly summary from existing accepted daily sources and
compares all data variables to the published monthly reference. Incomplete
November/December intervals are explicitly deferred. These tests do not modify
live source data or publications. The following acceptance review combines the
four reports under `nrt-daily-runner-aligned-20261203/commissioning-review.json`.

Scope/stopping rule: preserve passed science tests, fix launcher/consumer
compatibility failures, then advance to production-root wiring and a bounded
live daily cycle. Isolated component acceptance is not authorization to claim
that the acquisition/coordinator chain is validated. Keep the aligned live-root
restriction and paused cron until that final live-cycle gate passes. Each heavy
follow-up requests two hours on shared-128 (64 CPUs /160 GB scratch for the
latest-day retry, 16 CPUs /64 GB scratch for downstream checks). Jobs whose time
limits cross maintenance wait normally; do not use NRTRES or shorten scientific
acceptance to fit the queue.

### Bounded live daily continuation (December 3, 2026)

The isolated commissioning gate passed all four branches: constrained first
production, private revision, latest HRRR/GFS extension, and downstream summary/
subset checks. The latest test used GFS for all 24 hours; the downstream test
accepted 20 subsets and matched the complete October monthly reference.

Next scope: canonical CONUS NRT November 19–21, immediately following accepted
November 18, daily summaries November 18–20, and hourly/daily subsets for all
four domains. November 21's daily reduction requires November 22 and remains
deferred, as does incomplete November monthly output. No model jobs or cron
activation are part of this bounded test. Historical PRISM release-2 selections
may be absent after the operational pause: approved native-source fallback is
required rather than substituting private or newer unselected PRISM targets.
The previously accepted constrained numerical tests remain applicable; this
live test does not claim to exercise a selected PRISM constraint when absent.

Preflight performs bounded source acquisition, expands all nine baseline context
days and PRISM halo inputs, validates the existing model handoff and freezes
source identities before dependent work. Publication uses the maintained aligned
runner, canonical lock, native fallback, active-cell/envelope checks and receipts;
unchanged repeat must preserve output identities. Summaries and subsets follow
acceptance automatically, with their own repeat and current-source checks. An
explicit work-plan permit limits live aligned writes to three dates and canonical
roots, forbids private PRISM overrides, and leaves ordinary unattended activation
blocked. Older replacement backlog is reported and deferred outside this scope.

The shared campaign controller owns progression, with 64 worker CPUs maximum,
160 GB scratch for numerical work, zero automatic correctness retries, and a
12-hour controller budget. Each numerical stage has a three-hour ceiling; the
source stage has two hours. Maintenance queueing is allowed without a reservation
or weakening acceptance. No accepted numerical work repeats after a downstream
failure. Unknown software/scientific failures stop their dependent branch.
Plan, stage reports and final review:
`forcing/work/nrt-live-daily-20261203/`. Passing this live canary still leaves
regular coordinator integration and the backlog catch-up before cron activation;
the current automatic coordinator must not launch its legacy constraint path.

Controller **5650487** is submitted for this bounded continuation. Regression
validation passed: 1,368 tests, four skipped; changed Python files passed Ruff.
The immutable plan pins implementation/configuration files. Submission and job
state are recorded in `nrt-live-daily-20261203/submission.json` and `state.json`;
only `review.json` with passed status establishes final bounded-cycle acceptance.

### Regular coordinator integration and November catch-up (December 4 UTC)

Live commissioning completed: all four stages of controller 5650487 were
accepted. Source acquisition took 14m05s, canonical publication/repeat 45m55s,
and downstream work 9m44s. Three hourly days and 24 hourly/daily subdomain
products passed. November 19–21 used approved native forcing because selected
PRISM targets were absent. Optional Stage-IV retrieval was unavailable on two
dates; MRMS acquisition and required-source preflight passed. No cron/model
activation occurred.

The successful stage implementation is now maintained in
`bin/run_aligned_daily_stage.py`; the work-directory script is historical
commissioning evidence, not another operational entry point.
`bin/update_nwm_forcing.py --cycle daily --catchup-through YYYY-MM-DD`
plans from the latest accepted complete NRT day. Aligned daily revision
continuations use the same campaign path and no longer enter the legacy
calendar-constraint controller. Normal latest-hour extension retains its
validated native/GFS runner. Monthly-retro scheduling is unchanged. The shared
campaign controller, not a new polling loop, owns acceptance-gated progression.

Authorized catch-up scope is November 22–December 1 inclusive, four blocks of
at most three days. Each block acquires/checks sources, publishes and tests an
unchanged repeat, produces daily summaries and all four domain subsets, then
reviews identities before the next block starts. The final block completes
November 30's daily reduction and November's monthly summary/subsets. The
December 1 daily summary and incomplete December monthly product remain
explicitly deferred. Models, web refresh, and cron installation remain outside
this catch-up; no operational activation is implied by submission.

PRISM selection uses the existing second-release maturity policy and its queue
lock. Missing historical selections remain native fallback; current eligible
release-2 targets are frozen normally. Required HRRR/GFS inputs are acquired
before numerical publication when NLDAS is unavailable. Thermal context is
checked only for eligible PRISM constraints; unavailable preferred context
must not block native NRT extension. The source snapshot includes accepted
handoff, assets, selected fields and acquired GFS cache inputs. Monthly context
is checked before its dependent build. Scientific kernels and settled numerical
acceptance thresholds have not changed.

Limits/stopping rule: 64 worker CPUs, serial publication blocks, 160 GB scratch
for publication, four-hour publication ceiling per block, two-hour source and
downstream ceilings, 40-hour controller limit, no automatic correctness retries.
Retain accepted independent stages after failure. Conclude this campaign with
current output identities and all requested subsets/summaries accepted; any
unresolved error stops dependent tasks and is reported. Do not expand it into
another scientific optimization campaign. Catch-up completion is followed by
review of regular-cycle readiness before enabling cron.

Coordinator **5650555** was submitted through `update_nwm_forcing.py` for this
November 22–December 1 catch-up. The authoritative plan/state and per-block
reports are under
`forcing/work/aligned-daily-coordinator-20261204T040611730542Z/`.
Regression checks passed (1,372 passed, four skipped), focused coordinator tests
verify dispatch bypasses the legacy path, and Ruff/diff checks passed. Optional
PRISM/NLDAS network acquisition failures are reported distinctly; they may use
an approved available fallback, but missing required coverage or unknown software
failures still block publication. The immutable plan contains 16 accepted-gated
stages; final block review confirms November monthly completion and current
hourly/daily subset identities. Submission is not completion or cron activation.

### Mixed native/constrained baseline reuse correction (December 4)

Controller 5650555 stopped at its unchanged-repeat gate after publishing
November 22–24. Source task 5650556 passed. Publication task 5650557 took 2h50m;
November 23–24 were constrained and unchanged on repeat, but November 22 was
republished. Its native path requested latest-hour precipitation context while
neighboring constrained windows requested full context for the same baseline
cache path. This changed fingerprints and rewrote the shared baseline despite
unchanged external inputs. The gate correctly blocked all later stages.

The correction separates constraint eligibility from baseline context selection:
a complete native day uses full context when available, exactly as neighboring
constrained days do. Missing future support retains the validated latest-hour
fallback. Native publication still explicitly disables legacy PRISM constraints;
partial-day behavior is unchanged. Source preflight uses the same context
selector. Regression checks cover shared context, missing-context fallback and
propagation of unexpected errors. No scientific tolerance is relaxed.

Resume the same dates/resource ceilings using a versioned plan/state, preserving
the failed ledger and identity-current source acceptance. The publication stage
must pass the unchanged-repeat gate before summaries/subsets and later blocks
advance automatically. Existing baseline files are reused only when their
fingerprints match; constraint products affected by changed code identities may
require one recomputation. This is a targeted cache/repeatability fix, not a new
scientific campaign. Cron/model activation remains out of scope.

Recovery controller **5650715** resumes `plan-v2.json` / `state-v2.json` in the
same coordinator workspace. Source acceptance was rechecked against every
pinned input and retained; the original failed ledger/report remain preserved.
Focused tests and the full suite passed: 1,374 passed, four skipped; Ruff and
diff checks passed. Production repeatability is still a mandatory runtime gate,
not inferred from unit-test success.

### Regular daily-cycle commissioning after catch-up (December 4)

Recovery controller 5650715 completed all 16 stages in 3h12m51s. Every repeat
was unchanged. Hourly CONUS and four-domain data reached December 1 23 UTC;
daily summaries reached November 30 and November monthly summaries/subsets
passed. Accepted GFS use included 11 hours on November 30 and 24 on December 1.

Next bounded exercise invokes the regular daily coordinator, with model jobs
suppressed and cron still paused. Latest-hour acquisition/publication begins
December 2 and proceeds to the latest contiguous available hour at execution.
The existing seven-day bootstrap guard remains. Successful completion releases
hourly domain synchronization and the aligned daily revision continuation.
The latter now ends at the latest accepted complete day rather than the older
two-day lag, so newly completed days participate in summary propagation. Partial
latest-day support remains with the native runner; incomplete daily/monthly
intervals are explicitly deferred by the aligned stages.

Use the validated shared-128 allocation for the latest worker: 64 CPUs, explicit
2 GB/CPU, 160 GB scratch, two-hour limit. The aligned continuation retains its
64-CPU ceiling, independent stage acceptance and four-hour publication blocks.
Hourly domain sync now requires successful latest-worker completion. No new
scientific method or tolerance changes. Stop on unknown errors; retain passed
work rather than repeatedly rebuilding the whole chain. Review job-specific
latest-hour receipts, aligned stage reviews and subset acceptance before any
cron activation. Monthly-retro and model/web activation remain separate.

The regular daily test was submitted as latest-hour job **5653256**, with
success-dependent revision launcher **5653257** and hourly subdomain sync
**5653258**. The launcher will submit the aligned controller automatically;
its per-block reports remain the acceptance authority. The job-specific initial
coordinator manifest is `forcing/work/nwm-latest-cycle-daily-5653256.json`.
Focused coordinator, boundary and synchronization tests passed (45 tests),
including the newly required successful-parent dependency. Ruff/diff checks
passed. No cron, model jobs or web refresh was enabled.

### Latest-day downstream gaps (December 4)

The regular daily test passed numerical publication and revision acceptance.
Its downstream cutoff unnecessarily deferred December 3 daily summaries despite
accepted December 4 midnight, and its latest-hour hook propagated the partial
December 4 collection only to CNRFC. Fix these scheduling gaps without rebuilding
hourly forcing or changing scientific methods. Daily interval completion requires
an accepted contiguous next-day midnight prefix, not a complete next day.
Freeze that boundary identity before work and recheck it during final review.

The existing latest-hour subset worker now also propagates the extension report's
specific days to UCRB, B120 and Yampa directly from CONUS, matching the aligned
runner's crop provenance. Do not use the older nested-parent sweep here: that
would conflict with the accepted direct-CONUS receipts. Preserve successful-parent
dependencies, writer locks, retained-value checks and bounded source-race retries.

Bounded recovery: reuse the accepted December 2–3 publication receipt; refresh
December 1–3 summaries (unchanged summaries must skip), check all four domain
subsets, then propagate December 4 00–14 UTC. Require unchanged-repeat checks,
zero missing active values, exact retained subset values and current identities.
Use 16 CPUs/64 GB scratch for summaries and 32 CPUs/120 GB scratch for subset
propagation, on shared-128 with two-hour limits. Stop on unknown failures;
accepted hourly forcing is not rebuilt. Cron, model and web runs remain paused.

Recovery controller **5659359** was submitted with four acceptance-gated stages:
summary/subset catch-up, daily review, latest-hour propagation, and final
four-domain coverage/identity review. Workspace:
`forcing/work/nrt-downstream-boundary-fix-20261204/`. Original campaign evidence
is retained; reused numerical receipts identify their original source workspace.
Focused checks passed. The full suite passed 1,378 tests with four skips and
exposed one stale coordinator expectation; after updating that expectation for
successful-parent/all-domain propagation, its affected 26-test group passed.
Ruff and diff checks passed. Final publication acceptance remains pending the
controller's `final-review.json`.

Recovery **5659359 completed in 7m04s**, with all four stages accepted and no
failures. Summary/subset catch-up took 2m34s; latest-hour propagation took 29s
(three newly published subsets, 285 unchanged products skipped). Final review
accepted December 4 00–14 UTC and December 3 daily summaries for all four
subdomains, exact retained values and zero missing required active values.
Source/output identities were rechecked after completion and remained current.
The daily-only login1 cron activation is recorded in
[the operational schedule](nrt_operational_extension_schedule.md#daily-only-operational-activation--december-4-2026).

### Monthly retro updater commissioning — December 4, 2026

Scope: replace the monthly updater's legacy constraint/boundary path with the
accepted source-built aligned kernels; monthly cron remains paused. The current
accepted retro endpoint is April 18, 2026. Do not invoke the old broad monthly
production path during commissioning. Daily NRT operations remain enabled and
must not be redirected or blocked by this isolated campaign.

Initial bounded tests: April 19 (first extension day) and April 30 (month
boundary), independently prepared/built/audited through the shared campaign
controller. Refresh the relevant PRISM releases before selection. Require grid
count >=8 for **every** precipitation target and thermal halo, rather than using
age alone or checking only the center day. April files locally have count 8;
May files inspected before acquisition have count 7, so the April 30 test must
refresh/recheck May context before expensive processing. If stable context is
not yet released, report it as a source blocker; never label provisional targets
stable. Freeze source data and release receipts together and verify identities.

Use the maintained baseline builder, source-aligned 13–12 UTC constraints,
fast-8-stable thermal treatment and existing full-grid acceptance gates. Extend
the shared isolated candidate builder with an explicit retro stream, retaining
its NRT default. No new numerical algorithm or tolerance change. Source-baseline
construction no longer requires old retro files at the requested dates. Input
closure includes seven NLDAS-2 baseline days per candidate and all source hours
required by their precipitation preparation. Acquire missing NLDAS-2 before
freezing inputs; stop on unresolved context or unknown failures.

Acceptance: unchanged candidate repeat, stable target/halo identities, exact
calendar hours, established rain/thermal checks and finite physical values on
required cells. Resource ceiling: 128 worker CPUs, two independent cases;
prepare 8 CPUs/32 GB scratch/one hour, build 64 CPUs/160 GB/four hours, audit
16 CPUs/64 GB/one hour. Zero automatic retries for unknown errors. Candidate
outputs/baselines remain isolated under `forcing/work`; no production forcing,
model outputs, queue acknowledgements, cleanup or cron activation is authorized
by these tests. Stop after the two numerical acceptance reports; next gate is
isolated summaries/subsets and safe stable-stream publication, including an
explicit baseline cleanup plan. Do not turn this into another full archive repair.

Controller **5660652** submitted the six-stage two-case plan in
`forcing/work/monthly-retro-aligned-20261204/plan.json`; per-case reports are
under `2026-04-19/` and `2026-04-30/`. The shared candidate builder now accepts
`--stream retro` with stable-release checks; its default NRT behavior remains.
Focused kernel, input-halo and workflow checks passed. Review final acceptance
reports rather than inferring readiness from candidate completion. Monthly
operational dispatch/publication is not yet switched to this path.

### Six-hourly limited-scope integration — December 4, 2026

User authorized one regular six-hourly cycle, with model jobs suppressed and
six-hourly cron still paused. The maintained coordinator submitted latest-hour
worker **5661120**, success-dependent all-domain propagation **5661121**, and
job-specific completion review **5661146**. No PRISM revision continuation is
submitted. Workspace: `forcing/work/six-hourly-commissioning-20261204/`.

This exercises the same latest-hour runner as daily operations, with the
validated 64-CPU/160-GB-scratch/two-hour shared-128 allocation. The existing
seven-day catch-up ceiling remains; the accepted archive starts this exercise
at December 4 14 UTC, so only its newest collection should need extending.
Before submission, existing CONUS hourly and summary identities were recorded.
Final review requires successful source publication and subset acceptance,
matching timestamps and current source/output identities in all four domains,
zero missing active values, exact retained subset values, no PRISM application,
no revision launcher, unchanged older complete hourly collections and unchanged
CONUS daily/monthly summaries. Review runs after both jobs terminate so failures
produce an explicit report rather than requiring a manual completion prompt.
Do not enable six-hourly cron merely because submission succeeded. The separate
monthly-retro experiments use isolated outputs and can proceed concurrently.

### Complete April stable-stream handoff exercise

Both initial monthly candidates passed (controller 5660652, 2h01m38s).
Continue within the same numerical policy and 128-worker-CPU ceiling. Reuse
accepted April 19 and April 30 candidates and immutable accepted source-baseline
files where current fingerprints match. Build the missing April 20–29 and
May 1 candidates in bounded blocks. May 1 is read-only future context for
April 30's daily interval; it is not permission to extend production into May.

Assemble an **isolated** April 18–May 1 calendar archive with the accepted
existing April 18 retro boundary, refresh daily April 18–30, and use accepted
existing retro daily April 1–17 to complete April's monthly summary. No NRT
or provisional data substitutes for stable inputs. Audit new candidates with
the same accepted gates, freeze context before work, and test unchanged
publication/reduction repeats. Subset the new hourly, daily and monthly products
to all four domains, requiring exact retained values and zero active-cell gaps.
The isolated publication transaction and receipts must remain identity-current.
This tests a complete month, avoiding repeated single-day downstream exercises.
Monthly cron, real archive replacement, baseline cleanup and model/web runs
remain disabled; live publication authorization/gating is a separate final step.
Use 64 CPUs/160 GB scratch per build (maximum two), 16 CPUs/64 GB for audits,
and 32 CPUs/120 GB for downstream processing. Unknown failures stop their branch;
independent branches continue. Preserve accepted inputs and candidate evidence.

Controller **5669677** submitted the full isolated April handoff plan at
`forcing/work/monthly-retro-handoff-20261204/`. Its 17 acceptance-gated stages
include historical context preflight, five independent candidate blocks and
final publication/summary/subset rehearsal. Two initial candidates are reused;
11 additional candidate days cover April 20–29 and the May 1 boundary. Twenty-eight
baseline references reuse accepted immutable files from the first tests; the
normal native-source fingerprint check still decides whether each is reusable.
The archive baseline cache and production publications are untouched. Two build
workers at most share a 128-CPU ceiling. Controller has a 24-hour stopping bound;
worker build ceilings remain four hours and final downstream ceiling three hours.
Focused checks passed, including current cron activation expectations and the
existing daily/monthly reduction tests. No new numerical method was introduced.
