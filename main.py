import json
import hashlib
import os
from pathlib import Path
import tempfile

import httpx
import polars as pl
import plotly.express as px
import streamlit as st


API_URL = "https://api.popflash.site/api/rest"
DATA_DIR = Path(__file__).resolve().parent / "data"
MAX_NEW_MATCHES = 5


def flatten_value(value):
    """Keep simple values as-is; turn nested data into readable text."""
    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=False)
    return value


@st.cache_data(ttl=3600, show_spinner=False)
def load_matches(clan: str, match_limit: int):
    """Update the local archive with a small batch of uncached matches."""
    name = hashlib.sha256(clan.encode("utf-8")).hexdigest()[:16]
    path = DATA_DIR / f"matches_{name}.jsonl"
    rows = []
    if path.exists():
        try:
            with path.open(encoding="utf-8") as f:
                rows = [json.loads(line) for line in f if line.strip()]
            cached_ids = {str(row["match_id"]) for row in rows}
        except (OSError, ValueError, KeyError, TypeError) as exc:
            raise RuntimeError(f"Could not read saved data: {exc}") from exc
    else:
        cached_ids = set()

    try:
        rows, available, errors, pending = fetch_matches(
            clan, match_limit, rows, cached_ids
        )
    except (httpx.HTTPError, ValueError, KeyError) as exc:
        if not rows:
            raise RuntimeError(f"API request failed and no saved data exists: {exc}") from exc
        return rows, len(cached_ids), [], f"API request failed: {exc}. Showing saved data."

    notice = f"{pending} more matches to fetch; click Refresh data for the next batch." if pending else None
    if len(rows) and len({str(row["match_id"]) for row in rows}) > len(cached_ids):
        temp_path = None
        try:
            DATA_DIR.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=DATA_DIR, delete=False) as f:
                temp_path = Path(f.name)
                for row in rows:
                    f.write(json.dumps(row, ensure_ascii=False) + "\n")
            os.replace(temp_path, path)
        except OSError as exc:
            notice = f"Could not save archive: {exc}. " + (notice or "")
        finally:
            if temp_path is not None:
                temp_path.unlink(missing_ok=True)
    return rows, available, errors, notice


def fetch_matches(clan: str, match_limit: int, rows: list, cached_ids: set):
    errors = []

    with httpx.Client(
        timeout=30.0,
        follow_redirects=True,
        headers={
            "User-Agent": "672"
        }
    ) as client:
        response = client.get(
            f"{API_URL}/clan/{clan}/matches",
            params={"limit": match_limit},
        )
        response.raise_for_status()

        clan_data = response.json().get("clan", [])
        if not clan_data:
            raise ValueError(f"No clan found for {clan!r}.")

        entries = clan_data[0].get("clan_matches", [])
        matches = [entry["match"] for entry in entries if entry.get("match")]

        missing = []
        seen = set(cached_ids)
        for match in matches[:match_limit]:
            match_id = match.get("id")
            if match_id is not None and str(match_id) not in seen:
                missing.append(match)
                seen.add(str(match_id))
        pending = max(0, len(missing) - MAX_NEW_MATCHES)

        for match in missing[:MAX_NEW_MATCHES]:
            match_id = match.get("id")
            if match_id is None:
                continue

            try:
                response = client.get(f"{API_URL}/match/{match_id}")
                response.raise_for_status()
                match_data = response.json()["match"]
                users = match_data.get("users_matches", [])

                match_rows = []
                for entry in users:
                    # Exclude spectators.
                    if not entry.get("team"):
                        continue

                    user = entry.get("user") or {}

                    # Preserve the available stats without mutating the response.
                    row = {
                        key: flatten_value(value)
                        for key, value in entry.items()
                        if key not in {"user", "premium"}
                    }

                    row["match_id"] = str(match_id)
                    row["steamid"] = str(user.get("steamid") or "")
                    row["player"] = (
                        user.get("name")
                        or user.get("username")
                        or user.get("steamid")
                        or "Unknown"
                    )

                    row["match_id"] = str(match_id)
                    row["match_date"] = match_data.get("created_at")  # Check key

                    match_rows.append(row)

                if match_rows:
                    rows.extend(match_rows)
                else:
                    errors.append(f"Match {match_id}: no player data returned")

            except (httpx.HTTPError, KeyError, ValueError) as exc:
                errors.append(f"Match {match_id}: {exc}")
                if isinstance(exc, httpx.HTTPStatusError) and exc.response.status_code == 429:
                    break

    return rows, len(matches), errors, pending


