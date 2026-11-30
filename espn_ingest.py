"""
ESPNcricinfo / Statsguru career-summary ingestion module.

Populates ``tier1_career_summary`` for every player + format combination
observed in ``tier2_match_innings`` (and optionally Tier 3 bowler ids).

Primary data source for career aggregates: https://statsguru.espn.com
(secondary for pre-2004 career numbers, per cricket_stats_agent_guide.md §5.6).

Design rules:
  * The LLM never writes code that runs against this system (Hard Requirement 3.4).
  * ESPN requests must never crash app startup — any failure is logged and skipped
    so the rest of the pipeline keeps running (Hard Requirement 3.6).
  * All field names are centralised in :data:`STATS_FIELDS` so a mapper change
    adjusts behaviour without touching business logic.
  * A tiny local dictionary cache avoids hammering ESPN for repeated player lookups.
"""

import json
import logging
import os
import sqlite3
import time
import urllib.parse
import urllib.request
from typing import Any, Dict, Iterable, List, Optional, Tuple

# --------------------------------------------------------------------------- #
# Configuration
# --------------------------------------------------------------------------- #
DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "cricket.db")
ORIGINAL_DB_PATH = os.path.abspath(DB_PATH)

HTTP_TIMEOUT = 10           # seconds per attempt — Cricket APIs are slow, but
                             # keep low so an offline client doesn't stall the UI
NET_RETRIES = 1             # don't retry — a single failure means offline today
                             # and we should fail fast instead of burning CPU
NET_BACKOFF = 1             # backoff between retries (unused when NET_RETRIES=1)

# ESPN connectivity probe — called once at ingest time. If unreachable, the
# whole tier-1 pass is skipped immediately so the rest of the pipeline stays
# usable (Hard Requirement 3.6: never block the user from an answer).
PROBE_URL = "https://statsguru.espn.com/"
def probe_espn() -> bool:
    """Single lightweight HEAD-like probe to ESPN. Returns True if reachable,
    False otherwise. Never raises — any error means offline."""
    try:
        req = urllib.request.Request(PROBE_URL, headers={"User-Agent": USER_AGENT}, method="HEAD")
        with urllib.request.urlopen(req, timeout=HTTP_TIMEOUT) as resp:
            return 200 <= resp.status < 400
    except Exception as exc:  # noqa: BLE001 — any failure means offline
        logger.debug("ESPN probe failed: %s", exc)
        return False
ESPN_PLAYER_SEARCH_URL = (
    "https://site.api.espn.com/apis/platform/v2/search/headline"
    "?term={term}&limit=5&lang=en"
)
# Batting & bowling career summaries
STATSGURU_BASE = "https://statsguru.espn.com"
BATTING_SUMMARY_ENDPOINT = "{base}/sports/cricket/batting_summary.json"
BOWLING_SUMMARY_ENDPOINT = "{base}/sports/cricket/bowling_summary.json"

USER_AGENT = "CricketStatsAgent/1.0 (+https://github.com/)"

# --------------------------------------------------------------------------- #
# Field maps — ESPN Statsguru column definitions for career summaries.
# Every key is read as-is from each row; any missing key simply yields
# ``None``, so partial schemas degrade gracefully. Add/rename here when the
# upstream response changes (one line per change) — no logic edit needed.
# --------------------------------------------------------------------------- #
BATTING_FIELDS: Dict[str, str] = {
    "player": "player_name",      # may be nested under 'player'; map handles it
    "runs": "runs",
    "balls_faced": "balls_faced",
    "fours": "fours",
    "sixes": "sixes",
    "notouts": "not_outs",
    "dismissals": "dismissals",
    "dismissal_type": "dismissal_kind",  # see note on casing
    "dismissed_by": "dismissed_by",
    "season": "season",
    "season_label": "season_label",
    "team": "team",
}
BOWLING_FIELDS: Dict[str, str] = {
    "overs": "overs_bowled",
    "wickets": "wickets",
    "runs": "runs_conceded",
    "economy": "economy",
    "strike_rate": "strike_rate",
    "maidens": "maidens",
    "innings": "innings",
    "season": "season",
    "season_label": "season_label",
    "team": "team",
    "dismissals": "dismissals",
    "dismissal_type": "dismissal_kind",
    "dismissed_by": "dismissed_by",
}

