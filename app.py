import os

from flask import Flask, render_template, request, send_from_directory

import chart_renderer
import pipeline

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
CHART_DIR = os.path.join(BASE_DIR, "charts")

app = Flask(__name__)


@app.route("/")
def index():
    return render_template("index.html", result=None, question="")


@app.route("/ask", methods=["POST"])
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


@app.route("/plotly.min.js")
def plotly_js():
    chart_renderer.ensure_plotly_js(CHART_DIR)
    return send_from_directory(CHART_DIR, "plotly.min.js")


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000, debug=False)
