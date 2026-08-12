from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
import httpx
import asyncio
import pandas as pd
import numpy as np
import joblib
from pathlib import Path

api_server = FastAPI()

# CORS middleware adapted from Google Gemini (2026)
api_server.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

BACKEND_DIR = Path(__file__).resolve().parent
trained_models_dir = BACKEND_DIR / "trained_models"


try:
    MODELS = {
        "SVR": joblib.load(trained_models_dir / "SVR_model.pkl"),
        "RF": joblib.load(trained_models_dir / "RF_model.pkl"),
        "XGB": joblib.load(trained_models_dir / "XGB_model.pkl"),
    }
    SCALER_X = {
        "SVR": joblib.load(trained_models_dir / "SVR_scaler_x.pkl"),
        "RF": joblib.load(trained_models_dir / "RF_scaler_x.pkl"),
        "XGB": joblib.load(trained_models_dir / "XGB_scaler_x.pkl"),
    }
    SCALER_Y = {
        "SVR": joblib.load(trained_models_dir / "SVR_scaler_y.pkl"),
        "RF": joblib.load(trained_models_dir / "RF_scaler_y.pkl"),
        "XGB": joblib.load(trained_models_dir / "XGB_scaler_y.pkl"),
    }
    print("Models and Scalers loaded successfully.")
except Exception as e:
    print(f"Error loading models: {e}")


session_cache = {}


async def fetch_json(api_url):
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            api_response = await client.get(api_url)
            if api_response.status_code == 200:
                return api_response.json()
    except httpx.RequestError as e:
        print(f"error fetching {api_url}: {e}")
        return None


@api_server.get("/api/races/{year}")
async def get_races(year: int):
    race_calendar = await fetch_json(
        f"https://api.openf1.org/v1/sessions?year={year}&session_name=Race"
    )
    if not race_calendar:
        raise HTTPException(
            status_code=502, detail="Failed to fetch calendar from OpenF1 API"
        )
    return {
        "year": year,
        "races": [
            {
                "session_key": race.get("session_key"),
                "country": race.get("country_name"),
                "circuit": race.get("circuit_short_name"),
            }
            for race in race_calendar
        ],
    }


@api_server.get("/api/analysis/{session_key}")
async def get_analysis_data(session_key: int):
    laps_json, driver_json, pits_json = await asyncio.gather(
        fetch_json(f"https://api.openf1.org/v1/laps?session_key={session_key}"),
        fetch_json(f"https://api.openf1.org/v1/drivers?session_key={session_key}"),
        fetch_json(
            f"https://api.openf1.org/v1/pit?session_key={session_key}"
        ),  # Pit endpoint usage credit to Google Gemini (2026)
    )

    pits_json = pits_json or []

    if not laps_json or not driver_json:
        raise HTTPException(
            status_code=502, detail="Failed to fetch data from OpenF1 API"
        )

    # Driver colour retrieval adapted from Google Gemini (2026)
    driver_details = {}
    for driver in driver_json:
        driver_num = str(driver["driver_number"])
        colour = f"#{driver['team_colour']}" if driver.get("team_colour") else "#FFFFFF"
        driver_details[driver_num] = {
            "acronym": driver["name_acronym"],
            "colour": colour,
            "team": driver["team_name"],
        }

    driver_pits = {}
    for pit in pits_json:
        driver_num = str(pit.get("driver_number"))
        lap_num = pit.get("lap_number")
        if lap_num:
            driver_pits.setdefault(driver_num, []).append(lap_num)

    laps = pd.DataFrame(laps_json)
    laps = laps.dropna(subset=["lap_duration"]).copy()

    laps_by_driver = {
        str(driver): driver_telemetry.to_dict(orient="records")
        for driver, driver_telemetry in laps[
            ["driver_number", "lap_number", "lap_duration"]
        ].groupby("driver_number")
    }

    total_laps = int(laps["lap_number"].max())

    return {
        "total_laps": total_laps,
        "drivers_times": laps_by_driver,
        "driver_details": driver_details,
        "pit_stops": driver_pits,
    }


async def load_session(session_key: int):
    if session_key in session_cache:
        return session_cache[session_key]

    laps_json, weather_json, stints_json = await asyncio.gather(
        fetch_json(f"https://api.openf1.org/v1/laps?session_key={session_key}"),
        fetch_json(f"https://api.openf1.org/v1/weather?session_key={session_key}"),
        fetch_json(f"https://api.openf1.org/v1/stints?session_key={session_key}"),
    )

    if not laps_json or not weather_json or not stints_json:
        return None

    laps = pd.DataFrame(laps_json)
    laps = laps.dropna(subset=["lap_duration"]).copy()

    weather = pd.DataFrame(weather_json)
    stints = pd.DataFrame(stints_json)

    session_cache[session_key] = {"laps": laps, "weather": weather, "stints": stints}

    return session_cache[session_key]