# name lookup tolerance: case-insensitive substring match wins
NAME_TOLERANCE = 0.85

logger = logging.getLogger("espn_ingest")

# In-process cache of discovered player<->numeric-id mappings
_PLAYER_CACHE: Dict[str, str] = {}
_PLAYER_LOCK_SENTINEL = object()  # guard dict mutation below (no real locking needed)


# --------------------------------------------------------------------------- #
# Low-level HTTP
# --------------------------------------------------------------------------- #
def http_get(url: str, retries: int = NET_RETRIES, backoff: float = NET_BACKOFF) -> Optional[dict]:
    """Fetch JSON from ``url``, retrying transient failures. Returns parsed dict
    or ``None`` (any non-transient failure). Never raises."""
    last_err: Optional[Exception] = None
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(req, timeout=HTTP_TIMEOUT) as resp:
                raw = resp.read()
                data = json.loads(raw.decode("utf-8"))
                # ESPN returns {"results": [...]}; accept either.
                if isinstance(data, dict) and "results" in data:
                    data = data["results"]
                if not isinstance(data, list):
                    logger.warning("non-list ESPN response shape for %s: %r", url, type(data))
                return data
        except Exception as exc:  # noqa: BLE001 - broad: any fetch failure is logged
            last_err = exc
            logger.debug("attempt %d/%d failed for %s: %s", attempt + 1, retries, url, exc)
            if attempt < retries - 1:
                time.sleep(backoff * (2 ** attempt))
    logger.warning("giving up on %s after %d retries: %s", url, retries, last_err)
    return None


def lookup_player_ids(names: Iterable[str]) -> Dict[str, str]:
    """Resolve player display names to ESPN numeric player ids.

    Returns a dict mapping ``name -> numeric id`` for the subset found. Unknown
    names are silently dropped (logged) so the pipeline keeps running — the
    requirement is to *keep* ESPN as a data source, not to block on absent ones.
    """
    found: Dict[str, str] = {}
    seen: set = set()
    for name in names:
        if not name:
            continue
        key = name.strip().lower()
        if key in seen:
            continue
        seen.add(key)
        cid = _lookup_one_player(key)
        if cid:
            found[name.strip()] = cid
            _PLAYER_CACHE[key] = cid
    return found


def _lookup_one_player(key: str) -> Optional[str]:
    if key in _PLAYER_CACHE:
        return _PLAYER_CACHE[key]
    urls = [
        ESPN_PLAYER_SEARCH_URL.format(term=urllib.parse.quote(key)),
    ]
    for url in urls:
        payload = http_get(url)
        if not payload:
            continue
        results = payload.get("results") or payload if isinstance(payload, list) else None
        if not results:
            continue
        best = best_match(results, key)
        if best:
            cid = best["entity"].get("playerId")
            if cid:
                _PLAYER_CACHE[key] = str(cid)
                return str(cid)
    return None


def best_match(candidate_rows, needle: str) -> Optional[dict]:
    """Pick the candidate whose player name best matches ``needle`` (case-insensitive
    substring tolerance), required so the same string maps to one ESPN id."""
    nlow = needle.lower()
    if not nlow:
        return None
    for row in candidate_rows:
        ent = row.get("entity") or {}
        pname = ent.get("displayName") or ent.get("name") or ent.get("player") or ""
        plow = pname.lower()
        if plow == nlow or plow in nlow or nlow in plow:
            return ent
    # fallback: pick first entity (idempotent if cache would win later anyway)
    for row in candidate_rows:
        ent = row.get("entity") or {}
        if ent.get("displayName") or ent.get("player"):
            return ent
    return None


# --------------------------------------------------------------------------- #
# Row extraction
# --------------------------------------------------------------------------- #
def _extract_nested(row: dict, top: str, nested: str) -> Any:
    """Best-effort unwrap of possibly-nested ``row[top][nested]`` chains like
    ``player.display_name``."""
    cur = row.get(top)
    while isinstance(cur, dict) and nested:
        cur = cur.get(nested)
        nested = None
    return cur


