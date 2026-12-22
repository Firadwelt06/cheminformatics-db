#!/usr/bin/env python3
"""Load a PubChem CID-SMILES gzip prefix in restartable PostgreSQL batches."""

from __future__ import annotations

import argparse
import gzip
import os
import threading
import time
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from pathlib import Path
from typing import Iterable

import psycopg


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_FILE = ROOT / "data" / "pubchem_10.2M.smi.gz"
DEFAULT_DSN = "postgresql://chem:chem_dev_pw@localhost:5432/chemdb"
LOADER_SCHEMA = "pubchem_loader"

INSERT_BATCH_SQL = """
WITH parsed AS MATERIALIZED (
    SELECT source_id,
           smiles,
           mol_from_smiles(smiles::cstring) AS mol
    FROM pg_temp.pubchem_stage
),
inserted_molecules AS (
    INSERT INTO pubchem_loader.molecules (source, source_id, batch_no, mol)
    SELECT %s, source_id, %s, mol
    FROM parsed
    WHERE mol IS NOT NULL
    ON CONFLICT (source, source_id) DO NOTHING
    RETURNING 1
),
inserted_rejects AS (
    INSERT INTO pubchem_loader.rejects (source, source_id, batch_no, smiles)
    SELECT %s, source_id, %s, smiles
    FROM parsed
    WHERE mol IS NULL
    ON CONFLICT (source, source_id) DO NOTHING
    RETURNING 1
)
SELECT (SELECT count(*) FROM inserted_molecules),
       (SELECT count(*) FROM inserted_rejects)
"""

_thread_state = threading.local()
_connections: list[psycopg.Connection] = []
_connections_lock = threading.Lock()


def parse_record(line: bytes, path: Path, line_no: int) -> tuple[str, str]:
    fields = line.rstrip(b"\r\n").split(b"\t", maxsplit=1)
    if len(fields) != 2 or not fields[0] or not fields[1]:
        raise ValueError(f"{path}:{line_no}: expected a nonempty CID<TAB>SMILES record")
    try:
        return fields[0].decode("ascii"), fields[1].decode("ascii")
    except UnicodeDecodeError as exc:
        raise ValueError(f"{path}:{line_no}: record is not ASCII") from exc


def count_input_rows(path: Path, limit: int | None) -> int:
    count = 0
    with gzip.open(path, "rb") as stream:
        for _ in stream:
            count += 1
            if limit is not None and count >= limit:
                break
    if limit is not None and count < limit:
        raise ValueError(f"Requested {limit} rows, but {path} contains only {count}")
    return count


def batch_row_counts(row_count: int, batch_size: int) -> list[int]:
    full_batches, remainder = divmod(row_count, batch_size)
    counts = [batch_size] * full_batches
    if remainder:
        counts.append(remainder)
    return counts


def iter_batches(
    path: Path, row_limit: int, batch_size: int
) -> Iterable[tuple[int, list[tuple[str, str]]]]:
    batch_no = 1
    line_no = 0
    batch: list[tuple[str, str]] = []
    with gzip.open(path, "rb") as stream:
        for line in stream:
            line_no += 1
            if line_no > row_limit:
                break
            batch.append(parse_record(line, path, line_no))
            if len(batch) == batch_size:
                yield batch_no, batch
                batch_no += 1
                batch = []
    if batch:
        yield batch_no, batch


