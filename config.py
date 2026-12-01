"""Runtime settings, all overridable from the environment.

The app reads exactly one database and never writes to disk, so a deployment
only needs the code, the static/template folders, cricket.db and
GEMINI_API_KEY.
"""

import os

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

# The consolidated database: Tier 1 career summaries, Tier 2 innings and
# Tier 3 ball-by-ball data all live in this one file.
DB_PATH = os.path.abspath(
    os.environ.get("CRICNUFFY_DB", os.path.join(BASE_DIR, "cricket.db"))
)

# Where `python chart_renderer.py`-style CLI runs write standalone chart pages.
# The web app serves Plotly's bundle straight from the package and never writes
# here, so a read-only deployment does not need this directory.
CHART_DIR = os.path.abspath(
    os.environ.get("CRICNUFFY_CHART_DIR", os.path.join(BASE_DIR, "charts"))
)

HOST = os.environ.get("HOST", "127.0.0.1")
PORT = int(os.environ.get("PORT", "5000"))
DEBUG = os.environ.get("CRICNUFFY_DEBUG", "").strip().lower() in {"1", "true", "yes"}

# Rate limiting for the /ask endpoint (IP-based, in-memory sliding window).
# Disabled when running behind a proxy where all requests share one IP.
RATELIMIT_ENABLED = os.environ.get("RATELIMIT_ENABLED", "1").strip().lower() in {
    "1",
    "true",
    "yes",
}
RATELIMIT_MAX = int(os.environ.get("RATELIMIT_MAX", "30"))
RATELIMIT_WINDOW = int(os.environ.get("RATELIMIT_WINDOW", "60"))


def require_database():
    """Fail loudly at startup when the database is missing, not on first ask."""
    if not os.path.isfile(DB_PATH):
        raise RuntimeError(
            f"Database not found at {DB_PATH}. Set CRICNUFFY_DB to point at cricket.db."
        )
    return DB_PATH