def main():
    st.set_page_config(page_title="PopFlash Dashboard", layout="wide")
    st.title("PopFlash match explorer")
    st.caption("Explore player statistics across your clan's matches.")

    with st.sidebar:
        st.header("Data")
        clan = st.text_input("Clan", value="tetrisgod10000").strip()
        match_limit = st.number_input(
            "Maximum matches to load",
            min_value=1,
            max_value=500,
            value=20,
            step=10,
        )

        if st.button("Refresh data"):
            load_matches.clear()

    if not clan:
        st.info("Enter a clan name to get started.")
        return

    try:
        with st.spinner("Loading matches from PopFlash..."):
            rows, available_matches, errors, notice = load_matches(
                clan, int(match_limit)
            )
    except (httpx.HTTPError, ValueError, KeyError, RuntimeError) as exc:
        st.error(f"Could not load clan data: {exc}")
        return

    if notice:
        st.warning(notice)

    if errors:
        st.warning(
            f"Could not load {len(errors)} match(es). "
            "The remaining matches are shown below."
        )
        with st.expander("Show request errors"):
            for error in errors:
                st.write(error)

    if not rows:
        st.info("No player statistics were returned for these matches.")
        return

    # Build from all rows so that stats present only in later matches are kept.
    df = pl.from_dicts(rows, infer_schema_length=None, strict=False)

    df = df.with_columns(
        pl.col("match_date")
        .cast(pl.String)
        .str.slice(0, 10)
        .str.to_date("%Y-%m-%d", strict=False)
    )


    # Remove fields that aren't useful in the table.
    df = df.drop(
        [name for name in ("private", "is_coach", "user_id") if name in df.columns]
    )

    # Link directly to each PopFlash match report.
    df = df.with_columns(
        pl.concat_str(
            pl.lit("https://popflash.site/match/"),
            pl.col("match_id"),
        ).alias("match_url")
    )

    # Put identifying columns first.
    first_columns = [
        column
        for column in ["player", "steamid", "match_url", "team"]
        if column in df.columns
    ]

    df = df.select(
        first_columns
        + [column for column in df.columns if column not in first_columns]
    )

    players = sorted(
        str(player)
        for player in df["player"].drop_nulls().unique().to_list()
    )

    with st.sidebar:
        st.header("Filters")
        selected_players = st.multiselect(
            "Players",
            options=players,
            help="Leave empty to include everyone.",
        )

        after_date = st.date_input(
            "On or after",
            value=None,
            min_value=None,
            max_value=None,
        )

        before_date = st.date_input(
            "On or before",
            value=None,
            min_value=None,
            max_value=None,
        )

    if selected_players:
        df = df.filter(pl.col("player").is_in(selected_players))

    if selected_players:
        df = df.filter(pl.col("player").is_in(selected_players))

    if after_date and before_date and after_date > before_date:
        st.error("The start date must be on or before the end date.")
        st.stop()

    if after_date:
        df = df.filter(pl.col("match_date") >= after_date)

    if before_date:
        df = df.filter(pl.col("match_date") <= before_date)

    if df.is_empty():
        st.info("No rows match the current filters.")
        return

    # Keep the original column names internally for filtering and plotting.
    pdf = df.to_pandas()

    numeric_columns = [
        name
        for name, dtype in df.schema.items()
        if dtype.is_numeric()
           and name not in {"match_id", "steamid", "team"}
    ]

    col1, col2, col3 = st.columns(3)
    col1.metric("Player-match rows", f"{len(pdf):,}")
    col2.metric("Matches loaded", f"{pdf['match_id'].nunique():,}")
    col3.metric("Matches listed or saved", f"{available_matches:,}")

    st.subheader("Player statistics")

    table_view = st.radio(
        "View",
        ["Individual matches", "Player averages"],
        horizontal=True,
    )

    if table_view == "Player averages":
        # Group by Steam ID as well as name so that different players with
        # the same display name aren't combined.
        table_df = (
            df.group_by(["player", "steamid"])
            .agg(
                pl.col("match_id").n_unique().alias("matches"),
                *[
                    pl.col(column).mean().alias(column)
                    for column in numeric_columns
                ],
            )
            .sort("matches", descending=True)
        )

        st.caption(
            "Each row is one player. Statistics are averaged across "
            "their matches; missing values are excluded from each mean."
        )

    else:
        table_df = df.drop("match_id")

        st.caption(
            "Each row is one player in one match. Click a column header "
            "to sort; use the table toolbar to search or download the data."
        )

    # Rename only the displayed table, leaving the plot code unchanged.
    table = table_df.to_pandas().rename(
        columns={
            column: column.replace("_", " ").title()
            for column in table_df.columns
        }
    )

    st.dataframe(
        table,
        hide_index=True,
        width="stretch",
        column_config={
            "Match Url": st.column_config.LinkColumn(
                "Match",
                display_text="View report",
            ),
            "Steamid": st.column_config.TextColumn("Steam ID"),
        },
    )

    st.subheader("Explore the statistics")

    if not numeric_columns:
        st.info("No numeric statistics were found in the API response.")
        return

    distribution_tab, scatter_tab = st.tabs(
        ["Distribution", "Compare two statistics"]
    )

    with distribution_tab:
        stat = st.selectbox("Statistic", numeric_columns, key="distribution")
        chart_type = st.radio(
            "Chart",
            ["Histogram", "Box plot by player"],
            horizontal=True,
        )

        if chart_type == "Histogram":
            fig = px.histogram(
                pdf,
                x=stat,
                color="player",
                barmode="overlay",
                opacity=0.7,
                hover_data=["match_id"],
            )
        else:
            fig = px.box(
                pdf,
                x="player",
                y=stat,
                color="player",
                points="all",
                hover_data=["match_id"],
            )

        st.plotly_chart(fig, width="stretch")

    with scatter_tab:
        x_stat = st.selectbox("X axis", numeric_columns, key="scatter_x")
        y_stat = st.selectbox(
            "Y axis",
            numeric_columns,
            index=min(1, len(numeric_columns) - 1),
            key="scatter_y",
        )

        fig = px.scatter(
            pdf,
            x=x_stat,
            y=y_stat,
            color="player",
            hover_data=["match_id"],
        )
        st.plotly_chart(fig, width="stretch")


if __name__ == "__main__":
    main()