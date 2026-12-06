# Corrected-forcing subdomain spin-up

## Partial 2026 aligned retro extensions (2026-11-30)

All four 2025 aligned reruns passed through January 1, 2026. April recovery
5556888–5556902 passed numerical, publication, subset and terminal-lineage gates;
hourly retro calendars are accepted through April 18. The authorized next model
interval is **2026-01-01 00 UTC through 2026-04-18 00 UTC**, with forcing at the
terminal instant required. It produces complete daily intervals through April 17;
the missing April monthly forcing summary does not block model execution.

The existing yearly runner accepts 2026 only with the explicit
`--end-date 2026-04-18` option. Its underlying authorization guard enforces the
same endpoint; it cannot default to a full 2026 run. Partial April run records use
their full start/end dates to avoid ambiguity with a later complete month.
Numerics, executable, warm-restart settings and output reductions are unchanged.

The existing extension submitter checks all 108 calendar-day CONUS repair receipts
and four-domain subset identities/active coverage through the endpoint, plus the
accepted preceding-year markers and January 1 restart pairs, before authorizing
continuation. Models recheck their forcing and restart state at execution time.
Submission ledger: `nwm/status/aligned_fourfield_retro_v1/extension-2026-2026.json`.

Readiness/submission job **5558334** performs these checks and submits the four
model jobs on success. Its submission record is
`nwm/status/aligned_fourfield_retro_v1/extension-2026-readiness-submission.json`.
Thirty-two focused runner/extension tests and Ruff/diff checks passed before
submission, including rejection of missing or later 2026 endpoints.
Readiness completed successfully: all 108 calendar days per domain passed and
the model jobs were submitted as **5558336 (CNRFC)**, **5558337 (UCRB)**,
**5558338 (B120)** and **5558339 (Yampa)**. This is submission/readiness acceptance,
not model completion.

Run all domains independently with **CNRFC 96, UCRB 64, B120 32 and Yampa 32 MPI
ranks**, on shared-128/cnt108 without NRTRES. Retain the established 48-hour job
limits, node-local scratch, daily LDASOUT, hourly and daily CHRTOUT, calendar-day
hourly output collections and monthly restart checkpoints, including a terminal
April 18 pair. Outputs/restarts remain in the isolated
`aligned_fourfield_retro_v1` campaign. Routine model cron and NRT extension stay
paused; these jobs do not authorize an NRT handoff or archival promotion.

## 2020 extension and conditional 2021–2025 (2026-11-28)

Hourly-only release: **5546923** now checks/submits the 2021–2025 extension
without waiting for unrelated March 2026 repairs or daily/monthly summaries.
All hourly identities/subsets through January 1, 2026 and predecessor restart
pairs must still pass. Prior conditional readiness 5546335 was canceled.

Target-rebuild follow-up: readiness **5546335** now depends on recovery
**5546334**, replacing 5545136 after the March 12 spatial-reuse rejection.
The same exclusive model-extension ledger and acceptance gates are retained.

November 29 update: 5532382 was canceled after repair controller failure.
Replacement readiness **5545136** waits for recovery **5545134**, then performs
the same hourly/restart checks and writes the same exclusive extension ledger.
No 2021–2025 model jobs were submitted by the canceled readiness job.

All of 2021 forcing is fully accepted. Readiness **5532381** verifies the 2020
hourly span plus January 1, 2021 and then submits four annual 2020 model runs,
using `extension-2019-2019.json` as predecessor and recording
`nwm/status/aligned_fourfield_retro_v1/extension-2020-2020.json`.

Readiness **5532382** depends on both 5532381 and repair dispatcher **5532380**
(2022–March 2026). It verifies hourly repair/subset identities through January 1,
2026 and submits twenty annual runs for 2021–2025, chained to 2020 per domain.
Its ledger is `nwm/status/aligned_fourfield_retro_v1/extension-2021-2025.json`.
Runner authorization is now through 2025; no partial-2026 model run is submitted.
Existing accepted restart-pair checks, ranks 96/64/32/32, output modes and monthly
checkpoints are unchanged. Forty-one focused forcing/model tests passed.

## Extension through 2018, conditional 2019 (2026-11-27)

The 2017–2019 forcing campaign is fully published. Readiness/submission job
**5517328** verifies 2016-01-01 through 2019-01-01 and extends all four domains
through 2018, retaining success dependencies on their existing 2015 chains.
Its exclusive ledger is
`nwm/status/aligned_fourfield_retro_v1/extension-2016-2018.json`.

A separate 2019 readiness job **5517329** depends on both 5517328 and the January 2020
production trial **5517320**. It independently verifies all hourly receipts
through 2020-01-01 before submitting the four 2019 runs. Its ledger is
`nwm/status/aligned_fourfield_retro_v1/extension-2019-2019.json`.
This avoids using an unrepaired terminal midnight or delaying 2016–2018 behind
the trial. No 2020 annual runs are authorized by this extension.

The aligned runner ceiling is now 2019. Ranks remain CNRFC 96, UCRB 64,
B120 32 and Yampa 32; output modes, monthly restart checkpoints, acceptance
gates and existing jobs are unchanged. Twenty-four focused tests and changed-file
Ruff passed. Submission/readiness is not simulation completion or output acceptance.
The earlier 2016 boundary limitation below is historical and now resolved.

