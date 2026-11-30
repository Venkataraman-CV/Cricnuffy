"""Build an isolated Tier 1 test table.

Source choice: datasets download/jayanthbhansali/extracted/{batting,bowling}_profile.csv
  - the only dataset already shaped as career rows (one row per player per format)
  - carries balls_faced and strike_rate, so no external ball-by-ball source is needed
  - bowling_profile.csv is row-aligned with batting_profile.csv (same Name/Format order),
    so the two are concatenated rather than joined (a name join would multiply 27
    duplicate (Name, Format) keys into extra rows).

Added bowling columns (conservative set): balls_bowled, runs_conceded,
bowling_strike_rate, best_bowling_innings, five_wicket_hauls.

Writes tier1_test.db only. cricket.db is never opened.
"""

from pathlib import Path
import re
import sqlite3

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "datasets download" / "jayanthbhansali" / "extracted"
OUT_DB = ROOT / "tier1_test.db"

FORMAT_MAP = {"Test": "test", "ODI": "odi", "T20I": "t20"}  # IPL is not a schema format
HONORIFICS = {"sir", "dame", "mr", "mrs", "ms", "dr"}

COLUMNS = [
    ("player_id", "TEXT"),
    ("player_name", "TEXT"),
    ("country", "TEXT"),
    ("format", "TEXT"),
    ("matches", "INTEGER"),
    ("innings", "INTEGER"),
    ("runs", "INTEGER"),
    ("not_outs", "INTEGER"),
    ("batting_average", "REAL"),
    ("strike_rate", "REAL"),
    ("hundreds", "INTEGER"),
    ("fifties", "INTEGER"),
    ("high_score", "INTEGER"),
    ("balls_faced", "INTEGER"),
    ("wickets", "INTEGER"),
    ("bowling_average", "REAL"),
    ("economy", "REAL"),
    # conservative bowling additions
    ("balls_bowled", "INTEGER"),
    ("runs_conceded", "INTEGER"),
    ("bowling_strike_rate", "REAL"),
    ("best_bowling_innings", "TEXT"),
    ("five_wicket_hauls", "INTEGER"),
]


def slugify(name: str) -> str:
    words = [w for w in re.split(r"\s+", name.strip()) if w]
    if words and words[0].lower().rstrip(".") in HONORIFICS:
        words = words[1:]
    text = " ".join(words).lower()
    text = text.replace("'", "").replace(".", "")
    text = re.sub(r"[^a-z0-9]+", "_", text).strip("_")
    return text


def load_countries() -> pd.Series:
    """Player name -> country, from the bhuvaneshprasad Test cards.

    A player's country is the team he appeared for most often (dual nationals such
    as Abdul Kardar and Albert Trott keep their primary side, and ICC World XI
    appearances are ignored). Players who never appear in a Test card inherit the
    country of their players_info country_id, learned from the card data.
    """
    cards = ROOT / "datasets download" / "bhuvaneshprasad" / "extracted"
    bat = pd.read_csv(cards / "test_Batting_Card.csv", usecols=["team", "batsman"])
    bowl = pd.read_csv(cards / "test_Bowling_Card.csv", usecols=["team", "bowler id"])
    info = pd.read_csv(cards / "players_info.csv", usecols=["player_id", "player_name", "country_id", "gender"])

    rows = [(i, t) for t, i in zip(bat["team"], bat["batsman"])]
    rows += [(i, t) for t, i in zip(bowl["team"], bowl["bowler id"])]
    played = pd.DataFrame(rows, columns=["id", "team"])
    played = played[played["team"] != "ICC World XI"]
    primary = (
        played.value_counts(["id", "team"])
        .reset_index(name="n")
        .sort_values(["id", "n"], ascending=[True, False])
        .drop_duplicates("id")
        .set_index("id")["team"]
    )

    info["team"] = info["player_id"].map(primary)
    learned = (
        info.dropna(subset=["team"])
        .groupby("country_id")["team"]
        .agg(lambda s: s.value_counts().idxmax())
    )
    info["country"] = info["team"].fillna(info["country_id"].map(learned))

    info = info[info["gender"] == "M"]
    # One name, two countries means two different players: leave it unresolved.
    return info.groupby("player_name")["country"].agg(
        lambda s: s.value_counts().idxmax() if s.nunique() == 1 else None
    )


def to_num(series: pd.Series) -> pd.Series:
    """Source uses '-' for undefined values; force them back to NULL."""
    return pd.to_numeric(series.astype(str).str.strip().replace({"-": None}), errors="coerce")


