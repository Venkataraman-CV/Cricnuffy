import json
import os
import time
from typing import List, Literal, Optional

from pydantic import BaseModel

from llm_call_1_prototype import get_client

MODEL = "gemini-3.5-flash-lite"
MAX_SAMPLE_ROWS = 5
DEFAULT_SYSTEMPROMPT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "systemprompt2.txt")


class OutputPlan(BaseModel):
    answer_type: Literal["text", "table", "chart"]
    title: str = ""
    chart_type: Optional[Literal["bar", "line", "scatter"]] = None
    x: Optional[str] = None
    y: Optional[str] = None
    sort: Optional[Literal["ascending", "descending"]] = None
    value: Optional[str] = None
    sentence: Optional[str] = None
    table_columns: List[str] = []


def _normalize_result(columns, rows):
    """Accept either (columns, rows) or the dict-of-lists form used by dbconn."""
    if isinstance(columns, dict):
        data = columns
        columns = list(data.keys())
        height = max((len(v) for v in data.values()), default=0)
        rows = [[data[c][i] for c in columns] for i in range(height)]
    return list(columns), [list(r) for r in rows]


def _is_number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _column_stats(columns, rows):
    """Per-column facts the planner's choices are checked against."""
    stats = {}
    for i, col in enumerate(columns):
        values = [r[i] if i < len(r) else None for r in rows]
        present = [v for v in values if v is not None]
        numeric = [v for v in present if _is_number(v)]
        stats[col] = {
            "values": values,
            "present": present,
            # a chart axis needs numbers in every non-null cell
            "is_numeric": bool(present) and len(numeric) == len(present),
            "is_text": bool(present) and not numeric,
        }
    return stats


def _derive_value(columns, rows, stats):
    """Pick the single value a text answer should report, or None if ambiguous."""
    if len(rows) != 1:
        # One sentence cannot honestly represent several rows; those become a table.
        return None
    if len(columns) == 1:
        return rows[0][0]
    numeric = [c for c in columns if stats[c]["is_numeric"]]
    if len(numeric) == 1:
        return rows[0][columns.index(numeric[0])]
    return None


def repair_plan(plan, columns, rows):
    """Turn a model plan into one that references real columns and a usable shape.

    Fixes, in order of preference:
      * unknown column names are dropped (table) or re-chosen (chart x/y)
      * a non-numeric chart y is replaced by a numeric column, or downgraded to a table
      * x == y is fixed by picking a different x
      * a missing chart_type is inferred from the x column
      * a missing chart x/y that cannot be filled downgrades the plan to a table
      * empty table_columns fall back to every column
      * a text plan without value/sentence gets them derived from the row, or becomes a table
    """
    plan = plan.model_copy(deep=True)
    stats = _column_stats(columns, rows)

    # Column names that do not exist are never usable.
    plan.table_columns = [c for c in dict.fromkeys(plan.table_columns) if c in columns]

    if plan.answer_type == "chart":
        if plan.x is not None and plan.x not in columns:
            plan.x = None
        if plan.y is not None and plan.y not in columns:
            plan.y = None
        if plan.y is not None and not stats[plan.y]["is_numeric"]:
            plan.y = None
        if plan.x is not None and plan.x == plan.y:
            plan.x = None

        if plan.y is None:
            candidates = [c for c in columns if c != plan.x and stats[c]["is_numeric"]]
            plan.y = candidates[0] if candidates else None

        if plan.x is None and plan.y is not None:
            others = [c for c in columns if c != plan.y]
            text_cols = [c for c in others if stats[c]["is_text"]]
            plan.x = (text_cols or others or [None])[0]

        if plan.chart_type is None and plan.x is not None:
            plan.chart_type = "line" if stats[plan.x]["is_numeric"] else "bar"

        if plan.chart_type is None or plan.x is None or plan.y is None:
            plan.answer_type = "table"

    if plan.answer_type == "table":
        if not plan.table_columns:
            plan.table_columns = list(columns)
        if not plan.table_columns:
            plan.answer_type = "text"

    if plan.answer_type == "text" and len(rows) > 1:
        # A single value/sentence cannot represent a whole result set.
        plan.answer_type = "table"
        plan.table_columns = list(columns)
        # The sentence was written for the single value it wanted to state, and
        # is typically a summary the model computed itself (often wrongly).
        # Rows are shown instead, so the claim must not survive alongside them.
        plan.value = None
        plan.sentence = None

    if plan.answer_type == "text":
        if plan.value is None:
            value = _derive_value(columns, rows, stats)
            plan.value = None if value is None else str(value)
        if plan.value is None:
            # Several columns in one row: a single value would be a guess.
            plan.answer_type = "table"
            plan.table_columns = list(columns)
            plan.value = None
            plan.sentence = None
        elif not plan.sentence:
            label = (plan.title or "Result").strip().rstrip(".")
            plan.sentence = f"{label}: {plan.value}"

    return plan