## Continuous 2007–2015 extension and terminal boundary (2026-11-27)

Readiness job 5494825 stopped before submitting any model jobs: its final
2012-01-01 forcing manifest lacked `combined_repair` at that time. This was a
correct fail-closed boundary check, but the resulting KeyError omitted the date.
The check now reports the unrepaired date explicitly. No 2007–2011 model jobs
were launched by that attempt; its failed ledger is retained.

All 1,827 days of the 2012–2016 forcing campaign are now fully published,
including summaries and subsets, and all four model chains completed 2006.
Readiness/submission **5507281** checks the continuous 2007-01-01 through
2016-01-01 forcing span, then submits **36 annual jobs for 2007–2015**.
The ledger is `nwm/status/aligned_fourfield_retro_v1/extension-2007-2015.json`.
It verifies accepted 2006 endpoints/restarts and preserves annual success
dependencies, unchanged ranks/output modes, and isolated publication paths.

The user authorized extension into the repaired 2012–2016 period, and the
runner ceiling is 2016, but **2016 is not yet submitted**: its terminal midnight
needs repaired 2017-01-01 forcing, which still lacks the accepted repair receipt.
Do not silently use that unrepaired boundary or truncate the annual simulation.
Submit 2016 once the boundary is repaired, dependent on the accepted 2015 run.
Twenty-four focused tests and changed-file Ruff passed. Concurrency redesign
is deferred as requested; no forcing production or scheduler changes here.

## Aligned extension through 2011 (2026-11-26)

All 1,826 forcing days in 2007–2011 reached `published_all_products_current`.
The user authorized extending all four domain chains through 2011. Readiness
and submission job **5494825** verifies hourly CONUS repair identities and all
four subset receipts through **2012-01-01**, including the terminal midnight,
before submitting twenty annual model jobs. Its exclusive ledger is
`nwm/status/aligned_fourfield_retro_v1/extension-2007-2011.json`.

UCRB, B120 and Yampa completed 2006 with accepted annual markers. CNRFC's
2006 job **5485611** remains pending behind its preceding year; its 2007 job
will depend on successful completion of 5485611. The runner then independently
requires 2006 acceptance and the matching restart pair before execution.
Other domains' completed predecessors receive restart checks before submission
without an expired SLURM dependency. Later years are chained with `afterok`.

The aligned authorization ceiling is 2011; no physics, output modes, restart
cadence or resource allocations changed (96/64/32/32 ranks). Existing model
jobs and the forcing repair batch remain untouched. Twenty-four focused tests,
changed-file Ruff and diff checks passed. Submission is not model acceptance.

## Aligned extension through 2006 (2026-11-25)

All 44 annual jobs for 1991–2001 completed, with all 528 monthly acceptance
reports passed. Each domain published 4,018 daily land and channel records and
96,432 hourly channel records. Matching final restart pairs exist at
2002-01-01 00 UTC. These are execution, output and restart checks, not independent
hydrologic validation.

The next authorized extension is **2002–2006**, ending 2007-01-01 00 UTC.
Readiness/submission job **5485605** performs the checks below on shared-128.
The existing ledger-protected readiness recipe accepts explicit start/end years
and verifies corrected CONUS identities and all four subset receipts including
the terminal forcing date before submitting twenty annual jobs. Its ledger is
`nwm/status/aligned_fourfield_retro_v1/extension-2002-2006.json`.
Completed predecessors are verified by annual acceptance and paired restart
checks; they do not require dependencies on expired SLURM jobs. Each subsequent
year still requires its predecessor's successful completion and acceptance.

CNRFC remains at 96 MPI ranks, UCRB at 64, and B120/Yampa at 32 each (224 total).
Monthly checkpoints, daily LDASOUT, hourly/daily CHRTOUT, isolated campaign
paths, physics and executable remain unchanged. No old results are deleted and
cron remains paused. The aligned authorization ceiling is now 2006; the legacy
ceiling is unchanged. Twenty-four focused tests and changed-file Ruff passed.

## Aligned extension through 2001 (2026-11-23)

The user authorized extending all four domains without waiting for the full
2002–2006 forcing campaign. At submission, UCRB/B120/Yampa annual jobs through
1990 were completed; CNRFC's 1990 job was running. Readiness/submission job
**5457635** checks every corrected hourly CONUS manifest and all four current
subset identities/active-cell receipts from 1991-01-01 through **2002-01-01**,
including the ending midnight. Derived summaries are not model inputs and do
not block this hourly-only gate, including at the January 2002 boundary.

Only if those checks pass does the controller submit **44 annual jobs**,
1991–2001 for each domain, to the same isolated `aligned_fourfield_retro_v1`
campaign. Each domain's first job depends on its existing 1990 job; subsequent
years require the preceding year's success. The runner also checks the prior
year's acceptance and paired restart and retains its forcing snapshot checks.
Allocations remain CNRFC 96, UCRB 64, B120/Yampa 32 MPI ranks, independent
chains, monthly checkpoints, daily LDASOUT and hourly/daily CHRTOUT. No old
outputs/restarts are removed, no running model job is canceled and cron stays
paused. The aligned runner's explicit authorization ceiling is now 2001;
the legacy campaign ceiling is unchanged.

