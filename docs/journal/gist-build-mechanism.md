# GiST build mechanism at 1,975 molecules

These are client-observed durations of the `CREATE INDEX` statement on the
local PostgreSQL 15.20 / RDKit 4.3.0 Compose database. The test used a
temporary `molecules_mol_gist_build_test` index on the existing `mol` column,
dropped it between runs, and preserved the production index. Each memory/mode
combination was run five times. Concurrent progress was sampled from a second
database session every 2 ms.

| Method | `maintenance_work_mem` | Run durations (ms) | Median (ms) | IQR (ms) |
|---|---:|---|---:|---:|
| Plain | 64 MB | 3041.033, 2631.140, 2461.639, 4508.101, 4762.155 | 3041.033 | 1876.961 |
| Concurrent | 64 MB | 3953.868, 4740.173, 5064.292, 2911.227, 3168.226 | 3953.868 | 1571.947 |
| Plain | 1 GB | 3034.922, 2380.459, 2116.193, 2379.733, 2816.980 | 2380.459 | 437.247 |
| Concurrent | 1 GB | 3132.266, 3180.487, 3449.275, 3366.200, 3178.875 | 3180.487 | 187.325 |

The test took seconds, not tens of milliseconds, on this host. Run-to-run
spread is substantial. The 1 GB medians were lower, but the small sample and
overlapping ranges do not establish that more `maintenance_work_mem` speeds up
this build. At 1,975 molecules there is no reliable memory-setting effect to
claim; useful index-build scaling measurements belong with the 10k–10M-row
Week 3 experiment.

Observed concurrent phases across samples included `initializing`,
`building index`, `index validation: scanning table`, and `waiting for old
snapshots`. Not every phase appeared in every sample because progress
transitions are very short on this table. Plain builds expose no
`pg_stat_progress_create_index` row to another session.

The mechanism is the important difference: plain `CREATE INDEX` blocks
writes on the indexed table during the build. `CREATE INDEX CONCURRENTLY`
scans the table twice and may wait for old transactions/snapshots, trading a
longer build for allowing concurrent writes. This tiny-table result illustrates
the lifecycle; it is not a production performance comparison.
