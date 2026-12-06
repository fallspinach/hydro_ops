# Bounded forcing campaign controller

`bin/run_forcing_campaign.py` owns SLURM coordination for a reviewed JSON plan.
It reuses `hydro_ops.forcing.repair_schedule.ready_tasks` for CPU ceilings,
stage concurrency and writer locks. Scientific algorithms and acceptance
validators remain in their existing stage programs.

The user approves a campaign's dates, domains, acceptance rules, resource budget
and stopping conditions once. Passing a gate releases its declared successors
without another prompt. A performance result that is not faster does not
authorize an additional optimization campaign.

## Responsibilities and limits

- Poll once per minute. A job disappearing from the queue is not acceptance.
  Require successful accounting **and** the specified report fields.
- Atomically save state before submitting each job. Resume the same plan/state
  under an exclusive controller lock; retain accepted tasks and active jobs.
- Reuse pending/running CPU reservations and writer locks. Verify actual CPU
  allocations. Uncertain submission or accounting must never free capacity or
  trigger a duplicate submission.
- Retry only NODE_FAIL, BOOT_FAIL or PREEMPTED, only for tasks explicitly marked
  `retry_safe`, with at most two retries and exponential backoff. Such tasks must
  use attempt-specific scratch/evidence and safe transactional resumption.
  FAILED, OUT_OF_MEMORY, TIMEOUT, CANCELLED and acceptance rejection require
  diagnosis. No automatic tolerance changes, resource escalation or code edits.
- Block descendants of a rejected task while unrelated branches continue.
  Missing accounting preserves reservations; after 15 minutes, stop dispatch
  and report an actionable exception. SLURM outages receive the same grace.
- Preserve children when the controller stops. Its cumulative running budget
  defaults to 44 hours, within a 48-hour allocation. An unchanged plan can resume
  after interruption without starting accepted numerical work again.
- Require immutable plans and optionally pin code/configuration digests. A plan
  change or pinned-file change stops dispatch; it is not an implicit recovery.
  Unknown submission outcomes must be reconciled before resumption.

This initial runner uses the project's `shared-128`/`cnt108` prototype resource
settings, one-node tasks, explicit memory and scratch, and no reservation. It
removes inherited `SBATCH_*` defaults. It does not install cron or activate
operational NRTRES settings. Heavy computations remain in child SLURM jobs;
the controller needs only one CPU.

## Plan and state

A plan contains `scope`, `cpu_limit` (at most 1024), optional `stage_limits`,
`max_retries` (0–2), `max_controller_seconds` (at most 158400), optional
`pinned_files` (project-relative filename to SHA-256), and `tasks`.

Each task declares:

- `key`, `stage`, `cpus`, `scratch_gb`, and `minutes`;
- `required`: prerequisite task keys; `locks`: exclusive publication resources;
- `command`: argument list, using `@python@` for the configured interpreter and
  `@job:prerequisite@` where an accepted predecessor's job ID is required;
- `retry_safe`, default false;
- `acceptance`: report checks, each with `path` and `equals`. `@job@` in a report
  path selects that attempt's report; dotted keys address nested fields.

Use immutable job-specific acceptance reports that bind actual input/output
identities. A controller checks their declared predicates; it does not convert
an ingestion-only report into scientific approval. Scientific decisions must be
explicit gates in the approved plan. Publication tasks keep their own existing
transaction and duplicate-writer protection.

Run in SLURM after sourcing `bin/project_environment.sh`, passing `--plan` and
`--state`. `--once` performs one tick and exits for checkpoint/resume testing;
normal execution monitors continuously. The JSON state reports counts, attempt
history, failures, blockers, accepted evidence hashes and cumulative controller
time. Terminal states are `completed`, `needs_attention`, and `budget_exhausted`.
The CLI prints an outcome summary on completion or intervention. No email or
external messaging is sent.

## Adoption and validation

Existing campaign-specific dispatchers remain historical evidence; they are not
the template for additional date-specific controller variants. New campaigns
should use declarative plans and the shared runner once its reliability checks
pass. Existing live workflows are not silently migrated.

Unit tests cover restart without resubmission, report rejection, independent
progress, bounded transient retries, delayed accounting, uncertain submissions,
resource allocation, writer locks, plan changes and stale accounting after a
SLURM requeue. A live isolated canary tests checkpoint/resume and intentional
acceptance rejection with an independent branch. Its read-only scientific task
diagnoses the existing source-built temperature exception; it has no publication
authority. Campaign-specific job IDs and outcomes belong in
[the repair campaign](prism_window_alignment_repair.md), not this policy.