Submission ledger: `nwm/status/aligned_fourfield_retro_v1/extension-1991-2001.json`.
One-shot recipe: `nwm/work/extend-aligned-retro-1991-2001.py`. Exclusive ledger
creation prevents duplicate submission; an interrupted submission requires
inspection rather than blind retry. Twenty-four focused runner/extension tests
and changed-file Ruff passed. Submission is not model-result acceptance.

The readiness job passed all 4,019 dates but stopped during submission after
creating CNRFC jobs 5457746–5457756: SLURM rejected the dependency on UCRB's
expired completed 1990 job. B120/Yampa submission had not begun. This was not a
forcing or model failure. Recovery controller **5466526** checks accounting,
the accepted 1990 endpoint and paired January 1991 restart states for the other
three domains, then submits their 33 annual jobs without an expired initial
dependency. Subsequent annual dependencies remain `afterok`, and the runner's
previous-year acceptance check remains mandatory. CNRFC is untouched.
The original submitter now also verifies completed predecessors before omitting
their dependency. A dedicated exclusive recovery ledger records every attempt:
`nwm/status/aligned_fourfield_retro_v1/extension-1991-2001-recovery-20261124.json`.
Recovery checks queue/accounting names to reject duplicate chains; an uncertain
submission still requires inspection. No restart files are changed.

## Aligned retro reruns through 1990 (2026-11-22)

All twenty annual jobs in `aligned_fourfield_spinup_v1` passed, with sixty
accepted monthly checkpoints per domain and complete final restart pairs at
1986-01-01 00 UTC. This verifies execution/state/restart integrity, not independent
scientific equilibration. Aggregate annual job runtime was 10.62 hours for
CNRFC, 6.43 for UCRB, 4.13 for B120 and 1.17 for Yampa.

The new `aligned_fourfield_retro_v1` campaign runs **1979-01-02 through
1991-01-01 00 UTC**. January 1, 1979 remains excluded because its forcing is
partial. The accepted 1979–1980 monthly-constrained forcing is unchanged;
1981 onward uses the repaired four-field archive. The 1991-01-01 forcing
boundary is available from the completed 1991–1995 repair campaign.

Full-suite gate 5429933 precedes four independent two-day restart-continuation
tests (5429934, 5429947, 5429960, 5429973). Tests verify the new spin-up donor
checksums and active states, initialize January 1979, and compare continuous
and warm-restarted integrations. Each domain then has twelve annual jobs chained
with `afterok`; failed startup or annual acceptance blocks its successors.
The ledger is `nwm/status/aligned_fourfield_retro_v1/submission.json`.

Allocations are CNRFC 96, UCRB 64, B120 32 and Yampa 32 MPI ranks (224 total),
ordinary shared-128/cnt108 without NRTRES. Physics and executable are unchanged:
600/600 routing, fully coupled warm restarts, daily LDASOUT, hourly and daily
CHRTOUT, calendar-day hourly stacking and monthly restart checkpoints. Each
annual job has 120 GB scratch and a 48-hour limit; accepted monthly segments
remain resumable. Model allocations are separate from the forcing repair budget.

New outputs and restart files are isolated beneath each domain's
`retro/aligned_fourfield_retro_v1/`, with run receipts in the matching campaign
under `nwm/runs/`. Old outputs/restarts are not deleted or overwritten. Promotion
requires review of the new outputs; ordinary model/forcing cron remains paused.
The existing submitter selects this path with `--aligned-fourfield`; legacy
cleanup/submission behavior is unchanged. Thirty-nine focused tests passed.
The full regression gate completed with **1,262 passed, four skipped**; startup
tests and annual chains can now proceed under their ordinary dependencies.

## Aligned four-field restart of spin-up (2026-11-21)

The new isolated campaign is `aligned_fourfield_spinup_v1`, covering
1981-01-01 00 UTC through 1986-01-01 00 UTC. All four domains cold-start again;
no old spin-up checkpoints are reused. Existing physics, output-free operation,
monthly restart checkpoints and annual continuation checks are unchanged.

| Domain | MPI ranks | Annual job IDs, 1981–1985 |
|---|---:|---|
| CNRFC | 64 for 1981; 96 thereafter | 5417588–5417592 |
| UCRB | 64 | 5417593–5417597 |
| B120 | 32 | 5417598–5417602 |
| Yampa | 32 | 5417603–5417607 |

CNRFC's pending 1982–1985 allocations were increased to 96 MPI ranks on
2026-11-21, preserving the active 1981 run at 64 ranks and all dependencies.
The shared-128 QOS currently allows up to 127 CPUs per job. Future submissions
through `submit_repaired_domain_spinup.py` default to CNRFC 96, UCRB 64,
B120/Yampa 32 ranks (224 total). No executable, runtime runner or scientific
configuration was changed; scaling improvement remains to be measured.

The first job in each chain requires gate **5417587**. Its initial manual hold
has been replaced with an `afterok:5419245` dependency on the complete archive-edge
publication chain. It cannot run merely because the numerical/audit job succeeds.
It requires
`forcing/work/combined-release-19810101-edge-v1/live/report.json` to report
`published_all_products_current`, then checks all 1,827 input dates through the
ending midnight for current combined-repair manifests and all four domains'
subset identities/active-coverage receipts, following the actual CONUS→CNRFC→B120
and CONUS→UCRB→Yampa parent hierarchy. January 3 handoff job 5419238 binds the
completed full-grid audit 5417575 and verifies cross-boundary rainfall totals,
physical temperatures and records temperature jumps. Failure anywhere in the
chain blocks spin-up; success automatically enables the readiness gate and then
the four annual chains.

