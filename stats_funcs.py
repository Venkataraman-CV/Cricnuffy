import statistics


def _clean(values):
    """Drop missing (None) entries so stats functions don't crash on NULLs."""
    return [v for v in values if v is not None]


def _scalar(value):
    """Unwrap single-element lists/rows produced by dbconn.rows_to_columns."""
    while isinstance(value, (list, tuple)):
        if len(value) != 1:
            raise ValueError(f"expected a single value, got {value!r}")
        value = value[0]
    return value


def career_std_dev(scores):
    scores = _clean(scores)
    if len(scores) < 2:
        return None
    return statistics.stdev(scores)


def career_variance(scores):
    scores = _clean(scores)
    if len(scores) < 2:
        return None
    return statistics.variance(scores)


def rolling_average(scores, window):
    window = int(window)
    scores = _clean(scores)
    if window < 1 or window > len(scores):
        return None
    result = []
    for i in range(len(scores) - window + 1):
        slicesum = sum(scores[i:i + window])
        result.append(slicesum / window)
    return result


def innings_streak_finder(scores, threshold):
    """Return the length of the longest run of consecutive innings scoring >= threshold.

    Returns a single integer (0 when no innings reach the threshold).
    """
    threshold = float(threshold)
    scores = _clean(scores)
    longest = 0
    counter = 0
    for score in scores:
        if score >= threshold:
            counter += 1
            longest = max(longest, counter)
        else:
            counter = 0
    return longest


NON_DISMISSAL_OUTCOMES = {"retired hurt", "retired not out", "not out"}


def rateof_dismissals(dismissals):
    """Share of each dismissal type among actual dismissals.

    NULL/blank dismissal_kind means the batter was not out, and a retired
    innings is not a dismissal, so neither counts toward the distribution.
    Returns a dict {dismissal_type: share}, or None when nothing is left.
    """
    cleaned = []
    for d in _clean(dismissals):
        label = str(d).strip()
        if not label or label.lower() in NON_DISMISSAL_OUTCOMES:
            continue
        cleaned.append(label)
    if not cleaned:
        return None
    counter = {}
    for d in cleaned:
        counter[d] = counter.get(d, 0) + 1
    total = sum(counter.values())
    return {d: counter[d] / total for d in counter}


def century_conversion_rate(centuries, fifties):
    # Accept scalars or single-element lists straight from a SQL result row.
    centuries = _scalar(centuries) or 0
    fifties = _scalar(fifties) or 0
    total = centuries + fifties
    if total == 0:
        return None
    return centuries / total


def scoring_rate(balls, runs):
    if len(balls) != len(runs):
        return None
    rate = []
    # filter pairs together so balls and runs stay aligned
    for b, r in zip(balls, runs):
        if b is None or r is None or not b:
            continue
        rate.append((r / b) * 100)
    return rate


def _aligned(first, second):
    """Pair two columns, broadcasting a single value across the other list."""
    a = list(first) if isinstance(first, (list, tuple)) else [first]
    b = list(second) if isinstance(second, (list, tuple)) else [second]
    if len(a) == 1 and len(b) > 1:
        a = a * len(b)
    if len(b) == 1 and len(a) > 1:
        b = b * len(a)
    if len(a) != len(b):
        return None
    return a, b


def bowling_strike_rate(balls_bowled, wickets):
    """Balls per wicket, overall or per spell.

    Accepts one career pair (returns a float) or parallel per-spell lists
    (returns a list, skipping spells with no wickets).
    """
    pairs = _aligned(balls_bowled, wickets)
    if pairs is None:
        return None
    balls, wkts = pairs
    rates = [
        round(float(b) / w, 2)
        for b, w in zip(balls, wkts)
        if b is not None and w not in (None, 0)
    ]
    if not rates:
        return None
    return rates[0] if len(balls) == 1 else rates


def bowling_consistency_index(economy, stabilizer=1.0, min_samples=5):
    """Steadiness of a bowler's economy, 0-100 (higher = more consistent).

    100 / (1 + stdev / (mean + stabilizer)); the stabilizer keeps a low
    economy from dominating the ratio. Needs at least min_samples spells.
    """
    values = [float(v) for v in _clean(economy)]
    if len(values) < max(2, int(min_samples)):
        return None
    mean = statistics.fmean(values)
    spread = statistics.stdev(values)
    denominator = mean + float(stabilizer)
    if denominator <= 0:
        return None
    return round(100.0 / (1.0 + spread / denominator), 2)