def build() -> pd.DataFrame:
    bat = pd.read_csv(SRC / "batting_profile.csv")
    bowl = pd.read_csv(SRC / "bowling_profile.csv")

    assert len(bat) == len(bowl), "batting/bowling rows differ"
    assert (bat["Name"].values == bowl["Name"].values).all()
    assert (bat["Format"].values == bowl["Format"].values).all()

    df = pd.DataFrame({
        "player_name": bat["Name"],
        "format": bat["Format"].map(FORMAT_MAP),
        "matches": bat["Matches"],
        "innings": bat["Inn"],
        "runs": bat["Runs"],
        "not_outs": bat["NO"],
        "batting_average": to_num(bat["Avg"]),
        "strike_rate": to_num(bat["SR"]),
        "hundreds": bat["100"],
        "fifties": bat["50"],
        "high_score": pd.to_numeric(bat["HS"], errors="coerce"),
        "balls_faced": pd.to_numeric(bat["BF"], errors="coerce"),
        "wickets": bowl["Wkts"],
        "bowling_average": to_num(bowl["Avg"]),
        "economy": to_num(bowl["Econ"]),
        "balls_bowled": bowl["B"],
        "runs_conceded": bowl["Runs"],
        "bowling_strike_rate": to_num(bowl["SR"]),
        "best_bowling_innings": bowl["BBI"].astype("string").str.replace(" ", "", regex=False),
        "five_wicket_hauls": bowl["5W"],
    })

    df["country"] = df["player_name"].map(load_countries())

    # IPL has no format value in the schema.
    df = df[df["format"].notna()].copy()

    # BF of 0 means "not recorded", so SR=0.0 from the source is not a real rate.
    unknown_bf = df["balls_faced"] == 0
    df.loc[unknown_bf, ["balls_faced"]] = pd.NA
    df.loc[unknown_bf, "strike_rate"] = pd.NA

    for col in ["balls_bowled", "runs_conceded", "five_wicket_hauls", "wickets"]:
        df[col] = pd.to_numeric(df[col], errors="coerce").fillna(0).astype("int64")

    for col in ["matches", "innings", "runs", "not_outs", "hundreds", "fifties"]:
        df[col] = pd.to_numeric(df[col], errors="coerce").astype("int64")

    df["player_id"] = df["player_name"].map(slugify)

    # Same slug in the same format means two different people; suffix in file order.
    dup = df.duplicated(["player_id", "format"], keep="first")
    counter: dict[tuple[str, str], int] = {}
    for idx in df.index[dup]:
        key = (df.at[idx, "player_id"], df.at[idx, "format"])
        counter[key] = counter.get(key, 1) + 1
        df.at[idx, "player_id"] = f"{key[0]}_{counter[key]}"

    return df[list(dict(COLUMNS))][list(dict(COLUMNS))]


def main() -> None:
    df = build()

    if OUT_DB.exists():
        OUT_DB.unlink()

    ddl = ",\n            ".join(f"{name} {typ}" for name, typ in COLUMNS)
    con = sqlite3.connect(OUT_DB)
    con.execute(
        f"CREATE TABLE tier1_career_summary (\n            {ddl},\n"
        "            PRIMARY KEY (player_id, format)\n        )"
    )
    df.to_sql("tier1_career_summary", con, if_exists="append", index=False)
    con.commit()

    print(f"wrote {len(df)} rows to {OUT_DB.name}")
    print("\nrows by format:")
    print(df["format"].value_counts().sort_index().to_string())
    test = df[df["format"] == "test"]
    print(f"\ntest rows: {len(test)} (target 2500-3500)")
    print(f"test rows with wickets>0: {(test['wickets'] > 0).sum()} (target 1500-2500)")
    print(f"unique (player_id, format): {df[['player_id', 'format']].drop_duplicates().shape[0]}")
    print(f"null player_name: {df['player_name'].isna().sum()}")
    print(f"null country: {df['country'].isna().sum()} "
          f"({df['country'].notna().mean():.1%} populated)")
    print(f"null batting_average: {df['batting_average'].isna().sum()}")
    print(f"null strike_rate: {df['strike_rate'].isna().sum()}")
    print(f"null balls_faced: {df['balls_faced'].isna().sum()}")
    print(f"null bowling_average: {df['bowling_average'].isna().sum()}")
    print(f"null best_bowling_innings: {df['best_bowling_innings'].isna().sum()}")

    print("\nspot checks (test):")
    for name in ["Sachin Tendulkar", "Shane Warne", "Sir Donald Bradman", "Sir Alastair Cook"]:
        row = test[test["player_name"] == name]
        if row.empty:
            print(f"  {name}: not found")
            continue
        r = row.iloc[0]
        print(
            f"  {name}: {r['matches']} m, {r['runs']} runs, avg {r['batting_average']}, "
            f"SR {r['strike_rate']}, {r['wickets']} wkts, avg {r['bowling_average']}, "
            f"BBI {r['best_bowling_innings']}, 5W {r['five_wicket_hauls']}"
        )

    con.close()


if __name__ == "__main__":
    main()
