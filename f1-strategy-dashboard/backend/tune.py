from model_training import get_training_data, process_data, FEATURE_COLS
import asyncio
from sklearn.svm import SVR
from sklearn.ensemble import RandomForestRegressor
from xgboost import XGBRegressor
from sklearn.preprocessing import StandardScaler
from sklearn.pipeline import make_pipeline
from sklearn.model_selection import cross_val_score
from sklearn.metrics import mean_absolute_error
import pandas as pd
import optuna  # Optuna code adapted from Google Gemini (2026)


async def main():
    print("Collecting data.")
    raw_data = await get_training_data(train_keys)

    print("Processing data.")
    processed_data = process_data(raw_data)

    train_data = processed_data[processed_data["session_key"] != test_session_key]
    test_data = processed_data[processed_data["session_key"] == test_session_key]

    X_train = train_data[FEATURE_COLS].values
    y_train = train_data["pace_delta"].values
    X_test = test_data[FEATURE_COLS].values
    y_test = test_data["pace_delta"].values

    scaler_y = StandardScaler()
    y_train = scaler_y.fit_transform(y_train.reshape(-1, 1)).ravel()

    print("Hyperparameter search.")
    results = {"Model": [], "MAE (s)": [], "Best parameters": []}

    num_trials = 50
    cross_val = 5

    print("Tuning SVR.")

    def svr_objective(trial):
        c = trial.suggest_float("C", 5, 100, log=True)
        gamma = trial.suggest_float("gamma", 0.05, 1, log=True)
        epsilon = trial.suggest_float("epsilon", 0.01, 0.1)

        model = SVR(kernel="rbf", C=c, gamma=gamma, epsilon=epsilon)

        svr_pipeline = make_pipeline(StandardScaler(), model)

        score = cross_val_score(
            svr_pipeline,
            X_train,
            y_train,
            cv=cross_val,
            scoring="neg_root_mean_squared_error",
            n_jobs=-1,
        )
        return score.mean()

    svr_study = optuna.create_study(direction="maximize")
    svr_study.optimize(svr_objective, n_trials=num_trials)

    best_svr = SVR(kernel="rbf", **svr_study.best_params)
    svr_pipeline = make_pipeline(StandardScaler(), best_svr)
    svr_pipeline.fit(X_train, y_train)

    svr_preds = scaler_y.inverse_transform(
        svr_pipeline.predict(X_test).reshape(-1, 1)
    ).ravel()

    svr_mae = mean_absolute_error(y_test, svr_preds)
    results["Model"].append("SVR")
    results["MAE (s)"].append(f"{svr_mae:.3f}")
    results["Best parameters"].append(svr_study.best_params)

    print("Tuning Random Forest.")

    def rf_objective(trial):
        n_estimators = trial.suggest_int("n_estimators", 100, 500)
        max_depth = trial.suggest_int("max_depth", 3, 25)
        min_samples_leaf = trial.suggest_int("min_samples_leaf", 1, 10)
        min_samples_split = trial.suggest_int("min_samples_split", 2, 15)

        model = RandomForestRegressor(
            n_estimators=n_estimators,
            max_depth=max_depth,
            min_samples_leaf=min_samples_leaf,
            min_samples_split=min_samples_split,
            random_state=1503,
            n_jobs=-1,
        )

        rf_pipeline = make_pipeline(StandardScaler(), model)

        score = cross_val_score(
            rf_pipeline,
            X_train,
            y_train,
            cv=cross_val,
            scoring="neg_root_mean_squared_error",
            n_jobs=-1,
        )
        return score.mean()

    rf_study = optuna.create_study(direction="maximize")
    rf_study.optimize(rf_objective, n_trials=num_trials)

    best_rf = RandomForestRegressor(
        **rf_study.best_params, random_state=1503, n_jobs=-1
    )
    rf_pipeline = make_pipeline(StandardScaler(), best_rf)
    rf_pipeline.fit(X_train, y_train)

    rf_preds = scaler_y.inverse_transform(
        rf_pipeline.predict(X_test).reshape(-1, 1)
    ).ravel()

    rf_mae = mean_absolute_error(y_test, rf_preds)
    results["Model"].append("Random Forest")
    results["MAE (s)"].append(f"{rf_mae:.3f}")
    results["Best parameters"].append(rf_study.best_params)

    print("Tuning XGBoost.")

    def xgb_objective(trial):
        n_estimators = trial.suggest_int("n_estimators", 100, 800)
        learning_rate = trial.suggest_float("learning_rate", 0.01, 0.3, log=True)
        max_depth = trial.suggest_int("max_depth", 2, 14)

        model = XGBRegressor(
            n_estimators=n_estimators,
            learning_rate=learning_rate,
            max_depth=max_depth,
            random_state=1503,
            objective="reg:squarederror",
            n_jobs=-1,
        )

        xgb_pipeline = make_pipeline(StandardScaler(), model)

        score = cross_val_score(
            xgb_pipeline,
            X_train,
            y_train,
            cv=cross_val,
            scoring="neg_root_mean_squared_error",
            n_jobs=-1,
        )
        return score.mean()

    xgb_study = optuna.create_study(direction="maximize")
    xgb_study.optimize(xgb_objective, n_trials=num_trials)

    best_xgb = XGBRegressor(
        **xgb_study.best_params,
        random_state=1503,
        objective="reg:squarederror",
        n_jobs=-1,
    )
    xgb_pipeline = make_pipeline(StandardScaler(), best_xgb)
    xgb_pipeline.fit(X_train, y_train)

    xgb_preds = scaler_y.inverse_transform(
        xgb_pipeline.predict(X_test).reshape(-1, 1)
    ).ravel()
    xgb_mae = mean_absolute_error(y_test, xgb_preds)
    results["Model"].append("XGBoost")
    results["MAE (s)"].append(f"{xgb_mae:.3f}")
    results["Best parameters"].append(xgb_study.best_params)

    return results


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
        9078,
        7779,
        9070,
        9197,
        9625,
        9912,
        9896,
    ]
    test_session_key = 9165

    results = pd.DataFrame(asyncio.run(main()))
    print(results.to_string(index=False))
