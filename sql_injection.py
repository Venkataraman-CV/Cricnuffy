import json
import sqlite3
import os
from pathlib import Path

DB_PATH = "cricket.db"
MATCHES_DIR = "tests_male_json/"  # directory containing one JSON per match

def init_db(conn):
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS matches (
            match_id        TEXT PRIMARY KEY,
            data_version    TEXT,
            city            TEXT,
            venue           TEXT,
            match_type      TEXT,
            gender          TEXT,
            season          TEXT,
            date            TEXT,
            team1           TEXT,
            team2           TEXT,
            toss_winner     TEXT,
            toss_decision   TEXT,
            result          TEXT,
            winner          TEXT,
            player_of_match TEXT,
            event_name      TEXT
        );

        CREATE TABLE IF NOT EXISTS tier2_match_innings (
            match_id        TEXT,
            innings_number  INTEGER,
            batting_team    TEXT,
            player_id       TEXT,
            runs            INTEGER,
            balls_faced     INTEGER,
            fours           INTEGER,
            sixes           INTEGER,
            not_out         INTEGER,
            dismissal_kind  TEXT,
            dismissed_by    TEXT,
            PRIMARY KEY (match_id, innings_number, player_id)
        );

        CREATE TABLE IF NOT EXISTS tier3_ball_by_ball (
            match_id        TEXT,
            innings_number  INTEGER,
            over_number     INTEGER,
            ball_number     INTEGER,
            actual_delivery TEXT,
            batter          TEXT,
            bowler          TEXT,
            non_striker     TEXT,
            runs_batter     INTEGER,
            runs_extras     INTEGER,
            runs_total      INTEGER,
            wicket_kind     TEXT,
            player_out      TEXT,
            fielders        TEXT,
            wide            INTEGER DEFAULT 0,
            noball          INTEGER DEFAULT 0,
            bye             INTEGER DEFAULT 0,
            legbye          INTEGER DEFAULT 0,
            penalty         INTEGER DEFAULT 0,
            PRIMARY KEY (match_id, innings_number, over_number, ball_number)
        );
    """)
    # Existing databases predate the extras and match-date columns, so add them in place.
    existing = {row[1] for row in conn.execute("PRAGMA table_info(tier3_ball_by_ball)")}
    for column in ("wide", "noball", "bye", "legbye", "penalty"):
        if column not in existing:
            conn.execute(
                f"ALTER TABLE tier3_ball_by_ball ADD COLUMN {column} INTEGER DEFAULT 0"
            )
    match_columns = {row[1] for row in conn.execute("PRAGMA table_info(matches)")}
    if "date" not in match_columns:
        conn.execute("ALTER TABLE matches ADD COLUMN date TEXT")
    conn.commit()


def derive_match_id(filepath):
    return Path(filepath).stem


def insert_match(conn, match_id, data):
    info = data.get("info", {})
    teams = info.get("teams", [None, None])
    toss = info.get("toss", {})
    outcome = info.get("outcome", {})
    event = info.get("event", {})
    pom = info.get("player_of_match", [])
    dates = info.get("dates") or [None]

    conn.execute("""
        INSERT INTO matches
        (match_id, data_version, city, venue, match_type, gender, season, date,
         team1, team2, toss_winner, toss_decision, result, winner, player_of_match, event_name)
        VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
        ON CONFLICT(match_id) DO UPDATE SET date = excluded.date
    """, (
        match_id,
        data.get("meta", {}).get("data_version"),
        info.get("city"),
        info.get("venue"),
        info.get("match_type"),
        info.get("gender"),
        str(info.get("season")),
        dates[0],
        teams[0] if len(teams) > 0 else None,
        teams[1] if len(teams) > 1 else None,
        toss.get("winner"),
        toss.get("decision"),
        outcome.get("result"),
        outcome.get("winner"),
        ", ".join(pom) if pom else None,
        event.get("name"),
    ))


def process_innings(conn, match_id, innings_number, innings_data):
    batting_team = innings_data.get("team")
    # per-player accumulators for tier 2
    batters = {}

    for over_data in innings_data.get("overs", []):
        over_number = over_data.get("over")
        for ball_index, delivery in enumerate(over_data.get("deliveries", [])):
            batter     = delivery.get("batter")
            bowler     = delivery.get("bowler")
            non_striker = delivery.get("non_striker")
            runs       = delivery.get("runs", {})
            runs_batter  = runs.get("batter", 0)
            runs_extras  = runs.get("extras", 0)
            runs_total   = runs.get("total", 0)
            actual_del   = delivery.get("actual_delivery")

            # per-delivery extras breakdown, from Cricsheet's extras object
            extras = delivery.get("extras") or {}
            wide   = int(extras.get("wides", 0) or 0)
            noball = int(extras.get("noballs", 0) or 0)
            bye    = int(extras.get("byes", 0) or 0)
            legbye = int(extras.get("legbyes", 0) or 0)
            penalty = int(extras.get("penalty", 0) or 0)

            # wicket fields (take first wicket if multiple)
            wickets = delivery.get("wickets", [])
            wicket_kind  = None
            player_out   = None
            fielders_str = None
            if wickets:
                w = wickets[0]
                wicket_kind  = w.get("kind")
                player_out   = w.get("player_out")
                fielder_names = [f.get("name") for f in w.get("fielders", [])]
                fielders_str  = ", ".join(fielder_names) if fielder_names else None

            # insert tier 3 row; on re-ingest, refresh the extras columns of
            # rows that already exist so an older database can be backfilled
            conn.execute("""
                INSERT INTO tier3_ball_by_ball
                (match_id, innings_number, over_number, ball_number, actual_delivery,
                 batter, bowler, non_striker, runs_batter, runs_extras, runs_total,
                 wicket_kind, player_out, fielders, wide, noball, bye, legbye, penalty)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                ON CONFLICT(match_id, innings_number, over_number, ball_number) DO UPDATE SET
                    wide = excluded.wide,
                    noball = excluded.noball,
                    bye = excluded.bye,
                    legbye = excluded.legbye,
                    penalty = excluded.penalty
            """, (
                match_id, innings_number, over_number, ball_index,
                actual_del, batter, bowler, non_striker,
                runs_batter, runs_extras, runs_total,
                wicket_kind, player_out, fielders_str,
                wide, noball, bye, legbye, penalty
            ))

            # accumulate tier 2 stats per batter
            if batter not in batters:
                batters[batter] = {
                    "runs": 0, "balls": 0, "fours": 0, "sixes": 0,
                    "not_out": 1, "dismissal_kind": None, "dismissed_by": None
                }
            b = batters[batter]
            b["runs"]  += runs_batter
            # A wide is not a ball faced; no-balls and byes/leg-byes are.
            if wide == 0:
                b["balls"] += 1
            if runs_batter == 4:
                b["fours"] += 1
            if runs_batter == 6:
                b["sixes"] += 1

            # mark dismissal — check player_out, not just batter,
            # because run outs can dismiss the non-striker
            if wickets:
                for w in wickets:
                    out_player = w.get("player_out")
                    if out_player and out_player in batters:
                        batters[out_player]["not_out"] = 0
                        batters[out_player]["dismissal_kind"] = w.get("kind")
                        batters[out_player]["dismissed_by"] = bowler

    # insert tier 2 rows for this innings
    for player_id, stats in batters.items():
        conn.execute("""
            INSERT OR REPLACE INTO tier2_match_innings VALUES (?,?,?,?,?,?,?,?,?,?,?)
        """, (
            match_id, innings_number, batting_team, player_id,
            stats["runs"], stats["balls"], stats["fours"], stats["sixes"],
            stats["not_out"], stats["dismissal_kind"], stats["dismissed_by"]
        ))


def ingest_file(conn, filepath):
    with open(filepath, "r", encoding="utf-8") as f:
        data = json.load(f)

    match_id = derive_match_id(data.get("info", {}))
    insert_match(conn, match_id, data)

    for i, innings in enumerate(data.get("innings", [])):
        process_innings(conn, match_id, i, innings)

    conn.commit()


def ingest_all(matches_dir):
    conn = sqlite3.connect(DB_PATH)
    init_db(conn)

    files = list(Path(matches_dir).glob("*.json"))
    print(f"Found {len(files)} match files")

    for i, filepath in enumerate(files):
        try:
            ingest_file(conn, filepath)
            if (i + 1) % 100 == 0:
                print(f"  {i + 1}/{len(files)} processed")
        except Exception as e:
            print(f"  ERROR in {filepath.name}: {e}")

    conn.close()
    print("Done.")
def derive_match_id(info):
    teams = sorted(info.get("teams", []))
    dates = info.get("dates", ["unknown"])
    venue = info.get("venue", "unknown")
    raw = f"{teams[0]}__{teams[1]}__{dates[0]}__{venue}"
    return raw.lower().replace(" ", "_")


if __name__ == "__main__":
    ingest_all(MATCHES_DIR)
