"""Build compact offline SQLite LEI + Ultimate Parent index from Hillmere GLEIF Parquets."""
from __future__ import annotations

import argparse
import re
import sqlite3
from pathlib import Path

import pyarrow.parquet as pq

NON_ALNUM_RE = re.compile(r"[^A-Z0-9]+")


def norm_name(name: str) -> str:
    return re.sub(r"\s+", " ", NON_ALNUM_RE.sub(" ", (name or "").upper()).strip())


def build_sqlite_index(
    leis_parquet: Path,
    relationships_parquet: Path,
    output_db: Path,
    limit: int = 0,
) -> dict[str, int]:
    output_db.parent.mkdir(parents=True, exist_ok=True)
    if output_db.exists():
        output_db.unlink()

    parent_map: dict[str, str] = {}
    if relationships_parquet.exists():
        rel_tbl = pq.read_table(
            relationships_parquet,
            columns=["start_node_lei", "end_node_lei", "relationship_type", "relationship_status"],
        )
        for s, e, rtype, rstat in zip(
            rel_tbl["start_node_lei"].to_pylist(),
            rel_tbl["end_node_lei"].to_pylist(),
            rel_tbl["relationship_type"].to_pylist(),
            rel_tbl["relationship_status"].to_pylist(),
        ):
            if not s or not e or str(rstat or "").upper() != "ACTIVE":
                continue
            rt = str(rtype or "").upper()
            if "ULTIMATE" in rt:
                parent_map[str(s).upper()] = str(e).upper()
            elif str(s).upper() not in parent_map and "DIRECT" in rt:
                parent_map[str(s).upper()] = str(e).upper()

    conn = sqlite3.connect(str(output_db))
    conn.execute("PRAGMA journal_mode=OFF;")
    conn.execute("PRAGMA synchronous=OFF;")
    conn.execute(
        """
        CREATE TABLE lei_records (
            lei TEXT PRIMARY KEY,
            legal_name TEXT NOT NULL,
            norm_name TEXT NOT NULL,
            country_code TEXT,
            entity_status TEXT,
            registration_status TEXT,
            ultimate_parent_lei TEXT
        )
        """
    )

    pf = pq.ParquetFile(leis_parquet)
    inserted = 0
    for batch in pf.iter_batches(
        batch_size=50000,
        columns=["lei", "legal_name", "country_code", "entity_status", "registration_status"],
    ):
        rows = []
        for lei, lname, cty, estat, rstat in zip(
            batch["lei"].to_pylist(),
            batch["legal_name"].to_pylist(),
            batch["country_code"].to_pylist(),
            batch["entity_status"].to_pylist(),
            batch["registration_status"].to_pylist(),
        ):
            if not lei or not lname:
                continue
            lei_u = str(lei).strip().upper()
            rows.append(
                (
                    lei_u,
                    str(lname).strip(),
                    norm_name(str(lname)),
                    str(cty or "").strip().upper(),
                    str(estat or "").strip().upper(),
                    str(rstat or "").strip().upper(),
                    parent_map.get(lei_u, ""),
                )
            )
            inserted += 1
            if limit and inserted >= limit:
                break
        conn.executemany(
            "INSERT OR REPLACE INTO lei_records VALUES (?, ?, ?, ?, ?, ?, ?)",
            rows,
        )
        if limit and inserted >= limit:
            break

    conn.execute("CREATE INDEX idx_lei_norm_name ON lei_records(norm_name);")
    conn.commit()
    conn.close()
    return {"records_indexed": inserted, "parent_links": len(parent_map)}


def main() -> None:
    parser = argparse.ArgumentParser(description="Build offline SQLite GLEIF LEI index for DORA RoI Gate.")
    parser.add_argument(
        "--leis-parquet",
        default="/root/workspace/oxaide-snowflake-data/global-expansion/parquet/global_gleif_leis.parquet",
    )
    parser.add_argument(
        "--relationships-parquet",
        default="/root/workspace/oxaide-snowflake-data/global-expansion/parquet/global_gleif_relationships.parquet",
    )
    parser.add_argument("--output-db", required=True)
    parser.add_argument("--limit", type=int, default=0, help="Optional max rows for test builds (0 = all 3.39M)")
    args = parser.parse_args()
    stats = build_sqlite_index(
        Path(args.leis_parquet),
        Path(args.relationships_parquet),
        Path(args.output_db),
        limit=args.limit,
    )
    print(f"Built offline GLEIF LEI SQLite index: {stats}")


if __name__ == "__main__":
    main()
