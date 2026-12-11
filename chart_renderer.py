import html
import os
import re

import json

import plotly.graph_objects as go
import plotly.utils

import config
from llm_call_2_prototype import _normalize_result

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
CHART_DIR = config.CHART_DIR

# The pixel palette. The chart stays on cream "unbleached paper" even though
# the page in static/style.css has moved to pale blue paper.
PAPER = "#f8f1de"
PAPER_LIGHT = "#fdf8ec"
PAPER_DEEP = "#efe3c2"
INK = "#241f19"
INK_SOFT = "#5a5142"
RULE_SOFT = "#decfae"
GREEN = "#1d3b2a"
MAROON = "#6a1f26"
GOLD = "#a8822f"
# Charts are small text: axis ticks and hover values need a readable face, not
# the pixel display fonts the page headings use.
UI_FONT = '"IBM Plex Sans", "DejaVu Sans", system-ui, sans-serif'

# Plotly ships a modern dashboard look; this flattens it to a ruled scorecard.
PRINT_TEMPLATE = go.layout.Template(
    layout=go.Layout(
        paper_bgcolor=PAPER_LIGHT,
        plot_bgcolor=PAPER_LIGHT,
        colorway=[MAROON, GREEN, "#4b4638", GOLD],
        font={"family": UI_FONT, "size": 13, "color": INK},
        title={
            "font": {"family": UI_FONT, "size": 17, "color": INK},
            "x": 0,
            "xanchor": "left",
            "pad": {"b": 12},
        },
        legend={
            "bgcolor": "rgba(0,0,0,0)",
            "borderwidth": 0,
            "font": {"family": UI_FONT, "size": 12, "color": INK_SOFT},
        },
        hoverlabel={
            "bgcolor": PAPER_LIGHT,
            "bordercolor": INK,
            "font": {"family": UI_FONT, "size": 12, "color": INK},
        },
        xaxis={
            "showline": True,
            "linecolor": INK,
            "linewidth": 2,
            "mirror": False,
            "ticks": "outside",
            "ticklen": 4,
            "tickcolor": INK,
            "gridcolor": RULE_SOFT,
            "gridwidth": 1,
            "griddash": "dot",
            "zeroline": False,
            "tickfont": {"family": UI_FONT, "size": 11, "color": INK_SOFT},
            "title": {"font": {"family": UI_FONT, "size": 12, "color": MAROON}},
        },
        yaxis={
            "showline": True,
            "linecolor": INK,
            "linewidth": 2,
            "mirror": False,
            "ticks": "outside",
            "ticklen": 4,
            "tickcolor": INK,
            "gridcolor": RULE_SOFT,
            "gridwidth": 1,
            "griddash": "dot",
            "zeroline": False,
            "tickfont": {"family": UI_FONT, "size": 11, "color": INK_SOFT},
            "title": {"font": {"family": UI_FONT, "size": 12, "color": MAROON}},
        },
        bargap=0.38,
        margin={"t": 64, "l": 64, "r": 28, "b": 100},
    )
)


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
        trace = go.Scatter(
            x=x_values,
            y=y_values,
            mode="lines+markers",
            line={"color": MAROON, "width": 2},
            marker={"color": MAROON, "size": 5},
            hovertemplate=f"{plan.x}: %{{x}}<br>{plan.y}: %{{y}}<extra></extra>",
            name=plan.y,
        )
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
            textfont={"family": UI_FONT, "size": 10, "color": INK_SOFT},
            cliponaxis=False,
            customdata=labels,
            marker={
                "color": MAROON,
                "size": 7,
                "line": {"color": INK, "width": 1},
            },
            hovertemplate=(
                ("%{customdata}<br>" if labels is not None else "")
                + f"{plan.x}: %{{x}}<br>{plan.y}: %{{y}}<extra></extra>"
            ),
            name=plan.y,
        )
    else:
        trace = go.Bar(
            x=x_values,
            y=y_values,
            marker={"color": MAROON, "line": {"color": INK, "width": 1}},
            hovertemplate=f"{plan.x}: %{{x}}<br>{plan.y}: %{{y}}<extra></extra>",
            name=plan.y,
        )

    fig = go.Figure(trace)
    fig.update_layout(
        title=plan.title or f"{plan.y} by {plan.x}",
        xaxis_title=plan.x,
        yaxis_title=plan.y,
        template=PRINT_TEMPLATE,
        # The axis title and chart title already name the single series;
        # a legend box would only add dashboard clutter.
        showlegend=False,
        margin={"t": 64, "l": 64, "r": 28, "b": 100},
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
    """Write plotly.min.js next to the charts once, so each HTML file stays small.

    Only the CLI chart writer needs this; the web app serves the same bundle
    from memory.
    """
    path = os.path.join(out_dir, "plotly.min.js")
    if not os.path.exists(path):
        os.makedirs(out_dir, exist_ok=True)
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
    chart_div = fig.to_html(
        full_html=False,
        include_plotlyjs="directory",
        div_id="chart",
        config={"displayModeBar": False, "responsive": True},
    )
    title = html.escape(plan.title or f"{plan.y} by {plan.x}")
    document = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>{title}</title>
<style>
  @font-face {{ font-family: "Pixelify Sans"; font-weight: 400 700; font-display: swap;
               src: url("../static/fonts/pixelify-sans.woff2") format("woff2"); }}
  @font-face {{ font-family: "Press Start 2P"; font-weight: 400; font-display: swap;
               src: url("../static/fonts/press-start-2p.woff2") format("woff2"); }}
  body {{ margin: 0; border-top: 8px solid {GREEN}; background: {PAPER};
         color: {INK}; font-family: {UI_FONT}; }}
  .sheet {{ max-width: 900px; margin: 0 auto; padding: 40px 32px 64px; }}
  h1 {{ margin: 0 0 8px; padding-bottom: 20px; border-bottom: 4px solid {MAROON};
        font-size: 1.8rem; font-weight: 600; }}
  h2 {{ margin: 40px 0 10px; color: {MAROON}; font-family: "Press Start 2P", monospace;
        font-size: 0.6rem; letter-spacing: 0.04em; text-transform: uppercase; }}
  #chart {{ border: 3px solid {INK}; box-shadow: 6px 6px 0 {MAROON}; }}
  table.data {{ width: 100%; background: {PAPER_LIGHT}; border: 3px solid {INK};
               border-collapse: collapse; font-size: 1rem;
               box-shadow: 6px 6px 0 {MAROON};
               font-variant-numeric: lining-nums tabular-nums; }}
  table.data th {{ padding: 10px 10px 7px; color: {PAPER_LIGHT}; background: {MAROON};
                  font-family: "Press Start 2P", monospace; font-size: 0.5rem;
                  letter-spacing: 0.02em; line-height: 1.7; text-align: right;
                  text-transform: uppercase; white-space: nowrap; }}
  table.data td {{ padding: 8px 10px; border-bottom: 2px solid {RULE_SOFT}; text-align: right; }}
  table.data th:first-child, table.data td:first-child {{ text-align: left; }}
  table.data tbody tr:nth-child(even) {{ background: {PAPER_DEEP}; }}
  table.data tr:last-child td {{ border-bottom: 3px solid {INK}; }}
</style>
</head>
<body>
<div class="sheet">
<h1>{title}</h1>
{chart_div}
<h2>The figures</h2>
{_table_html(columns, rows)}
</div>
</body>
</html>
"""
    with open(path, "w", encoding="utf-8") as f:
        f.write(document)
    return path
