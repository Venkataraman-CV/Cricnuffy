"""Build a fresh, isolated Test-only Tier 1 table from ESPN Statsguru.

Source: ``python-espncricinfo`` (``Player.get_career_averages``), which fetches
the Statsguru career-averages page for a player and writes it as CSV. Only the
``overall`` row is kept, so each player yields one Test career row.

Identity: Cricsheet's ``people.csv`` register maps our Tier 2/3 player names to
ESPN numeric ids. ``player_id`` stays the Cricsheet scorecard name so the table
joins straight to ``tier2_match_innings`` / ``tier3_ball_by_ball``.

Writes ``tier1_espn.db`` only. ``cricket.db`` and ``tier1_test.db`` are opened
read-only (as a source of player names + country) and never modified.

Usage:
    python scripts/build_tier1_espn.py            # fresh rebuild
    python scripts/build_tier1_espn.py --resume   # keep existing rows, fill gaps
"""

from __future__ import annotations

import argparse
import csv
import logging
import re
import sqlite3
import sys
import tempfile
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CRICKET_DB = ROOT / "cricket.db"
OUT_DB = ROOT / "tier1_espn.db"
PEOPLE_CSV = ROOT / "data" / "cricsheet_people.csv"
PEOPLE_URL = "https://cricsheet.org/register/people.csv"

FORMAT = "test"
STATSGURU_CLASS = 1          # 1 = Test
REQUEST_PAUSE = 0.1          # seconds between players, to stay polite
FETCH_RETRIES = 2

log = logging.getLogger("build_tier1_espn")

COLUMNS = [
    ("player_id", "TEXT"),
    ("player_name", "TEXT"),
    ("country", "TEXT"),
    ("other_countries", "TEXT"),
    ("format", "TEXT"),
    ("matches", "INTEGER"),
    ("innings", "INTEGER"),
    ("runs", "INTEGER"),
    ("not_outs", "INTEGER"),
    ("batting_average", "REAL"),
    ("strike_rate", "REAL"),
    ("hundreds", "INTEGER"),
    ("fifties", "INTEGER"),
    ("high_score", "INTEGER"),
    ("balls_faced", "INTEGER"),
    ("wickets", "INTEGER"),
    ("bowling_average", "REAL"),
    ("economy", "REAL"),
    ("balls_bowled", "INTEGER"),
    ("runs_conceded", "INTEGER"),
    ("bowling_strike_rate", "REAL"),
    ("best_bowling_innings", "TEXT"),
    ("five_wicket_hauls", "INTEGER"),
    ("espn_id", "TEXT"),
    ("source", "TEXT"),
    ("fetched_at", "TEXT"),
]


# --------------------------------------------------------------------------- #
# Cricsheet identity
# --------------------------------------------------------------------------- #
def ensure_people_csv() -> Path:
    if not PEOPLE_CSV.exists():
        PEOPLE_CSV.parent.mkdir(parents=True, exist_ok=True)
        log.info("downloading Cricsheet people register -> %s", PEOPLE_CSV)
        urllib.request.urlretrieve(PEOPLE_URL, PEOPLE_CSV)
    return PEOPLE_CSV


