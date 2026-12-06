# Planner selectivity and function cost

## Estimate versus actual rows

The Q1–Q8 query catalog predicates all use `mol @> pattern::qmol`. PostgreSQL
uses the `contsel` restriction estimator for this operator overload, and every
plan estimated 2 rows on the 1,975-row molecules table.

| Query | Estimated rows | Actual rows | Actual / estimated |
|---|---:|---:|---:|
| Q1 `[B]` | 2 | 1 | 0.5x |
| Q2 sulfonamide | 2 | 57 | 28.5x |
| Q3 benzene | 2 | 1,367 | 683.5x |
| Q4 carboxylic acid | 2 | 201 | 100.5x |
| Q5 carbon | 2 | 1,974 | 987x |
| Q6 `[Se]` | 2 | 0 | 0x |
| Q7 `[Se]C` | 2 | 0 | 0x |
| Q8 `C[Se]C` | 2 | 0 | 0x |

Operator lookup:

```sql
SELECT oprname, oprleft::regtype, oprright::regtype,
       oprcode::regproc, oprrest::regproc, oprjoin::regproc
FROM pg_operator
WHERE oprname = '@>' AND oprleft = 'mol'::regtype;
```

Both `mol @> mol` and `mol @> qmol` resolve to `public.substruct` and use
`contsel` / `contjoinsel`. The benchmark uses the `qmol` overload. Its current
`procost` is 1.

## Q3/Q5 plan comparison

Run 54 used 50 randomized iterations of each variant. Execution distributions
overlapped substantially on this 1,975-row table; no plan winner is claimed.
The costs are planner estimates; time values are p50 / IQR milliseconds.

| Query | Variant | Plan and cost | Execution p50 / IQR |
|---|---|---|---:|
| Q3 | default | Bitmap Heap Scan, 4.29..11.76 | 132.020 / 82.942 |
| Q3 | forced bitmap | Bitmap Heap Scan, 4.29..11.76 | 121.539 / 105.627 |
| Q3 | forced sequential | Seq Scan, 0..261.69 | 132.878 / 79.232 |
| Q5 | default | Bitmap Heap Scan, 4.29..11.76 | 120.201 / 68.127 |
| Q5 | forced bitmap | Bitmap Heap Scan, 4.29..11.76 | 115.821 / 47.136 |
| Q5 | forced sequential | Seq Scan, 0..261.69 | 116.914 / 69.148 |

On this host and this table size, the choice is not measurable. The wrong
estimate is a potential scale/join problem, not a demonstrated 2K-row latency
penalty.

## Function COST and call-count experiment

The tested query was run with sequential scans forced:

```sql
SELECT count(*)
FROM molecules
WHERE mol @> 'c1ccccc1'::qmol AND mol_id < 1000;
```

`track_functions = all` and `pg_stat_user_functions` measured calls after each
query. The function cost was restored to 1 after the test.

| `substruct(mol,qmol)` COST | Filter order shown by EXPLAIN | Calls | Matching rows |
|---:|---|---:|---:|
| 1 | molecular predicate, then `mol_id < 1000` | 1,975 | 612 |
| 1,000 | `mol_id < 1000`, then molecular predicate | 999 | 612 |

This confirms the filter-order mechanism without relying on noisy single-run
timings. The approximate ~40-microsecond molecular-predicate cost compared
with ~0.05–0.1 microseconds for a simple operator suggests a workload-specific
`COST` test in the hundreds to about 1,000. No global setting was changed.

`COST` does not fix the row estimate. `contsel` remains a generic
constant-selectivity estimator; a chemistry-aware alternative requires a
custom estimator implementation in the extension. For joins, a practical
workaround is to materialize filtered molecule IDs in a separate step, or
cache pattern-to-matching-ID sets, and join against those explicit results.
That workaround is documented, not implemented.
