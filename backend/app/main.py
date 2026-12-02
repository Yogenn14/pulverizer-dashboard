"""
FastAPI server for the Pulverizer diagnostic dashboard.

Run (from the backend folder):
    uvicorn app.main:app --reload --port 8000
"""
import asyncio
import io
import tempfile
from contextlib import asynccontextmanager
from pathlib import Path

import pandas as pd
from fastapi import FastAPI, File, HTTPException, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from .engine import CM_PLOT_PATH, LOG_FILE, LiveMonitor, ModelManager, baseline_dataframe

models = ModelManager()
monitor = LiveMonitor(models)


@asynccontextmanager
async def lifespan(app: FastAPI):
    models.load_or_train()
    monitor.on_model_changed()
    monitor.start()
    yield
    monitor.stop()


app = FastAPI(title="Pulverizer Diagnostics API", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_methods=["*"],
    allow_headers=["*"],
)


# ------------------------------------------------------------------ live data
@app.get("/api/health")
def health():
    return {"ok": True}


@app.get("/api/state")
def state():
    return monitor.snapshot()


@app.get("/api/history")
def history(limit: int = 120):
    return list(monitor.history)[-limit:]


@app.websocket("/ws/live")
async def ws_live(ws: WebSocket):
    await ws.accept()
    try:
        while True:
            await ws.send_json(monitor.snapshot())
            await asyncio.sleep(0.5)
    except (WebSocketDisconnect, RuntimeError):
        pass


async def _mjpeg(get_frame):
    boundary = b"--frame\r\nContent-Type: image/jpeg\r\n\r\n"
    while True:
        jpg = get_frame()
        if jpg:
            yield boundary + jpg + b"\r\n"
        await asyncio.sleep(0.08)


@app.get("/video.mjpg")
def video():
    return StreamingResponse(_mjpeg(lambda: monitor.latest_jpeg),
                             media_type="multipart/x-mixed-replace; boundary=frame")


@app.get("/video/threshold.mjpg")
def video_threshold():
    return StreamingResponse(_mjpeg(lambda: monitor.latest_thresh_jpeg),
                             media_type="multipart/x-mixed-replace; boundary=frame")


# ------------------------------------------------------------------ settings
class SettingsIn(BaseModel):
    source: str | None = None
    camera_index: int | None = None
    ocr_interval: int | None = None
    preprocessing: str | None = None
    min_ocr_chars: int | None = None
    paused: bool | None = None


@app.get("/api/settings")
def get_settings():
    return monitor.settings


@app.put("/api/settings")
def put_settings(body: SettingsIn):
    if body.source and body.source not in ("camera", "simulated"):
        raise HTTPException(400, "source must be 'camera' or 'simulated'")
    if body.preprocessing and body.preprocessing not in ("binary", "adaptive"):
        raise HTTPException(400, "preprocessing must be 'binary' or 'adaptive'")
    return monitor.update_settings(body.model_dump())


# ------------------------------------------------------------------ model
@app.get("/api/model")
def model_info():
    return models.info()


@app.post("/api/model/train")
async def train(file: UploadFile = File(...)):
    name = file.filename or "dataset"
    suffix = Path(name).suffix.lower()
    if suffix not in (".csv", ".xlsx", ".xls"):
        raise HTTPException(400, "Upload a .csv, .xlsx or .xls file.")
    content = await file.read()
    try:
        if suffix == ".csv":
            df = pd.read_csv(io.BytesIO(content))
        else:
            with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tmp:
                tmp.write(content)
            df = pd.read_excel(tmp.name)
            Path(tmp.name).unlink(missing_ok=True)
        metrics = await asyncio.to_thread(models.train, df, name)
    except ValueError as e:
        raise HTTPException(400, str(e))
    except Exception as e:
        raise HTTPException(400, f"Could not read or train on this file: {e}")
    monitor.on_model_changed()
    return {"metrics": metrics, **models.info()}


@app.post("/api/model/reset")
async def reset_model():
    await asyncio.to_thread(models.train, baseline_dataframe(), "Baseline pulverizer dataset")
    monitor.on_model_changed()
    return models.info()


@app.get("/api/model/confusion-matrix")
def confusion_matrix_png():
    if not CM_PLOT_PATH.exists():
        raise HTTPException(404, "No confusion matrix yet (dataset needs at least 5 rows).")
    return FileResponse(CM_PLOT_PATH, media_type="image/png", headers={"Cache-Control": "no-store"})


class PredictIn(BaseModel):
    features: dict[str, float]


@app.post("/api/predict")
def predict(body: PredictIn):
    return models.predict(body.features)


# ------------------------------------------------------------------ audit log
@app.get("/api/logs")
def logs(limit: int = 200):
    return monitor.read_log(limit)


@app.get("/api/logs/download")
def download_log():
    if not LOG_FILE.exists():
        raise HTTPException(404, "No log file yet.")
    return FileResponse(LOG_FILE, media_type="text/csv", filename=LOG_FILE.name)


# ------------------------------------------------------------------ built frontend
DIST = Path(__file__).resolve().parents[2] / "frontend" / "dist"
if DIST.exists():
    app.mount("/", StaticFiles(directory=DIST, html=True), name="frontend")