def load_people() -> dict[str, list[str]]:
    """Cricsheet name -> candidate ESPN ids, keyed by ``name`` and ``unique_name``.

    Cricsheet's register has several people per plain name (``RP Singh`` maps
    first to a women's player, ``CJ Anderson`` to a non-Test namesake), and our
    scorecards only carry that plain name. So every candidate is kept and the
    fetcher takes the first id that actually has Test records.
    """
    mapping: dict[str, list[str]] = {}
    with ensure_people_csv().open(newline="", encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            espn_id = (row.get("key_cricinfo") or "").strip()
            if not espn_id.isdigit():
                continue
            for key in (row.get("name"), row.get("unique_name")):
                if key:
                    ids = mapping.setdefault(key.strip(), [])
                    if espn_id not in ids:
                        ids.append(espn_id)
    return mapping


def test_players(conn: sqlite3.Connection) -> list[str]:
    """Every player who batted or bowled in our Cricsheet Test set."""
    names = {
        row[0]
        for row in conn.execute(
            """
            SELECT DISTINCT t.player_id
            FROM tier2_match_innings t
            JOIN matches m USING (match_id)
            WHERE m.match_type = 'Test' AND t.player_id IS NOT NULL
            """
        )
    }
    names |= {
        row[0]
        for row in conn.execute(
            """
            SELECT DISTINCT b.bowler
            FROM tier3_ball_by_ball b
            JOIN matches m USING (match_id)
            WHERE m.match_type = 'Test' AND b.bowler IS NOT NULL
            """
        )
    }
    return sorted(n for n in names if n)


# Composite sides in ``matches`` that are not anybody's country. The 2005
# ICC World XI Super Series Test is the only one in this dataset.
NON_COUNTRIES = {"ICC World XI", "World XI", "Asia XI", "Africa XI"}


def player_countries(conn: sqlite3.Connection) -> dict[str, list[str]]:
    """Every Test side each player appeared for, most frequent first.

    A handful of players turned out for two countries (Ballance: England then
    Zimbabwe, Moor: Zimbabwe then Ireland, Rankin: Ireland then England), so all
    sides are kept rather than just the first.
    """
    rows = conn.execute(
        """
        SELECT t.player_id, t.batting_team, COUNT(*) AS n
        FROM tier2_match_innings t
        JOIN matches m USING (match_id)
        WHERE m.match_type = 'Test' AND t.player_id IS NOT NULL
          AND t.batting_team IS NOT NULL
        GROUP BY t.player_id, t.batting_team
        ORDER BY t.player_id, n DESC
        """
    )
    counts: dict[str, dict[str, int]] = {}
    for name, team, n in rows:
        if team in NON_COUNTRIES:
            continue
        per = counts.setdefault(name, {})
        per[team] = per.get(team, 0) + n

    # Bowlers who never batted have no Tier 2 innings, so fall back to their
    # bowling side: in each innings the bowler plays for the team *not* batting.
    bowling_rows = conn.execute(
        """
        SELECT b.bowler,
               CASE WHEN t.batting_team = m.team1 THEN m.team2 ELSE m.team1 END AS team,
               COUNT(*) AS n
        FROM tier3_ball_by_ball b
        JOIN matches m USING (match_id)
        JOIN (
            SELECT DISTINCT match_id, innings_number, batting_team FROM tier2_match_innings
        ) t ON t.match_id = b.match_id AND t.innings_number = b.innings_number
        WHERE m.match_type = 'Test' AND b.bowler IS NOT NULL AND t.batting_team IS NOT NULL
        GROUP BY b.bowler, team
        ORDER BY b.bowler, n DESC
        """
    )
    for name, team, n in bowling_rows:
        if team in NON_COUNTRIES:
            continue
        per = counts.setdefault(name, {})
        per[team] = per.get(team, 0) + n

    return {
        name: [team for team, _ in sorted(per.items(), key=lambda kv: (-kv[1], kv[0]))]
        for name, per in counts.items()
    }


# --------------------------------------------------------------------------- #
# Statsguru parsing
# --------------------------------------------------------------------------- #
def parse_number(value: str | None) -> int | float | None:
    if value is None:
        return None
    text = value.strip().replace(",", "")
    if text in {"", "-", "--", "—", "n/a"}:
        return None
    try:
        return int(text)
    except ValueError:
        try:
            return float(text)
        except ValueError:
            return None


def parse_high_score(value: str | None) -> int | None:
    if not value:
        return None
    match = re.match(r"^\s*(\d+)", value)
    return int(match.group(1)) if match else None


def overs_to_balls(value: str | None) -> int | None:
    """Cricket overs notation: 7339.5 means 7339 overs and 5 balls."""
    if not value:
        return None
    text = value.strip()
    if text in {"", "-", "--"}:
        return None
    whole, _, frac = text.partition(".")
    try:
        balls = int(whole) * 6 + (int(frac) if frac else 0)
    except ValueError:
        return None
    return balls if balls > 0 else None


def read_overall_row(csv_path: Path) -> dict[str, str]:
    """Return the ``overall`` data row keyed by its own header.

    Statsguru omits whole columns for players without that data (Bradman has no
    BF/SR/4s/6s), so the header is the only reliable schema.
    """
    with csv_path.open(newline="", encoding="utf-8") as fh:
        rows = list(csv.reader(fh))
    if len(rows) < 2:
        return {}
    header = [cell.strip() for cell in rows[0]]
    for row in rows[1:]:
        record = dict(zip(header, row))
        if any(str(cell).strip().lower() == "overall" for cell in row[:3]):
            return record
    return {}


def fetch_career(player, data_type: str, out_dir: Path) -> dict[str, str]:
    path = out_dir / f"{player.player_id}_{data_type}.csv"
    last_error: Exception | None = None
    for attempt in range(FETCH_RETRIES):
        try:
            player.get_career_averages(
                file_name=str(path), match_format=STATSGURU_CLASS, data_type=data_type
            )
            return read_overall_row(path)
        except Exception as exc:  # noqa: BLE001 - retry transient ESPN failures
            last_error = exc
            time.sleep(1.5 * (attempt + 1))
    raise last_error  # type: ignore[misc]


def build_row(
    cricsheet_name: str, espn_id: str, countries: list[str], batting: dict, bowling: dict
) -> dict:
    matches = parse_number(batting.get("Mat")) or parse_number(bowling.get("Mat"))
    innings = parse_number(batting.get("Inns"))
    not_outs = parse_number(batting.get("NO"))
    runs = parse_number(batting.get("Runs"))
    balls_faced = parse_number(batting.get("BF"))
    if balls_faced is None:
        balls_faced = parse_number(batting.get("Balls"))

    batting_average = parse_number(batting.get("Ave"))
    if batting_average is None and runs is not None and innings is not None and not_outs is not None:
        outs = innings - not_outs
        batting_average = round(runs / outs, 2) if outs else None
    strike_rate = parse_number(batting.get("SR"))
    if strike_rate is None and runs is not None and balls_faced:
        strike_rate = round(100 * runs / balls_faced, 2)

    wickets = parse_number(bowling.get("Wkts"))
    runs_conceded = parse_number(bowling.get("Runs"))
    balls_bowled = overs_to_balls(bowling.get("Overs"))
    if balls_bowled is None:
        balls_bowled = parse_number(bowling.get("Balls"))
    if not balls_bowled:
        balls_bowled = None

    return {
        "player_id": cricsheet_name,
        "player_name": None,  # filled from Player.name by caller
        "country": countries[0] if countries else None,
        "other_countries": "; ".join(countries[1:]) or None,
        "format": FORMAT,
        "matches": matches,
        "innings": innings,
        "runs": runs,
        "not_outs": not_outs,
        "batting_average": batting_average,
        "strike_rate": strike_rate,
        "hundreds": parse_number(batting.get("100")),
        "fifties": parse_number(batting.get("50")),
        "high_score": parse_high_score(batting.get("HS")),
        "balls_faced": int(balls_faced) if isinstance(balls_faced, float) else balls_faced,
        "wickets": wickets,
        "bowling_average": parse_number(bowling.get("Ave")),
        "economy": parse_number(bowling.get("Econ")),
        "balls_bowled": balls_bowled,
        "runs_conceded": runs_conceded,
        "bowling_strike_rate": parse_number(bowling.get("SR")),
        "best_bowling_innings": (bowling.get("BBI") or "").strip() or None,
        "five_wicket_hauls": parse_number(bowling.get("5")),
        "espn_id": espn_id,
        "source": "espn_statsguru",
        "fetched_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }


# --------------------------------------------------------------------------- #
# Database
# --------------------------------------------------------------------------- #
def create_schema(conn: sqlite3.Connection) -> None:
    ddl = ",\n            ".join(f"{name} {typ}" for name, typ in COLUMNS)
    conn.execute(
        f"CREATE TABLE IF NOT EXISTS tier1_career_summary (\n            {ddl},\n"
        "            PRIMARY KEY (player_id, format)\n        )"
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_tier1_espn_name "
        "ON tier1_career_summary (player_name)"
    )
    # Older builds lack newer columns; add them in place on --resume.
    existing = {row[1] for row in conn.execute("PRAGMA table_info(tier1_career_summary)")}
    for name, typ in COLUMNS:
        if name not in existing:
            conn.execute(f"ALTER TABLE tier1_career_summary ADD COLUMN {name} {typ}")
            log.info("added column %s to existing table", name)
    conn.commit()


def fetch_player(
    name: str, espn_ids: list[str], countries: list[str], tmp_parent: str
) -> dict:
    """Fetch one player's two Statsguru pages and return a table row.

    Candidate ids for a shared name are tried in register order until one has
    Test records; a namesake with no Tests yields an empty overall row.
    """
    from espncricinfo.player import Player

    for espn_id in espn_ids:
        player = Player(espn_id)
        with tempfile.TemporaryDirectory(dir=tmp_parent) as tmp_dir:
            tmp = Path(tmp_dir)
            batting = fetch_career(player, "batting", tmp)
            bowling = fetch_career(player, "bowling", tmp)
        if not batting and not bowling:
            continue
        row = build_row(name, espn_id, countries, batting, bowling)
        row["player_name"] = player.name
        time.sleep(REQUEST_PAUSE)
        return row

    raise LookupError(f"no Test records for any of ids {espn_ids}")


def insert_row(conn: sqlite3.Connection, row: dict) -> None:
    names = [name for name, _ in COLUMNS]
    placeholders = ", ".join("?" for _ in names)
    conn.execute(
        f"INSERT OR REPLACE INTO tier1_career_summary ({', '.join(names)}) "
        f"VALUES ({placeholders})",
        [row[name] for name in names],
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--resume", action="store_true", help="keep existing rows")
    parser.add_argument("--limit", type=int, help="stop after N new players (smoke test)")
    parser.add_argument("--workers", type=int, default=4, help="parallel ESPN fetches")
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        datefmt="%H:%M:%S",
    )

    if OUT_DB.exists() and not args.resume:
        OUT_DB.unlink()
        log.info("removed existing %s for a fresh build", OUT_DB.name)

    people = load_people()
    source = sqlite3.connect(f"file:{CRICKET_DB}?mode=ro", uri=True)
    names = test_players(source)
    countries = player_countries(source)
    source.close()
    log.info("Cricsheet Test players: %d", len(names))

    unmapped = [n for n in names if n not in people]
    mapped = [n for n in names if n in people]
    if unmapped:
        log.warning("not in Cricsheet register: %d %s", len(unmapped), unmapped[:10])

    out = sqlite3.connect(OUT_DB)
    create_schema(out)
    if args.resume:
        # Rows with no Test figures are retried: they usually mean a namesake
        # id was picked and a later candidate has the real career.
        repaired = out.execute(
            "DELETE FROM tier1_career_summary WHERE matches IS NULL"
        ).rowcount
        out.commit()
        if repaired:
            log.info("dropped %d empty rows for retry", repaired)
    already = {
        row[0] for row in out.execute("SELECT player_id FROM tier1_career_summary")
    }
    backfilled = out.executemany(
        "UPDATE tier1_career_summary SET country = ?, other_countries = ? "
        "WHERE player_id = ?",
        [
            (teams[0], "; ".join(teams[1:]) or None, name)
            for name, teams in countries.items()
            if name in already
        ],
    ).rowcount
    out.commit()
    if backfilled:
        log.info("refreshed country for %d existing rows", backfilled)

    todo = [n for n in mapped if n not in already]
    if args.limit is not None:
        todo = todo[: args.limit]
    log.info("%d players queued (%d already present)", len(todo), len(already))

    written = failed = 0
    started = time.time()
    with tempfile.TemporaryDirectory(prefix="espn_tier1_") as tmp_parent:
        with ThreadPoolExecutor(max_workers=max(1, args.workers)) as pool:
            futures = {
                pool.submit(
                    fetch_player, name, people[name], countries.get(name, []), tmp_parent
                ): name
                for name in todo
            }
            for index, future in enumerate(as_completed(futures), 1):
                name = futures[future]
                try:
                    insert_row(out, future.result())
                    out.commit()
                    written += 1
                except Exception as exc:  # noqa: BLE001 - one bad player must not stop the run
                    failed += 1
                    log.warning("FAILED %s (espn %s): %s", name, "/".join(people[name]), exc)
                if index % 25 == 0:
                    elapsed = time.time() - started
                    log.info(
                        "progress %d/%d | written %d | failed %d | %.1f min",
                        index, len(todo), written, failed, elapsed / 60,
                    )

    total = out.execute("SELECT COUNT(*) FROM tier1_career_summary").fetchone()[0]
    with_runs = out.execute(
        "SELECT COUNT(*) FROM tier1_career_summary WHERE runs IS NOT NULL"
    ).fetchone()[0]
    with_wkts = out.execute(
        "SELECT COUNT(*) FROM tier1_career_summary WHERE wickets IS NOT NULL"
    ).fetchone()[0]
    out.close()

    log.info(
        "done: %d rows in %s (%d with batting, %d with bowling, %d failed, %.1f min)",
        total, OUT_DB.name, with_runs, with_wkts, failed, (time.time() - started) / 60,
    )
    return 0 if total else 1


if __name__ == "__main__":
    sys.exit(main())
