#!/usr/bin/env python3
"""Run the query catalog benchmark against the local PostgreSQL database."""

from __future__ import annotations

import argparse
import os
import random
import statistics
import subprocess
from pathlib import Path
from typing import Any

import psycopg
from psycopg.types.json import Jsonb


EXPECTED_MOLECULES = 1975
WARMUP_RUNS = 3
PILOT_RUNS = 1
VARIANTS = {
    "default": ("on", "on", "on"),
    "seq": ("on", "off", "off"),
    "bitmap": ("off", "off", "on"),
    "gist": ("on", "on", "on"),
}
DEFAULT_DSN = "postgresql://chem:chem_dev_pw@localhost:5432/chemdb"
SUMMARY_SQL = """
    SELECT query_id, variant,
           count(*) FILTER (WHERE status = 'success') AS iterations,
           count(*) FILTER (WHERE status = 'timeout') AS timeouts,
           percentile_cont(0.5) WITHIN GROUP (ORDER BY planning_ms)
             FILTER (WHERE status = 'success') AS planning_p50_ms,
           percentile_cont(0.75) WITHIN GROUP (ORDER BY planning_ms)
             FILTER (WHERE status = 'success')
             - percentile_cont(0.25) WITHIN GROUP (ORDER BY planning_ms)
             FILTER (WHERE status = 'success') AS planning_iqr_ms,
           percentile_cont(0.5) WITHIN GROUP (ORDER BY exec_ms)
             FILTER (WHERE status = 'success') AS execution_p50_ms,
           percentile_cont(0.75) WITHIN GROUP (ORDER BY exec_ms)
             FILTER (WHERE status = 'success')
             - percentile_cont(0.25) WITHIN GROUP (ORDER BY exec_ms)
             FILTER (WHERE status = 'success') AS execution_iqr_ms,
           max(actual_rows) AS matches,
           mode() WITHIN GROUP (ORDER BY scan_type) AS scan_type,
           string_agg(DISTINCT index_name, ', ') FILTER (WHERE index_name IS NOT NULL) AS index_name,
           max(shared_hit) AS max_shared_hit,
           max(shared_read) AS max_shared_read,
           max(index_relpages) AS index_relpages,
           max(rows_removed_by_recheck) AS max_rows_removed_by_recheck,
           max(lossy_heap_blocks) AS max_lossy_heap_blocks,
           max(workers_launched) AS max_workers_launched,
           mode() WITHIN GROUP (ORDER BY plan_shape) AS plan_shape
    FROM bench.run_results
    WHERE run_id = %s
    GROUP BY query_id, variant
    ORDER BY query_id, variant
"""
RATIO_SQL = """
    WITH paired AS (
        SELECT query_id, iteration,
               max(exec_ms) FILTER (
                   WHERE variant = 'seq' AND status = 'success'
               ) AS seq_ms,
               max(exec_ms) FILTER (
                   WHERE variant = 'gist' AND status = 'success'
               ) AS gist_ms
        FROM bench.run_results
        WHERE run_id = %s
          AND variant IN ('seq', 'gist')
        GROUP BY query_id, iteration
        HAVING count(*) FILTER (
                   WHERE variant = 'seq' AND status = 'success'
               ) = 1
           AND count(*) FILTER (
                   WHERE variant = 'gist' AND status = 'success'
               ) = 1
    )
    SELECT query_id,
           count(*) AS paired_iterations,
           percentile_cont(0.5) WITHIN GROUP (
               ORDER BY seq_ms / NULLIF(gist_ms, 0)
           ) AS median_seq_over_gist_ratio
    FROM paired
    GROUP BY query_id
    ORDER BY query_id
"""