The submission ledger and release-gate record are under
`nwm/status/aligned_fourfield_spinup_v1/`. Runs and restarts use this campaign
name beneath each domain's existing `retro` directories. Ordinary cron/model
cycles remain paused. Twelve focused runner tests pass; no shared executable
or model physics was changed. The runner and submitter accept `--campaign`;
the submitter accepts `--afterok` for the first year in each chain. Defaults
remain compatible with the historical campaign below.

## Thermal forcing refresh and NRT continuation (November 2026)

The user authorized independent Yampa/B120/UCRB chains after forcing publication
5232861 passed. `bin/refresh_thermal_model_2026.py --stage submit` freezes one
campaign under `nwm/status/thermal_refresh_2026_v1/`. Each chain refreshes Retro
from **2026-02-01 00 UTC through 2026-04-18 00 UTC** (76 days), followed by NRT
from that new terminal pair through **2026-11-08 00 UTC** (204 days). The partial
November 8 forcing collection includes the required midnight; later hours are
outside this authorization. NRT has both an `afterok` dependency on its own
Retro job and an application-level check of its domain/plan/endpoint acceptance.

Yampa/B120 use 32 MPI ranks each; UCRB uses 64. Each job requests 120 GB scratch,
six hours, ordinary shared-128 resources and no NRTRES. Existing CNRFC jobs and
cron are unchanged. The existing shared runner gains a narrowly bounded refresh
campaign only; previous campaign endpoint and acceptance guards remain intact.

Before either long run, the driver verifies the forcing publication identity,
domain/startup evidence, parent/subset lineage and paired initial checkpoints.
It preserves initialization and pins forcing inodes in an isolated workspace,
then performs a two-day continuous versus warm-restart comparison. The shared
runner uses `rst_typ=1`, 600/600 routing steps, daily LDASOUT, hourly/daily CHRTOUT,
calendar-day hourly stacking, and monthly plus terminal restart checkpoints.
Neither existing accepted run markers nor stale old NRT records skip new work.

Outputs remain staged until the complete interval and source-identity checks
pass. Existing recoverable publication merges hourly boundary records, backs up
old destinations and replaces only validated products. Interior old checkpoints
not regenerated (notably April 17) are moved to an inventoried recovery location,
not left discoverable as current state; February 1 remains untouched. The driver
records new acceptance under `<domain>/<stream>/acceptance.json` and updates
NRT daily-status endpoints after publication. Old model receipts are historical
evidence, not proof of current canonical values. No old backups are deleted and
no daily cron hooks, including UCRB operations, are enabled by this campaign.

The full regression suite passed 898 tests with four skips before the final
checkpoint-retirement test was added; all nine targeted refresh tests passed.
Model tests execute inside the submitted jobs before production publication.

Submission ledger: `nwm/status/thermal_refresh_2026_v1/submission.json`.
Yampa Retro/NRT: **5237506 → 5237507**; B120: **5237508 → 5237509**;
UCRB: **5237510 → 5237511**. These are submissions, not completed simulations
or publication acceptance.

## Remaining B120/UCRB intervals (November 8, 2026)

Receipt review found continuous accepted segments from January 2, 1979 through
December 31, 2020 00 UTC for B120 (504 segments), January 1, 2026 for UCRB
(564), and April 17, 2026 for Yampa (569). Counts matched daily LDASOUT,
hourly/daily CHRTOUT expectations and terminal restart pairs existed. This was
an acceptance-record review, not a fresh full-payload or scientific audit.
These corrected runs already publish to canonical archives: no separate
promotion is needed. Old production model data were removed by 5150917;
preserve new outputs, checkpoints and historical evidence.

UCRB final job 5179521 stopped before simulation because the March 12, 2026
CONUS forcing identity changed after its original preflight. The current file
passes the accepted coupled-replay publication check and its UCRB subset matches.
Do not simply bypass or overwrite the old preflight: retain it as evidence.

`bin/submit_remaining_retro.py --domain ucrb` submitted fresh 2026-only
preflight **5217097**, then **5217098** (64 MPI ranks) to continue from the
accepted January 1 pair through April 17, 2026 00 UTC. Separate evidence lives
under `nwm/status/repaired_rain_retro_v1/ucrb-extension-20260101-20260417/`.

`--domain b120` submitted preflight **5217099**, one-day bridge **5217100**
(December 31, 2020 to January 1, 2021), then yearly jobs **5217101–5217106**
through April 17, 2026. B120 uses 32 MPI ranks, independent of UCRB/CNRFC.
Evidence lives under the corresponding `b120-extension-20201231-20260417/`
directory. Each submission ledger is exclusive-create to prevent blind repeats.

The existing `continue_yampa_retro.py` now accepts `--domain b120|ucrb|yampa`
(default Yampa unchanged). UCRB is bounded to 2026; B120/Yampa preserve the
partial-2020 bridge semantics. Preflight checks every required forcing day and
subset provenance, including terminal midnight. Models require successful
preflight, unchanged pinned forcing, preceding interval acceptance and paired
restarts. Each model job requests 120 GB scratch and six hours, without NRTRES;
daily land and hourly/daily channel output, option-1 warm restart and monthly
checkpoints remain unchanged. CNRFC's active chain is untouched. Submission is
not completion; inspect job-specific logs and interval acceptance before use.