def ensure_batches(
    dsn: str, source: str, row_counts: list[int]
) -> set[int]:
    with psycopg.connect(dsn) as connection:
        with connection.cursor() as cursor:
            for batch_no, row_count in enumerate(row_counts, start=1):
                cursor.execute(
                    """
                    INSERT INTO pubchem_loader.load_batches
                        (source, batch_no, row_count)
                    VALUES (%s, %s, %s)
                    ON CONFLICT (source, batch_no) DO NOTHING
                    """,
                    (source, batch_no, row_count),
                )
                cursor.execute(
                    """
                    SELECT row_count
                    FROM pubchem_loader.load_batches
                    WHERE source = %s AND batch_no = %s
                    """,
                    (source, batch_no),
                )
                stored_row_count = cursor.fetchone()[0]
                if stored_row_count != row_count:
                    raise ValueError(
                        f"Batch {batch_no} for source {source!r} was registered "
                        f"with {stored_row_count} rows, not {row_count}; "
                        "resume with the original batch size and input prefix."
                    )

            cursor.execute(
                """
                SELECT batch_no
                FROM pubchem_loader.load_batches
                WHERE source = %s AND batch_no > %s
                """,
                (source, len(row_counts)),
            )
            extra_batches = [row[0] for row in cursor.fetchall()]
            if extra_batches:
                raise ValueError(
                    f"Source {source!r} has unexpected batch numbers: {extra_batches}"
                )

            cursor.execute(
                """
                SELECT batch_no
                FROM pubchem_loader.load_batches
                WHERE source = %s AND status = 'done'
                """,
                (source,),
            )
            return {row[0] for row in cursor.fetchall()}


def worker_connection(dsn: str) -> psycopg.Connection:
    connection = getattr(_thread_state, "connection", None)
    if connection is None or connection.closed:
        connection = psycopg.connect(dsn)
        connection.execute(
            """
            CREATE TEMP TABLE pubchem_stage (
                source_id text NOT NULL,
                smiles    text NOT NULL
            ) ON COMMIT DELETE ROWS
            """
        )
        connection.commit()
        _thread_state.connection = connection
        with _connections_lock:
            _connections.append(connection)
    return connection


def load_batch(
    dsn: str,
    source: str,
    batch_no: int,
    rows: list[tuple[str, str]],
) -> dict[str, float | int] | None:
    connection = worker_connection(dsn)
    with connection.transaction():
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT row_count, status
                FROM pubchem_loader.load_batches
                WHERE source = %s AND batch_no = %s
                FOR UPDATE SKIP LOCKED
                """,
                (source, batch_no),
            )
            batch = cursor.fetchone()
            if batch is None or batch[1] == "done":
                return None
            if batch[0] != len(rows):
                raise ValueError(
                    f"Batch {batch_no} expected {batch[0]} rows, got {len(rows)}"
                )

            copy_started = time.perf_counter()
            with cursor.copy(
                "COPY pg_temp.pubchem_stage (source_id, smiles) FROM STDIN"
            ) as copy:
                for row in rows:
                    copy.write_row(row)
            copy_seconds = time.perf_counter() - copy_started

            parse_insert_started = time.perf_counter()
            cursor.execute(INSERT_BATCH_SQL, (source, batch_no, source, batch_no))
            inserted_molecules, inserted_rejects = cursor.fetchone()
            cursor.execute(
                """
                UPDATE pubchem_loader.load_batches
                SET status = 'done', finished_at = clock_timestamp()
                WHERE source = %s AND batch_no = %s AND status = 'pending'
                """,
                (source, batch_no),
            )
            if cursor.rowcount != 1:
                raise RuntimeError(
                    f"Could not mark source {source!r} batch {batch_no} done"
                )
            parse_insert_seconds = time.perf_counter() - parse_insert_started

    return {
        "batch_no": batch_no,
        "rows": len(rows),
        "inserted_molecules": inserted_molecules,
        "inserted_rejects": inserted_rejects,
        "copy_seconds": copy_seconds,
        "parse_insert_seconds": parse_insert_seconds,
    }


def verify_reconciliation(dsn: str, source: str, expected_rows: int) -> tuple[int, int]:
    with psycopg.connect(dsn) as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT
                    (SELECT count(*) FROM pubchem_loader.molecules WHERE source = %s),
                    (SELECT count(*) FROM pubchem_loader.rejects WHERE source = %s),
                    (SELECT coalesce(sum(row_count), 0)
                     FROM pubchem_loader.load_batches
                     WHERE source = %s AND status = 'done')
                """,
                (source, source, source),
            )
            molecules, rejects, completed_rows = cursor.fetchone()
    if completed_rows != expected_rows or molecules + rejects != expected_rows:
        raise RuntimeError(
            "Reconciliation failed for "
            f"{source!r}: expected={expected_rows}, completed_batch_rows={completed_rows}, "
            f"molecules={molecules}, rejects={rejects}"
        )
    return molecules, rejects


