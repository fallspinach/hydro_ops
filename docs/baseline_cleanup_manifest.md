# Explicit baseline cleanup plan

## Completed retro campaign review — November 30, 2026

**December 1 retry:** job 5572708 stopped before creating a deletion journal;
no files were removed. Compute-node probe **5582671** reproduced the cause:
`st_dev` differs across clients of the same shared filesystem, while inode,
size, mtime and link count match. Device numbers are not persistent
file identifiers. The executor now requires each current target to be on the
current project filesystem and compares inode, logical size, mtime and hard-link count across hosts. Physical
allocation is used for space estimates, not file identity. Current-production inode protection and hard-link accounting remain
within that verified filesystem. Plan approval additionally pins SHA-256 for
all four plan files; altered content is rejected even if size/mtime are restored.

Retry **5582680** also stopped before deletion: physical allocation counts on
newly copied plan files changed as writes settled. Plan checksums and logical
identities matched. That bookkeeping is now excluded from identity comparisons,
with its own regression test.

User-authorized retry **5582681** refreshes the unchanged **66,076-file forcing-only
scope** into `plan-retry-5582681/`, under this campaign's cleanup status directory,
then performs the complete replacement/evidence/target preflight before deletion.
The old plan, approval and failed-job log are preserved. No new model outputs,
climatologies or other paths are added. The retry's `execution.json` and durable
`deletion-journal.jsonl` are authoritative; `retry.json` points to the refreshed
plan. Fifteen focused tests passed, including cross-node mount IDs, actual
cross-filesystem rejection, same-stat content alteration, and hard links.

Read-only inventory 5565187 completed with no scan errors. The next planner,
`bin/plan_completed_retro_cleanup.py`, consumes its explicit file ledger instead
of recursively deleting workspaces. This is a new review-only plan format;
**do not pass it to the historical cleanup executors**.

Planning job **5567408** writes
`forcing/status/cleanup/retro-completion-20261130/plan-5567408/`.
Six focused checks passed, covering protected paths, changed inventory files,
current-inode retention and deferred model outputs.

On December 1 the user approved the forcing-only group: **66,076 paths**,
with approximately **219.7 TB** reclaimable allocated storage. Cleanup job
**5572708** waits for NRT controller 5567598 to finish (`afterany`), then
`bin/execute_completed_retro_cleanup.py` rechecks queued/running consumers,
all selected identities, accepted replacements and retained evidence before
deleting anything. Any failed check stops execution. The approval pins the
reviewed plan files; `approval.json`, `submission.json`, `execution.json` and
`deletion-journal.jsonl` reside in the plan directory. Historical release retry
paths are retired before removing their payloads. No model outputs, checkpoints,
climatologies, blocked entries or evidence are authorized for deletion. An
interrupted deletion requires journal review, not automatic retry. Eleven focused
planner/executor tests pass, including replacement/evidence changes and hard links.

Scope: dated numerical payloads in completed, fully finalized retro combined
release workspaces, their exactly referenced raw candidates, and old unqualified
daily/hourly model outputs with matching accepted replacements. Every selected
file must still match the inventory identity and hard-link count. Forcing
replacement evidence includes the current publication transaction, manifest,
static-mask acceptance chain and derived-product completion. All supporting
JSON is retained and hashed. No numerical revalidation is repeated.

Old model outputs are listed separately as `deferred_model_cutover`: matched
new campaign outputs and monthly acceptance do not by themselves establish that
all downstream readers have switched. In particular, the web raster setup still
selects the older climatology. Preserve these outputs until that cutover passes.
All restart/spin-up files, climatologies, NRT workspaces, current archives,
source inputs and unreviewed experiments remain excluded. Preserve 1979–1980
and the April 18, 2026 forcing boundary in this first plan.

Output includes file-level `entries.jsonl`, `replacement-proofs.json`,
`retained-evidence.json` and `report.json`. Reclaimable allocated bytes count only
inodes whose complete hard-link count appears among eligible deletions. Thus
cross-workspace duplicates and links outside the plan do not inflate savings.
The estimate remains subject to filesystem snapshots/deduplication.

No deletion is authorized by planning. A subsequent execution requires explicit
approval, fresh job/consumer review, identity/evidence revalidation, retirement
of affected historical retry paths, and a durable deletion journal. Keep accepted
audit evidence even after retiring its numerical originals/candidates.

`bin/plan_baseline_cleanup.py` is read-only with respect to forcing data. It has
no deletion option. It creates a JSON inventory listing each eligible baseline
NetCDF and manifest sidecar by absolute path and inode/size/mtime identity.
Each entry names its retro replacement and captures the replacement's identity,
previously audited data checksum, and hashes/identities of the supporting audit
and manifest JSON files.

