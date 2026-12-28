# Benchmark journal

This file holds the day-by-day measurements and short validation runs that are
too provisional for the project README. Short runs are checks of the harness,
not performance evidence.

## Pre-index baseline

Run 37 passed the 1,975-molecule assertion. All six plans were `Seq Scan`, had
no `Gather`, estimated 2 rows, and recorded 0 shared reads. Actual matches were
Q1=1, Q2=57, Q3=1,367, Q4=201, Q5=1,974, and Q6=0. The molecule without
carbon is `mol_id=1709`, canonical SMILES `[N-]=[N+]=O` (nitrous oxide); its
BBBP record is row 2033 with label 1.

The repeat baseline p50s differed substantially between runs 36 and 37
(29–216% for Q1–Q5), despite 0 shared reads. This is measured run-to-run
variation on one small dataset and machine, not a general timing-noise bound.

## Day 2: substructure GiST

The index was created after loading BBBP using
`CREATE INDEX CONCURRENTLY molecules_mol_gist ON molecules USING gist (mol);`.
On PostgreSQL 15.20 with RDKit extension 4.3.0 / `rdkit_version()` 0.73.0,
building it took 7.156 seconds wall-clock from PowerShell (including
`docker compose exec` startup) and occupied 860,160 bytes (840 kB). The table
had 1,975 distinct BBBP molecules.

The plans were all `Bitmap Index Scan` → `Bitmap Heap Scan`, with a `Recheck
Cond`; the planner estimated 2 rows for every SMARTS. The recorded candidate
counts below came from a plan inspection, not from the original benchmark
harness.

| Query | Plan rows | Bitmap index candidates | Actual rows | Rows removed by recheck |
|---|---:|---:|---:|---:|
| Q1 | 2 | 31 | 1 | 30 |
| Q2 | 2 | 84 | 57 | 27 |
| Q3 | 2 | 1,810 | 1,367 | 443 |
| Q4 | 2 | 1,285 | 201 | 1,084 |
| Q5 | 2 | 1,974 | 1,974 | 0 |
| Q6 | 2 | 1,400 | 0 | 1,400 |

Q5's 1,974 actual matches are 987x its estimate (1,974 / 2). For Q6, the
index returned 1,400 candidates, all removed by the heap recheck; 1,400 is
about 71% of the 1,975-row table. Thus this zero-match SMARTS was not a
no-recheck best case for this GiST signature index.

### Separate-run comparison (runs 38 and 39; historical)

These were separate invocations, so the ratio of p50s is not an interleaved
paired measurement. The Q5 buffer claim from the original README is omitted:
the old measurements were affected by a double-counting bug and should not be
used to claim higher shared-buffer usage.

| Query | Run 38 baseline p50 (ms) | Run 39 GiST p50 (ms) | Ratio of p50s (not paired) | Matches |
|---|---:|---:|---:|---:|
| Q1 | 68.3465 | 2.4695 | 27.68x | 1 |
| Q2 | 70.8260 | 2.9510 | 24.00x | 57 |
| Q3 | 77.1645 | 70.0805 | 1.10x | 1,367 |
| Q4 | 76.7535 | 51.6275 | 1.49x | 201 |
| Q5 | 69.8945 | 63.2225 | 1.11x | 1,974 |
| Q6 | 67.3545 | 53.0105 | 1.27x | 0 |

### Interleaving validation (runs 40 and 41; not performance runs)

Run 40 validated interleaved ordering with a short adaptive budget. Run 41
smoke-tested the final version (one paired iteration per query). Both passed
the 1,975-row assertion. Their tiny sample sizes are not estimates of stable
performance; run 41 has only one pair for each query.

| Query | Run 40 paired iterations | Run 40 median seq / gist ratio |
|---|---:|---:|
| Q1 | 10 | 37.17x |
| Q2 | 10 | 16.88x |
| Q3 | 7 | 1.19x |
| Q4 | 6 | 1.22x |
| Q5 | 2 | 0.56x |
| Q6 | 4 | 0.87x |

| Query | Run 41 median seq / gist ratio (one pair) |
|---|---:|
| Q1 | 22.83x |
| Q2 | 19.13x |
| Q3 | 0.84x |
| Q4 | 2.78x |
| Q5 | 0.66x |
| Q6 | 1.24x |

The runner computes the median of per-iteration `seq / gist` execution-time
ratios. Values above 1 mean the sequential scan took longer.

## Day 3

Day 3 adds Q7/Q8 to test selenium-carbon patterns against Q6's signature
collisions, stores per-row Morgan bit fingerprints with a GiST index, and
extends the benchmark records with timeout outcomes and bitmap recheck metrics.

