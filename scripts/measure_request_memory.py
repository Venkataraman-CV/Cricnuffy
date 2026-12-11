"""Measure where memory goes in a /ask request.

Run one stage per process so RSS numbers are clean:

    python scripts/measure_request_memory.py <stage>

Stages: bare, flask, app, plotlyjs, genai, request2, request3,
        request2full, request3full, rows3full

The tier 2/3 SQL is executed against the local cricket.db (same tables the
Turso deployment serves) and the two Gemini calls are stubbed: the client is
really constructed, only generate_content is short-circuited, so the measured
memory is the app's own footprint plus payloads.
"""

import contextlib
import json
import os
import resource
import sqlite3
import sys
import tracemalloc

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
DB = os.path.join(ROOT, "cricket.db")

# config.require_database() runs at import time.
os.environ.setdefault("GEMINI_API_KEY", "dummy")
os.environ.setdefault("TURSO_DB_URL", "https://example.invalid")
os.environ.setdefault("TURSO_AUTH_TOKEN", "dummy")


def rss_mb():
    with open("/proc/self/status") as f:
        for line in f:
            if line.startswith("VmRSS:"):
                return int(line.split()[1]) / 1024.0
    return -1.0


def peak_mb():
    # ru_maxrss is KiB on Linux
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0


def report(label, before_rss=None):
    parts = [f"{label:<34} rss={rss_mb():7.1f} MB  peak={peak_mb():7.1f} MB"]
    if before_rss is not None:
        parts.append(f"delta={rss_mb() - before_rss:+7.1f} MB")
    print("  ".join(parts))


def local_run_sql(sql, db_url, auth_token):
    """dbconn.run_sql, but reading the local copy of the same tables."""
    con = sqlite3.connect(DB)
    try:
        cur = con.execute(sql)
        columns = [d[0] for d in cur.description] if cur.description else []
        rows = [tuple(r) for r in cur.fetchall()]
        return columns, rows
    finally:
        con.close()


TIER2_SQL = (
    "SELECT T2.match_id, T2.innings_number, T2.runs "
    "FROM tier2_match_innings AS T2 "
    "JOIN tier1_career_summary AS T1 ON T2.player_id = T1.player_id "
    "WHERE T1.player_name = 'Steven Smith' AND T1.format = 'test' "
    "ORDER BY T2.match_id, T2.innings_number"
)

TIER2_FULL_SQL = (
    "SELECT player_id, runs FROM tier2_match_innings "
    "WHERE runs IS NOT NULL ORDER BY runs DESC"
)

TIER3_SQL = (
    "SELECT bowler, match_id, innings_number, "
    "SUM(runs_batter + wide + noball) * 6.0 / "
    "(COUNT(*) - SUM(wide) - SUM(noball)) AS economy "
    "FROM tier3_ball_by_ball WHERE bowler = 'JM Anderson' "
    "GROUP BY bowler, match_id, innings_number"
)

TIER3_FULL_SQL = "SELECT * FROM tier3_ball_by_ball"


def _fake_llm(question, columns, rows):
    """Build a plausible output plan for (columns, rows) without a network call."""
    import llm_call_2_prototype as out

    text_col = next(
        (c for c in columns if not all(isinstance(r[columns.index(c)], (int, float)) for r in rows or [(None,) * len(columns)])),
        columns[0],
    )
    num_col = next(
        (c for c in columns if c != text_col and all(isinstance(r[columns.index(c)], (int, float)) for r in rows)),
        columns[-1],
    )
    plan_json = json.dumps(
        {
            "answer_type": "chart",
            "title": "Measured result",
            "chart_type": "bar",
            "x": text_col,
            "y": num_col,
            "sort": "descending",
            "value": None,
            "sentence": None,
            "table_columns": list(columns),
        }
    )
    return out.OutputPlan.model_validate_json(plan_json)


def exercise_request(sql, out_plan_kind):
    """Run answer_question's memory-heavy steps with the HTTP calls stubbed."""
    import pipeline
    import llm_call_1_prototype as llm
    import llm_call_2_prototype as out
    from llm_call_1_prototype import QueryPlan

    def fake_planner(question, systemprompt_path=None, sql_error=None):
        llm.get_client()  # real client construction: that is the persistent cost
        return QueryPlan(tier="tier2_match_innings", sql=sql, clarifying_question=None, post_processing=[])

    def fake_output(question, columns, rows, systemprompt_path=None):
        out.get_client()
        columns, rows = out._normalize_result(columns, rows)
        plan = _fake_llm(question, columns, rows)
        return out.repair_plan(plan, columns, rows)

    pipeline.llm.ask = fake_planner
    pipeline.output_planner.ask = fake_output
    pipeline.dbconn.run_sql = local_run_sql

    before = rss_mb()
    with open(os.devnull, "w") as devnull, contextlib.redirect_stdout(devnull):
        result = pipeline.answer_question("memory probe")
    report(f"answer_question ({out_plan_kind})", before)
    print(
        f"    status={result['status']} rows={len(result['rows'])} "
        f"charts={list(result['chart_options'])} "
        f"chart_json={sum(len(v) for v in result['chart_options'].values()) / 1e6:.2f} MB"
    )
    return result


