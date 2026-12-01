from flask import Flask, Response, render_template, request

import config
import pipeline

_plotly_js = None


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