The benchmark harness was exercised with a 1 ms statement timeout (run 45):
all 16 timed variant executions were retained as timeout rows, and the script
completed. This is a behavior check only, not a timing result.
Run 47 exercised the one-pair rebuild smoke command after the schema changes;
its single-pair timings are validation output, not performance evidence.

### Full paired run 46 (`day3_paired`)

This run used the default 30-second/query adaptive budget, up to 100 iterations,
and 30-second statement timeouts. It completed with 1,380 successful
observations and no timed-out observations. Candidate/recheck/lossy values
below are from the extended harness and its saved benchmark rows.

| Query | Matches | Paired iterations | Median seq / gist | GiST candidates | Removed by recheck | Lossy heap blocks |
|---|---:|---:|---:|---:|---:|---:|
| Q1 `[B]` | 1 | 78 | 56.22x | 31 | 30 | 0 |
| Q2 sulfonamide | 57 | 100 | 27.25x | 84 | 27 | 0 |
| Q3 benzene | 1,367 | 56 | 1.01x | 1,810 | 443 | 0 |
| Q4 carboxylic acid | 201 | 56 | 1.38x | 1,285 | 1,084 | 0 |
| Q5 carbon | 1,974 | 100 | 0.92x | 1,974 | 0 | 0 |
| Q6 `[Se]` | 0 | 100 | 1.22x | 1,400 | 1,400 | 0 |
| Q7 `[Se]C` | 0 | 100 | 1.18x | 1,400 | 1,400 | 0 |
| Q8 `C[Se]C` | 0 | 100 | 1.20x | 1,400 | 1,400 | 0 |

Appending carbon constraints in Q7/Q8 did not reduce the signature candidates
for this dataset/index; all three zero-match selenium queries had the same
1,400 candidates and recheck removals.

The persistent Morgan bit fingerprints populated all 1,975 molecules and
produced 1,951 distinct fingerprints. The GiST fingerprint index occupied
272 kB. The aspirin example at threshold 0.3 returned ten results. With
sequential scans disabled to check index eligibility, `EXPLAIN (ANALYZE,
BUFFERS)` used `molecules_fingerprint_gist` via a Bitmap Index Scan, returned
28 candidates, and removed zero by recheck. This verifies an available index
path, not a measured large-scale speedup.

The former README per-row timings (~0.06 and ~0.036 ms/row) do not have enough
preserved query/run provenance to reconcile. They have been removed from the
headline claims rather than implying they measure the same query.

## PostgreSQL runtime memory snapshot (2026-12-21)

Measured inside the running `chem-pg` container:

| Setting | Value |
|---|---:|
| `shared_buffers` | 163848 kB |
| `effective_cache_size` | 5242888 kB |
| `maintenance_work_mem` | 65536 kB |
| `max_wal_size` | 1024 MB |
| `/dev/shm` (`df -h`) | 1.0G size, 1.1M used, 1023M available (1% used) |

The container's configured shared-memory allocation was 1 GiB. Compose already
sets `shm_size: 1g`.

## PubChem loader 100k worker trial (2026-12-22)

The first 100,000 records of the PubChem prefix were loaded into independent
sources for each worker count, using four 25,000-row transactions per run.
Every run reconciled to 99,980 molecules plus 20 parse rejects. COPY and
parse/insert values are sums of the per-batch timings; elapsed time is wall
clock for the full command, including input scan and reconciliation.

| Workers | COPY total (s) | Parse/insert total (s) | Elapsed (s) |
|---:|---:|---:|---:|
| 1 | 0.556 | 38.377 | 40.516 |
| 2 | 0.527 | 52.811 | 27.803 |
| 3 | 0.694 | 62.529 | 35.032 |
| 4 | 0.876 | 151.841 | 40.503 |

Two workers had the shortest elapsed time in this single small trial; the
result is preliminary and does not establish a general optimum.

### Controlled repeats (2026-12-22; supersedes the single-run comparison)

To improve the comparison, each worker count was run three times, in
interleaved order. Each run loaded the same 100,000-row PubChem prefix as 20
transactions of 5,000 rows, truncating all trial tables before every run. The
runs used a separate `pubchem_loader_trials` database; every one reconciled to
99,980 molecules plus 20 rejects. COPY and parse/insert are sums across all
batches, while elapsed is command wall time. The table reports median and
observed range across the three repetitions; these are small-run results, not
large-scale throughput estimates.

