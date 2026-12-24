# PostgreSQL + RDKit search benchmarks

This project measures molecular substructure and fingerprint-similarity search
with PostgreSQL 15 and the RDKit cartridge, using a pinned 2,039-row BBBP
artifact (1,975 distinct molecules).

## Headline findings

The full paired substructure run (run 46, `day3_paired`) interleaved sequential
and GiST-enabled plans, with randomized variant order. It used the default
30-second-per-query adaptive budget and recorded 1,380 successful observations
with no timed-out observations.

| Query | Pattern | Matches | Paired iterations | Median seq / GiST | GiST candidates | Removed by recheck |
|---|---|---:|---:|---:|---:|---:|
| Q1 | `[B]` | 1 | 78 | 56.22x | 31 | 30 |
| Q2 | `S(=O)(=O)N` | 57 | 100 | 27.25x | 84 | 27 |
| Q3 | `c1ccccc1` | 1,367 | 56 | 1.01x | 1,810 | 443 |
| Q4 | `C(=O)[OH]` | 201 | 56 | 1.38x | 1,285 | 1,084 |
| Q5 | `[#6]` | 1,974 | 100 | 0.92x | 1,974 | 0 |
| Q6 | `[Se]` | 0 | 100 | 1.22x | 1,400 | 1,400 |
| Q7 | `[Se]C` | 0 | 100 | 1.18x | 1,400 | 1,400 |
| Q8 | `C[Se]C` | 0 | 100 | 1.20x | 1,400 | 1,400 |

Ratios are medians of per-iteration `seq_ms / gist_ms`; above 1 means the
sequential plan was slower. On this dataset, GiST substantially helped the
rare Q1/Q2 patterns, was near-neutral or slower for common Q3/Q5, and showed a
smaller measured improvement for Q4. The Q6–Q8 experiment did not reduce the
false-candidate count: each zero-match selenium pattern still produced 1,400
candidates, all removed by heap recheck—about 71% of the table.

The GiST `mol` plans estimate 2 rows for every SMARTS. Q3 actually matches
1,367, illustrating the planner's selectivity error. These are measurements
from one machine and a small dataset, not large-scale performance promises.
Repeated baseline p50s differed by 29–216% for Q1–Q5; interleaved pairing
reduces separate-run timing confounds but cannot eliminate system noise.
A findings-led narrative draft is in [docs/blog-post.md](docs/blog-post.md).

### Planner selectivity and function cost

For Q1–Q8, PostgreSQL estimated 2 rows for every `mol @> qmol` predicate
(`contsel`), regardless of the actual result:

| Query | Estimated | Actual | Actual / estimated |
|---|---:|---:|---:|
| Q1 | 2 | 1 | 0.5x |
| Q2 | 2 | 57 | 28.5x |
| Q3 | 2 | 1,367 | 683.5x |
| Q4 | 2 | 201 | 100.5x |
| Q5 | 2 | 1,974 | 987x |
| Q6–Q8 | 2 each | 0 each | 0x |

This estimate is not fixed by changing function `COST`; `contsel` is a
constant-selectivity estimator. At 1,975 rows the Q3/Q5 plan choice was not
measurable: in run 54, default, forced-bitmap, and forced-sequential execution
medians overlapped within broad IQRs. The practical risk is at larger scale or
in joins, where an underestimate can drive a poor join strategy.

The operator implementation `public.substruct(mol,qmol)` currently has
`COST 1`. A transactional filter-order test on
`mol @> 'c1ccccc1'::qmol AND mol_id < 1000` showed the mechanism: at cost 1,
the structure predicate was evaluated first; at cost 1000, PostgreSQL placed
the cheap `mol_id` filter first. With `track_functions = all`, the function
call count fell from 1,975 to 999 (the number of rows with `mol_id < 1000`),
while both queries returned 612 rows. The test rolled back and left the
installed cost unchanged. An approximate calibration from the observed
~40-microsecond per-call cost versus ~0.05–0.1 microseconds for a simple
operator suggests testing a `COST` in the hundreds to about 1,000; this is a
workload-specific starting range, not a universal setting.

`ALTER OPERATOR ... SET (RESTRICT = ...)` alone does not provide a
chemistry-aware estimator: the built-in `contsel` remains a generic fixed
estimate. A custom selectivity estimator requires extension/C implementation.
For join workloads, a documented workaround is to materialize the molecule
filter as a separate step, or cache pattern-to-matching-ID results, so later
joins consume explicit matches rather than relying on this estimate. This
workaround is documented, not implemented.
The full estimates, plan timings, SQL, and call-count evidence are in the
[planner selectivity journal](docs/journal/planner-selectivity.md).

