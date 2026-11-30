import html
import os
import re

import json

import plotly.graph_objects as go
import plotly.utils

from llm_call_2_prototype import _normalize_result

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
CHART_DIR = os.path.join(BASE_DIR, "charts")


def _sort_rows(plan, columns, rows):
    """Apply the planner's sort to the rows (rankings by y, series by x)."""
    if not plan.sort or not rows:
        return rows
    key_col = plan.y if plan.chart_type == "bar" else plan.x
    if key_col not in columns:
        return rows
    index = columns.index(key_col)
    try:
        return sorted(
            rows,
            key=lambda row: (row[index] is None, "" if row[index] is None else row[index]),
            reverse=(plan.sort == "descending"),
        )
    except TypeError:
        # mixed types cannot be ordered; keep the SQL order
        return rows


def _point_labels(columns, rows, plan):
    """Pick the column that names each scatter point, or None if there is none.

    A player/team name column is preferred; otherwise the first non-numeric
    column that is not an axis.
    """
    for preferred in ("player_name", "name", "label"):
        if preferred in columns and preferred not in (plan.x, plan.y):
            index = columns.index(preferred)
            return ["" if row[index] is None else str(row[index]) for row in rows]
    for col in columns:
        if col in (plan.x, plan.y):
            continue
        if not _is_numeric_column(columns, rows, col):
            index = columns.index(col)
            return ["" if row[index] is None else str(row[index]) for row in rows]
    return None


def build_figure(plan, columns, rows):
    """Build a Plotly figure for a chart plan. Returns None when there is no data."""
    columns, rows = _normalize_result(columns, rows)
    if not rows or plan.x not in columns or plan.y not in columns:
        return None

    rows = _sort_rows(plan, columns, rows)
    x_index = columns.index(plan.x)
    y_index = columns.index(plan.y)
    x_values = [row[x_index] for row in rows]
    y_values = [row[y_index] for row in rows]

    if plan.chart_type == "line":
        trace = go.Scatter(x=x_values, y=y_values, mode="lines+markers", name=plan.y)
    elif plan.chart_type == "scatter":
        labels = _point_labels(columns, rows, plan)
        # On-point text labels only for a readable number of points;
        # with many points the name moves to the hover label instead.
        show_text = labels is not None and len(rows) <= 25
        trace = go.Scatter(
            x=x_values,
            y=y_values,
            mode="markers+text" if show_text else "markers",
            text=labels if show_text else None,
            textposition="top center",
            cliponaxis=False,
            customdata=labels,
            hovertemplate=(
                ("%{customdata}<br>" if labels is not None else "")
                + f"{plan.x}: %{{x}}<br>{plan.y}: %{{y}}<extra></extra>"
            ),
            name=plan.y,
        )
    else:
        trace = go.Bar(x=x_values, y=y_values, name=plan.y)

    fig = go.Figure(trace)
    fig.update_layout(
        title=plan.title or f"{plan.y} by {plan.x}",
        xaxis_title=plan.x,
        yaxis_title=plan.y,
        template="plotly_white",
        margin={"t": 70, "l": 70, "r": 30, "b": 110},
    )
    if plan.chart_type == "bar" and len(x_values) > 6:
        fig.update_xaxes(tickangle=-45)
    return fig


def sorted_rows(plan, columns, rows):
    """Rows in the order the chart displays them (the data table follows suit)."""
    return _sort_rows(plan, columns, rows)


def _is_numeric_column(columns, rows, name):
    """True when a column exists and every non-null value is a number."""
    if name not in columns:
        return False
    index = columns.index(name)
    values = [row[index] for row in rows if index < len(row)]
    present = [v for v in values if v is not None]
    return bool(present) and all(
        isinstance(v, (int, float)) and not isinstance(v, bool) for v in present
    )


def chart_options(plan, columns, rows):
    """Build the switchable chart figures for a plan.

    Returns {chart_type: figure JSON}. Bar is always offered; line and scatter
    need a numeric x axis. The page redraws these client-side with Plotly.
    """
    columns, rows = _normalize_result(columns, rows)
    types = ["bar"]
    if _is_numeric_column(columns, rows, plan.x):
        types += ["line", "scatter"]

    options = {}
    for chart_type in types:
        variant = plan.model_copy(update={"chart_type": chart_type})
        fig = build_figure(variant, columns, rows)
        if fig is not None:
            figure = {
                "data": [trace.to_plotly_json() for trace in fig.data],
                "layout": fig.layout.to_plotly_json(),
            }
            # indexes with PlotlyJSONEncoder so Plotly receives plain arrays, not numpy types
            options[chart_type] = json.dumps(figure, cls=plotly.utils.PlotlyJSONEncoder)
    return options


def _slug(plan):
    text = plan.title or f"{plan.y}-by-{plan.x}"
    text = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return (text[:60] or "chart")


def _table_html(columns, rows):
    head = "".join(f"<th>{html.escape(str(c))}</th>" for c in columns)
    body = "".join(
        "<tr>" + "".join(f"<td>{html.escape('' if v is None else str(v))}</td>" for v in row) + "</tr>"
        for row in rows
    )
    return (
        '<table class="data">'
        f"<thead><tr>{head}</tr></thead>"
        f"<tbody>{body}</tbody>"
        "</table>"
    )


def ensure_plotly_js(out_dir):
    """Write plotly.min.js next to the charts once, so each HTML file stays small."""
    path = os.path.join(out_dir, "plotly.min.js")
    if not os.path.exists(path):
        from plotly.offline import get_plotlyjs

        with open(path, "w", encoding="utf-8") as f:
            f.write(get_plotlyjs())


def render_html(plan, columns, rows, out_dir=CHART_DIR):
    """Write the chart and its data table to a self-contained HTML file.

    Returns the file path, or None when the plan has no rows to plot.
    """
    columns, rows = _normalize_result(columns, rows)
    fig = build_figure(plan, columns, rows)
    if fig is None:
        return None

    rows = _sort_rows(plan, columns, rows)
    os.makedirs(out_dir, exist_ok=True)
    ensure_plotly_js(out_dir)
    path = os.path.join(out_dir, _slug(plan) + ".html")

    # "directory" writes plotly.min.js once next to the charts instead of into every file
    chart_div = fig.to_html(full_html=False, include_plotlyjs="directory", div_id="chart")
    title = html.escape(plan.title or f"{plan.y} by {plan.x}")
    document = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>{title}</title>
<style>
  body {{ font-family: system-ui, sans-serif; margin: 24px; color: #1f2933; }}
  h1 {{ font-size: 1.3rem; }}
  table.data {{ border-collapse: collapse; margin-top: 28px; font-size: 0.85rem; }}
  table.data th, table.data td {{ border: 1px solid #d9e2ec; padding: 4px 10px; text-align: right; }}
  table.data th {{ background: #f0f4f8; }}
  table.data th:first-child, table.data td:first-child {{ text-align: left; }}
</style>
</head>
<body>
<h1>{title}</h1>
{chart_div}
<h2 style="font-size:1rem;margin-top:32px;">Data</h2>
{_table_html(columns, rows)}
</body>
</html>
"""
    with open(path, "w", encoding="utf-8") as f:
        f.write(document)
    return path
