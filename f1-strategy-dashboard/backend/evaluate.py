import time
import requests
import numpy as np
import pandas as pd
from sklearn.metrics import mean_absolute_error, mean_squared_error


def evaluate_race(
    session_key: int,
    driver_number: int,
    pit_lap: int,
    compound: str,
    label: str,
    model_type: str,
):
    print(f"\nevaluating: {label} using {model_type}")
    url = f"http://localhost:8000/api/predict/{session_key}/{driver_number}/{pit_lap}/{compound}/{model_type}"

    for attempt in range(3):
        try:
            response = requests.get(url, timeout=120)
            break
        except requests.exceptions.RequestException as e:
            print(f"attempt {attempt + 1} failed: {e}")
            if attempt < 2:
                time.sleep(5)
            else:
                print("all attempts failed, skipping.")
                return

    data = response.json()

    if not response.ok:
        print(f"error: {data.get('detail', 'unknown error')}")
        return

    strategy = data["strategy"]
    actual_race = data["actual_race"]

    actual_dict = {point["lap"]: point["time"] for point in actual_race}

    real_times = list(actual_dict.values())
    if not real_times:
        print("error: No actual laps found to compare against.")
        return

    real_median_pace = np.median(real_times)
    safety_car_threshold = real_median_pace * 1.07

    predicted_times = []
    actual_times = []

    for lap_time in strategy:
        lap = lap_time["lap"]
        if lap_time["is_simulated"] and not lap_time["is_pit_lap"]:
            if lap in actual_dict:
                real_time = actual_dict[lap]
                if real_time <= safety_car_threshold:
                    predicted_times.append(lap_time["time"])
                    actual_times.append(real_time)

    if len(predicted_times) < 5:
        print(f"error: not enough comparable laps ({len(predicted_times)}), skipping.")
        return

    mae = mean_absolute_error(actual_times, predicted_times)
    rmse = np.sqrt(mean_squared_error(actual_times, predicted_times))

    print(f"Laps compared: {len(predicted_times)}")
    print(f"MAE: {mae:.3f} seconds")
    print(f"RMSE: {rmse:.3f} seconds")

    return {
        "Race": label,
        "Model": model_type,
        "Laps": len(predicted_times),
        "MAE (s)": round(mae, 3),
        "RMSE (s)": round(rmse, 3),
    }


if __name__ == "__main__":

    test_cases = [
        (9078, 27, 34, "MEDIUM", "2023 Miami - HUL"),
        (7779, 11, 19, "HARD", "2023 Saudi Arabia - PER"),
        (9070, 16, 12, "HARD", "2023 Azerbaijan - LEC"),
        (9197, 77, 30, "MEDIUM", "2023 Abu Dhabi - BOT"),
        (9625, 81, 40, "HARD", "2024 Mexico - PIA"),
        (9912, 63, 28, "HARD", "2025 Italy (Monza) - RUS"),
        (9896, 14, 28, "MEDIUM", "2025 Singapore - ALO"),
    ]

    models_to_test = ["SVR", "RF", "XGB"]
    results = []

    for args in test_cases:
        for model_type in models_to_test:
            time.sleep(2.5)
            result = evaluate_race(*args, model_type=model_type)
            if result:
                results.append(result)

    if results:
        results = pd.DataFrame(results)

        print("\n--- Individual Race Results ---")
        print(results.to_string(index=False))

        print("\n--- Average Performance by Model ---")

        summary_df = (
            results.groupby("Model")[["MAE (s)", "RMSE (s)"]]
            .mean()
            .round(3)
            .reset_index()
        )
        print(summary_df.to_string(index=False))
