# Forced sequential scans with parallel workers

The test ran Q3 (`c1ccccc1`, 1,367 matches) and Q5 (`[#6]`, 1,974 matches)
against the 1,975-row table. RDKit's `substruct` overloads report
`proparallel = 's'` (parallel safe). The Docker/WSL2 environment reports four
CPUs. The table is about 237 pages / 2 MB, below PostgreSQL's default 8 MB
parallel-scan threshold.

The harness interleaved randomized variants at requested worker counts 0, 2,
4, and 8. Each query/variant had three warmups and 30 timed `EXPLAIN ANALYZE`
observations. Index and bitmap scans were disabled; `parallel_workers` on the
table was set for each variant, and the session set `min_parallel_table_scan_size`,
`parallel_setup_cost`, and `parallel_tuple_cost` to zero. The table option was
reset after each sample. The run is `day3_parallel_workers`, run ID 2.

| Query | Requested | Plan | Workers launched | Planning p50 (ms) | Planning IQR (ms) | Execution p50 (ms) | Execution IQR (ms) | Matches |
|---|---:|---|---:|---:|---:|---:|---:|---:|
| Q3 | 0 | Seq Scan | 0 | 0.1435 | 0.0425 | 125.106 | 45.514 | 1,367 |
| Q3 | 2 | Gather -> Parallel Seq Scan | 2 | 0.1460 | 0.0318 | 189.845 | 61.410 | 1,367 |
| Q3 | 4 | Gather -> Parallel Seq Scan | 4 | 0.1525 | 0.0400 | 268.039 | 73.819 | 1,367 |
| Q3 | 8 | Gather -> Parallel Seq Scan | 7 | 0.1485 | 0.0423 | 417.446 | 97.992 | 1,367 |
| Q5 | 0 | Seq Scan | 0 | 0.1540 | 0.0650 | 188.516 | 164.763 | 1,974 |
| Q5 | 2 | Gather -> Parallel Seq Scan | 2 | 0.1630 | 0.0463 | 254.546 | 88.768 | 1,974 |
| Q5 | 4 | Gather -> Parallel Seq Scan | 4 | 0.1520 | 0.0415 | 329.083 | 169.033 | 1,974 |
| Q5 | 8 | Gather -> Parallel Seq Scan | 7 | 0.1555 | 0.0498 | 525.541 | 175.954 | 1,974 |

Each variant completed all 30 iterations without a timeout. The requested 8
workers consistently launched 7, not 8. On this small table, forced
parallelism was slower at every tested worker count; the zero-worker
sequential scan had the lowest execution median for both queries. Gather
startup/coordination and CPU contention outweigh parallel work saved here.
These results do not establish how parallel scans behave at larger table
sizes. The eight-worker setting also exceeds the four CPUs available to this
Docker/WSL2 environment, so that row measures oversubscription as well as
parallel overhead.

Reproduce with:

```powershell
py .\scripts\run_benchmark.py --parallel-workers 0 2 4 8 --queries Q3 Q5 --label day3_parallel_workers --target-query-seconds 30 --max-iterations 50
```