B120 preflight 5217099 and the bridge 5217100 passed, but 2021 job 5217101
stopped before simulation: the shared corrected-retro guard still limited the
post-2020 small-domain continuation to Yampa. The guard now includes B120 with
the same April 17, 2026 upper bound and explicit initialization/startup gates.
Regression tests cover both domains for 2021–2026 and reject a later endpoint
or missing initialization. Retry **5217121** replaces only the failed 2021 job;
existing 2022 job **5217102** now depends on it, preserving jobs 5217103–5217106.
SLURM rejected a dependency on the already completed preflight/bridge jobs, so
their successful accounting and acceptance records were checked before retry
submission; runtime still rechecks preflight, forcing pins and bridge acceptance.
The ledger is `b120-extension-20201231-20260417/retry-2021-guard.json` beneath
the campaign status directory. No bridge rerun or output deletion was needed.

## Yampa continuation after its partial 2020 run

Yampa accepted the 2001–2020 extension, ending at **2020-12-31 00 UTC**.
`bin/submit_yampa_retro_continuation.py` schedules a dedicated provenance
preflight, a one-day **December 31, 2020 → January 1, 2021** bridge, then yearly
jobs 2021–2026 ending **April 17, 2026 00 UTC**. Each model job uses 32 MPI
ranks, 120 GB requested scratch, and a six-hour limit (recent years took about
22 minutes). Other domains and their active chains are unchanged.

The bridge explicitly uses the December 31 paired checkpoint, preserves all
previous output, and stores interval acceptance as
`20201231-20210101-passed.json`, not `2020-passed.json`. The 2021 job requires
that bridge marker; subsequent years require their preceding annual acceptance.
Existing hourly calendar-file merging handles the shared midnight file without
repeating the initial output step. Daily LDASOUT, hourly/daily CHRTOUT, option-1
warm restarts and monthly checkpoints remain enabled; the final partial April
run saves an additional terminal restart pair.

Preflight covers every required date including terminal midnight and verifies
the complete CONUS→UCRB→Yampa corrected-forcing provenance chain. Evidence and
submission ledger: `nwm/status/repaired_rain_retro_v1/yampa-extension-20201231-20260417/`.

Submitted: preflight **5181249**, December 31 bridge **5181250**, and yearly
2021–2026 jobs **5181251–5181256**. Every stage depends on successful completion
of its predecessor and checks the corresponding acceptance evidence at runtime.
Regression suite: **693 passed, four skipped**; focused interval tests and
Ruff/shell/diff checks passed. Submission is not evidence of model completion.

## UCRB extension through April 2026

UCRB accepted all 120 monthly segments for 1991–2000 and retains the matching
January 1, 2001 land/hydro restart pair. Its newly authorized continuation uses
`bin/submit_repaired_retro_extension.py --ucrb`: a dedicated forcing-provenance
preflight followed by 26 sequential yearly jobs, 2001–2026, at **64 MPI ranks**.
The terminal time is **2026-04-17 00 UTC**, completing April 16. April 18 forcing
has not been accepted by the rain-repair publication campaign and is not used.

The preflight verifies every required corrected CONUS publication and direct
CONUS→UCRB subset receipt, including the ending midnight, across repair waves
5–7. Every annual job rechecks pinned file identities and requires the preceding
year's accepted paired restart. Existing monthly output/state checks, locks,
daily LDASOUT, hourly/daily CHRTOUT, monthly restarts, and 120 GB scratch requests
are preserved. The final partial April segment and partial-year acceptance use
date-range labels, with an additional restart pair at April 17 00 UTC.

Evidence/ledger: `nwm/status/repaired_rain_retro_v1/ucrb-extension-2001-20260417/`.
Other domains' existing chains and authorization endpoints are unchanged.

Submitted November 5: preflight **5179495**, followed by UCRB annual jobs
**5179496–5179521**. The first year depends on the preflight; later years depend
on their predecessor. These are submitted jobs, not accepted model results.
Regression checks: **692 passed, four skipped**, plus Ruff/shell/diff checks.

## B120/Yampa corrected Retro extension (November 2026)

Both small-domain chains accepted all monthly segments through **2001-01-01
00 UTC**. The next authorized extension is **2001-01-01 through 2020-12-31
00 UTC**, using the same `repaired_rain_retro_v1` campaign, canonical archives,
and matching option-1 land/hydro checkpoints. CNRFC/UCRB chains are unchanged.

`bin/submit_repaired_retro_extension.py` submits a metadata/provenance preflight,
then two independent chains of 20 annual jobs. Each model job uses 32 MPI ranks
and 120 GB requested scratch. Preflight verifies accepted wave-5/wave-6 repairs,
current CONUS publication identities, and both links in the CONUS→CNRFC→B120
or CONUS→UCRB→Yampa subset chain for every required day, including terminal
midnight. Jobs verify pinned identities again before model execution, and retain
the existing per-month input/output checks and duplicate-writer lock.