def git_revision() -> str:
    root = Path(__file__).resolve().parents[1]
    revision = subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=root,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()
    changes = subprocess.run(
        ["git", "status", "--porcelain", "--untracked-files=normal"],
        cwd=root,
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    return f"{revision}-dirty" if changes.strip() else revision


def explain(cursor: psycopg.Cursor[Any], smarts: str) -> dict[str, Any]:
    cursor.execute(
        """
        EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON)
        SELECT mol_id FROM molecules WHERE mol @> %s::qmol
        """,
        (smarts,),
    )
    result = cursor.fetchone()[0]
    return result[0]


def explain_similarity(
    cursor: psycopg.Cursor[Any], smiles: str, result_limit: int
) -> dict[str, Any]:
    cursor.execute(
        f"""
        EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON)
        SELECT mol_id
        FROM molecules AS m
        ORDER BY m.fingerprint <%%>
                  morganbv_fp(mol_from_smiles(%s::cstring))
        LIMIT {int(result_limit)}
        """,
        (smiles,),
    )
    result = cursor.fetchone()[0]
    return result[0]


def explain_similarity_with_timeout(
    cursor: psycopg.Cursor[Any],
    smiles: str,
    result_limit: int,
    timeout_ms: int,
) -> dict[str, Any]:
    cursor.execute("BEGIN")
    cursor.execute(
        "SELECT set_config('statement_timeout', %s, true)",
        (f"{timeout_ms}ms",),
    )
    try:
        document = explain_similarity(cursor, smiles, result_limit)
    except psycopg.errors.QueryCanceled:
        cursor.execute("ROLLBACK")
        raise
    cursor.execute("COMMIT")
    return document


def similarity_top10(
    cursor: psycopg.Cursor[Any], smiles: str, result_limit: int
) -> list[tuple[int, float]]:
    cursor.execute(
        f"""
        WITH query AS (
            SELECT morganbv_fp(mol_from_smiles(%s::cstring)) AS fingerprint
        )
        SELECT m.mol_id,
               tanimoto_sml(m.fingerprint, q.fingerprint) AS similarity
        FROM molecules AS m
        CROSS JOIN query AS q
        ORDER BY m.fingerprint <%%> q.fingerprint, m.mol_id
        LIMIT {int(result_limit)}
        """,
        (smiles,),
    )
    return [
        (row[0], float(row[1]))
        for row in cursor.fetchall()
    ]


def plan_metrics(
    plan: dict[str, Any],
) -> tuple[
    str | None,
    str | None,
    int | None,
    int | None,
    int | None,
    int | None,
    str | None,
]:
    scan_types = {
        "Bitmap Heap Scan",
        "Foreign Scan",
        "Index Only Scan",
        "Index Scan",
        "Parallel Seq Scan",
        "Seq Scan",
        "Tid Scan",
    }
    scan_type = None
    index_names: set[str] = set()
    has_bitmap_index_scan = False
    rows_removed_by_recheck = 0
    lossy_heap_blocks = 0
    has_bitmap_heap_scan = False
    has_sort = False
    candidates = 0
    candidate_scan_found = False
    workers_launched = 0
    has_gather = False
    nodes = [plan]
    while nodes:
        node = nodes.pop(0)
        if node.get("Node Type") == "Sort":
            has_sort = True
        if node.get("Node Type") == "Gather":
            has_gather = True
        workers_launched += node.get("Workers Launched", 0)
        node_type = node.get("Node Type")
        if node_type == "Seq Scan" and node.get("Parallel Aware"):
            node_type = "Parallel Seq Scan"
        if scan_type is None and node_type in scan_types:
            scan_type = node_type
        if node.get("Index Name"):
            index_names.add(node["Index Name"])
        if node_type == "Bitmap Index Scan":
            has_bitmap_index_scan = True
            candidate_scan_found = True
            candidates += round(
                node.get("Actual Rows", 0) * node.get("Actual Loops", 1)
            )
        if node_type in {"Index Scan", "Index Only Scan"}:
            candidate_scan_found = True
            candidates = round(
                node.get("Actual Rows", 0) * node.get("Actual Loops", 1)
            )
        if node_type in {"Seq Scan", "Parallel Seq Scan"}:
            candidate_scan_found = True
            candidates = round(
                node.get("Actual Rows", 0) * node.get("Actual Loops", 1)
            )
        if node.get("Node Type") == "Bitmap Heap Scan":
            has_bitmap_heap_scan = True
            loops = node.get("Actual Loops", 1)
            rows_removed_by_recheck += round(
                node.get("Rows Removed by Index Recheck", 0) * loops
            )
            lossy_heap_blocks += node.get("Lossy Heap Blocks", 0)
        nodes.extend(node.get("Plans", []))
    return (
        scan_type,
        ", ".join(sorted(index_names)) or None,
        candidates if candidate_scan_found else None,
        rows_removed_by_recheck if has_bitmap_heap_scan else None,
        lossy_heap_blocks if has_bitmap_heap_scan else None,
        workers_launched,
        (
            "Gather -> Parallel Seq Scan"
            if scan_type == "Parallel Seq Scan" and has_gather and not has_sort
            else
            "Index Scan with no Sort"
            if scan_type == "Index Scan" and not has_sort
            else "Seq Scan with Sort"
            if scan_type in {"Seq Scan", "Parallel Seq Scan"} and has_sort
            else "Bitmap Heap Scan"
            if scan_type == "Bitmap Heap Scan"
            else scan_type
        ),
    )


def set_variant(cursor: psycopg.Cursor[Any], variant: str) -> None:
    if variant.startswith("workers_"):
        workers = int(variant.removeprefix("workers_"))
        cursor.execute(f"ALTER TABLE molecules SET (parallel_workers = {workers})")
        cursor.execute(
            """
            SELECT set_config('enable_seqscan', 'on', false),
                   set_config('enable_indexscan', 'off', false),
                   set_config('enable_bitmapscan', 'off', false),
                   set_config('min_parallel_table_scan_size', '0', false),
                   set_config('parallel_setup_cost', '0', false),
                   set_config('parallel_tuple_cost', '0', false),
                   set_config('max_parallel_workers', '8', false),
                   set_config('max_parallel_workers_per_gather', %s, false)
            """,
            (str(workers),),
        )
        return
    seqscan, indexscan, bitmapscan = VARIANTS[variant]
    cursor.execute(
        """
        SELECT set_config('enable_seqscan', %s, false),
               set_config('enable_indexscan', %s, false),
               set_config('enable_bitmapscan', %s, false)
        """,
        (seqscan, indexscan, bitmapscan),
    )


def reset_parallel_variant(
    cursor: psycopg.Cursor[Any],
    variant: str,
    original_parallel_workers: str | None,
) -> None:
    if variant.startswith("workers_"):
        if original_parallel_workers is None:
            cursor.execute("ALTER TABLE molecules RESET (parallel_workers)")
        else:
            cursor.execute(
                "ALTER TABLE molecules SET "
                f"(parallel_workers = {int(original_parallel_workers)})"
            )


def variant_names(args: argparse.Namespace) -> list[str]:
    if args.parallel_workers is not None:
        return [f"workers_{workers}" for workers in args.parallel_workers]
    if args.planner_comparison:
        return ["default", "seq", "bitmap"]
    if args.variants:
        return ["seq", "gist"]
    return ["gist"]


def explain_with_timeout(
    cursor: psycopg.Cursor[Any], smarts: str, timeout_ms: int
) -> dict[str, Any]:
    cursor.execute("BEGIN")
    cursor.execute(
        "SELECT set_config('statement_timeout', %s, true)",
        (f"{timeout_ms}ms",),
    )
    try:
        document = explain(cursor, smarts)
    except psycopg.errors.QueryCanceled:
        cursor.execute("ROLLBACK")
        raise
    cursor.execute("COMMIT")
    return document


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--label",
        default="benchmark",
        help="descriptive label recorded for this benchmark run (default: benchmark)",
    )
    variant_group = parser.add_mutually_exclusive_group()
    variant_group.add_argument(
        "--variants",
        action="store_true",
        help="interleave sequential-scan and planner-free GiST variants per iteration",
    )
    variant_group.add_argument(
        "--planner-comparison",
        action="store_true",
        help="interleave default, forced sequential, and forced bitmap plans",
    )
    variant_group.add_argument(
        "--parallel-workers",
        nargs="+",
        type=int,
        metavar="N",
        help="interleave forced sequential plans requesting these worker counts",
    )
    parser.add_argument(
        "--queries",
        nargs="+",
        metavar="QUERY_ID",
        help="limit the run to selected catalog query IDs",
    )
    parser.add_argument(
        "--dsn",
        default=os.environ.get("DATABASE_URL", DEFAULT_DSN),
        help="PostgreSQL connection string (default: DATABASE_URL or local Compose)",
    )
    parser.add_argument(
        "--statement-timeout-ms",
        type=int,
        default=30000,
        help="per-query PostgreSQL statement timeout in milliseconds (default: 30000)",
    )
    parser.add_argument(
        "--target-query-seconds",
        type=float,
        default=30,
        help="approximate timed-run budget per query for adaptive iterations (default: 30)",
    )
    parser.add_argument(
        "--max-iterations",
        type=int,
        default=100,
        help="maximum timed iterations per query (default: 100)",
    )
    args = parser.parse_args()
    if (
        args.statement_timeout_ms <= 0
        or args.target_query_seconds <= 0
        or args.max_iterations <= 0
    ):
        parser.error("timeout, target duration, and max iterations must all be positive")
    if args.parallel_workers and any(
        workers < 0 or workers > 8 for workers in args.parallel_workers
    ):
        parser.error("parallel worker counts must be between 0 and 8")
    if (
        args.parallel_workers
        and len(set(args.parallel_workers)) != len(args.parallel_workers)
    ):
        parser.error("parallel worker counts must be unique")

    with psycopg.connect(args.dsn, autocommit=True) as connection:
        with connection.cursor() as cursor:
            row_count = cursor.execute(
                """
                SELECT count(DISTINCT m.mol_id)
                FROM molecules AS m
                JOIN dataset_records AS r USING (mol_id)
                WHERE r.dataset = 'bbbp'
                """
            ).fetchone()[0]
            if row_count != EXPECTED_MOLECULES:
                raise RuntimeError(
                    f"Expected {EXPECTED_MOLECULES} distinct BBBP molecules, "
                    f"found {row_count}; refusing to run benchmark."
                )

            cursor.execute(
                """
                SELECT current_setting('server_version'),
                       current_setting('work_mem'),
                       current_setting('shared_buffers'),
                       current_setting('enable_seqscan'),
                       current_setting('enable_indexscan'),
                       current_setting('enable_bitmapscan')
                """
            )
            (
                pg_version,
                work_mem,
                shared_buffers,
                enable_seqscan,
                enable_indexscan,
                enable_bitmapscan,
            ) = cursor.fetchone()
            statement_timeout = f"{args.statement_timeout_ms}ms"
            variants = variant_names(args)
            settings = {
                "work_mem": work_mem,
                "shared_buffers": shared_buffers,
                "enable_seqscan": enable_seqscan,
                "enable_indexscan": enable_indexscan,
                "enable_bitmapscan": enable_bitmapscan,
                "statement_timeout": statement_timeout,
                "target_query_seconds": args.target_query_seconds,
                "max_iterations": args.max_iterations,
                "parallel_workers_requested": args.parallel_workers,
                "parallel_cost_overrides": bool(args.parallel_workers),
                "variants": variants,
                "paired_variants": bool(
                    args.variants or args.planner_comparison or args.parallel_workers
                ),
            }

            index_relpages = cursor.execute(
                """
                SELECT relpages
                FROM pg_class
                WHERE oid = 'molecules_fingerprint_gist'::regclass
                """
            ).fetchone()[0]

            query_sql = """
                SELECT query_id, smarts, query_kind, result_limit
                FROM bench.query_catalog
            """
            query_params: tuple[Any, ...] = ()
            if args.queries:
                query_sql += " WHERE query_id = ANY(%s)"
                query_params = (args.queries,)
            query_sql += " ORDER BY query_id"
            queries = cursor.execute(query_sql, query_params).fetchall()
            if not queries:
                raise RuntimeError(
                    "No matching benchmark queries found in bench.query_catalog."
                )

            run_id = cursor.execute(
                """
                INSERT INTO bench.runs
                    (label, git_sha, pg_version, row_count, settings)
                VALUES (%s, %s, %s, %s, %s)
                RETURNING run_id
                """,
                (args.label, git_revision(), pg_version, row_count, Jsonb(settings)),
            ).fetchone()[0]

            original_parallel_workers = None
            if args.parallel_workers is not None:
                original_parallel_workers = cursor.execute(
                    """
                    SELECT (
                        SELECT option_value
                        FROM pg_options_to_table(c.reloptions)
                        WHERE option_name = 'parallel_workers'
                    )
                    FROM pg_class AS c
                    WHERE c.oid = 'molecules'::regclass
                    """
                ).fetchone()[0]
            for query_id, smarts, query_kind, result_limit in queries:
                for _ in range(WARMUP_RUNS):
                    for variant in random.sample(variants, k=len(variants)):
                        set_variant(cursor, variant)
                        try:
                            if query_kind == "similarity":
                                explain_similarity_with_timeout(
                                    cursor, smarts, result_limit,
                                    args.statement_timeout_ms,
                                )
                            else:
                                explain_with_timeout(
                                    cursor, smarts, args.statement_timeout_ms
                                )
                        except psycopg.errors.QueryCanceled:
                            print(f"{query_id}/{variant}: warm-up timed out")
                        finally:
                            reset_parallel_variant(
                                cursor, variant, original_parallel_workers
                            )

                durations = {variant: [] for variant in variants}
                top10_by_variant: dict[str, list[tuple[int, float]]] = {}
                iteration = 1
                target_ms = args.target_query_seconds * 1000
                max_iterations = args.max_iterations
                while iteration <= max_iterations:
                    for variant in random.sample(variants, k=len(variants)):
                        set_variant(cursor, variant)
                        try:
                            if query_kind == "similarity":
                                document = explain_similarity_with_timeout(
                                    cursor, smarts, result_limit,
                                    args.statement_timeout_ms,
                                )
                                top10_by_variant[variant] = similarity_top10(
                                    cursor, smarts, result_limit
                                )
                            else:
                                document = explain_with_timeout(
                                    cursor, smarts, args.statement_timeout_ms
                                )
                        except psycopg.errors.QueryCanceled as error:
                            cursor.execute(
                                """
                                INSERT INTO bench.run_results
                                    (run_id, query_id, iteration, variant,
                                     status, timeout_ms, error_message)
                                VALUES (%s, %s, %s, %s, 'timeout', %s, %s)
                                """,
                                (
                                    run_id,
                                    query_id,
                                    iteration,
                                    variant,
                                    args.statement_timeout_ms,
                                    str(error),
                                ),
                            )
                            print(
                                f"{query_id}/{variant}: timed out after "
                                f"{args.statement_timeout_ms} ms"
                            )
                            continue
                        finally:
                            reset_parallel_variant(
                                cursor, variant, original_parallel_workers
                            )
                        plan = document["Plan"]
                        shared_hit = plan.get("Shared Hit Blocks", 0)
                        shared_read = plan.get("Shared Read Blocks", 0)
                        (
                            scan_type,
                            index_name,
                            candidates,
                            rows_removed_by_recheck,
                            lossy_heap_blocks,
                            workers_launched,
                            plan_shape,
                        ) = plan_metrics(plan)
                        cursor.execute(
                            """
                            INSERT INTO bench.run_results
                                (run_id, query_id, iteration, variant, exec_ms,
                                 plan_rows, actual_rows, shared_hit, shared_read,
                                 scan_type, index_name, planning_ms, plan_json,
                                 candidates, rows_removed_by_recheck,
                                 lossy_heap_blocks, plan_shape, index_relpages,
                                 workers_launched)
                            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s,
                                    %s, %s, %s, %s, %s, %s, %s, %s, %s)
                            """,
                            (
                                run_id,
                                query_id,
                                iteration,
                                variant,
                                document["Execution Time"],
                                plan["Plan Rows"],
                                plan["Actual Rows"],
                                shared_hit,
                                shared_read,
                                scan_type,
                                index_name,
                                document["Planning Time"],
                                Jsonb(document) if iteration == 1 else None,
                                candidates,
                                rows_removed_by_recheck,
                                lossy_heap_blocks,
                                plan_shape,
                                index_relpages,
                                workers_launched,
                            ),
                        )
                        durations[variant].append(document["Execution Time"])

                    if (
                        query_kind == "similarity"
                        and args.variants
                        and set(top10_by_variant) == set(variants)
                    ):
                        reference_variant = variants[0]
                        for comparison_variant in variants[1:]:
                            if (
                                top10_by_variant[reference_variant]
                                != top10_by_variant[comparison_variant]
                            ):
                                raise RuntimeError(
                                    f"{query_id}: top-10 similarity equality "
                                    f"assertion failed between {reference_variant} "
                                    f"and {comparison_variant} variants"
                                )

                    if iteration == PILOT_RUNS:
                        median_ms = max(sum(
                            statistics.median(samples)
                            if samples
                            else args.statement_timeout_ms
                            for samples in durations.values()
                        ), 1)
                        target_iterations = int(target_ms / median_ms)
                        max_iterations = max(
                            PILOT_RUNS,
                            min(args.max_iterations, target_iterations),
                        )
                        print(
                            f"{query_id}: {max_iterations} timed iteration(s) "
                            f"per variant (pilot pair median {median_ms:.3f} ms)"
                        )
                    iteration += 1

            summary = cursor.execute(SUMMARY_SQL, (run_id,)).fetchall()
            paired = (
                cursor.execute(RATIO_SQL, (run_id,)).fetchall()
                if args.variants
                else []
            )

    print(f"run_id={run_id}")
    print(
        "query_id\tvariant\titerations\ttimeouts\tplanning_p50_ms"
        "\tplanning_iqr_ms\texecution_p50_ms\texecution_iqr_ms"
        "\tmatches\tscan_type\tindex_name\tmax_shared_hit\tmax_shared_read"
        "\tindex_relpages\tmax_rows_removed_by_recheck"
        "\tmax_lossy_heap_blocks\tmax_workers_launched\tplan_shape"
    )
    for (
        query_id,
        variant,
        iterations,
        timeouts,
        planning_p50,
        planning_iqr,
        execution_p50,
        execution_iqr,
        matches,
        scan_type,
        index_name,
        max_shared_hit,
        max_shared_read,
        index_relpages,
        max_rows_removed_by_recheck,
        max_lossy_heap_blocks,
        max_workers_launched,
        plan_shape,
    ) in summary:
        print(
            f"{query_id}\t{variant}\t{iterations}\t{timeouts}"
            f"\t{planning_p50}\t{planning_iqr}"
            f"\t{execution_p50}\t{execution_iqr}"
            f"\t{matches}\t{scan_type}\t{index_name or '-'}"
            f"\t{max_shared_hit}\t{max_shared_read}\t{index_relpages}"
            f"\t{max_rows_removed_by_recheck}\t{max_lossy_heap_blocks}"
            f"\t{max_workers_launched}\t{plan_shape}"
        )
    if args.variants:
        print("query_id\tpaired_iterations\tmedian_seq_over_gist_ratio")
        for query_id, paired_iterations, ratio in paired:
            print(f"{query_id}\t{paired_iterations}\t{ratio}")


if __name__ == "__main__":
    main()
