# F1 Strategy: A Predictive Race Simulation and Analysis Tool

## Requirements

- Python 3.13.0
- Node.js 20+

## Setup

### Installing Backend Dependencies

    cd backend
    pip install -r requirements.txt

### Installing Frontend Dependencies

    cd frontend
    npm install

## Running the Application

Train the models first:

    cd backend
    python model_training.py

Start the backend:

    cd backend
    uvicorn main:api_server --reload

Start the frontend in a new terminal:

    cd frontend
    npm run dev

Open http://localhost:5173 in your browser

## Evaluation and Tuning Files

Run with the backend active and in a new terminal:

    cd backend
    python evaluate.py
    python tune.py