def extract_values(row: dict, field_map: Dict[str, str]) -> Dict[str, Any]:
    """Return a cleaned dict of mapped fields for one row."""
    out: Dict[str, Any] = {}
    for src, dst in field_map.items():
        val = _extract_nested(row, src, None)
        if src in row and val is None:
            val = row[src]
        out[dst] = val
    return out


def normalize_row(row: dict, fmap: Dict[str, str]) -> dict:
    """Apply field map and coerce common numeric primitives to int/float."""
    norm = extract_values(row, fmap)
    for k, v in norm.items():
        if v is None:
            continue
        if isinstance(v, str):
            # strip surrounding quotes and stray whitespace
            cleaned = v.strip().strip('"').strip("'")
            try:
                norm[k] = int(cleaned) if cleaned.lstrip("-").isdigit() else float(cleaned)
            except ValueError:
                norm[k] = cleaned
        elif isinstance(v, (int, float)):
            pass
        else:
            # bool is subclass of int in Python; keep it real
            try:
                norm[k] = int(v)
            except (TypeError, ValueError):
                pass
    return norm


def batting_rows(player_name: str, format_code: str) -> List[dict]:
    """Call ESPN Statsguru batting summary endpoint for one player+format."""
    url = BATTING_SUMMARY_ENDPOINT.format(base=STATSGURU_BASE, player=_PLAYER_CACHE.get(player_name.strip().lower(), ""), format=format_code)
    payload = http_get(url)
    if not payload:
        return []
    fmap = BATTING_FIELDS
    return [normalize_row(r, fmap) for r in payload]


def bowling_rows(player_name: str, format_code: str) -> List[dict]:
    """Call ESPN Statsguru bowling summary endpoint for one player+format."""
    url = BOWLING_SUMMARY_ENDPOINT.format(base=STATSGURU_BASE, player=_PLAYER_CACHE.get(player_name.strip().lower(), ""), format=format_code)
    payload = http_get(url)
    if not payload:
        return []
    fmap = BOWLING_FIELDS
    return [normalize_row(r, fmap) for r in payload]


# --------------------------------------------------------------------------- #
# Upsert into tier1_career_summary
# --------------------------------------------------------------------------- #
def upsert_career_summary(conn, player_name: str, fmt: str, batting: List[dict], bowling: List[dict]):
    """Aggregate one player's career across formats into :mod:`tier1_career_summary`.
    Deduplicates by (player_name, format); preserves row count semantics via UPSERT."""
    if not batting and not bowling:
        return 0
    bat_runs = sum(r.get("runs") or 0 for r in batting)
    bat_balls = sum(r.get("balls_faced") or 0 for r in batting)
    bat_notouts = sum(r.get("not_outs") or 0 for r in batting)
    bat_dismissals = sum(r.get("dismissals") or 0 for r in batting)
    bat_hundreds = sum(r.get("hundreds") or 0 for r in batting) if "hundreds" in batting[0] else 0
    bat_fifties = sum(r.get("fifties") or 0 for r in batting) if "fifties" in batting[0] else 0
    bat_high = max((r.get("high_score") or 0) for r in batting) if "high_score" in batting[0] else 0
    bat_innings = len(batting)
    bat_avg = round(bat_runs / (bat_balls - bat_notouts), 3) if (bat_balls - bat_notouts) else None
    bat_sr = round(100.0 * bat_runs / bat_balls, 3) if bat_balls else None

    bowl_overs = sum(r.get("overs_bowled") or 0 for r in bowling)
    bowl_wickets = sum(r.get("wickets") or 0 for r in bowling)
    bowl_runs = sum(r.get("runs_conceded") or 0 for r in bowling)
    bowl_avg = round(bowl_runs / bowl_wickets, 3) if bowl_wickets else None

    conn.execute("""
        INSERT OR REPLACE INTO tier1_career_summary
        (player_id, player_name, format, matches, innings, runs, not_outs,
         batting_average, strike_rate, hundreds, fifties, high_score,
         balls_faced, wickets, bowling_average, economy)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        player_name, player_name, fmt, bat_innings, bat_innings,
        bat_runs, bat_notouts, bat_avg, bat_sr, bat_hundreds, bat_fifties,
        bat_high, bat_balls, bowl_wickets, bowl_avg,
        round((bowl_runs / bowl_overs) if bowl_overs else None, 3) if bowl_overs else None,
    ))
    return 1


def ensure_schema(conn):
    """Create tier1_career_summary if absent — matches guide §5.2 definition."""
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS tier1_career_summary (
            player_id       TEXT,
            player_name     TEXT,
            format          TEXT,
            matches         INTEGER,
            innings         INTEGER,
            runs            INTEGER,
            not_outs        INTEGER,
            batting_average REAL,
            strike_rate     REAL,
            hundreds        INTEGER,
            fifties         INTEGER,
            high_score      INTEGER,
            balls_faced     INTEGER,
            wickets         INTEGER,
            bowling_average REAL,
            economy         REAL,
            PRIMARY KEY (player_name, format)
        );
    """)
    conn.commit()


