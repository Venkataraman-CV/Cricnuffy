import time
from collections import defaultdict

from flask import Flask, Response, abort, render_template, request, jsonify

import config
import dbconn
import pipeline

_plotly_js = None


class _RateLimiter:
    """Simple in-memory IP-based rate limiter with a sliding window."""

    def __init__(self, max_requests, window_seconds):
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._hits = defaultdict(list)

    def allowed(self, key):
        now = time.time()
        cutoff = now - self.window_seconds
        hits = [t for t in self._hits[key] if t > cutoff]
        if len(hits) >= self.max_requests:
            self._hits[key] = hits
            return False
        hits.append(now)
        self._hits[key] = hits
        return True


def _plotly_bundle():
    """Plotly's browser bundle, read from the installed package and cached.

    Serving it from memory keeps the deployment read-only: nothing is written
    to disk while the site runs.
    """
    global _plotly_js
    if _plotly_js is None:
        from plotly.offline import get_plotlyjs

        _plotly_js = get_plotlyjs()
    return _plotly_js


def create_app():
    app = Flask(__name__)
    config.require_database()

    limiter = _RateLimiter(config.RATELIMIT_MAX, config.RATELIMIT_WINDOW)

    @app.before_request
    def _enforce_rate_limit():
        if not config.RATELIMIT_ENABLED:
            return
        if request.path == "/ask" and request.method == "POST":
            if not limiter.allowed(request.remote_addr or "unknown"):
                abort(
                    429,
                    "Too many questions. Please wait a moment and try again.",
                )

    @app.errorhandler(429)
    def _rate_limited(error):
        return (
            "<h3>Too many requests</h3>"
            f"<p>{error.description}</p>"
            "<p><a href='/'>Back to the query page</a></p>",
            429,
            {"Content-Type": "text/html"},
        )

    @app.get("/health")
    def health():
        """Health check endpoint that verifies the Turso database is reachable."""
        try:
            columns, rows = dbconn.run_sql("SELECT 1 AS ok", config.TURSO_DB_URL, config.TURSO_AUTH_TOKEN)
            ok = rows and rows[0][0] == 1
            if ok:
                return jsonify(status="healthy"), 200
            return jsonify(status="unhealthy", message="Unexpected response from database"), 500
        except Exception as e:  # never expose tracebacks; just report unhealthy
            return jsonify(status="unhealthy", message=str(e)), 500

    @app.get("/")
    def index():
        return render_template("index.html", result=None, question="")

    @app.post("/ask")
    def ask():
        question = (request.form.get("question") or "").strip()
        clarification = (request.form.get("clarification") or "").strip()
        correction = (request.form.get("correction") or "").strip()

        if not question:
            return render_template("index.html", result=None, question="")

        # A clarification answer or a correction is just more context for the same prompt.
        full_question = question
        if clarification:
            full_question += "\nClarification: " + clarification
        if correction:
            full_question += "\nCorrection: " + correction

        try:
            result = pipeline.answer_question(full_question)
        except Exception as e:  # never show a Flask traceback to the user
            result = {
                "status": "error",
                "question": full_question,
                "message": str(e),
                "sql": None,
            }

        return render_template("index.html", result=result, question=question)

    @app.get("/plotly.min.js")
    def plotly_js():
        return Response(_plotly_bundle(), mimetype="application/javascript")

    return app


app = create_app()


if __name__ == "__main__":
    app.run(host=config.HOST, port=config.PORT, debug=config.DEBUG)
