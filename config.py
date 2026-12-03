"""Runtime settings, all overridable from the environment.

The app reads exactly one database (now hosted on Turso) and never writes to
disk, so a deployment only needs the code, the static/template folders,
TURSO_DB_URL, TURSO_AUTH_TOKEN and GEMINI_API_KEY.
"""

import os

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

# Turso (libSQL) database URL. Defaults to the Cricnuffy production database.
TURSO_DB_URL = os.environ.get(
    "TURSO_DB_URL",
    "libsql://cricket-venkatcv.aws-ap-south-1.turso.io",
)
TURSO_AUTH_TOKEN = os.environ.get("TURSO_AUTH_TOKEN")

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
    """Fail loudly at startup when the Turso database cannot be reached."""
    if not TURSO_DB_URL:
        raise RuntimeError(
            "TURSO_DB_URL is not set. Set it to your libsql:// Turso URL."
        )
    if not TURSO_AUTH_TOKEN:
        raise RuntimeError(
            "TURSO_AUTH_TOKEN is not set. Set it to your Turso auth token."
        )
    return TURSO_DB_URL