def cleaning_and_median(laps: pd.DataFrame, stints: pd.DataFrame):
    raw_median = laps["lap_duration"].median()
    clean_laps = laps[
        laps["lap_duration"] <= raw_median * 1.07
    ].copy()  # uses same 107% rule that F1 uses itself

    clean_laps = clean_laps[clean_laps["lap_number"] > 1]

    in_laps = (
        stints[["driver_number", "lap_end"]]
        .dropna()
        .rename(columns={"lap_end": "lap_number"})
        .assign(is_in_lap=True)
    )
    clean_laps = clean_laps.merge(
        in_laps, on=["driver_number", "lap_number"], how="left"
    )
    clean_laps = clean_laps[clean_laps["is_in_lap"] != True].drop(columns=["is_in_lap"])

    median_pace = clean_laps["lap_duration"].median()
    return clean_laps, median_pace, raw_median


@api_server.get(
    "/api/predict/{session_key}/{driver_number}/{pit_lap}/{new_compound}/{model_type}"
)
async def get_prediction(
    session_key: int,
    driver_number: int,
    pit_lap: int,
    new_compound: str,
    model_type: str,
):
    model = MODELS[model_type]
    scaler_X = SCALER_X[model_type]
    scaler_y = SCALER_Y[model_type]

    data = await load_session(session_key)
    if not data:
        raise HTTPException(
            status_code=502, detail="Failed to fetch data for this session"
        )

    laps = data["laps"]
    weather = data["weather"]
    stints = data["stints"]
    total_laps = int(laps["lap_number"].max())
    median_track_temp = weather["track_temperature"].median()

    clean_laps, median_pace, raw_median = cleaning_and_median(laps, stints)

    driver_laps = laps[laps["driver_number"] == driver_number].sort_values("lap_number")
    if driver_laps.empty:
        raise HTTPException(
            status_code=404,
            detail="Selected driver has no valid telemetry for this session",
        )

    laps_before_pit = driver_laps[driver_laps["lap_number"] < pit_lap]

    field_before_pit = clean_laps[clean_laps["lap_number"] < pit_lap]
    field_pace_median = (
        field_before_pit["lap_duration"].median()
        if not field_before_pit.empty
        else median_pace
    )

    # Pace offset idea and logic proposed by Google Gemini (2026)
    pace_offset = 0.0
    if not laps_before_pit.empty:
        driver_early_clean = laps_before_pit[
            laps_before_pit["lap_duration"] <= raw_median * 1.07
        ]["lap_duration"]

        driver_median = driver_early_clean.median()
        pace_offset = driver_median - field_pace_median

    all_laps_before_pit = pd.DataFrame({"lap_number": range(1, pit_lap)})
    driver_laps_filled = all_laps_before_pit.merge(
        driver_laps[["lap_number", "lap_duration"]], on="lap_number", how="left"
    )

    driver_laps_filled["lap_duration"] = driver_laps_filled["lap_duration"].interpolate(
        method="linear", limit_direction="both"
    )

    lap_time_map = dict(
        zip(
            driver_laps_filled["lap_number"].astype(int),
            driver_laps_filled["lap_duration"],
        )
    )

    known_laps = driver_laps["lap_number"].astype(int).tolist()

    simulated_race = []
    for lap_num in range(1, pit_lap):
        lap_time = lap_time_map.get(lap_num)
        simulated_race.append(
            {
                "lap": lap_num,
                "time": round(float(lap_time), 3),
                "is_simulated": False,
                "is_pit_lap": lap_num not in known_laps,
            }
        )

    pit_stop_penalty = await calculate_pit_penalty(session_key)
    simulated_race.append(
        {
            "lap": pit_lap,
            "time": round(
                float(laps_before_pit.iloc[-1]["lap_duration"] + pit_stop_penalty),
                3,
            ),
            "is_simulated": True,
            "is_pit_lap": True,
        }
    )

    future_lap_nums = np.arange(pit_lap + 1, total_laps + 1)
    future_lap_count = len(future_lap_nums)
    tyre_age = future_lap_nums - pit_lap
    tyre_age_squared = tyre_age**2
    fuel_load = np.maximum(total_laps - future_lap_nums, 0) / total_laps
    track_temp = np.full(future_lap_count, median_track_temp)
    is_soft = np.full(future_lap_count, 1 if new_compound == "SOFT" else 0)
    is_medium = np.full(future_lap_count, 1 if new_compound == "MEDIUM" else 0)
    is_hard = np.full(future_lap_count, 1 if new_compound == "HARD" else 0)

    X = np.column_stack(
        [
            tyre_age,
            tyre_age_squared,
            fuel_load,
            track_temp,
            is_soft,
            is_medium,
            is_hard,
        ]
    )
    X_scaled = scaler_X.transform(X)

    y_scaled = model.predict(X_scaled)
    predicted_pace_deltas = scaler_y.inverse_transform(y_scaled.reshape(-1, 1)).ravel()

    for lap_num, pace_delta in zip(future_lap_nums, predicted_pace_deltas):
        predicted_time = median_pace + pace_delta + pace_offset
        simulated_race.append(
            {
                "lap": int(lap_num),
                "time": round(float(predicted_time), 3),
                "is_simulated": True,
                "is_pit_lap": False,
            }
        )

    actual_laps = driver_laps.copy()
    actual_laps["lap"] = actual_laps["lap_number"].astype(int)
    actual_laps["time"] = actual_laps["lap_duration"].round(3)
    ghost = actual_laps[["lap", "time"]].to_dict(orient="records")

    return {
        "driver_number": driver_number,
        "compound": new_compound,
        "strategy": simulated_race,
        "actual_race": ghost,
        "total_laps": total_laps,
    }


