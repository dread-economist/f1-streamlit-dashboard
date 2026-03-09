import requests
import pandas as pd
import streamlit as st
import plotly.express as px

BASE_URL = "https://api.openf1.org/v1"

st.set_page_config(page_title="F1 Driver Dashboard", layout="wide")


@st.cache_data(ttl=30)
def get_openf1(endpoint: str, params=None) -> pd.DataFrame:
    url = f"{BASE_URL}/{endpoint}"
    response = requests.get(url, params=params or {}, timeout=30)

    if response.status_code != 200:
        raise requests.HTTPError(
            f"{response.status_code} error for {response.url}\n{response.text[:300]}",
            response=response
        )

    data = response.json()
    if not data:
        return pd.DataFrame()
    return pd.DataFrame(data)


def safe_numeric(df: pd.DataFrame, cols: list[str]) -> pd.DataFrame:
    for c in cols:
        if c in df.columns:
            df[c] = pd.to_numeric(df[c], errors="coerce")
    return df


st.title("Formula 1 Driver Dashboard")
st.caption("Live / recent session explorer built with Streamlit + OpenF1")

with st.sidebar:
    st.header("Controls")
    session_key = st.text_input("Session key", value="latest")
    load_telemetry = st.checkbox("Load telemetry for selected drivers", value=True)

st.info(
    "If `latest` fails for telemetry, try a numeric historical session key instead."
)

# Load lighter endpoints first
try:
    drivers = get_openf1("drivers", {"session_key": session_key})
    laps = get_openf1("laps", {"session_key": session_key})
except requests.HTTPError as e:
    st.error(f"Could not load session data.\n\n{e}")
    st.stop()

if drivers.empty:
    st.warning("No driver data returned. Try another session key.")
    st.stop()

drivers = drivers[["driver_number", "full_name", "name_acronym", "team_name"]].drop_duplicates()
drivers = drivers.sort_values(["team_name", "full_name"])

driver_options = drivers["driver_number"].tolist()
default_selection = driver_options[:2] if len(driver_options) >= 2 else driver_options

selected_drivers = st.multiselect(
    "Choose drivers",
    options=driver_options,
    default=default_selection,
    format_func=lambda x: f"{x} - {drivers.loc[drivers['driver_number'] == x, 'full_name'].iloc[0]}"
)

if not selected_drivers:
    st.info("Select at least one driver.")
    st.stop()

filtered_drivers = drivers[drivers["driver_number"].isin(selected_drivers)].copy()

if not laps.empty:
    laps = safe_numeric(
        laps,
        [
            "lap_duration",
            "duration_sector_1",
            "duration_sector_2",
            "duration_sector_3",
            "st_speed",
            "lap_number"
        ]
    )
    laps = laps[laps["driver_number"].isin(selected_drivers)].copy()

# Load telemetry only for selected drivers
car_data = pd.DataFrame()

if load_telemetry:
    car_params = [("session_key", session_key)]
    for d in selected_drivers:
        car_params.append(("driver_number", int(d)))

    try:
        car_data = get_openf1("car_data", car_params)
        car_data = safe_numeric(car_data, ["speed", "throttle", "brake", "rpm", "n_gear"])
        if "date" in car_data.columns:
            car_data["date"] = pd.to_datetime(car_data["date"], errors="coerce")
    except requests.HTTPError as e:
        st.warning(
            "Telemetry could not be loaded for this session. "
            "Try a numeric historical session key instead of `latest`, "
            "or select fewer drivers."
        )
        st.code(str(e))

col1, col2 = st.columns([1, 1])

with col1:
    st.subheader("Selected drivers")
    st.dataframe(filtered_drivers, use_container_width=True)

with col2:
    if not car_data.empty:
        speed_summary = (
            car_data.groupby("driver_number", as_index=False)
            .agg(
                max_speed=("speed", "max"),
                avg_speed=("speed", "mean")
            )
            .merge(filtered_drivers, on="driver_number", how="left")
            .sort_values("max_speed", ascending=False)
        )
        st.subheader("Speed summary")
        st.dataframe(
            speed_summary[["driver_number", "full_name", "team_name", "max_speed", "avg_speed"]],
            use_container_width=True
        )
    else:
        st.subheader("Speed summary")
        st.info("No telemetry loaded.")

st.subheader("Lap summary")

if not laps.empty:
    lap_summary = (
        laps.groupby("driver_number", as_index=False)
        .agg(
            best_lap=("lap_duration", "min"),
            best_s1=("duration_sector_1", "min"),
            best_s2=("duration_sector_2", "min"),
            best_s3=("duration_sector_3", "min"),
            best_speed_trap=("st_speed", "max"),
            laps_completed=("lap_number", "max")
        )
        .merge(filtered_drivers, on="driver_number", how="left")
        .sort_values("best_lap", na_position="last")
    )

    st.dataframe(
        lap_summary[
            [
                "driver_number",
                "full_name",
                "team_name",
                "best_lap",
                "best_s1",
                "best_s2",
                "best_s3",
                "best_speed_trap",
                "laps_completed",
            ]
        ],
        use_container_width=True
    )
else:
    st.info("No lap data available.")

st.subheader("Speed over time")

if not car_data.empty and "date" in car_data.columns:
    chart_df = car_data.merge(
        filtered_drivers[["driver_number", "name_acronym"]],
        on="driver_number",
        how="left"
    )

    fig = px.line(
        chart_df.sort_values("date"),
        x="date",
        y="speed",
        color="name_acronym",
        title="Driver speed over time"
    )
    fig.update_layout(xaxis_title="Time", yaxis_title="Speed (km/h)")
    st.plotly_chart(fig, use_container_width=True)
else:
    st.info("No time-series telemetry available.")

st.subheader("Raw data")

tab1, tab2, tab3 = st.tabs(["Drivers", "Laps", "Car data"])

with tab1:
    st.dataframe(drivers, use_container_width=True)

with tab2:
    st.dataframe(laps if not laps.empty else pd.DataFrame(), use_container_width=True)

with tab3:
    st.dataframe(car_data if not car_data.empty else pd.DataFrame(), use_container_width=True)