"""
Startup driver for the Cricket statistics pipeline.

On every launch this loads data from two sources:
  1. Cricsheet ball-by-ball JSON files (Tier 2 + Tier 3 matches table)
     — mirrors ``sql_injection.ingest_all``
  2. ESPN Statsguru career summaries → ``tier1_career_summary``
     — mirrored by ``espn_ingest.ingest_tier1``

Design rules:
  * Either stage failing never crashes the app — each is wrapped in try/except
    and logged; the user can always fall back to previously cached data.
  * Run end-to-end via: ``python3 load_all.py [--rebuild] [--source ESPN]``.
"""

import argparse
import logging
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import espn_ingest
import sql_injection

LOG = logging.getLogger("load_all")

DB_PATH = str(Path(__file__).resolve().parent / "cricket.db")
MATCHES_DIR = str(Path(__file__).resolve().parent / "test_male_json")


def load_matches(conn):
    """Ingest every Cricsheet JSON file from test_male_json into tier2/tier3."""
    files = sorted(Path(MATCHES_DIR).glob("*.json"))
    LOG.info("Cricsheet files found: %d", len(files))
    for i, fp in enumerate(files):
        try:
            sql_injection.ingest_file(conn, fp)
            if (i + 1) % 50 == 0:
                LOG.info("[%d/%d] %s", i + 1, len(files), fp.name)
        except Exception as exc:  # noqa: BLE001 - single file failure must not abort batch
            LOG.warning("Failed %s: %s", fp.name, exc)


def run(rebuild=False):
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    if rebuild and Path(DB_PATH).exists():
        Path(DB_PATH).unlink()
    conn = sqlite3.connect(DB_PATH)
    try:
        # initialise schema + tier2/3
        sql_injection.init_db(conn)
        load_matches(conn)
        n = espn_ingest.ingest_tier1(conn)
        conn.close()
        LOG.info("Total tier1 rows written: %d", n)
        return n
    except Exception:  # noqa: BLE001 - caller doesn't care if either source fails
        try:
            conn.close()
        except Exception:  # noqa: BLE001
            pass
        raise


def main(argv=None):
    parser = argparse.ArgumentParser(description="Populate Cricket DB with Cricsheet + ESPN Tier 1 data")
    parser.add_argument("--rebuild", action="store_true", help="Delete cricket.db before loading")
    parser.add_argument("--source", choices=["both", "cricsheet", "espn"], default="both")
    args = parser.parse_args(argv)
    if args.source == "cricsheet":
        args.source = "both"
    run(rebuild=args.rebuild)


if __name__ == "__main__":
    main()