Checks require stable accepted PRISM, all 24 correctly dated calendar-hour
records, the current static-envelope mask/policy/content audit, matching
publication identities, and the CNRFC policy for dates on/after July 1, 2020.
The planner reuses prior scientific audits; it does not recompute full NetCDF
checksums or revalidate every field value. Any missing/stale/unaccepted
replacement is reported as blocked. The entire report passes only when every
requested day is eligible.

The September 22–23, 2026 plan is:

```bash
python bin/plan_baseline_cleanup.py \
  --start 2003-01-02 --end 2020-10-12 --workers 4 \
  --output forcing/status/cleanup/baseline-20030102-20201012-deletion-plan.json
```

This scope retains January 1, 2003 and October 13, 2020 as boundary buffers. It
does not include NRT-period baseline, final retro files, summaries, source data,
or leftover hourly files. It does not recursively delete directories.

Before any separately authorized deletion, check active and queued consumers,
revalidate the recorded baseline/replacement/evidence identities, and abort any
changed entry. A saved plan is evidence of eligibility at scan time, not a lease
preventing later changes. Keep the manifest and a separate execution journal
after cleanup; baseline files would otherwise require regeneration to recover.

`bin/execute_baseline_cleanup_plan.py --plan PLAN --journal NEW_JOURNAL` performs
identity/evidence preflight only. Explicit `--execute` enables deletion after
all entries pass. It confines targets to the exact dated baseline file and
sidecar, rejects symlinks and changed files, rechecks each entry immediately
before deletion, and writes durable per-day intent/completion records. It never
deletes directories or expands wildcards. Interrupted execution requires review
of the journal; it does not silently resume or skip missing targets.

The approved 2003–2020 plan's execution journal is
`forcing/status/cleanup/baseline-20030102-20201012-deletion-journal.jsonl`.
Only its final `completed` event establishes successful execution.

## Completed precipitation-repair originals (separate cleanup scope)

`bin/plan_forcing_repair_cleanup.py` inventories the original hourly snapshots
from the seven completed Retro precipitation-repair campaigns. This is **not**
the baseline cleanup plan format and must not be passed to the baseline deletion
executor. There is no deletion mode in this new planner.

For each proposed old file it verifies the snapshot identity, rejects symlinks,
protects any inode still used by the canonical replacement, and validates the
current rain-repair publication through its accepted audit/transaction chain.
The plan pins replacement identities and the hashes of all required JSON
evidence. It preserves that evidence, even where the old numerical files may
eventually be deleted. Reclaim estimates group device/inode pairs and count
space only when all known hard links are included in the plan; snapshots or
filesystem-level deduplication may still affect actual savings.

Job **5188478** completed on November 6, 2026. Its plan is
`forcing/status/cleanup/repair-originals-5188478.json`, with a separate progress
report. Expected final status is `review_required`, not deletion authorization.
An operator must review active/queued consumers and retire old retry paths that
still require originals before execution. All identities and evidence must be
checked again immediately before separately authorized deletion.

This first inventory excludes NRT originals, repair candidates/windows, old
summary backups, operational test workspaces, canonical forcing/baselines and
all model outputs/restarts. Summary backups and other large intermediate files
will require a subsequent scoped inventory. No files have been deleted by this
planning work.

The reviewed first batch contains 16,556 paths (approximately 72.7 TB of
reclaimable allocated storage). The December 31, 1980 snapshot remains protected
because its inode is still used by production. The user authorized execution
after consumer review. Active model jobs use canonical forcing/publication JSON,
and the operational revision tests use current baselines, not these snapshots.

`bin/execute_forcing_repair_cleanup.py --plan PLAN --journal NEW_JOURNAL`
performs preflight only; `--execute` enables the authorized deletion. The scoped
SLURM entry point is `slurm/execute_forcing_repair_cleanup.sh`. It holds the
CONUS precipitation-publication lock, rejects unreviewed active job entry points,
rechecks every original/replacement/evidence identity, and journals each unlink
durably. It accounts for multiple snapshot links to the same inode. No recursive
directory deletion is used. A final `completed` journal event, not submission
or SLURM completion alone, establishes success.

Snapshot `RETIRED.json` markers disable historical snapshot validation and
publication retries; existing canonical audit readers continue to use retained
JSON evidence. Future repairs must prepare new inputs rather than reuse retired
campaigns. Interrupted execution requires journal review and explicit recovery,
not blind resubmission. Deleted numerical originals cannot be restored by Git;
recreating their values would require regeneration from source data.

Execution job **5188493** was submitted after the consumer review and tests
(707 passed, 4 skipped). Its durable journal will be
`forcing/status/cleanup/repair-originals-deletion-5188493.jsonl`; its log is
`forcing/logs/repair-cleanup-execute-5188493.out`. Submission does not establish
that any deletion has occurred: preflight must pass first.
