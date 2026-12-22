# Week 3 benchmark predictions

**Pre-registered:** 2026-12-19, before the Week 3 scale benchmark.

These are wall-clock estimates for a plain `CREATE INDEX` on the `mol` GiST
after data is loaded, on the current local Docker/WSL2 setup. The reference is
the journal's 1,975-molecule test (2.38 s median, 1 GB
`maintenance_work_mem`). Scale estimates assume 10 million distinct molecules,
similar molecule complexity and index settings, and enough memory/disk to avoid
unplanned swapping. They are hypotheses, not performance claims.

## Predictions

1. **Mol GiST build time:** 100k: **2 minutes**; 1M: **25 minutes**; 10M:
   **5 hours**. I expect roughly `N log N` growth rather than a perfectly
   linear curve: tenfold increases should cost somewhat more than tenfold as
   the index grows and I/O becomes more important. I expect the largest step
   to be especially noisy because cache state and temporary/WAL I/O matter.
   **What would change my mind:** repeatable tenfold steps near 10x would make
   me call it effectively linear over this range; substantially larger ratios
   or a clear I/O wait plateau would make me reject the simple `N log N`
   expectation.

2. **Mol GiST size at 10M:** **about 4.3 GB** (plausible range **3–7 GB**),
   scaling the observed 840 kB at 1,975 molecules approximately by entry
   count. This assumes similar page occupancy and molecule mix.
   **What would change my mind:** a measured size outside that range, or
   evidence that average molecule complexity / GiST page occupancy changes
   materially with the generated data.

3. **Fingerprint GiST size at 10M:** **about 1.4 GB** (plausible range
   **1–3 GB**), scaling the observed 272 kB at 1,975 molecules by entry count.
   **What would change my mind:** a measured size outside that range, or
   evidence that fingerprint distribution and resulting page splits/occupancy
   differ substantially at scale.

**Least confident:** the 10M mol GiST build-time estimate. Extrapolating from a
small test to millions of molecules compounds uncertainty in index-build
behavior, CPU cost per molecule, memory pressure, and storage throughput.

## Dated addendum (2026-12-21)

The running PostgreSQL container reported these actual settings:

| Setting | Value |
|---|---:|
| `shared_buffers` | 163848 kB |
| `effective_cache_size` | 5242888 kB |
| `maintenance_work_mem` | 65536 kB |
| `max_wal_size` | 1024 MB |
| `/dev/shm` | 1.0G total (1.1M used when measured) |

`PGDATA` is on an HDD (storage detail provided for this addendum). The settings
and storage context differ from the original prediction's 1 GB
`maintenance_work_mem` reference and assumption of enough memory/disk to avoid
unplanned swapping.

**Updated 10M mol GiST build-time planning range: 5–24 hours.** This is a
provisional recommendation, not a measured result or a confidence interval.
The lower end retains the original 5-hour point estimate; the upper end allows
for greater I/O and memory-pressure costs with `PGDATA` on HDD and
`maintenance_work_mem` at 64 MB. No 10M build or HDD throughput measurement is
available, so the build could take longer.

## Corrective dated addendum (2026-12-22; supersedes the HDD storage note)

The current container reports `PGDATA` at `/var/lib/postgresql/data` in the
`cheminformatics_pgdata` Docker volume, on SSD-backed storage. This supersedes
the earlier HDD note. The host C: drive was also checked and is a physical
SSD. The current PostgreSQL settings measured in the running container are:

| Setting | Value |
|---|---:|
| `shared_buffers` | 128 MB |
| `effective_cache_size` | 4 GB |
| `maintenance_work_mem` | 64 MB |
| `max_wal_size` | 1 GB |
| `/dev/shm` | 1.0 GB total |

For the full PubChem scale rung (10.2M input records, 10,199,166 successfully
parsed molecules), my provisional planning range for the **mol GiST index
build** remains **5–24 hours**. This is a recommendation for scheduling, not
a measured duration or confidence interval. The SSD removes the earlier HDD
assumption, but there is still no multi-million-row index-build measurement
to narrow the range, and the measured `maintenance_work_mem` is only 64 MB.
The actual build may fall outside this range. No 10.2M GiST build had started
when this addendum was recorded.
