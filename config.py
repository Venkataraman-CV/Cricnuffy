"""Runtime settings, all overridable from the environment.

The app reads exactly one database (now hosted on Turso) and never writes to
disk, so a deployment only needs the code, the static/template folders,
TURSO_DB_URL, TURSO_AUTH_TOKEN and GEMINI_API_KEY.
"""

import os

BASE_DIR = os.path.dirname(os.path.abspath(__file__))


def _http_url(url):
    """Turn a Turso libsql/ws URL into its HTTP endpoint.

    The libsql client dials libsql:// and ws:// URLs as WebSockets, and the
    WebSocket handshake to Turso is rejected (HTTP 400), while plain HTTPS
    serves the same queries. Since the app only reads, HTTPS is used.
    """
    if not url:
        return url
    for scheme in ("libsql://", "ws://", "wss://"):
        if url.startswith(scheme):
            return "https://" + url[len(scheme):]
    return url


# Turso (libSQL) database URL. Required; there is no built-in default, so no
# deployment (or database) is baked into the code. See .env.example.
TURSO_DB_URL = _http_url(os.environ.get("TURSO_DB_URL"))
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

# Rows sent to the browser for a table or chart answer. The whole result is
# still fetched and post-processed (statistics need every row), but only the
# first MAX_RESULT_ROWS are rendered, which keeps the page and the worker's
# memory bounded on large tier2/tier3 results.
MAX_RESULT_ROWS = max(1, int(os.environ.get("MAX_RESULT_ROWS", "1000")))

# Rows shown on one page of a result table. Larger tables get page controls.
TABLE_PAGE_SIZE = max(1, int(os.environ.get("TABLE_PAGE_SIZE", "50")))

# How long browsers may reuse static assets (stylesheet, fonts, Plotly bundle)
# without asking this server again. Asset URLs carry a size/mtime stamp, so a
# deploy busts the cache even with a long lifetime. A long lifetime means a
# page load no longer needs this process while it is busy with a big query.
STATIC_CACHE_SECONDS = max(0, int(os.environ.get("STATIC_CACHE_SECONDS", "86400")))


def require_database():
    """Fail loudly at startup when the Turso database cannot be reached."""
    if not TURSO_DB_URL:
        raise RuntimeError(
            "TURSO_DB_URL is not set. Set it to your Turso database URL "
            "(libsql:// or https://)."
        )
    if not TURSO_AUTH_TOKEN:
        raise RuntimeError(
            "TURSO_AUTH_TOKEN is not set. Set it to your Turso auth token."
        )
    return TURSO_DB_URL