@api_server.get("/api/simulator/setup/{session_key}")
async def get_simulator_setup(session_key: int):
    drivers_json, stints_json, pits_json = await asyncio.gather(
        fetch_json(f"https://api.openf1.org/v1/drivers?session_key={session_key}"),
        fetch_json(f"https://api.openf1.org/v1/stints?session_key={session_key}"),
        fetch_json(f"https://api.openf1.org/v1/pit?session_key={session_key}"),
    )

    if not drivers_json or not stints_json or not pits_json:
        raise HTTPException(
            status_code=502, detail="Failed to fetch setup data from OpenF1 API"
        )

    has_wet_tyres = any(
        str(stint.get("compound")) in ["WET", "INTERMEDIATE"] for stint in stints_json
    )
    if has_wet_tyres:
        raise HTTPException(
            status_code=422,
            detail="Race Rejected: this session contains Wet or Intermediate tyre conditions, which the model is not trained to simulate",
        )

    stints = pd.DataFrame(stints_json)
    total_laps = int(stints["lap_end"].max())

    driver_pits = {}
    for pit in pits_json:
        driver_num = pit.get("driver_number")
        lap_num = pit.get("lap_number")
        driver_pits.setdefault(driver_num, []).append(lap_num)

    drivers = []
    # Race compound usage adapted from Claude (2026)
    driver_compounds = {}
    sorted_stints = sorted(stints_json, key=lambda s: s.get("stint_number") or 0)
    for stint in sorted_stints:
        driver_num = stint.get("driver_number")
        compound = stint.get("compound")
        if compound:
            driver_compounds.setdefault(driver_num, []).append(compound)

    for driver in drivers_json:
        driver_num = driver.get("driver_number")
        if driver_num not in driver_compounds:
            continue
        drivers.append(
            {
                "driver_number": driver_num,
                "acronym": driver.get("name_acronym", f"Car {driver_num}"),
                "team": driver.get("team_name", "Unknown"),
                "compounds_used": driver_compounds[driver_num],
                "actual_pit_laps": sorted(driver_pits.get(driver_num, [])),
            }
        )

    drivers.sort(key=lambda d: (d["team"], d["acronym"]))

    # Multi-stop strategy warning logic adapted from Google Gemini (2026)
    multipit_warnings = []
    multi_pit_drivers = [
        driver["acronym"] for driver in drivers if len(driver["actual_pit_laps"]) > 1
    ]
    if multi_pit_drivers:
        multipit_warnings.append(
            f"This race contains multi-stop strategies ({', '.join(multi_pit_drivers)}). "
            "The simulator models a single pit stop only."
        )

    return {
        "drivers": drivers,
        "total_laps": total_laps,
        "multipit_warnings": multipit_warnings,
    }


async def calculate_pit_penalty(session_key: int):
    DEFAULT_PENALTY = 24.0

    pits_json = await fetch_json(
        f"https://api.openf1.org/v1/pit?session_key={session_key}"
    )
    if pits_json:
        valid_stops = [
            pit["pit_duration"]
            for pit in pits_json
            if pit.get("pit_duration") and 15.0 <= pit["pit_duration"] <= 40.0
        ]
        if len(valid_stops) >= 3:
            return round(float(np.median(valid_stops)), 3)

    return DEFAULT_PENALTY
