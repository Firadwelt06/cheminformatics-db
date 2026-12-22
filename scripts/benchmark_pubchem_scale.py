#!/usr/bin/env python3
"""Benchmark the Week 1-2 query panel across PubChem scale-rung tables."""

from __future__ import annotations

import argparse
import os
import random
import statistics
import uuid
from collections import defaultdict
from dataclasses import dataclass
from typing import Any

import psycopg
from psycopg import sql
from psycopg.types.json import Jsonb


DEFAULT_DSN = "postgresql://chem:chem_dev_pw@localhost:5432/chemdb"
QUERY_IDS = (
    "Q1", "Q2", "Q3", "Q4", "Q5", "Q6",
    "S1", "S2", "S3", "S4", "S5", "S6", "S7", "S8",
)
RUNG_TABLES = {
    "10k": "molecules_10k",
    "100k": "molecules_100k",
    "1m": "molecules_1m",
    "10_2m": "molecules_10_2m",
}


@dataclass(frozen=True)
class QuerySpec:
    query_id: str
    query_text: str
    query_kind: str
    result_limit: int


def load_queries(connection: psycopg.Connection[Any]) -> list[QuerySpec]:
    with connection.cursor() as cursor:
        cursor.execute(
            """
            SELECT query_id, smarts, query_kind, result_limit
            FROM bench.query_catalog
            WHERE query_id = ANY(%s)
            """,
            (list(QUERY_IDS),),
        )
        rows = cursor.fetchall()

    queries = [
        QuerySpec(query_id, query_text, query_kind, result_limit)
        for query_id, query_text, query_kind, result_limit in rows
    ]
    found = {query.query_id for query in queries}
    missing = sorted(set(QUERY_IDS) - found)
    if missing:
        raise RuntimeError(f"Missing Week 1-2 query catalog entries: {missing}")
    return sorted(queries, key=lambda query: QUERY_IDS.index(query.query_id))


def ensure_result_table(connection: psycopg.Connection[Any]) -> None:
    with connection.cursor() as cursor:
        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS pubchem_scale.query_plans (
                run_id uuid NOT NULL,
                rung text NOT NULL,
                query_id text NOT NULL,
                variant text NOT NULL CHECK (variant IN ('baseline', 'indexed')),
                repetition int NOT NULL,
                execution_ms double precision NOT NULL,
                plan jsonb NOT NULL,
                recorded_at timestamptz NOT NULL DEFAULT now(),
                PRIMARY KEY (run_id, rung, query_id, variant, repetition)
            )
            """
        )


def explain_query(
    cursor: psycopg.Cursor[Any],
    table_name: str,
    query: QuerySpec,
    variant: str,
) -> dict[str, Any]:
    cursor.execute("BEGIN")
    if variant == "baseline":
        cursor.execute("SET LOCAL enable_indexscan = off")
        cursor.execute("SET LOCAL enable_bitmapscan = off")
    else:
        cursor.execute("SET LOCAL enable_indexscan = on")
        cursor.execute("SET LOCAL enable_bitmapscan = on")

    table = sql.Identifier("pubchem_scale", table_name)
    if query.query_kind == "substructure":
        statement = sql.SQL(
            """
            EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON)
            SELECT source_id FROM {} WHERE mol @> %s::qmol
            """
        ).format(table)
        cursor.execute(statement, (query.query_text,))
    elif query.query_kind == "similarity":
        statement = sql.SQL(
            """
            EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON)
            SELECT source_id
            FROM {}
            ORDER BY fingerprint <%%>
                     morganbv_fp(mol_from_smiles(%s::cstring))
            LIMIT %s
            """
        ).format(table)
        cursor.execute(statement, (query.query_text, query.result_limit))
    else:
        cursor.execute("ROLLBACK")
        raise ValueError(f"Unsupported query kind {query.query_kind!r}")

    plan = cursor.fetchone()[0][0]
    cursor.execute("COMMIT")
    return plan


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--dsn",
        default=os.environ.get("DATABASE_URL", DEFAULT_DSN),
        help="PostgreSQL connection string",
    )
    parser.add_argument("--runs", type=int, default=5)
    parser.add_argument("--seed", type=int, default=23)
    parser.add_argument(
        "--rungs",
        nargs="+",
        choices=tuple(RUNG_TABLES),
        default=tuple(RUNG_TABLES),
    )
    arguments = parser.parse_args()
    if arguments.runs < 1:
        parser.error("--runs must be at least 1")

    run_id = uuid.uuid4()
    randomizer = random.Random(arguments.seed)
    totals: dict[tuple[str, str, str], list[float]] = defaultdict(list)

    with psycopg.connect(arguments.dsn, autocommit=True) as connection:
        ensure_result_table(connection)
        queries = load_queries(connection)
        print(f"run_id={run_id} runs={arguments.runs} queries={len(queries)}")

        for rung in arguments.rungs:
            table_name = RUNG_TABLES[rung]
            for repetition in range(1, arguments.runs + 1):
                for query in queries:
                    variants = ["baseline", "indexed"]
                    randomizer.shuffle(variants)
                    for variant in variants:
                        with connection.cursor() as cursor:
                            plan = explain_query(cursor, table_name, query, variant)
                            execution_ms = float(plan["Execution Time"])
                            cursor.execute(
                                """
                                INSERT INTO pubchem_scale.query_plans
                                    (run_id, rung, query_id, variant, repetition,
                                     execution_ms, plan)
                                VALUES (%s, %s, %s, %s, %s, %s, %s)
                                """,
                                (
                                    run_id,
                                    rung,
                                    query.query_id,
                                    variant,
                                    repetition,
                                    execution_ms,
                                    Jsonb(plan),
                                ),
                            )
                        totals[(rung, query.query_id, variant)].append(execution_ms)
                        print(
                            f"rung={rung} query={query.query_id} variant={variant} "
                            f"rep={repetition} execution_ms={execution_ms:.3f}",
                            flush=True,
                        )

    print("rung,query,variant,median_ms,min_ms,max_ms")
    for (rung, query_id, variant), values in sorted(totals.items()):
        print(
            f"{rung},{query_id},{variant},{statistics.median(values):.3f},"
            f"{min(values):.3f},{max(values):.3f}"
        )


if __name__ == "__main__":
    main()