| Workers | COPY median (range), s | Parse/insert median (range), s | Elapsed median (range), s |
|---:|---:|---:|---:|
| 1 | 1.559 (1.485–2.017) | 55.717 (38.476–79.899) | 60.518 (42.204–84.124) |
| 2 | 1.425 (1.360–1.503) | 60.804 (59.874–76.465) | 33.180 (32.696–41.764) |
| 3 | 1.755 (1.445–3.763) | 84.671 (77.556–142.474) | 34.610 (31.291–55.625) |
| 4 | 2.838 (1.839–4.288) | 129.606 (111.473–162.690) | 38.626 (30.609–46.104) |

Two to four workers had overlapping elapsed-time ranges. Parse/insert sums
increased markedly at three and four workers, consistent with contention, but
this limited and variable trial cannot identify a reliable optimum. The prior
single-run result is retained above as history only, not as the worker
recommendation.

## PubChem 10.2M loader and kill-recovery result (2026-12-22)

The full 10,200,000-record PubChem prefix was loaded as 102 batches of 100,000
rows each with two workers. `docker kill chem-pg` was issued during batch
processing. After restarting the container, the ledger showed 2 batches done
and 100 pending; rerunning the same source and batch size resumed without
reloading committed batches. Docker Desktop later stopped unexpectedly during
that resumed run; after Docker was restored, the loader was rerun and completed.

Final reconciliation: **10,199,166 molecule rows + 834 rejects = 10,200,000
input rows**. The batch ledger contains 102 done batches totaling 10,200,000
rows and no pending batches. COPY time summed across batches was 26.151 seconds;
parse/insert time summed across batches was 4,699.774 seconds. Those stage
totals cover batches 64–102 processed by the final resume command, not the
entire ingestion. That command took 3,045.326 seconds wall-clock, including the
input scan and final reconciliation; this excludes the earlier partial attempt
and Docker restart time.

This loader does not perform canonical-SMILES or InChIKey deduplication.

### Load duration, crash evidence, and scale-rung scope

The measured first-batch-commit to final-batch-commit span was **7,239.072
seconds (2 h 00 m 39 s)**, including the interruptions and restarts. Exact
initial CLI start and final CLI end timestamps were not retained, so this is a
commit-span measure, not a fully instrumented end-to-end CLI duration. Do not
derive a whole-load rows-per-second figure from it or from the final resume
command's 3,045.326 seconds: that command processed only batches 64–102.

The loader has 102 batches for 10.2M input records. The 10M-input rung is
batches 1–100: **9,999,168 molecules + 832 rejects = 10,000,000 inputs**.
Batches 101–102 add 200,000 inputs: 199,998 molecules and 2 rejects. A
10M-rung index must be restricted to source
`pubchem_cid_smiles_10.2m` and `batch_no <= 100`; an unfiltered index would
include the additional 200k source rows.

Worker-trial data were kept out of the main load database and the eight
original trial sources were removed there before the scale audit. The
controlled repeats used a separate temporary database and were verified at
100,000 rows per run. That temporary database was dropped after recording the
results; a post-drop database listing returned no matching database, and the
main loader still contains only the full PubChem source.

Docker Desktop logs around the unexpected interruption reported
`service command failed: daemon.json is invalid: : signal: bus error (core dumped)`.
The WSL bootstrap later exited with status 135 (SIGBUS), followed by a failed
VHDX detach. The host `~/.docker/daemon.json` parsed as valid; the container
reported `OOMKilled=false`; no PostgreSQL OOM log or relevant Windows
system/application event was found. The proximate failure is in the
Docker Desktop/WSL service path. Subsequent evidence showed serious USB/storage
errors on external drive E:, including corruption affecting the downloaded
ChEMBL archive workflow. E: is therefore the strongest candidate trigger/source
of the storage instability that preceded the Docker failure.

The exact low-level code path and root cause are not proven, so this is not
evidence that memory exhaustion or a PostgreSQL OOM was responsible and it
does not claim every SIGBUS detail is explained. With the storage evidence
identified and Docker/PostgreSQL restored and usable, the operational crash
issue is resolved. No large GiST build was started during the reported
interruption.

## PubChem 10.2M scale benchmark audit (2026-12-23)

The 10.2M rung means 10,200,000 input records in the loader source, but the
scale table contains 10,199,166 parsed molecules. The exact scale-table counts
were 10,000, 100,000, 1,000,000, and 10,199,166 rows. Join checks confirmed
the 10k, 100k, and 1m rungs are nested prefixes of the 10.2M table.

Both existing full-rung GiST indexes were rechecked and were valid and ready:

| Index | Size | Wall-clock build time |
|---|---:|---:|
| `molecules_10_2m_mol_gist` | 4,104 MB | 2:48:55.322 |
| `molecules_10_2m_fingerprint_gist` | 1,256 MB | 20:39.806 |