Forcing is published through December 31, 2020, but January 1, 2021 is still
behind the blocked wave-7 publication gate. Thus the last job completes
**December 30**, not the entire 2020 calendar year. It saves an additional
checkpoint at December 31 00 UTC. Its final segment uses a date-range run
directory and its completion is `20200101-20201231-passed.json`, deliberately
not `2020-passed.json`. Later continuation must use that checkpoint and an
explicit interval once repaired 2021 forcing is published; it must not treat
this partial year as a full-year acceptance or silently rerun overlapping days.

Outputs remain daily LDASOUT and both hourly/daily CHRTOUT; restart checkpoints
remain monthly plus the partial-year terminal checkpoint. No old-data cleanup,
model physics change, executable rebuild, or cron installation is part of this
extension. Ledger and preflight evidence are under
`nwm/status/repaired_rain_retro_v1/extension-2001-2020/`.

Submitted November 5: preflight **5177570**, B120 **5177571–5177590**,
and Yampa **5177591–5177610**. Each first year depends on successful preflight;
subsequent years depend on the preceding year and validate its acceptance and
restart pair at runtime. These are submissions, not completed simulations.
Regression verification: 686 tests passed, four skipped; changed Python files
passed Ruff and the shell entry point passed syntax checking.

The approved new campaign is `repaired_rain_spinup_v1`, covering **1981-01-01
00 UTC through 1986-01-01 00 UTC** for CNRFC, UCRB, B120 and Yampa. It starts
from cold conditions, not old precipitation-driven spin-up states. This campaign
does not launch retrospective or NRT production automatically.

## Gates and execution

Corrected forcing was published and subset for the full interval, including the
ending midnight record. Cold-start/option-1 continuation equivalence tests passed:
CNRFC 5106713, B120 5106714, UCRB 5106715 and Yampa 5106716. These are engineering
checks, not proof of hydrologic equilibrium or independent model validation.

`bin/submit_repaired_domain_spinup.py` previews the plan; `--submit` creates four
independent five-job chains. Each job covers one calendar year, with `afterok`
dependencies within a domain. CNRFC/UCRB request 64 MPI ranks each; B120/Yampa
request 32 each (192 total if all four run). Each requests 120 GB node scratch
and a conservative 48-hour limit. The user explicitly approved exceeding the
earlier combined 512-CPU budget; forcing repair allocations remain unchanged.
No NRTRES reservation is requested.

Submitted chains (1981 through 1985 in order):

| Domain | MPI ranks | Annual job IDs |
|---|---:|---|
| CNRFC | 64 | 5109654, 5109655, 5109656, 5109657, 5109658 |
| UCRB | 64 | 5109659, 5109660, 5109661, 5109662, 5109663 |
| B120 | 32 | 5109664, 5109665, 5109666, 5109667, 5109668 |
| Yampa | 32 | 5109669, 5109670, 5109671, 5109672, 5109673 |

Pre-submission checks: 651 tests passed, four skipped; targeted Ruff and shell
syntax checks passed. Cold and warm namelists were generated against the actual
template successfully. Submission does not establish completion or checkpoint
acceptance; inspect each monthly and annual acceptance report.

`slurm/run_repaired_domain_spinup.sh` loads the validated MPI/compiler stack;
`bin/run_repaired_domain_spinup.py` executes successive calendar-month segments.
History output is disabled (both hourly/daily LDASOUT and CHRTOUT, plus ancillary
history). Each segment writes only its terminal land/hydro restart pair, at
00 UTC on the first of the following month. Cold-start settings match the passed
test; subsequent segments use `rst_typ=1`, `RSTRT_SWC=0`, `GW_RESTART=1`.
Terrain/channel timesteps remain 600/600 seconds, lakes disabled,
`PCP_PARTITION_OPTION=1`, and `t0OutputFlag=0`.

## Isolation, publication and recovery

- Runs, logs and monthly acceptance markers:
  `nwm/runs/<domain>/retro/repaired_rain_spinup_v1/YYYYMM/`.
- Monthly checkpoint pairs:
  `nwm/restarts/<domain>/retro/repaired_rain_spinup_v1/YYYY/MM/`.
- Submission ledger: `nwm/status/repaired_rain_spinup_v1/submission.json`.
- SLURM logs: `nwm/logs/repaired-domain-spinup-JOBID.out`.

The domain campaign lock excludes duplicate writers. Each month pins hourly
forcing using same-filesystem hardlinks after checking current subset receipts;
timestamps/required variables are checked before execution. Atomic source-file
replacement cannot change the pinned files. Model parameters must match their
accepted checksums. Resume requires matching executable, runner, template,
parameter-manifest and test-gate signatures plus unchanged checkpoint checksums.

Publication requires the completion sentinel, no history files, correctly dated
restart pairs, finite routing state, finite/unmasked active land state, and
unchanged pinned inputs. Each restart file is atomically published; the monthly
`accepted.json` marker gates use of the pair. There is no whole-pair atomic rename.
An interrupted publication cannot silently authorize continuation. A conflicting
unaccepted checkpoint blocks the retry for inspection.

Successful months can be skipped on resubmission after rechecking acceptance and
restart checksums. Automatic failure retries are not submitted; an annual failure
blocks later years. Accepted checkpoints survive scratch cleanup. Failed attempts
retain logs and input snapshots; scheduler scratch itself may be purged.
The submission command refuses an existing ledger to prevent duplicate chains.