def close_worker_connections() -> None:
    with _connections_lock:
        connections = list(_connections)
        _connections.clear()
    for connection in connections:
        connection.close()


def run_load(
    dsn: str,
    path: Path,
    source: str,
    batch_size: int,
    workers: int,
    max_rows: int | None,
) -> None:
    run_started = time.perf_counter()
    row_count = count_input_rows(path, max_rows)
    row_counts = batch_row_counts(row_count, batch_size)
    completed = ensure_batches(dsn, source, row_counts)
    print(
        f"Source={source} rows={row_count} batch_size={batch_size} workers={workers} "
        f"batches={len(row_counts)} already_done={len(completed)}",
        flush=True,
    )

    totals = {
        "rows": 0,
        "copy_seconds": 0.0,
        "parse_insert_seconds": 0.0,
        "inserted_molecules": 0,
        "inserted_rejects": 0,
    }
    pending: set[Future] = set()

    def collect(done: set[Future]) -> None:
        for future in done:
            result = future.result()
            if result is None:
                continue
            for key in totals:
                totals[key] += result[key]
            print(
                f"batch={result['batch_no']} rows={result['rows']} "
                f"copy={result['copy_seconds']:.3f}s "
                f"parse_insert={result['parse_insert_seconds']:.3f}s",
                flush=True,
            )

    try:
        with ThreadPoolExecutor(max_workers=workers) as executor:
            for batch_no, rows in iter_batches(path, row_count, batch_size):
                if batch_no in completed:
                    continue
                while len(pending) >= workers:
                    done, pending = wait(pending, return_when=FIRST_COMPLETED)
                    collect(done)
                pending.add(executor.submit(load_batch, dsn, source, batch_no, rows))
            while pending:
                done, pending = wait(pending, return_when=FIRST_COMPLETED)
                collect(done)
    finally:
        close_worker_connections()

    molecules, rejects = verify_reconciliation(dsn, source, row_count)
    elapsed_seconds = time.perf_counter() - run_started
    print(
        f"VERIFIED source={source} rows={row_count} molecules={molecules} rejects={rejects} "
        f"copy_seconds={totals['copy_seconds']:.3f} "
        f"parse_insert_seconds={totals['parse_insert_seconds']:.3f} "
        f"elapsed_seconds={elapsed_seconds:.3f}",
        flush=True,
    )


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--file", type=Path, default=DEFAULT_FILE)
    parser.add_argument(
        "--dsn",
        default=os.environ.get("DATABASE_URL", DEFAULT_DSN),
        help="PostgreSQL connection string (default: DATABASE_URL or local Compose)",
    )
    parser.add_argument("--source", default="pubchem_cid_smiles_10.2m")
    parser.add_argument("--batch-size", type=int, default=100_000)
    parser.add_argument("--workers", type=int, choices=range(1, 5), default=1)
    parser.add_argument(
        "--max-rows",
        type=int,
        help="Load only a prefix, useful for timings on a fixed-size rung",
    )
    args = parser.parse_args()
    if args.batch_size <= 0 or (args.max_rows is not None and args.max_rows <= 0):
        parser.error("--batch-size and --max-rows must be positive")
    if not args.file.is_file():
        parser.error(f"Input file does not exist: {args.file}")
    return args


if __name__ == "__main__":
    arguments = parse_args()
    run_load(
        arguments.dsn,
        arguments.file,
        arguments.source,
        arguments.batch_size,
        arguments.workers,
        arguments.max_rows,
    )
