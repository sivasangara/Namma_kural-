# Chennai Traffic Pulse | சென்னை போக்குவரத்து துடிப்பு

> **Simulated Data Notice:** Because no free historical hourly traffic feed exists for Chennai, all traffic speeds, monsoon slowdowns, and route forecasts in the default configuration are **simulated** from a 6-month synthetic Chennai dataset (`data/generate.py`). You can swap in real CSV or commercial API feeds by changing one config value (`TRAFFIC_PROVIDER`).

A bilingual (**English & தமிழ்**) traffic congestion forecasting and alternate-routing web application scoped strictly to **Chennai District (Greater Chennai Corporation area, ~435 sq km)**.

---

## Features

- **Chennai District OSMnx Road Network**: Fetches `"Chennai, Tamil Nadu, India"` via OSMnx (`68,873` nodes, `174,588` directed edges), clips to the district boundary, tags all **14 major Chennai corridors**, and snaps all **24 selectable origins/destinations** (with English and Tamil names).
- **Chennai-Aware 6-Month Synthetic Data**: Models morning peak (`08:00–11:00`), evening peak (`17:00–20:00`), weekend drops, weekday IT traffic on **Rajiv Gandhi Salai (OMR)** and **Sardar Patel Road**, weekend evening leisure traffic on **ECR** and **Kamarajar Salai (Beach Road)**, **Pongal** & **Deepavali** festival patterns, **October–December Northeast Monsoon** rain slowdowns, random incidents, and AR(1) noise.
- **Pluggable Real-Data Adapters (`data/providers.py`)**: Swap `"synthetic"` for `"csv"`, `"tomtom"`, `"here"`, or `"google_maps"` using `TRAFFIC_PROVIDER`.
- **LightGBM Speed & Congestion Models (`model/train.py`)**: Strict chronological train/validation/test split (no shuffling) with 15 features including `1h`, `2h`, `3h`, `24h` lag speeds and rolling averages, compared against a historical-average baseline, saved with `joblib`, and explained with **SHAP** plots.
- **Time-Dependent Alternate Routing (`model/routing.py`)**: Uses A* shortest path weighted by `length / predicted_speed`, returns the fastest route and a penalized alternative route (travel time, distance, average congestion, main roads), and scans the next **24 hours** to recommend the best departure hour.
- **Bilingual & Accessible UI (`web/`)**: React + Vite + Leaflet map with green/amber/red corridor overlays, fastest vs. alternative routes, 24-hour departure forecast chart, one-click English/Tamil toggle (`Noto Sans Tamil`, persisted in `localStorage`), dark/light theme toggle (system default + dark CartoDB tiles), and responsive mobile layout.

---

## Architecture

```mermaid
flowchart LR
    OSM["OSMnx: Chennai, Tamil Nadu, India"] --> NET["data/network.py<br/>Clip & Tag 14 Corridors + 24 Places"]
    GEN["data/generate.py<br/>6-Month Synthetic Hourly Traffic"] --> PROV["data/providers.py<br/>TRAFFIC_PROVIDER Adapter"]
    CSV["Real CSV / TomTom / HERE / Google Maps"] -.-> PROV
    PROV --> FEAT["model/features.py<br/>Lags (1h,2h,3h,24h) & Rolling Means"]
    FEAT --> TRAIN["model/train.py<br/>LightGBM Regressor & Classifier + SHAP"]
    TRAIN --> BUNDLE["model/artifacts/traffic_models.joblib"]
    NET --> ROUTE["model/routing.py<br/>A* Shortest Path + Penalized Alt + 24h Scan"]
    BUNDLE --> PRED["model/predict.py<br/>24h Autoregressive Forecast"]
    PRED --> ROUTE
    ROUTE --> API["api/main.py (FastAPI)<br/>/health /places /predict /route /forecast"]
    API --> WEB["web/ (React + Vite + Leaflet)<br/>Bilingual EN/TA + Dark/Light + Chart"]
```

---

## Quick Start

### Option 1: Single Command (`make run` / `run.sh`)

