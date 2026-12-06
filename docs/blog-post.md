# Where chemical GiST indexes help—and where they don't

![Annotated EXPLAIN ANALYZE plan: PostgreSQL estimated 2 rows, while the query returned 1,367.](./substructure-plan.png)

I benchmarked PostgreSQL/RDKit molecular searches on 1,975 distinct BBBP
molecules. The result was not "an index makes every chemistry query fast."
GiST helped when the query's signature was selective, had little benefit for
common patterns, and could still return a large set of false candidates for a
zero-match query. The planner also estimated two matches for every tested
substructure pattern, whether the actual answer was zero or 1,974.

## Method: interleave the comparison

On this Docker Desktop/WSL2 host, repeated separate baseline runs differed by
29–216% in their medians for Q1–Q5. That variability makes a simple
"before/after" timing easy to misread. The main substructure benchmark
therefore randomized and interleaved sequential and GiST-enabled variants,
then compared per-iteration execution times. The full run used an adaptive
budget of about 30 seconds per query, up to 100 iterations.

Pairing reduces the effect of host drift; it does not make this one-host,
small-dataset experiment noise-free. Full methodology and SQL are in the
[benchmark README](../README.md) and [journal](./journal/benchmark-history.md).

## GiST helps when query bits are rare

The rare boron pattern `[B]` matched one molecule. Its GiST search produced
31 candidates, of which 30 were rejected by heap recheck; the paired median
showed a 56.22x speedup over the sequential scan. The sulfonamide pattern
matched 57 molecules and showed a 27.25x speedup.

Common patterns did not tell the same story. Benzene matched 1,367 molecules
and was near-neutral at 1.01x; carbon matched 1,974 and was slightly slower
with GiST at 0.92x (ratios are sequential time divided by GiST time). The
carboxylic-acid query showed a smaller 1.38x speedup.

The zero-match selenium experiment exposed a different limitation. `[Se]`,
`[Se]C`, and `C[Se]C` each produced 1,400 candidates, all rejected by recheck.
Adding the carbon constraints did not reduce signature collisions for these
queries. Those false candidates are about 71% of the table.

The fingerprint-similarity experiment also cautioned against inferring work
from query-molecule size alone: in its selected set, the smallest query
molecule touched more shared-buffer pages than the largest. That is an
observation from one small run, not a general rule or a large-scale
performance claim. The fingerprint index and similarity example demonstrate
an available indexed path; they do not establish large-scale speedup.

## The planner is blind to these patterns

For Q1–Q8, PostgreSQL estimated two rows for every `mol @> qmol` predicate.
The actual answers ranged from zero to 1,974; Q5's 1,974 matches were 987
times the estimate. The operator uses the generic `contsel` estimator, which
does not model the chemistry pattern.

At this table size, run 54 did not show a measurable winner between default,
forced-sequential, and forced-bitmap plans for Q3/Q5: their timing
distributions overlapped substantially. The bad estimate becomes a concern
at larger scale or in joins; it is not evidence that a different plan wins
today.

Changing the cost of the `substruct` function affects expression ordering,
not the fixed selectivity estimate. In a controlled test, raising the
function cost from 1 to 1,000 made PostgreSQL evaluate the cheap `mol_id < 1000`
predicate first. Function calls fell from 1,975 to 999, while both versions
returned the same 612 rows. This supports the mechanism, not a universal
cost setting. A custom chemistry-aware estimate requires extension code;
for joins, a practical documented workaround is to materialize or cache the
molecule matches before joining.

## Parallel workers and index build trade-offs

The `substruct` function is marked parallel-safe, but forced parallel
sequential scans were slower on this roughly 2 MB table. Across 30
interleaved iterations, execution medians rose from 125 to 417 ms for Q3 and
from 189 to 526 ms for Q5 when requested workers increased from zero to
eight. Only seven of eight workers launched, and the host had four CPUs.
This measures overhead and oversubscription at the current size, not the
behavior of a larger workload.

Five-run GiST build tests showed additional validation and snapshot-wait
phases for `CREATE INDEX CONCURRENTLY`. It had longer medians than plain index
creation in the tested combinations. The runs were noisy and did not establish
a `maintenance_work_mem` benefit. Concurrent creation is a write-availability
trade-off, not a faster build in this experiment.

## Limits and next step

The dataset has 1,975 distinct molecules, and all timings come from one
Windows/Docker host. Fingerprint and parallel results are not large-scale
performance claims. The 10-million-row benchmark, index-build scaling, and
larger join workloads remain Week 3 work.

> I benchmarked chemical substructure indexes with paired, randomized runs
> and found where they help, where they don't, and why the planner can't tell.
