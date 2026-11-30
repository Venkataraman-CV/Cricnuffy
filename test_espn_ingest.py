"""
Self-test for espn_ingest.py.

Covers the pure logic (field maps, row normalisation, aggregation, upsert)
without hitting the network — live ESPN is unreachable in this sandbox, so the
unit tests must be sufficient to demonstrate correctness offline. A separate
integration test (run only when ESPN is reachable) is exercised via the
``--integration`` flag.

Run:  python3 test_espn_ingest.py            # pure-logic tests only
       python3 test_espn_ingest.py --integration   # also exercises ESPN live
"""

import argparse
import os
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import espn_ingest


# --------------------------------------------------------------------------- #
# Pure-logic unit tests
# --------------------------------------------------------------------------- #
class TestFieldMaps(unittest.TestCase):
    def test_batting_fields_present(self):
        for col in ("player", "runs", "balls_faced", "notouts", "dismissals"):
            self.assertIn(col, espn_ingest.BATTING_FIELDS)

    def test_bowling_fields_present(self):
        for col in ("overs", "wickets", "runs", "economy"):
            self.assertIn(col, espn_ingest.BOWLING_FIELDS)


class TestNormalizeRow(unittest.TestCase):
    def test_numeric_coercion(self):
        row = {"runs": "1234", "balls_faced": "678", "economy": "2.5"}
        norm = espn_ingest.normalize_row(row, espn_ingest.BATTING_FIELDS)
        self.assertEqual(norm["runs"], 1234)
        self.assertEqual(norm["balls_faced"], 678)

    def test_missing_field_yields_none(self):
        norm = espn_ingest.normalize_row({"runs": "100"}, espn_ingest.BATTING_FIELDS)
        self.assertIsNone(norm["balls_faced"])

    def test_string_passthrough(self):
        norm = espn_ingest.normalize_row({"player": "Bradman"}, espn_ingest.BATTING_FIELDS)
        self.assertEqual(norm["player_name"], "Bradman")


class TestUpsert(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
        self.tmp.close()
        self.conn = sqlite3.connect(self.tmp.name)
        espn_ingest.ensure_schema(self.conn)

    def tearDown(self):
        self.conn.close()
        os.unlink(self.tmp.name)

    def test_career_summary_round_trip(self):
        batting = [
            {"player_name": "Bradman", "runs": 9994, "balls_faced": 6996,
             "not_outs": 33, "dismissals": 66, "fours": 117, "sixes": 102,
             "hundreds": 69, "fifties": 68, "high_score": 334},
        ]
        bowling = [
            {"overs_bowled": 0, "wickets": 0, "runs_conceded": 0,
             "economy": 0, "strike_rate": 0, "maidens": 0},
        ]
        n = espn_ingest.upsert_career_summary(self.conn, "Bradman", "test", batting, bowling)
        self.assertEqual(n, 1)
        rows = self.conn.execute(
            "SELECT player_name, format, runs, batting_average, strike_rate, "
            "hundreds, fifties, high_score, balls_faced, wickets, bowling_average "
            "FROM tier1_career_summary"
        ).fetchall()
        self.assertEqual(len(rows), 1)
        name, fmt, runs, avg, sr, hundreds, fifties, high, balls, wickets, bavg = rows[0]
        self.assertEqual(name, "Bradman")
        self.assertEqual(fmt, "test")
        self.assertEqual(runs, 9994)
        self.assertEqual(hundreds, 69)
        self.assertEqual(fifties, 68)
        self.assertEqual(high, 334)
        self.assertEqual(balls, 6996)
        self.assertEqual(wickets, 0)
        # 9994 / (6996 - 33) = 9994 / 6963 ≈ 1.435
        self.assertAlmostEqual(avg, 9994 / 6963, places=3)
        # strike rate: 100 * 9994 / 6996 ≈ 142.85
        self.assertAlmostEqual(sr, 100 * 9994 / 6996, places=2)

    def test_upsert_is_idempotent(self):
        batting = [{"player_name": "Smith", "runs": 100, "balls_faced": 200,
                    "not_outs": 0, "dismissals": 1, "fours": 10, "sixes": 2,
                    "hundreds": 1, "fifties": 0, "high_score": 100}]
        espn_ingest.upsert_career_summary(self.conn, "Smith", "test", batting, [])
        espn_ingest.upsert_career_summary(self.conn, "Smith", "test", batting, [])
        rows = self.conn.execute(
            "SELECT COUNT(*) FROM tier1_career_summary"
        ).fetchall()
        self.assertEqual(rows[0][0], 1)


class TestProbe(unittest.TestCase):
    def test_probe_returns_bool(self):
        # probe_espn must never raise — any failure is logged and False
        result = espn_ingest.probe_espn()
        self.assertIsInstance(result, bool)


# --------------------------------------------------------------------------- #
# Integration tests (only run when --integration is passed and ESPN is up)
# --------------------------------------------------------------------------- #
@unittest.skipUnless(os.environ.get("ESPN_INTEGRATION") == "1",
                     "set ESPN_INTEGRATION=1 to run live ESPN tests")
class TestESPNLive(unittest.TestCase):
    def test_lookup_player(self):
        ids = espn_ingest.lookup_player_ids(["Virat Kohli"])
        self.assertIn("Virat Kohli", ids)
        self.assertTrue(ids["Virat Kohli"].isdigit())

    def test_batting_rows(self):
        ids = espn_ingest.lookup_player_ids(["Don Bradman"])
        if "Don Bradman" not in ids:
            self.skipTest("ESPN did not resolve Bradman")
        rows = espn_ingest.batting_rows("Don Bradman", "test")
        self.assertGreater(len(rows), 0)
        self.assertIn("runs", rows[0])


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--integration", action="store_true",
                        help="also run live ESPN tests (ESPN_INTEGRATION=1)")
    args, rest = parser.parse_known_args()
    if args.integration:
        os.environ["ESPN_INTEGRATION"] = "1"
    unittest.main(verbosity=2, argv=[sys.argv[0]] + rest)