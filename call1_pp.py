import stats_funcs as st
import json

# Result column names that carry the unit of the statistic.
RESULT_LABELS = {
    "career_std_dev": "standard_deviation (runs)",
    "career_variance": "variance (runs\u00b2)",
}


def result_label(function):
    """Column name for a function's result, with its unit when it has one."""
    return RESULT_LABELS.get(function, "result")


function_registry = {
    "career_std_dev": st.career_std_dev,
    "career_variance": st.career_variance,
    "rolling_average": st.rolling_average,
    "innings_streak_finder": st.innings_streak_finder,
    "century_conversion_rate": st.century_conversion_rate,
    "scoring_rate": st.scoring_rate,
    "rateof_dismissals": st.rateof_dismissals,
    "bowling_strike_rate": st.bowling_strike_rate,
    "bowling_consistency_index": st.bowling_consistency_index,
    "dot_ball_share": st.dot_ball_share,
    "wicket_haul_rate": st.wicket_haul_rate,
    "player_performance": st.player_performance,
}


def run_post_processing(step, col_data):
    """
    Execute one LLM post_processing step against the query result.

    step:     a Postprocessing object (has .function, .input_col, .params)
    col_data: dict mapping column name -> list of values,
              e.g. {"runs": [10, 20, 30], "balls_faced": [12, 25, 40]}

    Returns the function's output, or a dict with an "error" key on failure.
    """
    func = function_registry.get(step.function)
    if func is None:
        return {"error": f"Unknown function: {step.function}"}

    # params arrives as a JSON string from the LLM (e.g. '{"threshold": 50}'),
    # but accept a dict too so callers can bypass the JSON round-trip.
    if isinstance(step.params, str):
        try:
            params = json.loads(step.params) if step.params.strip() else {}
        except json.JSONDecodeError as exc:
            return {"error": f"Invalid JSON in params for {step.function}: {exc}"}
    else:
        params = step.params or {}

    # make sure every column the function needs is present
    missing = [col for col in step.input_col if col not in col_data]
    if missing:
        return {"error": f"Missing input columns {missing} for {step.function}"}

    # Optional grouping: run the function once per value of a label column
    # (e.g. career_std_dev of runs per player) instead of once over all rows.
    group_by = params.pop("group_by", None)
    if group_by:
        if group_by not in col_data:
            return {"error": f"Unknown group_by column {group_by!r} for {step.function}"}
        grouped = {}
        for i, label in enumerate(col_data[group_by]):
            bucket = grouped.setdefault(label, {col: [] for col in col_data})
            for col in col_data:
                bucket[col].append(col_data[col][i])
        results = []
        result_col = result_label(step.function)
        for label, bucket in grouped.items():
            try:
                value = func(*[bucket[col] for col in step.input_col], **params)
            except Exception as exc:
                return {"error": f"{step.function} failed for {label!r}: {exc}"}
            results.append({group_by: label, result_col: value})
        return results

    args = [col_data[col] for col in step.input_col]

    try:
        return func(*args, **params)
    except Exception as exc:
        return {"error": f"{step.function} failed: {exc}"}


