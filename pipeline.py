import json
import sys

import call1_pp
import chart_renderer
import config
import dbconn
import llm_call_1_prototype as llm
import llm_call_2_prototype as output_planner

TURSO_DB_URL = config.TURSO_DB_URL
TURSO_AUTH_TOKEN = config.TURSO_AUTH_TOKEN


def _is_number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _sequence_labels(steps, length):
    """X values for a per-innings result returned as a bare list of numbers.

    A rolling average's first value covers innings 1..window, so it is labelled
    with the innings it ends on; other per-innings results start at innings 1.
    """
    start = 1
    if steps:
        step = steps[-1]
        if step.function == "rolling_average":
            try:
                start = int(json.loads(step.params or "{}").get("window", 1))
            except (ValueError, TypeError):
                start = 1
    return list(range(start, start + length))


def _to_plan_input(result, steps=None):
    """Shape a post-processing result as (columns, rows) for the output planner.

    Returns None when there is nothing to present (error dict or empty result).
    """
    if isinstance(result, dict):
        if not result or (len(result) == 1 and "error" in result):
            return None
        if all(isinstance(v, (list, tuple)) for v in result.values()):
            return result, []  # the planner accepts dict-of-lists directly
        # A dict of scalars (e.g. dismissal rates) is a key/value table.
        return ["type", "value"], [[k, v] for k, v in result.items()]
    if _is_number(result) or isinstance(result, str):
        value_col = steps[-1].function if steps else "result"
        return [value_col], [[result]]
    if isinstance(result, (list, tuple)):
        rows = list(result)
        if not rows:
            return None
        if all(isinstance(item, dict) for item in rows):
            columns = list(rows[0].keys())
            return columns, [[item.get(c) for c in columns] for item in rows]
        if all(isinstance(item, (list, tuple)) for item in rows):
            width = max(len(item) for item in rows)
            columns = [f"value_{i + 1}" for i in range(width)]
            return columns, [[item[i] if i < len(item) else None for i in range(width)] for item in rows]
        if all(_is_number(item) for item in rows):
            value_col = steps[-1].function if steps else "value"
            return ["innings", value_col], [
                [label, value]
                for label, value in zip(_sequence_labels(steps, len(rows)), rows)
            ]
        return ["result"], [[item] for item in rows]
    return None


def answer_question(user_question):
    """Run the full pipeline and return a result the web UI can render.

    status is "ok", "clarify" (message holds the question), or "error".
    On "ok", columns/rows hold the presented data, plus answer_type and,
    for charts, chart_options (figure JSON per chart type); text answers
    also carry sentence.
    """
    result = {
        "status": "error",
        "question": user_question,
        "message": "",
        "sql": None,
        "answer_type": None,
        "title": "",
        "sentence": None,
        "columns": [],
        "rows": [],
        "table_columns": [],
        "chart_options": {},
        "chart_type": None,
        "plan": None,
    }

    max_sql_attempts = 3
    query_plan = None
    sql_error = None
    for attempt in range(1, max_sql_attempts + 1):
        query_plan = llm.ask(user_question, sql_error=sql_error)
        if query_plan is None:
            result["message"] = "The query planner did not return a plan (check the server log)."
            return result
        if query_plan.clarifying_question:
            result["status"] = "clarify"
            result["message"] = query_plan.clarifying_question
            return result
        if query_plan.sql is None:
            result["message"] = "No SQL was produced and no clarifying question either — check the prompt."
            return result

        result["sql"] = query_plan.sql
        try:
            columns, rows = dbconn.run_sql(query_plan.sql, TURSO_DB_URL, TURSO_AUTH_TOKEN)
            break
        except Exception as e:
            sql_error = str(e)
            print(f"SQL failed (attempt {attempt}/{max_sql_attempts}): {sql_error}")
            if attempt == max_sql_attempts:
                result["message"] = (
                    f"The SQL query failed {max_sql_attempts} times; last error: {sql_error}"
                )
                return result

    column_data = dbconn.rows_to_columns(rows, columns)

    result_data = column_data
    if not query_plan.post_processing:
        print("Direct result:", column_data)
    else:
        for step in query_plan.post_processing:
            result_data = call1_pp.run_post_processing(step, column_data)
            print("Post-processing result:", result_data)

    plan_input = _to_plan_input(result_data, query_plan.post_processing)
    if plan_input is None:
        result["message"] = "The query/post-processing produced no usable result."
        return result

    plan_columns, plan_rows = output_planner._normalize_result(*plan_input)
    output_plan = output_planner.ask(user_question, plan_columns, plan_rows)
    if output_plan is None:
        result["message"] = "The output planner failed; the raw result is still valid."
        return result

    print("Presentation plan:", output_planner.describe(output_plan))
    result.update(
        status="ok",
        plan=output_plan,
        answer_type=output_plan.answer_type,
        title=output_plan.title,
        sentence=output_plan.sentence,
    )

    if output_plan.answer_type == "chart":
        result["columns"] = plan_columns
        result["rows"] = chart_renderer.sorted_rows(output_plan, plan_columns, plan_rows)
        result["table_columns"] = plan_columns
        options = chart_renderer.chart_options(output_plan, plan_columns, plan_rows)
        result["chart_options"] = options
        if options:
            result["chart_type"] = (
                output_plan.chart_type if output_plan.chart_type in options else next(iter(options))
            )
        else:
            result["message"] = "There are no rows to chart; the data is shown below instead."
    elif output_plan.answer_type == "table":
        result["columns"] = plan_columns
        result["rows"] = plan_rows
        result["table_columns"] = output_plan.table_columns or plan_columns

    return result


def run_pipeline(user_question):
    result = answer_question(user_question)
    if result["status"] == "clarify":
        print("Clarifying question:", result["message"])
        return 0
    if result["status"] != "ok":
        print(result["message"])
        return 1

    output_plan = result["plan"]
    if output_plan.answer_type == "chart":
        chart_path = chart_renderer.render_html(output_plan, result["columns"], result["rows"])
        if chart_path:
            print("Chart written to:", chart_path)
        else:
            print("No rows to chart; the raw result above is still valid.")

    return 0


if __name__ == "__main__":
    question = sys.argv[1] if len(sys.argv) > 1 else (
        "What is the longest streak of consecutive innings with 50 or more runs for Steven Smith in Tests?"
    )
    sys.exit(run_pipeline(question))
