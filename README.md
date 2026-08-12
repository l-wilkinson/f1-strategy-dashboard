# F1 Race Strategy Analysis & Simulation Dashboard

For my final year project, I built a full-stack web application that predicts Formula 1 lap times and simulates race strategy using machine learning.

The tool trains and compares three machine learning models to predict lap times based on tyre compound, tyre degradation, and fuel load dynamics:

- **Support Vector Regression (SVR)**
- **Random Forest**
- **XGBoost**

Each model was trained on data from 21 races and evaluated against 7 unseen races.

## Tech stack

- **Backend:** Python (model training and inference)
- **Frontend:** Svelte
- **Additional libraries:** Svelte-Chart.js, Chart.js, XGBoost, Scikit-Learn, Pandas, NumPy, Optuna, Joblib
- **F1 data source:** OpenF1.org via REST API

## Key features

**Lap Time Analysis** — Request a specific Grand Prix and view each driver's lap times across the race, with a filter to toggle individual drivers on and off.

<img width="496" height="380" alt="Lap Time Analysis screenshot" src="https://github.com/user-attachments/assets/1e7c7345-4da0-4c5d-8596-d221b4517dfa" />

**Strategy Simulator** — Simulate counterfactual scenarios by picking a season, Grand Prix, driver, new tyre compound, ML model, and the lap the driver pits on. Running the simulation displays a graph of the model's predicted result, alongside a lap-by-lap comparison table.

<img width="496" height="471" alt="Strategy Simulator screenshot" src="https://github.com/user-attachments/assets/ef166d3e-4e56-476f-9f1e-a4392d5635b0" />

## Results

| Model | MAE (seconds) |
|---|---|
| XGBoost | 0.594 |
| Random Forest | 0.600 |
| SVR | 0.621 |

## Running it locally

See the README inside the project directory for steps on setting up and running in a virtual Python environment.

---
*Final year project, BSc Computer Science, Leeds Beckett University*
