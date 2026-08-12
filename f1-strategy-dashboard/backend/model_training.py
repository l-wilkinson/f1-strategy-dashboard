from main import fetch_json
import asyncio
import numpy as np
import pandas as pd
from sklearn.svm import SVR
from sklearn.ensemble import RandomForestRegressor
from xgboost import XGBRegressor
from sklearn.preprocessing import StandardScaler
from sklearn.metrics import mean_absolute_error
import joblib
from pathlib import Path


async def get_training_data(session_keys):
    training_data = []
    for key in session_keys:
        await asyncio.sleep(7)

        laps_json, stints_json, weather_json = await asyncio.gather(
            fetch_json(f"https://api.openf1.org/v1/laps?session_key={key}"),
            fetch_json(f"https://api.openf1.org/v1/stints?session_key={key}"),
            fetch_json(f"https://api.openf1.org/v1/weather?session_key={key}"),
        )

        if not laps_json or not stints_json or not weather_json:
            print(f"could not fetch necessary data for {key}, skipping")
            continue

        laps = pd.DataFrame(laps_json)
        stints = pd.DataFrame(stints_json)
        weather = pd.DataFrame(weather_json)

        laps["session_key"] = key

        laps = laps.merge(
            stints[
                [
                    "driver_number",
                    "lap_start",
                    "lap_end",
                    "compound",
                    "tyre_age_at_start",
                    "stint_number",
                ]
            ],
            on="driver_number",
            how="left",
        )

        laps = laps[
            (laps["lap_number"] >= laps["lap_start"])
            & (laps["lap_number"] <= laps["lap_end"])
        ]

        training_data.append(
            {"session_key": key, "laps": laps, "stints": stints, "weather": weather}
        )

    return training_data


def process_data(training_data):
    processed_laps = []

    for race in training_data:
        laps = race["laps"].copy()
        weather = race["weather"]
        stints = race["stints"]

        laps["date_start"] = pd.to_datetime(laps["date_start"], format="ISO8601")
        weather["date"] = pd.to_datetime(weather["date"], format="ISO8601")

        laps.dropna(subset=["date_start"], inplace=True)

        laps = pd.merge_asof(
            laps.sort_values("date_start"),
            weather[["date", "track_temperature"]].sort_values("date"),
            left_on="date_start",
            right_on="date",
            direction="backward",
        )

        laps["track_temperature"] = laps["track_temperature"].ffill().bfill()

        session_median = laps["lap_duration"].median()
        laps = laps[laps["lap_duration"] <= (session_median * 1.07)]

        laps = laps[laps["lap_number"] > 1]

        in_laps = stints[["driver_number", "lap_end"]].rename(
            columns={"lap_end": "lap_number"}
        )
        in_laps["is_in_lap"] = True
        laps = laps.merge(in_laps, on=["driver_number", "lap_number"], how="left")
        laps = laps[laps["is_in_lap"] != True]
        laps.drop(columns=["is_in_lap"], inplace=True)

        laps.sort_values(["driver_number", "lap_number"], inplace=True)

        # Tyre age calculation adapted from Google Gemini (2026)
        laps["tyre_age"] = (
            laps.groupby(["driver_number", "stint_number"]).cumcount() + 1
        ) + laps["tyre_age_at_start"].fillna(0)

        laps["tyre_age_squared"] = laps["tyre_age"] ** 2

        total_laps = laps["lap_number"].max()
        laps["fuel_load"] = np.maximum(total_laps - laps["lap_number"], 0) / total_laps

        clean_median = laps["lap_duration"].median()
        laps["pace_delta"] = laps["lap_duration"] - clean_median

        processed_laps.append(laps)

    processed_data = pd.concat(processed_laps, ignore_index=True)

    # Onehot encoding adapted from Google Gemini (2026)
    processed_data = pd.get_dummies(
        processed_data, columns=["compound"], prefix="tyre", dtype=int
    )
    for col in ["tyre_SOFT", "tyre_MEDIUM", "tyre_HARD"]:
        if col not in processed_data.columns:
            processed_data[col] = 0

    processed_data.dropna(inplace=True)

    return processed_data


FEATURE_COLS = [
    "tyre_age",
    "tyre_age_squared",
    "fuel_load",
    "track_temperature",
    "tyre_SOFT",
    "tyre_MEDIUM",
    "tyre_HARD",
]


def train_model(processed_data, model_type, test_session_key):
    train_data = processed_data[processed_data["session_key"] != test_session_key]
    test_data = processed_data[processed_data["session_key"] == test_session_key]

    X_train = train_data[FEATURE_COLS].values
    y_train = train_data["pace_delta"].values
    X_test = test_data[FEATURE_COLS].values
    y_test = test_data["pace_delta"].values

    scaler_X = StandardScaler()
    scaler_y = StandardScaler()
    X_train_scaled = scaler_X.fit_transform(X_train)
    X_test_scaled = scaler_X.transform(X_test)
    y_train_scaled = scaler_y.fit_transform(y_train.reshape(-1, 1)).ravel()

    # parameters tuned by tune.py
    if model_type == "SVR":
        model = SVR(kernel="rbf", C=5.2916, gamma=0.0579, epsilon=0.0330)
    elif model_type == "XGB":
        model = XGBRegressor(
            n_estimators=137,
            learning_rate=0.0121,
            max_depth=2,
            random_state=1503,
            n_jobs=-1,
        )
    elif model_type == "RF":
        model = RandomForestRegressor(
            n_estimators=276,
            max_depth=5,
            min_samples_leaf=2,
            min_samples_split=11,
            random_state=1503,
            n_jobs=-1,
        )

    model.fit(X_train_scaled, y_train_scaled)

    scaled_predictions = model.predict(X_test_scaled)
    predicted_seconds = scaler_y.inverse_transform(
        scaled_predictions.reshape(-1, 1)
    ).ravel()

    model_mae = mean_absolute_error(y_test, predicted_seconds)
    print(f"[{model_type}] MAE on Test Set: {model_mae:.3f} seconds")

    trained_models_dir = Path(__file__).resolve().parent / "trained_models"
    trained_models_dir.mkdir(exist_ok=True)

    joblib.dump(model, trained_models_dir / f"{model_type}_model.pkl")
    joblib.dump(scaler_X, trained_models_dir / f"{model_type}_scaler_x.pkl")
    joblib.dump(scaler_y, trained_models_dir / f"{model_type}_scaler_y.pkl")

    print(f"{model_type} saved. {len(train_data)} training laps.\n")


async def main():
    print("Collecting data.")
    raw_data = await get_training_data(train_keys)

    print("Processing data.")
    processed_data = process_data(raw_data)

    print("Training models.")
    for model_type in ["SVR", "XGB", "RF"]:
        train_model(processed_data, model_type=model_type, test_session_key=9165)


if __name__ == "__main__":
    train_keys = [
        9189,
        9205,
        9181,
        9213,
        9221,
        9173,
        9165,
        9157,
        9472,
        9480,
        9488,
        9523,
        9673,
        9531,
        9550,
        9858,
        9904,
        9928,
        9939,
        9920,
        9839,
    ]

    asyncio.run(main())