```bash
# Install Python and Node dependencies first
pip install -r requirements.txt
cd web && npm install && cd ..

# Generate data (if missing), cache OSMnx graph, train LightGBM, and start API + Web UI
make run
# or directly:
bash run.sh
```

Then open **http://127.0.0.1:5173** in your browser (FastAPI docs available at **http://127.0.0.1:8000/docs**).

### Option 2: Step-by-Step Setup

```bash
python -m venv .venv
# Linux/macOS: source .venv/bin/activate
# Windows PowerShell: .\.venv\Scripts\Activate.ps1

pip install -r requirements.txt
python -m data.generate
python -m data.network
python -m model.train
python -m pytest -v

# Terminal 1: Backend API
python -m uvicorn api.main:app --host 127.0.0.1 --port 8000

# Terminal 2: Frontend
cd web
npm install
npm run dev
```

---

## Model Evaluation (Chronological Test Split)

- **Train**: `2026-07-16` to `2026-11-15` (`126,807` rows)
- **Validation**: `2026-11-15` to `2026-12-18` (`34,142` rows)
- **Test**: `2026-12-18` to `2027-01-20` (`34,099` rows)

| Model | Test MAE (km/h) | Test RMSE (km/h) | Congestion F1 (Macro) | Congestion F1 (Weighted) |
| --- | ---: | ---: | ---: | ---: |
| **Historical-Average Baseline** | 5.5459 | 7.6666 | 0.5921 | 0.6996 |
| **LightGBM (Regressor + Classifier)** | **1.9587** | **2.7285** | **0.8792** | **0.8994** |

SHAP feature importance plots are saved at:
- [shap_summary.png](model/artifacts/shap_summary.png)
- [shap_importance_bar.png](model/artifacts/shap_importance_bar.png)

Top SHAP drivers by mean `|SHAP|`: `lag_speed_1h` (`4.41`), `rain_intensity` (`4.06`), `hour` (`2.57`), `road_segment_id` (`1.28`), `lag_speed_24h` (`0.92`), and `day_of_week` (`0.83`).

---

## Plugging in Real Traffic Data

Change **one environment variable** (`TRAFFIC_PROVIDER`) before training or running the API:

1. **Historical / Collected CSV**:
   ```bash
   export TRAFFIC_PROVIDER=csv
   export TRAFFIC_CSV_PATH=/path/to/chennai_real_traffic.csv
   python -m model.train
   ```
   Required CSV columns: `timestamp`, `segment_id`, `corridor_id`, `road_name`, `road_class`, `speed_kmh`, `rain_intensity`, `temperature`, `is_holiday_festival`.

2. **Live Commercial Feeds (Stubs in `data/providers.py`)**:
   - **TomTom Flow Segment Data**: set `TRAFFIC_PROVIDER=tomtom` and `TOMTOM_API_KEY=...`, then implement HTTP polling in `TomTomTrafficProvider.fetch_segment_speed()`.
   - **HERE Traffic API v7**: set `TRAFFIC_PROVIDER=here` and `HERE_API_KEY=...`, then implement `HERETrafficProvider.fetch_corridor_flows()`.
   - **Google Maps Distance Matrix**: set `TRAFFIC_PROVIDER=google_maps` and `GOOGLE_MAPS_API_KEY=...`, then implement `GoogleMapsDistanceMatrixProvider.fetch_od_speeds()`.

---

## Limitations

- **Simulated Baseline Data**: Default speeds are synthetic (`data/generate.py`) rather than live loop-detector or probe-GPS measurements.
- **No Live Incidents or Roadworks**: Random incidents are modeled statistically during training, not ingested from live police/civic alerts.
- **District Boundary Snapping**: Everything is clipped strictly to Chennai District (~435 sq km). Bordering southern localities such as **Tambaram**, **Chromepet**, and **Pallavaram** snap to the nearest valid Chennai District road node along **GST Road**.
- **24-Hour Inference Seeding**: Interactive web predictions seed initial lag buffers (`t-1..t-24`) from the learned segment hourly profile rather than real-time sensor observations.
