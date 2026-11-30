"""Build ``tier1_all.db``: one table holding both Tier 1 sources.

``tier1_espn.db`` covers the 11 Cricsheet Test nations; ``afg_tests.db`` covers
Afghanistan, which Cricsheet withholds. Their rows are disjoint, so this script
copies both into a single ``tier1_career_summary`` table keyed by
``(origin, player_id, format)``.

Why a table and not a view: SQLite forbids views that reference attached
databases ("view v cannot reference objects in database aux"), so no persistent
view can span two files. This combined file is the portable answer; if you want
a live view instead, use the ``ATTACH`` snippet in the README, which works
because temp views may reference attached databases.

The rows are copied verbatim, so the two identity vocabularies are preserved:
``player_id`` is the Cricsheet scorecard name for the Cricsheet nations and the
ESPN id for Afghanistan. ``espn_id`` is the field that is consistent across
both, which is why it is indexed here.

Usage:
    python scripts/build_tier1_combined.py            # rebuild tier1_all.db
"""

from __future__ import annotations

import argparse
import logging
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SOURCES = (
    ("tier1_espn.db", "tier1_espn.db"),
    ("afg_tests.db", "afg_tests.db"),
)
OUT_DB = ROOT / "tier1_all.db"

log = logging.getLogger("build_tier1_combined")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", default=str(OUT_DB))
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

    out_path = Path(args.out)
    if out_path.exists():
        out_path.unlink()
    out = sqlite3.connect(out_path)

    total = 0
    for db_name, origin in SOURCES:
        db_path = ROOT / db_name
        if not db_path.exists():
            log.error("missing source %s - run its builder first", db_name)
            return 1
        out.execute("ATTACH DATABASE ? AS src", (str(db_path),))
        if total == 0:
            columns = [row[1] for row in out.execute("PRAGMA src.table_info(tier1_career_summary)")]
            ddl = ",\n            ".join(f"{c} {t}" for c, t in out.execute(
                "SELECT name, type FROM pragma_table_info('tier1_career_summary', 'src')"
            ))
            out.execute(
                f"CREATE TABLE tier1_career_summary (\n            {ddl},\n"
                "            origin TEXT NOT NULL,\n"
                "            PRIMARY KEY (origin, player_id, format)\n        )"
            )
        column_sql = ", ".join(columns)
        copied = out.execute(
            f"INSERT INTO tier1_career_summary ({column_sql}, origin) "
            f"SELECT {column_sql}, ? FROM src.tier1_career_summary",
            (origin,),
        ).rowcount
        log.info("%s -> %d rows", db_name, copied)
        total += copied
        # The insert opens a transaction that holds the attached database's
        # lock, so commit before detaching.
        out.commit()
        out.execute("DETACH DATABASE src")

    out.execute("CREATE INDEX idx_tier1_all_espn ON tier1_career_summary (espn_id)")
    out.execute("CREATE INDEX idx_tier1_all_name ON tier1_career_summary (player_name)")
    out.commit()

    rows = out.execute("SELECT COUNT(*) FROM tier1_career_summary").fetchone()[0]
    by_origin = out.execute(
        "SELECT origin, COUNT(*) FROM tier1_career_summary GROUP BY origin ORDER BY origin"
    ).fetchall()
    countries = out.execute(
        "SELECT COUNT(DISTINCT country) FROM tier1_career_summary"
    ).fetchone()[0]
    shared = out.execute(
        "SELECT COUNT(*) FROM (SELECT espn_id FROM tier1_career_summary "
        "GROUP BY espn_id HAVING COUNT(DISTINCT origin) > 1)"
    ).fetchone()[0]
    overlaps = out.execute(
        "SELECT COUNT(*) FROM (SELECT espn_id FROM tier1_career_summary "
        "GROUP BY espn_id HAVING COUNT(*) > 1)"
    ).fetchone()[0]
    out.close()

    log.info("built %s: %d rows %s, %d countries", out_path.name, rows, by_origin, countries)
    if shared:
        log.warning("%d espn_ids appear in both sources", shared)
    if overlaps:
        log.info("%d espn_ids shared by more than one row (duplicate Cricsheet names)", overlaps)
    return 0 if rows == total else 1


if __name__ == "__main__":
    sys.exit(main())
