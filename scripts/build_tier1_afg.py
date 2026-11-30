"""Build the Afghanistan Test Tier 1 table in ``afg_tests.db``.

Cricsheet withholds men's Afghanistan matches (see its README), so ``cricket.db``
has no AFG Tests and ``build_tier1_espn.py`` cannot seed these players. Instead
the player list comes from Statsguru's team filter, which also supplies the ESPN
player ids directly - no name matching, no namesake guessing.

Because there is no Cricsheet scorecard name for these players, ``player_id`` is
the ESPN numeric id as TEXT (e.g. ``'533956'`` for Rahmat Shah). Future AFG
Tier 2/3 rows use the same ids, so the overlay joins on that key.

Writes ``afg_tests.db`` only; ``cricket.db`` and ``tier1_espn.db`` are untouched.

Usage:
    python scripts/build_tier1_afg.py                 # build/refresh, team 40
    python scripts/build_tier1_afg.py --resume        # skip rows already present
    python scripts/build_tier1_afg.py --limit 5       # smoke test
"""

from __future__ import annotations

import argparse
import logging
import re
import sqlite3
import sys
import tempfile
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from build_tier1_espn import (  # noqa: E402 - sibling script
    COLUMNS,
    FORMAT,
    REQUEST_PAUSE,
    build_row,
    create_schema,
    fetch_career,
    insert_row,
)

ROOT = Path(__file__).resolve().parent.parent
OUT_DB = ROOT / "afg_tests.db"

STATSGURU_CLASS = 1            # 1 = Test
AFGHANISTAN_TEAM_ID = 40       # Statsguru team id
STATSGURU_TEAM_STATS = (
    "https://stats.espncricinfo.com/ci/engine/stats/index.html"
    "?class={cls};team={team};template=results;type={kind}"
)
PLAYER_LINK = re.compile(r'<a href="/ci/content/player/(\d+)\.html"[^>]*>([^<]+)</a>')
DATA_ROW = re.compile(r'<tr class="data1">.*?</tr>', re.S)

log = logging.getLogger("build_tier1_afg")


def fetch_html(url: str, retries: int = 3) -> str:
    last_error: Exception | None = None
    for attempt in range(retries):
        try:
            request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(request, timeout=30) as response:
                return response.read().decode("utf-8", "ignore")
        except Exception as exc:  # noqa: BLE001 - retry transient Statsguru failures
            last_error = exc
            time.sleep(1.5 * (attempt + 1))
    raise last_error  # type: ignore[misc]


def team_players(team_id: int) -> dict[str, str]:
    """ESPN id -> display name, from the team's batting and bowling stats pages.

    Both pages are read because a player can appear in only one of them, and the
    union is every cricketer who has played a Test for the side.
    """
    players: dict[str, str] = {}
    for kind in ("batting", "bowling"):
        html = fetch_html(
            STATSGURU_TEAM_STATS.format(cls=STATSGURU_CLASS, team=team_id, kind=kind)
        )
        rows = DATA_ROW.findall(html)
        for row in rows:
            match = PLAYER_LINK.search(row)
            if match:
                espn_id, name = match.group(1), match.group(2).strip()
                players.setdefault(espn_id, name)
        log.info("%s page: %d rows, %d players so far", kind, len(rows), len(players))
    return players


def fetch_player(espn_id: str, name: str, tmp_parent: str) -> dict:
    from espncricinfo.player import Player

    player = Player(espn_id)
    with tempfile.TemporaryDirectory(dir=tmp_parent) as tmp_dir:
        tmp = Path(tmp_dir)
        batting = fetch_career(player, "batting", tmp)
        bowling = fetch_career(player, "bowling", tmp)
    if not batting and not bowling:
        raise LookupError(f"no Test records for id {espn_id}")

    row = build_row(espn_id, espn_id, ["Afghanistan"], batting, bowling)
    row["player_name"] = name
    time.sleep(REQUEST_PAUSE)
    return row


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--team", type=int, default=AFGHANISTAN_TEAM_ID)
    parser.add_argument("--db", default=str(OUT_DB))
    parser.add_argument("--resume", action="store_true", help="skip rows already present")
    parser.add_argument("--limit", type=int, help="stop after N new players")
    parser.add_argument("--workers", type=int, default=4)
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        datefmt="%H:%M:%S",
    )

    db_path = Path(args.db)
    players = team_players(args.team)
    log.info("Statsguru team %d: %d Test players", args.team, len(players))

    out = sqlite3.connect(db_path)
    create_schema(out)

    already: set[str] = set()
    if args.resume and db_path.exists():
        already = {
            row[0] for row in out.execute("SELECT player_id FROM tier1_career_summary")
        }
    todo = [(espn_id, name) for espn_id, name in sorted(players.items()) if espn_id not in already]
    if args.limit is not None:
        todo = todo[: args.limit]
    log.info("%d players queued (%d already present)", len(todo), len(already))

    written = failed = 0
    started = time.time()
    with tempfile.TemporaryDirectory(prefix="espn_afg_tier1_") as tmp_parent:
        with ThreadPoolExecutor(max_workers=max(1, args.workers)) as pool:
            futures = {
                pool.submit(fetch_player, espn_id, name, tmp_parent): (espn_id, name)
                for espn_id, name in todo
            }
            for index, future in enumerate(as_completed(futures), 1):
                espn_id, name = futures[future]
                try:
                    insert_row(out, future.result())
                    out.commit()
                    written += 1
                except Exception as exc:  # noqa: BLE001 - one bad player must not stop the run
                    failed += 1
                    log.warning("FAILED %s (espn %s): %s", name, espn_id, exc)
                if index % 10 == 0:
                    log.info(
                        "progress %d/%d | written %d | failed %d | %.1f min",
                        index, len(todo), written, failed, (time.time() - started) / 60,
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
        total, db_path.name, with_runs, with_wkts, failed, (time.time() - started) / 60,
    )
    return 0 if total else 1


if __name__ == "__main__":
    sys.exit(main())