def validate_plan(plan, columns, rows):
    """Return a list of problems with a plan (empty list = valid)."""
    problems = []
    if plan.answer_type == "chart":
        for field in ("chart_type", "x", "y"):
            if getattr(plan, field) is None:
                problems.append(f"chart plan is missing '{field}'")
        for field in ("x", "y"):
            col = getattr(plan, field)
            if col is not None and col not in columns:
                problems.append(f"'{field}' refers to unknown column '{col}'")
        if plan.y in columns:
            index = columns.index(plan.y)
            values = [r[index] for r in rows if index < len(r)]
            present = [v for v in values if v is not None]
            if not present or not all(_is_number(v) for v in present):
                problems.append(f"y column '{plan.y}' holds non-numeric values, so it cannot be charted")
        if plan.x is not None and plan.x == plan.y:
            problems.append("x and y are the same column")
    elif plan.answer_type == "table":
        if not plan.table_columns:
            problems.append("table plan has no table_columns")
        for col in plan.table_columns:
            if col not in columns:
                problems.append(f"unknown table column '{col}'")
    elif plan.answer_type == "text":
        if len(rows) > 1:
            problems.append(f"text plan covers {len(rows)} rows, but a text answer needs a single row")
        if not plan.sentence:
            problems.append("text plan has no sentence")
        if plan.value is None:
            problems.append("text plan has no value")
    return problems


def ask(question, columns, rows, systemprompt_path=DEFAULT_SYSTEMPROMPT):
    """Ask the output planner how to present an already-computed result.

    columns: list of column names, or a dict of {column: values}
    rows:    list of row tuples/lists (ignored if columns is a dict)
    Returns a repaired, valid OutputPlan, or None on failure.
    """
    columns, rows = _normalize_result(columns, rows)

    try:
        with open(systemprompt_path) as f:
            SYSTEM_PROMPT = f.read()
    except Exception as e:
        print(f"Error reading output planner prompt: {e}")
        return None

    try:
        client = get_client()
    except Exception as e:
        print(f"Error initializing Gemini client: {e}")
        return None

    sample = rows[:MAX_SAMPLE_ROWS]
    # JSON-safe: tuples/rows become lists, non-serializable values become strings
    sample_json = json.dumps(sample, default=str)
    contents = (
        SYSTEM_PROMPT
        + "\n\nQuestion: " + question
        + "\nColumns: " + json.dumps(columns)
        + "\nRow count: " + str(len(rows))
        + f"\nFirst {len(sample)} rows: " + sample_json
    )

    max_retries = 3
    response = None
    for attempt in range(max_retries):
        try:
            response = client.models.generate_content(
                model=MODEL,
                contents=contents,
                config={
                    "response_mime_type": "application/json",
                    "response_schema": OutputPlan,
                },
            )
            break
        except Exception as e:
            msg = str(e)
            transient = "503" in msg or "429" in msg or "RESOURCE_EXHAUSTED" in msg
            if transient and attempt < max_retries - 1:
                wait = 2 ** (attempt + 1)
                print(f"Model busy / rate-limited, retrying in {wait}s (attempt {attempt+1}/{max_retries})...")
                time.sleep(wait)
                continue
            print(f"Error from output planner: {e}")
            return None

    try:
        plan = OutputPlan.model_validate_json(response.text)
    except Exception as e:
        print(f"Error parsing output planner response: {e}")
        return None

    problems = validate_plan(plan, columns, rows)
    if problems:
        repaired = repair_plan(plan, columns, rows)
        if repaired.model_dump() != plan.model_dump():
            print("Repaired output plan: " + "; ".join(problems))
        for problem in validate_plan(repaired, columns, rows):
            print(f"WARNING: {problem}")
        plan = repaired

    return plan


def describe(plan):
    """Render a plan as a short human-readable summary."""
    if plan is None:
        return "No output plan."
    if plan.answer_type == "text":
        return f"TEXT: {plan.sentence}  (value={plan.value})"
    if plan.answer_type == "table":
        return f"TABLE: {plan.title}  columns={plan.table_columns}"
    sort = f", sort={plan.sort}" if plan.sort else ""
    return f"CHART ({plan.chart_type}): {plan.title}  x={plan.x} y={plan.y}{sort}"


if __name__ == "__main__":
    import config
    import dbconn

    TURSO_DB_URL = config.TURSO_DB_URL
    TURSO_AUTH_TOKEN = config.TURSO_AUTH_TOKEN

    # Sample results that exercise each answer type.
    samples = [
        (
            "What is Steven Smith's Test batting average?",
            "SELECT batting_average FROM tier1_career_summary "
            "WHERE player_name = 'Steven Smith' AND format = 'test'",
        ),
        (
            "Top 10 Test batsmen by career batting average, minimum 50 innings",
            "SELECT player_name, batting_average FROM tier1_career_summary "
            "WHERE format = 'test' AND innings >= 50 "
            "ORDER BY batting_average DESC LIMIT 10",
        ),
        (
            "Show Steven Smith's Test career numbers",
            "SELECT matches, innings, runs, batting_average, hundreds, fifties "
            "FROM tier1_career_summary WHERE player_name = 'Steven Smith' AND format = 'test'",
        ),
        (
            "Steven Smith's runs in each of his last 8 Test innings",
            "SELECT T2.match_id, T2.innings_number, T2.runs FROM tier2_match_innings AS T2 "
            "JOIN tier1_career_summary AS T1 ON T2.player_id = T1.player_id "
            "WHERE T1.player_name = 'Steven Smith' AND T1.format = 'test' "
            "ORDER BY T2.match_id, T2.innings_number DESC LIMIT 8",
        ),
    ]

    for question, sql in samples:
        print("=" * 60)
        print("Q:", question)
        columns, rows = dbconn.run_sql(sql, TURSO_DB_URL, TURSO_AUTH_TOKEN)
        print(f"result: {len(rows)} row(s) {columns}")
        plan = ask(question, columns, rows)
        print(describe(plan))