Old model outputs/restarts are not deleted or promoted by this campaign. Review
the completed five-year state before using it to initialize corrected-forcing
retro/NRT reruns. Scientific spin-up convergence remains a separate assessment.

## Corrected-state retrospective startup tests

All four five-year chains completed with 60 passed monthly acceptance records
per domain. The next gate is `bin/test_repaired_retro_start.py`, submitted through
`slurm/test_repaired_retro_start.sh`: CNRFC **5150178** (64 ranks), UCRB
**5150179** (64), B120 **5150180** (32), and Yampa **5150181** (32).
Each requests 120 GB scratch and two hours, without a reservation.

The test verifies final spin-up checkpoint checksums, screens active land state
against broad physical bounds, and inventories finite routing state. It copies
the new domain-specific 1986-01-01 checkpoint pair into an isolated initialization
at 1979-01-02. Physical fields and the hydro history counter are preserved;
accumulated land diagnostics are reset using the existing initialization policy.
The production initialization helper now accepts an explicit donor directory;
its default CONUS donor remains unchanged for existing callers.

Tests run January 2–4 continuously and January 3–4 from the intermediate warm
restart. They validate daily LDASOUT, hourly and daily CHRTOUT, archive records,
active-cell coverage, and final-state continuation equivalence. The small test
uses daily checkpoints to exercise continuation, not the intended monthly
production checkpoint cadence. It is an engineering gate, not a convergence test.

Reports and initialization copies are isolated under
`nwm/outputs/<domain>/tests/repaired-retro-start-<job>/`; the job-specific final
report is `acceptance.json`. Submission bookkeeping is
`nwm/status/repaired_rain_spinup_v1/retro-start-tests.json`.
No old outputs/restarts are deleted and no long production chains are launched
by these tests. Review results before preparing cleanup and production reruns.

## Approved old-archive replacement and 1979–2000 reruns

All four startup tests passed. The user authorized deleting obsolete results
for these four domains and starting the long reruns. Cleanup job **5150917**
first writes `nwm/status/repaired_rain_retro_v1/deletion-plan.jsonl`, then removes
only inventoried model-data files under the old Retro/NRT archives. Its
`deleted.jsonl` journal and `cleanup.json` report record execution. The new
`repaired_rain_spinup_v1` checkpoints, isolated tests, metadata/logs and CONUS
archives are excluded. Deleted model data are not moved to trash; recovering
them requires rerunning the model or an independently retained backup.
Historical acceptance/promotion records are provenance, not evidence that
deleted outputs remain available.

`bin/submit_repaired_retro.py` submitted 88 annual jobs via
`slurm/run_repaired_retro.sh`, four independent 22-year chains:

| Domain | MPI ranks | First job (1979) | Last job (2000) |
|---|---:|---:|---:|
| CNRFC | 64 | 5150918 | 5150939 |
| UCRB | 64 | 5150940 | 5150962 |
| B120 | 32 | 5150964 | 5150987 |
| Yampa | 32 | 5150988 | 5151009 |

Exact IDs and dependencies are in
`nwm/status/repaired_rain_retro_v1/submission.json` (IDs need not be contiguous).
Every chain waits for successful cleanup, then for its preceding annual job.
Year 2000 additionally waits for forcing publication **5133400**, protecting the
2001-01-01 terminal forcing boundary. Jobs request 120 GB scratch and 48 hours,
without NRTRES. Maximum model concurrency is 192 MPI ranks.

`bin/run_repaired_retro.py` verifies the cleanup and new startup gate, uses the
tested 1979-01-02 initialization, and requires preceding-year acceptance for
later years. It reuses the established monthly production/validation/publishing
runner, with `rst_typ=1`, daily LDASOUT, hourly and daily CHRTOUT, explicit
calendar-day hourly record stacking, and monthly restart pairs. No Jan 1, 1979
simulation is attempted. New outputs/restarts use the canonical
`nwm/{outputs,restarts}/<domain>/retro/` roots; fresh run/acceptance records use
`nwm/runs/<domain>/retro/repaired_rain_retro_v1/`. Old run markers cannot skip new
months. The existing production campaigns retain their original routing rules.

Validation before submission: full existing suite 670 passed, four skipped;
new cleanup-scope and campaign-gate checks plus production tests: 10 passed.
Ruff, shell syntax and diff checks passed. Submission is not completion or
scientific validation; inspect monthly acceptance and job-specific reports.

## CNRFC corrected Retro-to-NRT continuation

The authorized NRT continuation starts at **2026-04-17 00 UTC**, exactly where
Retro job **5202844** ends, and stops at **2026-11-11 00 UTC** (208 days).
The November 11 forcing file contained 00–02 UTC at submission; only its 00 UTC
record is needed as the terminal forcing hour. This CNRFC handoff intentionally
differs from the April 18 handoff used by the other three refreshed domains.

Preflight **5252816** depends on successful Retro completion **5202844** and
CNRFC NRT forcing synchronization **5251966**. `bin/run_cnrfc_repaired_nrt.py`
verifies the actual Retro completion receipt and matching restart pair, model
parameters, accepted startup gate, NRT subset lineage, and endpoint coverage.
It records a separate frozen campaign under
`nwm/status/cnrfc_repaired_nrt_20260417_20261111_v1/`; submission details are in
`submission.json`, and preparation acceptance is `prepare-acceptance.json`.