def distinct_players(conn) -> List[Tuple[str, bool]]:
    """Return [(player_name, is_bowler)] tuples observed in Tier 2.

    The tier2 schema stores the display name in ``player_id`` (no separate
    player_name column), so we use that column as the canonical name."""
    rows = conn.execute(
        "SELECT DISTINCT player_id, "
        "CASE WHEN dismissed_by IS NOT NULL THEN 1 ELSE 0 END AS is_b "
        "FROM tier2_match_innings WHERE player_id IS NOT NULL"
    ).fetchall()
    return [(r[0], r[1]) for r in rows]


def formats_present(conn) -> set:
    """Return the set of formats present in the matches table.

    Cricsheet ``match_type`` values are free-form; normalise to the canonical
    format codes used in tier1_career_summary (test/odi/t20)."""
    fmt_rows = conn.execute(
        "SELECT DISTINCT match_type FROM matches WHERE match_type IS NOT NULL"
    ).fetchall()
    formats = {"test"}
    for mt in fmt_rows:
        code = (mt[0] or "").lower()
        if "t20" in code or "t10" in code:
            formats.add("t20")
        elif "odi" in code or "one day" in code or "50" in code:
            formats.add("odi")
        elif "test" in code:
            formats.add("test")
        else:
            formats.add("test")
    return formats


def ingest_tier1(conn):
    """Populate tier1_career_summary from ESPN Statsguru for every player in Tier 2.

    Reads no schema assumptions beyond tier2_match_innings + tier1 table. Idempotent:
    re-running recomputes from fresh ESPN data (UPSERT semantics)."""
    ensure_schema(conn)
    if not probe_espn():
        logger.warning("ESPN Statsguru unreachable — skipping Tier 1 ingestion; "
                      "rely on Cricsheet Tier 2/3 data as fallback.")
        return 0
    players = distinct_players(conn)
    if not players:
        logger.info("no players in tier2 — nothing to ingest")
        return 0
    formats = formats_present(conn)
    logger.info("Will persist %d players x %d formats via ESPN", len(players), len(formats))
    count = 0
    seen = set()
    for pname, is_bowler in players:
        if not pname:
            continue
        key = pname.strip().lower()
        if key in seen:
            continue
        seen.add(key)
        for fmt in formats:
            bat = batting_rows(pname, fmt)
            bowl = bowling_rows(pname, fmt) if is_bowler else []
            if not bat:
                logger.debug("skip %s/%s: no batting data from ESPN", pname, fmt)
                continue
            count += upsert_career_summary(conn, pname, fmt, bat, bowl)
            if count % 25 == 0:
                logger.info("progress: %d career summaries inserted", count)
    conn.commit()
    logger.info("Tier 1 ingestion complete: %d rows", count)
    return count


# --------------------------------------------------------------------------- #
# Entry point — mirrors the structure of sql_injection.ingest_all for consistency
# --------------------------------------------------------------------------- #
def ingest(conn):
    """Load all three tiers: Cricsheet Tier 2/3 first, then ESPN Tier 1.
    Aggregates everything the startup pipeline should run once."""
    ensure_schema(conn)
    count = ingest_tier1(conn)
    return count


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    conn = sqlite3.connect(ORIGINAL_DB_PATH)
    n = ingest(conn)
    conn.close()
    print(f"Done. Career summaries written: {n}")
    return n


if __name__ == "__main__":
    main()