RDKit's substructure function is parallel-safe, but forced parallel scans did
not help at this table size. Across 30 interleaved iterations, execution
medians increased from 125 to 417 ms for Q3 and from 189 to 526 ms for Q5 as
worker requests rose from 0 to 8 (only 7 workers launched at the highest
setting). The table is about 2 MB and the host has four CPUs; this is a
small-table/oversubscription result, not a conclusion about larger tables.
See the [parallel worker journal](docs/journal/parallel-workers.md).

No single per-row parsing-versus-stored-`mol` timing is reported: the saved
evidence does not preserve enough query/run provenance to reconcile earlier
figures. The paired per-query results above are the supported comparison.
Short validation tables and the historical separate-run measurements are in
the [benchmark journal](docs/journal/benchmark-history.md).

## Quickstart

Requirements: Windows, Docker Desktop with WSL2, Docker Compose v2, PowerShell
7+, Python, and Git. The BBBP CSV is not included because its upstream license
is marked unknown. Download the pinned, checksummed artifact first:

```powershell
.\scripts\Download-BBBP.ps1
```

Start PostgreSQL and load the data:

```powershell
docker compose up --build -d
docker compose exec -T db psql -v ON_ERROR_STOP=1 -U chem -d chemdb -f /sql/01_schema.sql
docker compose exec -T db psql -v ON_ERROR_STOP=1 -U chem -d chemdb -f /sql/02_stage_bbbp.sql
$hash = (Get-FileHash .\data\bbbp.csv -Algorithm SHA256).Hash.ToLowerInvariant()
docker compose exec -T db psql -v ON_ERROR_STOP=1 -v "file_sha256=$hash" -U chem -d chemdb -f /sql/02_load_bbbp.sql
docker compose exec -T db psql -v ON_ERROR_STOP=1 -U chem -d chemdb -f /sql/05_build_mol_gist_index.sql
docker compose exec -T db psql -v ON_ERROR_STOP=1 -U chem -d chemdb -f /sql/03_bench_schema.sql
docker compose exec -T db psql -v ON_ERROR_STOP=1 -U chem -d chemdb -f /sql/04_seed_query_catalog.sql
docker compose exec -T db psql -v ON_ERROR_STOP=1 -U chem -d chemdb -f /sql/06_fingerprint_index.sql
py -m pip install -r requirements.txt
```

Run an interleaved benchmark (defaults: up to 100 timed iterations per query,
about 30 seconds of timed work per query, and a 30-second per-statement
timeout):

```powershell
py .\scripts\run_benchmark.py --variants --label day3_paired
```

The runner checks for 1,975 distinct BBBP molecules before recording a run.
Successful rows in `bench.run_results` include plan estimates, actual matches,
buffer counts, candidates, `rows_removed_by_recheck`, and
`lossy_heap_blocks`. A statement timeout is recorded as `status = 'timeout'`
with `timeout_ms` and `error_message`; `exec_ms` and plan fields remain null,
and timed-out samples are excluded from latency ratios.

For fingerprint similarity, the setup script persists Morgan bit fingerprints
in `molecules.fingerprint` (`bfp`) and creates the `gist_bfp_ops` index. The
runnable aspirin example uses a Tanimoto threshold of 0.3:

```powershell
docker compose exec -T db psql -v ON_ERROR_STOP=1 -U chem -d chemdb -f /sql/queries/similarity_top_10.sql
```

On the 1,975-row table, the example returned ten top-ranked structures. The
separate plan check at `rdkit.tanimoto_threshold = 0.3` used
`molecules_fingerprint_gist` via a Bitmap Index Scan, returned 28 candidates,
and removed none by recheck. That check disables sequential scans to verify
index eligibility; it is not evidence that the planner should prefer the index
for every table size or threshold. The fingerprint index occupied 272 kB in
this run. See [`sql/07_explain_fingerprint_similarity.sql`](sql/07_explain_fingerprint_similarity.sql)
for the reproducible plan check.

`scripts\Verify-Rebuild.ps1` performs a destructive clean rebuild: it removes
the Compose named volumes, loads BBBP, creates the benchmark catalog and both
GiST indexes, executes a one-iteration paired benchmark smoke test, and
compares `pg_dump --schema-only` output from the rebuilt and previously
running databases. Run it only when discarding the current database volume is
acceptable; `-WhatIf` previews the action.