The full-rung molecule and fingerprint indexes were built sequentially with
PostgreSQL `\timing` enabled. Small-rung index build times are not recorded
historically and are therefore not claimed here.

The benchmark query method was the runner
`scripts\benchmark_pubchem_scale.py`, using 14 Week 1-2 catalog queries:
eight substructure and six similarity queries. It ran randomized
`baseline`/`indexed` variant order for five repetitions and stored
`EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON)` plans in
`pubchem_scale.query_plans`. Baseline runs disabled index scans and bitmap
scans; indexed runs enabled both. The existing small-rung panels each contain
140 rows: 14 queries x 2 variants x 5 repetitions.

Docker Desktop and `chem-pg` were rechecked as running, C: had more than 15 GiB
free, and both full-rung indexes remained valid and ready. The container
restarted while the laptop was off, so PostgreSQL statistics were rebuilt;
`ANALYZE pubchem_scale.molecules_10_2m` completed with
10,183,114 estimated live tuples and `last_analyze =
2026-12-23 18:06:42.134714+00`. The earlier 12:26:56.500091+00 analysis
recorded 10,192,975 estimated live tuples before that restart. These are planner
estimates, not exact counts.

The settings that applied to the actual 10.2M index builds were
`shared_buffers=128MB`, `effective_cache_size=4GB`,
`maintenance_work_mem=64MB`, WSL memory `5GB`, and WSL swap `2GB`.
The earlier runtime snapshot of `163848 kB` shared buffers and
`5242888 kB` effective cache size was measured before the current build
settings and is not described as the build-run setting.

The five-run 10.2M panel was not retained. A first attempt produced no complete
panel and was stopped when the laptop needed to shut down. A later attempt
reached Q1 baseline and indexed executions, but the next substructure execution
was still active after approximately 44 minutes. The runner was stopped,
PostgreSQL session 151 was cancelled, and no database activity remained.

Labelled only as one query, one run, n=1, the recorded Q1 baseline was
779,599.714 ms and the indexed variant was 2,451,296.256 ms. These are
censored observations, not a retained benchmark timing pair or a complete
panel. The `EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON)` plans were not retained,
so the indexed execution's slower result is not explained here. The 4 GB
mol GiST and WSL/effective-cache-memory context are not enough, by themselves, to
attribute it to index size or heap/working-memory behavior.

### Storage audit

Worker-trial molecules and batches were absent from `pubchem_loader`:
zero trial molecules and zero trial batches matched their source pattern.
The 10.2M scale table and all smaller rungs were CTAS-derived from
`pubchem_cid_smiles_10.2m`, not from trial rows. No `VACUUM FULL` rewrite
of the scale rungs was needed to remove trial rows. The scale rungs have no
primary key or `(source, source_id)` unique index.

| Rung | Molecules | Heap bytes | Heap bytes/molecule | Total bytes | Total bytes/molecule | Mol GiST bytes | Fingerprint GiST bytes | TOAST bytes |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 10k | 10,000 | 4,210,688 | 421.07 | 10,117,120 | 1,011.71 | 4,415,488 | 1,449,984 | 0 |
| 100k | 100,000 | 40,927,232 | 409.27 | 99,459,072 | 994.59 | 44,244,992 | 14,221,312 | 8,192 |
| 1m | 1,000,000 | 459,816,960 | 459.82 | 1,023,590,400 | 1,023.59 | 431,210,496 | 132,390,912 | 8,192 |
| 10.2m | 10,199,166 | 5,361,278,976 (4.99 GiB) | 525.66 | 10,982,703,104 | 1,076.84 | 4,303,183,872 | 1,316,667,392 | 49,152 |

Heap and total bytes per molecule rise at the 10.2M rung rather than remaining
flat; this is a storage finding requiring repeat or structural analysis before
attribution.

The original `PREDICTIONS_week3.md` was pre-registered in commit
`021fd9450c16adeed7d12fa71f1871954ef47264` on 2026-12-19. The HDD addendum was
committed as `d5fbadec33b922ee45d37f588de0d5dcf91c7eac` on 2026-12-21. The
corrective SSD addendum was committed as
`77a5d88e6e69cf14930df41a6aaa044099330cea` on 2026-12-22, before the 10.2M
GiST builds. The original mol GiST prediction was about 4.3 GB (3–7 GB
range); the actual 4,303,183,872-byte index is almost exactly 4.303 decimal GB,
and was within the range. The original
fingerprint prediction was about 1.4 GB (1–3 GB range); the actual
1,316,667,392-byte index was within it. The mol build time of 2:48:55.322 was
below the later 5–24-hour planning range. The fingerprint build time was
20:39.806; no pre-registered fingerprint build-time estimate existed.