def breakdown(sql, label, render=True):
    """Attribute traced memory to each step of one request."""
    import chart_renderer
    import dbconn
    import llm_call_2_prototype as out
    import pipeline  # noqa: F401

    tracemalloc.start()
    base_cur, _ = tracemalloc.get_traced_memory()
    before_rss = rss_mb()

    def traced(tag):
        cur, peak = tracemalloc.get_traced_memory()
        print(f"    {tag:<32} traced={cur / 1e6:8.2f} MB  peak={peak / 1e6:8.2f} MB")

    columns, rows = local_run_sql(sql, None, None)
    traced(f"{len(rows)} rows fetched (tuples)")
    column_data = dbconn.rows_to_columns(rows, columns)
    traced("rows_to_columns (dict of lists)")
    plan_columns, plan_rows = out._normalize_result(column_data, [])
    traced("_normalize_result (list of lists)")

    plan = _fake_llm("probe", plan_columns, plan_rows)
    plan = out.repair_plan(plan, plan_columns, plan_rows)
    options = chart_renderer.chart_options(plan, plan_columns, plan_rows)
    chart_bytes = sum(len(v) for v in options.values())
    traced(f"chart_options JSON ({chart_bytes / 1e6:.2f} MB)")

    html_len = 0
    if render:
        import app as app_module

        with app_module.app.test_request_context("/"):
            html = app_module.render_template(
                "index.html",
                result={
                    "status": "ok",
                    "answer_type": "chart",
                    "title": plan.title,
                    "sentence": plan.sentence,
                    "columns": plan_columns,
                    "rows": chart_renderer.sorted_rows(plan, plan_columns, plan_rows),
                    "table_columns": plan_columns,
                    "chart_options": options,
                    "chart_type": "bar",
                    "message": "",
                    "sql": sql,
                    "question": "probe",
                },
                question="probe",
            )
        html_len = len(html)
        traced(f"render_template HTML ({html_len / 1e6:.2f} MB)")

    report(f"{label} total", before_rss)
    print(f"    html={html_len / 1e6:.2f} MB  charts={list(options)}")


def main():
    stage = sys.argv[1] if len(sys.argv) > 1 else "bare"
    report("start")

    if stage == "bare":
        return
    if stage == "flask":
        import flask  # noqa: F401

        report("after import flask")
        return
    if stage == "app":
        import app  # noqa: F401  (creates the app; imports pipeline, plotly, genai)

        report("after import app (no request)")
        return
    if stage == "plotlyjs":
        import app

        report("after import app")
        before = rss_mb()
        js = app._plotly_bundle()
        report("plotly.min.js cached", before)
        print(f"    bundle size: {len(js) / 1e6:.2f} MB (str chars)")
        return
    if stage == "genai":
        import app
        import llm_call_1_prototype as llm

        report("after import app")
        before = rss_mb()
        client = llm.get_client()
        report("genai.Client()", before)
        tracemalloc.start()
        client2 = llm.get_client()
        cur, peak = tracemalloc.get_traced_memory()
        tracemalloc.stop()
        print(f"    second client allocates {cur / 1e6:.2f} MB live (peak {peak / 1e6:.2f} MB)")
        return
    if stage == "request2":
        exercise_request(TIER2_SQL, "tier2 single-player innings")
        return
    if stage == "request3":
        exercise_request(TIER3_SQL, "tier3 bowling aggregate")
        return
    if stage == "request2full":
        exercise_request(TIER2_FULL_SQL, "tier2 whole table (32.9k rows)")
        return
    if stage == "request3full":
        exercise_request(TIER3_FULL_SQL, "tier3 whole table (1.73M rows)")
        return
    if stage == "rows3full":
        # Materialization cost only, scaled: no chart/planner step.
        import dbconn
        import pipeline  # noqa: F401

        before = rss_mb()
        n = int(sys.argv[2]) if len(sys.argv) > 2 else 100000
        tracemalloc.start()
        columns, rows = local_run_sql(
            f"SELECT * FROM tier3_ball_by_ball LIMIT {n}", None, None
        )
        column_data = dbconn.rows_to_columns(rows, columns)
        cur, peak = tracemalloc.get_traced_memory()
        tracemalloc.stop()
        report(f"{n} tier3 rows + column dict", before)
        print(
            f"    {len(rows)} rows x {len(columns)} cols: traced live {cur / 1e6:.2f} MB "
            f"peak {peak / 1e6:.2f} MB  ({cur / max(len(rows), 1):.0f} B/row)"
        )
        return
    if stage == "repeat":
        import pipeline  # noqa: F401

        report("after import")
        for i in range(5):
            exercise_request(TIER3_SQL, f"tier3 request #{i + 1}")
        return
    if stage == "breakdown2":
        breakdown(TIER2_FULL_SQL, "tier2 whole table (32.9k rows)")
        return
    if stage == "breakdown3":
        n = int(sys.argv[2]) if len(sys.argv) > 2 else 100000
        breakdown(TIER3_FULL_SQL + f" LIMIT {n}", f"tier3 sample ({n} rows)")
        return
    raise SystemExit(f"unknown stage {stage}")


if __name__ == "__main__":
    main()