## Caveats and next step

- The paired measurements cover 1,975 distinct structures on one machine.
  Prior repeat baselines differed by 29–216% for Q1–Q5; pairing is the
  mitigation, not a guarantee of low variance.
- A zero-match substructure query can still return many GiST signature
  candidates that the heap must recheck.
- The similarity plan demonstrates an available indexed path, not a
  large-scale speedup. The current example uses Morgan bit fingerprints and
  an explicit threshold; its index and threshold behavior should be measured
  again on larger data.
- On the 1,975-row table, five-run GiST build tests showed extra concurrent
  build phases and longer median client time than plain builds; timings were
  noisy and `maintenance_work_mem` had no conclusive effect. See the [build
  mechanism journal](docs/journal/gist-build-mechanism.md); scale measurements
  are deferred to Week 3.
- The pinned BBBP artifact has 2,039 source rows, not the 2,053 compounds
  reported in the original MoleculeNet paper. See [Wu et al. (2018)](https://pmc.ncbi.nlm.nih.gov/articles/PMC5868307/).
- **Week 3:** evaluate a 10-million-row workload and report throughput,
  storage, planner estimates, and paired timings.

## PubChem batch loader

The PubChem loader stores its tables in the `pubchem_loader` schema so it does
not conflict with the existing `public.molecules` table. Initialize the
restartable batch tables, then run a 100k-row worker trial:

```powershell
docker compose exec -T db psql -v ON_ERROR_STOP=1 -U chem -d chemdb -f /sql/08_pubchem_loader.sql
python scripts\load_pubchem.py --source pubchem_100k_w1 --max-rows 100000 --batch-size 25000 --workers 1
```

For worker scaling, use a unique `--source` value for each trial and vary
`--workers` from 1 to 4. The loader reports COPY and parse/insert time per batch,
their totals, wall-clock elapsed time, and verifies that loaded molecules plus
rejects equal the selected input prefix. A full load defaults to the complete
`data/pubchem_10.2M.smi.gz` file. To resume after a database restart, rerun the
same command with the same source, input prefix, and batch size; committed
batches are skipped and an interrupted batch rolls back.

### Full PubChem load and recovery record

The full load used two workers, 100,000 input rows per batch, and source
`pubchem_cid_smiles_10.2m`. The loader invocation was:

```powershell
python scripts\load_pubchem.py --source pubchem_cid_smiles_10.2m --batch-size 100000 --workers 2
```

During the deliberate kill test, `docker kill chem-pg` stopped the container
while batches were being processed. After the container was restarted, the
ledger showed 2 batches done and 100 pending. Rerunning the same loader
invocation resumed from the pending batches; committed batches were not
reloaded.

Docker Desktop then stopped unexpectedly during the resumed load. Its logs
reported `service command failed: daemon.json is invalid: : signal: bus error
(core dumped)`; the WSL bootstrap later exited with status 135 (SIGBUS), followed
by a failed VHDX detach. The host `~/.docker/daemon.json` parsed as valid, and
the container reported `OOMKilled=false`. After Docker Desktop was restored,
the same loader invocation was run again; the final resume processed batches
64–102 and completed the source.

Final reconciliation was 10,199,166 molecules plus 834 rejects, totaling
10,200,000 input records, with all 102 batches done. First committed batch to
final committed batch spanned 7,239.072 seconds (2 h 00 m 39 s), including the
interruptions and restarts. The exact initial CLI start and final CLI end times
were not retained, so this is not a precise end-to-end CLI duration. The
underlying Docker Desktop/WSL failure trigger remains unknown. The load did not
perform canonical-SMILES or InChIKey deduplication.

For the 10-million-input-record scale rung, use the first 100 batches of
`pubchem_cid_smiles_10.2m`; the full source has 102 batches. The 10M rung
contains 9,999,168 parsed molecules and 832 rejects. If building a scale-rung
index later, constrain it to that source and those first 100 batches:

```sql
CREATE INDEX molecules_10m_mol_gist
ON pubchem_loader.molecules USING gist (mol)
WHERE source = 'pubchem_cid_smiles_10.2m' AND batch_no <= 100;
```

This is the intended target definition, not an instruction that the index has
already been built. Canonical-SMILES and InChIKey deduplication are separate
work and have not been performed.

## PubChem scale benchmark status (2026-12-23)

The 10.2M scale rung represents 10,200,000 loader input records. It contains
10,199,166 parsed molecules in `pubchem_scale.molecules_10_2m`, plus 834
rejects in the full loader source. The exact small-rung counts are 10,000,
100,000, and 1,000,000 rows; join checks confirmed that these rungs are nested
prefixes of the full table.

The existing full-rung molecule GiST index is 4,104 MB and completed in
2:48:55.322. The existing fingerprint GiST index is 1,256 MB and completed in
20:39.806. Both indexes were rechecked as valid and ready. Historical build
times for the smaller rungs are not available and are not inferred here.

The 10k, 100k, and 1m query panels each retain 140 rows (14 queries x
baseline/indexed variants x five repetitions). The 10.2M panel does not yet
have five retained repetitions. The partial Q1 result is censored, not a
timing panel: baseline took 779.599714 seconds and indexed took 2451.296256
seconds, each as one execution for n=1. The next substructure execution ran
past 44 minutes before the runner was stopped. No `EXPLAIN` plan was retained
for a defensible indexed-slower explanation. Both Docker Desktop/API 500 and
SIGBUS/WSL interruptions remain unresolved; Docker and PostgreSQL recovered,
but no claim is made that the root host failure is fixed.

Storage measurements were taken with `pg_relation_size` and
`pg_total_relation_size`. The scale rungs were CTAS-created only from
`pubchem_cid_smiles_10.2m`; zero worker-trial molecules and zero trial batches
remain in `pubchem_loader`, so their rows are not included in the 10.2M
CTAS-derived rungs. The scale rungs have no primary-key or `(source,
source_id)` index; source and source_id exist only in the loader table.

| Rung | Molecules | Heap B | Heap B/molecule | Total B | Total B/molecule | Mol GiST B | Fingerprint GiST B | TOAST B |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 10k | 10,000 | 4,210,688 | 421.07 | 10,117,120 | 1,011.71 | 4,415,488 | 1,449,984 | 0 |
| 100k | 100,000 | 40,927,232 | 409.27 | 99,459,072 | 994.59 | 44,244,992 | 14,221,312 | 8,192 |
| 1m | 1,000,000 | 459,816,960 | 459.82 | 1,023,590,400 | 1,023.59 | 431,210,496 | 132,390,912 | 8,192 |
| 10.2m | 10,199,166 | 5,361,278,976 (4.99 GiB) | 525.66 | 10,982,703,104 | 1,076.84 | 4,303,183,872 | 1,316,667,392 | 49,152 |

The benchmark runner uses `EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON)`, randomized
baseline/indexed variant order, and JSON plan retention in
`pubchem_scale.query_plans`. It does not rebuild either full-rung index.
This is a documented timing blocker for issue #23, not a successful 10.2M
benchmark result.

## License and data

The repository's code and documentation are licensed under the [MIT License](LICENSE).
That license does not apply to the BBBP CSV: the upstream artifact's license
is unknown, so the file is downloaded locally and excluded from Git. Consult
the upstream dataset and paper for source-specific citation and reuse terms.

## ChEMBL assay metadata (2026-12-24)

ChEMBL 37 release 37's 1.9-GiB PostgreSQL archive was downloaded to
`E:\chembl\chembl_37_postgresql.tar.gz`, SHA-256
`d5fb08a6c9bf6cf7319dbdf74bdb5a7d4ce767aace670250ba1435cab4d58c58`,
and matches the upstream checksum. `pg_restore -l` reported 1,008 archive
entries. The selected tables were restored into a separate
`chembl_37_assays` database.

Restored rows:

| Table | Rows |
|---|---:|
| `molecule_dictionary` | 2,921,148 |
| `compound_structures` | 2,897,819 |
| `activities` | 24,527,044 |
| `assays` | 1,970,438 |
| `docs` | 101,100 |
| `target_dictionary` | 18,552 |

The molecule-to-assay join was bounded to one molecule and 100 output rows:

```sql
SELECT m.chembl_id, m.pref_name, a.assay_id, x.chembl_id,
       a.standard_type, a.standard_value, a.standard_units
FROM molecule_dictionary m
JOIN activities a ON a.molregno = m.molregno
JOIN assays x ON x.assay_id = a.assay_id
WHERE m.chembl_id = 'CHEMBL25'
LIMIT 100;
```

PostgreSQL 15.20 returned 100 actual rows. The `EXPLAIN (ANALYZE, BUFFERS,
FORMAT JSON)` plan was retained in `assay_join_plans` and recorded
186,992.127 ms execution time. The plan root was `Limit`; it reported 622,399
shared-read blocks and 182 shared-hit blocks.
