# Pulverizer Diagnostics Dashboard

A web front end for the pulverizer OCR + Random Forest fault-diagnosis script.

```
 Camera / SCADA screen
        │
        ▼
┌──────────────────────────────┐      WebSocket (live state, 2×/s)     ┌───────────────────────────┐
│  Python backend (FastAPI)    │ ────────────────────────────────────▶ │  React dashboard (Vite)   │
│  backend/app/engine.py       │      MJPEG  (/video.mjpg)              │  frontend/src             │
│  • OpenCV capture + OCR      │ ────────────────────────────────────▶ │  • Live Monitor           │
│  • Random Forest predict     │      REST   (/api/...)                 │  • Manual Diagnosis       │
│  • CSV audit log             │ ◀───────────────────────────────────▶ │  • Model & Training       │
│  • model training (.xlsx)    │                                        │  • Audit Log              │
└──────────────────────────────┘                                        └───────────────────────────┘
```

Your original logic is kept in `backend/app/engine.py`. What changed:
- The `input()` prompts are replaced by a **dataset upload** on the *Model & Training* page.
- `cv2.imshow` is replaced by a **video stream** in the browser. The problem, solution and confidence overlays are drawn as web UI instead of on the frame.
- The `while True` loop runs in a **background thread**.
- The "optional enhancement" code that sat after `finally:` never ran in the original script. It is now a working setting: **Adaptive + blur** preprocessing, and OCR results of 3 characters or fewer are ignored.
- A **Simulated** input source cycles through the baseline fault conditions. Use it to demo the system without a camera.
- Your existing `random_forest_model.pkl` from the old script still loads. Copy it into `backend/data/`.

## Requirements
- Python 3.10+
- Node.js 18+
- Tesseract OCR installed at `C:\Program Files\Tesseract-OCR\tesseract.exe`, or set `TESSERACT_CMD` to its path

## Run it: development (two terminals)

**Terminal 1: backend**
```bash
cd backend
python -m venv .venv
.venv\Scripts\activate            # macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
```

**Terminal 2: frontend**
```bash
cd frontend
npm install
npm run dev
```
Then open http://localhost:5173.

On Windows you can double-click `start_backend.bat`, then `start_frontend.bat`.

## Run it: single app (for a demo or presentation)
```bash
cd frontend && npm install && npm run build
cd ../backend && uvicorn app.main:app --port 8000
```
Open http://localhost:8000. The backend serves the built dashboard itself, so no Node is needed at runtime.

## Training dataset format
One row per reading. Put the sensor columns first, then `Status` (the problem) and `Action` (the solution).
If those headers are missing, the last two columns are used. `Timestamp`/`Date` columns are ignored.

| Mill_Inlet_Air_Temperature | … | Bunker_Level | Status | Action |
|---|---|---|---|---|
| 150 | … | 15 | Normal | Continue routine plant monitoring. |

The OCR assigns the numbers it reads, in order, to the feature columns. The feature order is shown on the *Model & Training* page.

## Files written (backend/data/)
- `random_forest_model.pkl`: the trained model and the problem→solution mapping
- `live_diagnostic_log.csv`: the audit trail, also downloadable from the *Audit Log* page
- `confusion_matrix.png`

## Environment variables (optional)
| Variable | Default | Purpose |
|---|---|---|
| `TESSERACT_CMD` | Windows default path | Tesseract executable |
| `CAMERA_INDEX` | `0` | Webcam index |
| `PULVERIZER_SOURCE` | `camera` | `camera` or `simulated` at startup |
| `PULVERIZER_DATA_DIR` | `backend/data` | Where the model, log and plot are stored |

## API
| Method | Path | Purpose |
|---|---|---|
| WS | `/ws/live` | Live state snapshot |
| GET | `/video.mjpg`, `/video/threshold.mjpg` | Camera feed / OCR-preprocessed feed |
| GET | `/api/state`, `/api/history` | Current state / recent readings |
| GET/PUT | `/api/settings` | Source, camera, OCR interval, preprocessing, pause |
| GET | `/api/model` | Metrics, features, solution mapping |
| POST | `/api/model/train` | Upload .xlsx/.csv and retrain |
| POST | `/api/model/reset` | Retrain on the baseline data |
| GET | `/api/model/confusion-matrix` | PNG |
| POST | `/api/predict` | `{ "features": {...} }` → prediction |
| GET | `/api/logs`, `/api/logs/download` | Audit log |