def dot_ball_share(dot_balls, deliveries):
    """Percentage of deliveries that concede no runs (0-100).

    Accepts one career pair (returns a float) or parallel per-spell lists.
    """
    pairs = _aligned(dot_balls, deliveries)
    if pairs is None:
        return None
    dots, total = pairs
    shares = [
        round((d / t) * 100, 2)
        for d, t in zip(dots, total)
        if d is not None and t not in (None, 0)
    ]
    if not shares:
        return None
    return shares[0] if len(dots) == 1 else shares


def wicket_haul_rate(wickets, minimum=3):
    """Percentage of innings/spells with at least `minimum` wickets (0-100)."""
    values = _clean(wickets)
    if not values:
        return None
    cutoff = float(minimum)
    return round((sum(1 for w in values if w >= cutoff) / len(values)) * 100, 2)


def _overs(legal_balls):
    """Cricket overs notation: 12.1 means 12 overs and 1 ball."""
    if legal_balls is None:
        return ""
    balls = int(legal_balls)
    return f"{balls // 6}.{balls % 6}"


def _rate(numerator, denominator, scale=1.0):
    """Rounded ratio, or '' when it cannot be computed."""
    if denominator in (None, 0):
        return ""
    return round(numerator * scale / denominator, 2)


_ORDINALS = {1: "1st innings", 2: "2nd innings", 3: "3rd innings", 4: "4th innings"}


def player_performance(match_id, match_date, opponent, innings_number,
                       runs, balls_faced, not_out,
                       legal_balls, runs_conceded, wickets):
    """Summarise one player's batting and bowling in a match or series.

    Takes one row per innings the player batted or bowled. Returns a table with
    one row per innings (batting runs, balls faced, bowling figures) and a final
    total row with the batting total/average and bowling average, economy and
    strike rate across all rows.
    """
    rows = list(zip(
        match_id, match_date, opponent, innings_number,
        runs, balls_faced, not_out, legal_balls, runs_conceded, wickets,
    ))
    if not rows:
        return None

    # Label the player's innings in each match in order (1st, 2nd, ...).
    order_by_match = {}
    for i, row in enumerate(rows):
        order_by_match.setdefault(row[0], []).append(i)
    innings_label = [""] * len(rows)
    for indexes in order_by_match.values():
        indexes.sort(key=lambda i: (rows[i][3] is None, rows[i][3]))
        for position, i in enumerate(indexes, start=1):
            innings_label[i] = _ORDINALS.get(position, f"{position}th innings")

    output = []
    total_runs = 0
    total_balls_faced = 0
    dismissals = 0
    batted = False
    total_legal_balls = 0
    total_runs_conceded = 0
    total_wickets = 0
    bowled = False

    for i, row in enumerate(rows):
        (_match_id, date, opp, _innings, r, bf, no,
         balls, conceded, wkts) = row

        has_bat = r is not None or bf is not None
        has_bowl = balls is not None or conceded is not None or wkts is not None

        if has_bat:
            batted = True
            total_runs += r or 0
            total_balls_faced += bf or 0
            if no == 0:
                dismissals += 1
        if has_bowl:
            bowled = True
            total_legal_balls += balls or 0
            total_runs_conceded += conceded or 0
            total_wickets += wkts or 0

        output.append({
            "match_date": date,
            "opponent": opp,
            "innings": innings_label[i],
            "batting_runs": r if has_bat else "",
            "balls_faced": bf if has_bat else "",
            "not_out": ("Yes" if no else "No") if has_bat else "",
            "bowling_overs": _overs(balls) if has_bowl else "",
            "bowling_runs_conceded": conceded if has_bowl else "",
            "bowling_wickets": wkts if has_bowl else "",
            "batting_average": "",
            "bowling_average": "",
            "bowling_economy": "",
            "bowling_strike_rate": "",
        })

    output.append({
        "match_date": "Series total" if len(order_by_match) > 1 else "Match total",
        "opponent": "",
        "innings": "",
        "batting_runs": total_runs if batted else "",
        "balls_faced": total_balls_faced if batted else "",
        "not_out": "",
        "bowling_overs": _overs(total_legal_balls) if bowled else "",
        "bowling_runs_conceded": total_runs_conceded if bowled else "",
        "bowling_wickets": total_wickets if bowled else "",
        "batting_average": _rate(total_runs, dismissals) if batted else "",
        "bowling_average": _rate(total_runs_conceded, total_wickets) if bowled else "",
        "bowling_economy": _rate(total_runs_conceded, total_legal_balls, 6.0) if bowled else "",
        "bowling_strike_rate": _rate(total_legal_balls, total_wickets, 1.0) if bowled else "",
    })
    return output