Model **5252817** depends on that preflight and requests **64 MPI ranks**, 120 GB
scratch and eight hours on shared-128, without NRTRES. It reuses the staged
thermal-refresh runner with explicit CNRFC bounds, runs a two-day continuous/
warm-restart equivalence check, then continues the full interval only if that
check passes. The other domains' intervals and campaigns are unchanged.
Outputs are daily LDASOUT plus hourly/daily CHRTOUT, with calendar-day hourly
collections and monthly-plus-terminal restart pairs (`rst_typ=1`).

Forcing is pinned into an immutable snapshot; current lineage is checked again
before transactional publication to canonical CNRFC NRT paths. Changed sources,
failed startup checks, or failed archive acceptance prevent publication.
Superseded outputs/checkpoints remain recoverable in the campaign workspace;
no old results are deleted on submission. The final outcome is
`cnrfc/nrt/acceptance.json` beneath the campaign root. Routine model cron remains
paused. Validation before submission: **909 passed, four skipped**, Ruff,
shell syntax and diff checks passed. Submission is not model acceptance.

## CNRFC 2026 release gate (November 10, 2026)

The 2025 continuation completed with an accepted January 1, 2026 restart pair.
Job **5202844** remains held pending refreshed forcing identities following the
PRISM thermal publication. Revalidation **5252358** waits for successful completion
of the queued CNRFC Retro sync **5251970**, so pins are not refreshed before that
writer finishes. It uses four CPUs and one hour on shared-128, without NRTRES.

The one-time gate script and submission ledger are retained in
`nwm/status/repaired_rain_retro_v1/cnrfc-extension-2001-20260417/` as
`refresh-2026-preflight.py` and `revalidation-5252358.json`. Under publication/subset
locks it verifies current CONUS and CNRFC lineage for all 107 forcing days,
including the terminal midnight day, the 2025 restart pair, parameter checksums,
and existing startup acceptance. It preserves the original 2026 pins before
atomically replacing only `cnrfc-2026.json`. No forcing is rewritten.

Only after these checks pass does the gate request release of **5202844**;
the model also depends on successful completion of **5252358**. A failed gate
does not authorize model execution. The job-specific outcome is
`refresh-2026-5252358.json`, not the original all-years acceptance record.
The model endpoint remains **April 17, 2026 00 UTC**; this is not an NRT
continuation or an extension of the authorized simulation interval. Routine
model cron hooks remain paused. Existing extension tests: 21 passed.

## CNRFC continuation through April 2026

On November 7, 2026, all 22 CNRFC annual completion records (1979–2000)
and all 264 monthly acceptance records passed. The matching land/hydro restart
pair at 2001-01-01 00 UTC passed `restart_check`. The final 2000 job, 5150939,
completed in 3h34m14s on 64 ranks. December recorded 744 hourly CHRTOUT records,
31 daily LDASOUT files, and 31 daily CHRTOUT files. This is operational/archive
acceptance, not independent hydrologic validation.

`bin/submit_repaired_retro_extension.py --cnrfc --after 5202241` submitted the
continuation from 2001-01-01 through **2026-04-17 00 UTC**, the accepted forcing
endpoint, not the end of calendar year 2026. Preflight **5202816** waits for the
bounded Retro forcing publication canary 5202241 before auditing and pinning
every daily forcing file and its CONUS-to-CNRFC subset lineage, including the
terminal forcing day. The extension audit recognizes completed coupled-replay
publication receipts as well as the earlier rain-only campaign receipts; stale
identities or incomplete downstream publication remain failures.

The 26 yearly model jobs start with **5202817** (2001) and end with **5202844**
(2026); each waits for successful completion of the preceding job. Exact IDs,
commands and dates are in
`nwm/status/repaired_rain_retro_v1/cnrfc-extension-2001-20260417/submission.json`.
Each requests 64 MPI ranks, 120 GB scratch, and 48 hours without NRTRES.
Existing daily LDASOUT, hourly/daily CHRTOUT, monthly restart checkpoints, and
`rst_typ=1` are unchanged. Eight focused tests passed, with Ruff and diff checks.
No shared executable was rebuilt. Submission does not imply forcing preflight
or simulation completion.

For other already-pinned model chains, replacing a forcing file intentionally
invalidates its old identity: the UCRB 2026 preflight evidence predates the
March 2026 publication canary and must be rechecked before that year executes.
Do not bypass this guard or silently edit pinned identities.

Preflight **5202816 passed** in 7m31s across all 26 years. Initial 2001 job
5202817 failed before model execution: `run_cnrfc_production.py` still omitted
CNRFC from the corrected post-2000 extension authorization guard. The guard now
permits CNRFC under the same explicit initialization/test-gate/end-date limits
as UCRB; model physics, executable and restart files are unchanged. Replacement
**5203602** retries 2001, and 2002 job **5202818** now depends on its success.
The remaining chain and April 17, 2026 endpoint were retained: shortening the
period would not resolve this initialization guard error. Retry provenance is
in `cnrfc-extension-2001-20260417/retry-5203602.json` under the campaign status
directory. Nine focused model-extension tests passed after updating the earlier
test that intentionally rejected all CNRFC post-2000 runs.