The Docker Desktop API HTTP 500 and SIGBUS/WSL interruption remain unresolved.
Docker and PostgreSQL subsequently started again, but that recovery is not
claimed to prove the underlying host failure is fixed. The 10.2M panel was
skipped as a blocker rather than rerun because one baseline-plus-indexed query
pair can take at least tens of minutes and may take much longer.

## Open-loop review (2026-12-24)

### S8 top-node buffers

The 1M-rung `S8` plans are saved in `pubchem_scale.query_plans`. The harness
stores the top-plan node in `bench.run_results.shared_hit/shared_read`, so
parent-inclusive top-node values should be compared directly with those fields.
The scale runner does not store planning time as a separate column, but it is
available in each retained JSON plan.

| S8 1M variant | Execution median ms | Execution range ms | Planning median ms | Top shared-hit median | Top shared-read median |
|---|---:|---:|---:|---:|---:|
| Baseline | 939.476 | 823.326–1,391.222 | 5.988 | 9,217 | 47,028 |
| Indexed | 10.194 | 8.266–34.595 | 4.269 | 655 | 13 |

The top `Limit` node already includes child activity for these plans, so child
blocks must not be added to it. Planning time was 5.988 ms for baseline and
4.269 ms for indexed on their medians. These are 1M-rung JSON-plan observations,
not a complete 10.2M S8 panel.

### Prepared fingerprint planning issue

The prepared fingerprint query is a separate planning-time issue:

```sql
PREPARE fp_q(text) AS
SELECT source_id
FROM pubchem_scale.molecules_1m
ORDER BY fingerprint <%> morganbv_fp(mol_from_smiles($1))
LIMIT 10;
```

PostgreSQL 15.20 did not accept the RDKit `cstring` parameter cleanly in this
`PREPARE` form; it reported indeterminate datatype through
`mol_from_smiles`. Direct non-prepared fingerprint queries remain valid. A
follow-up should record `plan_cache_mode` values using
`auto`, `force_generic_plan`, and `force_custom_plan`, and repeat with a known
BFP parameter or precomputed fingerprint without conflating it with the
SMILES/cstring conversion. This remains an open issue, not a measured generic
versus custom plan result.

## Public-post outline: “I predicted my database at 10M molecules. Here's what I got wrong.”

- **Mol GiST prediction:** about 4.3 GB (3–7 GB range). Result: 4,303,183,872
  bytes, almost exactly 4.303 decimal GB (4.01 GiB), within the range.
- **Fingerprint GiST prediction:** about 1.4 GB (1–3 GB range). Result:
  1,316,667,392 bytes (1.23 GiB), within the range.
- **Mol build time:** original 5-hour point estimate; 5–24-hour SSD planning
  range in the dated addendum. Result: 2:48:55.322, below the range.
- **Fingerprint build time:** no pre-registered build-time prediction. Result:
  20:39.806.
- **Storage:** heap and total bytes per molecule rose at 10.2M:
  525.66 heap bytes/molecule and 1,076.84 total bytes/molecule, versus
  421.07 and 1,011.71 at 10k. This may be real scale structure or table/layout
  noise; it needs attribution.
- **Heap:** the 10.2M heap was 5,361,278,976 bytes, or 4.99 GiB.
- **Worker trial:** only 100k rows, with 20 transactions of 5,000 rows for
  each controlled repetition, and three repetitions; a small thin trial, not
  a reliable worker optimum.
- **Trial-row caution:** worker-trial sources were removed and the trial
  database was dropped; the scale rungs came from CTAS of the full PubChem
  source. No trial rows were almost indexed in the final rungs.
- **Docker:** Docker Desktop returned API HTTP 500, later stopped, and SIGBUS/
  WSL evidence showed a service failure. Docker was recovered and the container
  restarted. Serious USB/storage errors on external drive E: are the strongest
  identified trigger; the exact low-level root mechanism remains unproven.
- **Incomplete evidence:** the 10.2M five-run query panel was not retained;
  the next substructure query ran past 44 minutes. Q1 has only censored n=1
  observations, not a five-run result. No 10.2M `EXPLAIN` is available to
  explain why indexed Q1 was slower in that sample.
- **1M build scaling:** 1M build time and setup are not preserved and cannot
  be used to check 10.2M scaling. 1M index sizes are measured, not build times.
- **What remains:** overnight 10.2M benchmark with statement timeout, repeated
  1M build measurements, fuller worker trials, and the generic/custom
  fingerprint plan-cache test.
