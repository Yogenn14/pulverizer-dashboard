"""
Pulverizer diagnostic engine.

This is the original script's logic (Random Forest training + live OCR loop)
restructured so it can run behind a web API:
  * no input() prompts  -> datasets are uploaded from the dashboard
  * no cv2.imshow()     -> frames are streamed to the browser as MJPEG
  * the while-loop runs in a background thread and publishes a state snapshot
"""
import csv
import os
import re
import shutil
import threading
import time
from collections import deque
from datetime import datetime
from pathlib import Path

import cv2
import joblib
import matplotlib

matplotlib.use("Agg")  # no GUI window from a server thread
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import (ConfusionMatrixDisplay, accuracy_score,
                             classification_report, confusion_matrix)
from sklearn.model_selection import train_test_split

try:
    import pytesseract
except ImportError:  # OCR becomes unavailable, the rest still works
    pytesseract = None

# ==============================================================================
# CONFIGURATION
# ==============================================================================
DATA_DIR = Path(os.environ.get("PULVERIZER_DATA_DIR", Path(__file__).resolve().parent.parent / "data"))
DATA_DIR.mkdir(parents=True, exist_ok=True)

MODEL_PATH = DATA_DIR / "random_forest_model.pkl"
LOG_FILE = DATA_DIR / "live_diagnostic_log.csv"
CM_PLOT_PATH = DATA_DIR / "confusion_matrix.png"

_default_tess = r"C:\Program Files\Tesseract-OCR\tesseract.exe"
TESSERACT_CMD = os.environ.get("TESSERACT_CMD") or (_default_tess if os.path.exists(_default_tess) else None)
if pytesseract is not None and TESSERACT_CMD:
    pytesseract.pytesseract.tesseract_cmd = TESSERACT_CMD

DEFAULT_FEATURES = [
    "Mill_Inlet_Air_Temperature",
    "Mill_Outlet_Air_Temperature",
    "Coal_Flow",
    "Differential_Pressure",
    "Air_Flow",
    "Tempering_Damper",
    "Mill_Motor_Ampere",
    "Bunker_Level",
]

BASELINE_DATA = [
    [150.0, 75.0, 5.0, 3.2, 45.0, 20.0, 85.0, 15.0, "Normal", "Continue routine plant monitoring."],
    [152.0, 76.0, 5.1, 3.1, 46.0, 21.0, 86.0, 16.0, "Normal", "Continue routine plant monitoring."],
    [180.0, 95.0, 12.0, 6.8, 30.0, 10.0, 140.0, 5.0, "Mill Overload", "Reduce coal feed rate immediately to prevent trip."],
    [185.0, 98.0, 12.5, 7.0, 28.0, 8.0, 145.0, 4.0, "Mill Overload", "Reduce coal feed rate immediately to prevent trip."],
    [130.0, 60.0, 1.0, 1.2, 50.0, 50.0, 45.0, 2.0, "Low Coal Supply", "Check bunker level and feeder gate status."],
    [132.0, 61.0, 1.1, 1.3, 51.0, 48.0, 46.0, 2.5, "Low Coal Supply", "Check bunker level and feeder gate status."],
    [145.0, 80.0, 6.0, 7.5, 25.0, 15.0, 110.0, 20.0, "Mill Choking", "Reduce coal feed, increase airflow, check for blockages."],
    [120.0, 50.0, 8.0, 4.0, 40.0, 80.0, 90.0, 30.0, "High Moisture Coal", "Increase primary air temperature and adjust tempering damper."],
]

FALLBACK_SOLUTION = "Inspect machine manual for guidelines."


def baseline_dataframe() -> pd.DataFrame:
    return pd.DataFrame(BASELINE_DATA, columns=DEFAULT_FEATURES + ["Status", "Action"])


def ocr_available() -> bool:
    if pytesseract is None:
        return False
    try:
        pytesseract.get_tesseract_version()
        return True
    except Exception:
        return False


# ==============================================================================
# MODEL MANAGER  (STEP 2 of the original script)
# ==============================================================================
class ModelManager:
    def __init__(self):
        self.lock = threading.RLock()
        self.model = None
        self.solution_mapping: dict[str, str] = {}
        self.features: list[str] = list(DEFAULT_FEATURES)
        self.metrics: dict = {}

    # ---------- persistence ----------
    def load_or_train(self):
        if MODEL_PATH.exists():
            try:
                self._load(MODEL_PATH)
                return
            except Exception as e:
                print(f"[WARN] Could not load saved model ({e}); retraining on baseline data.")
        self.train(baseline_dataframe(), source="Baseline pulverizer dataset")

    def _load(self, path: Path):
        obj = joblib.load(path)
        with self.lock:
            if isinstance(obj, dict):  # format saved by this dashboard
                self.model = obj["model"]
                self.solution_mapping = dict(obj["mapping"])
                self.features = list(obj["features"])
                self.metrics = dict(obj.get("metrics", {}))
            else:  # (model, mapping) tuple saved by the original script
                self.model, mapping = obj
                self.solution_mapping = dict(mapping)
                self.features = list(getattr(self.model, "feature_names_list", DEFAULT_FEATURES))
                self.metrics = {"source": f"Loaded from {path.name}", "accuracy": None}
            self.metrics.setdefault("classes", [str(c) for c in self.model.classes_])
        print(f"[INFO] Loaded Random Forest model from '{path}'.")

    def _save(self):
        joblib.dump({"model": self.model, "mapping": self.solution_mapping,
                     "features": self.features, "metrics": self.metrics}, MODEL_PATH)

    # ---------- training ----------
    @staticmethod
    def read_dataset(path: str | Path) -> pd.DataFrame:
        path = str(path)
        return pd.read_csv(path) if path.lower().endswith(".csv") else pd.read_excel(path)

    def train(self, df: pd.DataFrame, source: str = "Uploaded dataset") -> dict:
        if df is None or df.empty or len(df.columns) < 3:
            raise ValueError("Dataset needs at least one feature column plus Status and Action columns.")

        problem_col = "Status" if "Status" in df.columns else df.columns[-2]
        solution_col = "Action" if "Action" in df.columns else df.columns[-1]

        df = df.dropna(subset=[problem_col])
        mapping = {}
        for _, row in df.iterrows():
            mapping[str(row[problem_col]).strip()] = str(row[solution_col]).strip()

        feature_cols = [
            c for c in df.columns
            if c not in [problem_col, solution_col]
            and not pd.api.types.is_datetime64_any_dtype(df[c])
            and str(c).lower() not in ["timestamp", "date", "time", "datetime"]
        ]
        if not feature_cols:
            feature_cols = [c for c in DEFAULT_FEATURES if c in df.columns]
        if not feature_cols:
            raise ValueError("No numeric feature columns found in the dataset.")

        X = df[feature_cols].apply(pd.to_numeric, errors="coerce").fillna(0)
        y = df[problem_col].astype(str).str.strip()

        if y.nunique() < 2:
            raise ValueError("Dataset must contain at least two different Status classes.")

        metrics = {"source": source, "rows": int(len(df)), "accuracy": None, "report": None,
                   "has_confusion_matrix": False}

        rf = RandomForestClassifier(n_estimators=100, random_state=42)
        if len(df) >= 5:
            X_train, X_test, y_train, y_test = train_test_split(X, y, test_size=0.2, random_state=42)
            rf.fit(X_train, y_train)
            y_pred = rf.predict(X_test)
            metrics["accuracy"] = float(accuracy_score(y_test, y_pred))
            metrics["report"] = classification_report(y_test, y_pred, zero_division=0, output_dict=True)
            metrics["test_rows"] = int(len(y_test))
            try:
                fig, ax = plt.subplots(figsize=(8, 6))
                cm = confusion_matrix(y_test, y_pred, labels=rf.classes_)
                ConfusionMatrixDisplay(confusion_matrix=cm, display_labels=rf.classes_).plot(
                    cmap=plt.cm.Blues, ax=ax, xticks_rotation=45)
                plt.title("Pulverizer Fault Classification - Confusion Matrix", fontsize=12, fontweight="bold")
                plt.tight_layout()
                plt.savefig(CM_PLOT_PATH, dpi=150)
                plt.close(fig)
                metrics["has_confusion_matrix"] = True
            except Exception as e:
                print(f"[WARN] Could not generate Confusion Matrix plot: {e}")
        else:
            rf.fit(X, y)

        rf.feature_names_list = feature_cols  # keeps compatibility with the original script
        metrics["classes"] = [str(c) for c in rf.classes_]
        metrics["features"] = feature_cols
        metrics["trained_at"] = datetime.now().isoformat(timespec="seconds")

        with self.lock:
            self.model = rf
            self.solution_mapping = mapping
            self.features = feature_cols
            self.metrics = metrics
            self._save()
        acc = metrics["accuracy"]
        print(f"[INFO] Trained Random Forest on {len(df)} rows"
              + (f" — accuracy {acc * 100:.2f}%" if acc is not None else ""))
        return metrics

    # ---------- inference ----------
    def predict(self, telemetry: dict) -> dict:
        with self.lock:
            row = {f: float(telemetry.get(f, 0.0) or 0.0) for f in self.features}
            input_df = pd.DataFrame([row])[self.features]
            pred = str(self.model.predict(input_df)[0])
            proba = self.model.predict_proba(input_df)[0]
            classes = [str(c) for c in self.model.classes_]
            return {
                "problem": pred,
                "confidence": float(np.max(proba)) * 100,
                "solution": self.solution_mapping.get(pred, FALLBACK_SOLUTION),
                "probabilities": {c: float(p) * 100 for c, p in zip(classes, proba)},
            }

    def info(self) -> dict:
        with self.lock:
            return {"features": self.features, "solution_mapping": self.solution_mapping,
                    "metrics": self.metrics}


# ==============================================================================
# LIVE MONITOR  (STEPS 3 & 4 of the original script)
# ==============================================================================
class LiveMonitor:
    def __init__(self, models: ModelManager):
        self.models = models
        self.lock = threading.Lock()
        self.thread = None
        self.running = False

        # settings the dashboard can change
        self.settings = {
            "source": os.environ.get("PULVERIZER_SOURCE", "camera"),  # "camera" | "simulated"
            "camera_index": int(os.environ.get("CAMERA_INDEX", "0")),
            "ocr_interval": 5,
            "preprocessing": "adaptive",  # "binary" (original) | "adaptive" (the 'optional enhancement')
            "min_ocr_chars": 3,
            "paused": False,
        }

        self.cap = None
        self.camera_ok = False
        self.ocr_ok = ocr_available()
        self.frame_count = 0
        self.fps = 0.0
        self.latest_jpeg: bytes | None = None
        self.latest_thresh_jpeg: bytes | None = None
        self.history: deque = deque(maxlen=600)
        self.telemetry = {f: 25.0 for f in models.features}
        self.raw_ocr = ""
        self.ocr_text = "N/A"
        self.prediction = {"problem": "Initializing...", "confidence": 0.0,
                           "solution": "N/A", "probabilities": {}}
        self.last_update = None
        self._sim_step = 0
        self._camera_reopen = True

    # ---------- lifecycle ----------
    def start(self):
        if self.running:
            return
        self.running = True
        self._prepare_log()
        self.thread = threading.Thread(target=self._loop, daemon=True, name="pulverizer-monitor")
        self.thread.start()

    def stop(self):
        self.running = False
        if self.thread:
            self.thread.join(timeout=3)
        self._release_camera()
        print("[INFO] SCADA monitoring system shut down cleanly.")

    def update_settings(self, changes: dict) -> dict:
        with self.lock:
            if "camera_index" in changes and changes["camera_index"] != self.settings["camera_index"]:
                self._camera_reopen = True
            if changes.get("source") == "camera" and self.settings["source"] != "camera":
                self._camera_reopen = True
            self.settings.update({k: v for k, v in changes.items() if k in self.settings and v is not None})
            self.settings["ocr_interval"] = max(1, int(self.settings["ocr_interval"]))
            return dict(self.settings)

    def on_model_changed(self):
        """Called after retraining: feature list may have changed."""
        with self.lock:
            feats = self.models.features
            self.telemetry = {f: self.telemetry.get(f, 25.0) for f in feats}
            self.history.clear()
        self._prepare_log()

    # ---------- CSV audit log ----------
    def _log_header(self):
        return ["Timestamp"] + self.models.features + [
            "Extracted_Text", "Predicted_Problem", "Excel_Solution", "Confidence_%"]

    def _prepare_log(self):
        header = self._log_header()
        if LOG_FILE.exists():
            with open(LOG_FILE, newline="") as f:
                existing = next(csv.reader(f), None)
            if existing == header:
                return
            # feature set changed -> archive the old log instead of mixing columns
            stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            shutil.move(str(LOG_FILE), str(LOG_FILE.with_name(f"live_diagnostic_log_{stamp}.csv")))
        with open(LOG_FILE, "w", newline="") as f:
            csv.writer(f).writerow(header)

    def _append_log(self, snap: dict):
        row = [snap["timestamp"]] + [snap["telemetry"][f] for f in self.models.features] + [
            snap["ocr_text"], snap["problem"], snap["solution"], f"{snap['confidence']:.2f}"]
        try:
            with open(LOG_FILE, "a", newline="") as f:
                csv.writer(f).writerow(row)
        except OSError as e:  # e.g. the CSV is open in Excel on Windows
            print(f"[WARN] Could not write log: {e}")

    # ---------- camera ----------
    def _open_camera(self):
        self._release_camera()
        idx = self.settings["camera_index"]
        backend = cv2.CAP_DSHOW if os.name == "nt" else cv2.CAP_ANY
        for i in (idx, idx + 1):
            cap = cv2.VideoCapture(i, backend)
            if cap.isOpened():
                self.cap = cap
                self.camera_ok = True
                return
            cap.release()
        self.camera_ok = False

    def _release_camera(self):
        if self.cap is not None:
            self.cap.release()
            self.cap = None
        self.camera_ok = False

    # ---------- OCR ----------
    def _threshold(self, frame):
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        if self.settings["preprocessing"] == "adaptive":
            blurred = cv2.GaussianBlur(gray, (3, 3), 0)
            return cv2.adaptiveThreshold(blurred, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
                                         cv2.THRESH_BINARY, 11, 2)
        _, thresh = cv2.threshold(gray, 130, 255, cv2.THRESH_BINARY)
        return thresh

    def _run_ocr(self, frame):
        thresh = self._threshold(frame)
        self.latest_thresh_jpeg = cv2.imencode(".jpg", thresh, [cv2.IMWRITE_JPEG_QUALITY, 70])[1].tobytes()
        if not self.ocr_ok:
            return
        try:
            text = pytesseract.image_to_string(thresh, config=r"--oem 3 --psm 6").strip()
        except Exception:
            text = ""
        if len(text) <= self.settings["min_ocr_chars"]:
            text = ""  # ignore noise (the original 'optional enhancement')
        self.raw_ocr = text
        self.ocr_text = re.sub(r"[\r\n]+", " ", text)[:80] if text else "N/A"

        numbers = [float(n) for n in re.findall(r"\d+\.?\d*", text) if n != "."]
        feats = self.models.features
        if len(numbers) >= len(feats):
            for i, f in enumerate(feats):
                self.telemetry[f] = numbers[i]

    # ---------- simulated feed (demo without a camera / SCADA screen) ----------
    def _simulate(self):
        feats = self.models.features
        base = baseline_dataframe()
        if all(f in base.columns for f in feats):
            # hold each operating condition for ~40 ticks, add sensor noise
            row = base.iloc[(self._sim_step // 40) % len(base)]
            for f in feats:
                v = float(row[f])
                self.telemetry[f] = round(v + np.random.normal(0, max(abs(v) * 0.015, 0.05)), 2)
        else:
            for f in feats:
                self.telemetry[f] = round(self.telemetry.get(f, 25.0) + np.random.normal(0, 0.5), 2)
        self._sim_step += 1
        self.raw_ocr = "SIMULATED FEED\n" + "\n".join(f"{f}: {v}" for f, v in self.telemetry.items())
        self.ocr_text = "SIMULATED FEED"

    def _placeholder_frame(self, message):
        frame = np.zeros((480, 720, 3), dtype=np.uint8)
        frame[:] = (24, 20, 18)
        cv2.putText(frame, message, (30, 240), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (200, 200, 200), 1)
        cv2.putText(frame, datetime.now().strftime("%Y-%m-%d %H:%M:%S"), (30, 275),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.5, (120, 120, 120), 1)
        return frame

    # ---------- main loop ----------
    def _loop(self):
        t_last = time.time()
        while self.running:
            if self.settings["paused"]:
                time.sleep(0.2)
                continue
            source = self.settings["source"]
            frame, ret = None, False

            if source == "camera":
                if self._camera_reopen:
                    self._camera_reopen = False
                    self._open_camera()
                if self.cap is not None:
                    ret, frame = self.cap.read()
                    if not ret:
                        self.camera_ok = False
                if not ret or frame is None:
                    frame = self._placeholder_frame("SCADA MONITOR FEED (NO CAMERA STREAM DETECTED)")
            else:
                if self.cap is not None:
                    self._release_camera()
                frame = self._placeholder_frame("SIMULATED TELEMETRY FEED")

            self.frame_count += 1
            tick = self.frame_count % self.settings["ocr_interval"] == 0

            if tick:
                if source == "camera" and ret:
                    self._run_ocr(frame)
                elif source == "simulated":
                    self._simulate()

            try:
                self.prediction = self.models.predict(self.telemetry)
            except Exception as e:
                self.prediction = {"problem": "Model error", "confidence": 0.0,
                                   "solution": str(e), "probabilities": {}}

            self.latest_jpeg = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 75])[1].tobytes()

            if tick:
                snap = self.snapshot()
                self.history.append({"timestamp": snap["timestamp"], "telemetry": dict(snap["telemetry"]),
                                     "problem": snap["problem"], "confidence": snap["confidence"]})
                self._append_log(snap)
                self.last_update = snap["timestamp"]

            now = time.time()
            dt = now - t_last
            t_last = now
            if dt > 0:
                self.fps = 0.9 * self.fps + 0.1 * (1.0 / dt)
            time.sleep(0.03)  # same pacing as cv2.waitKey(30)

        self._release_camera()

    # ---------- read-only views ----------
    def snapshot(self) -> dict:
        p = self.prediction
        return {
            "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "telemetry": dict(self.telemetry),
            "features": list(self.models.features),
            "raw_ocr": self.raw_ocr,
            "ocr_text": self.ocr_text,
            "problem": p["problem"],
            "solution": p["solution"],
            "confidence": round(p["confidence"], 2),
            "probabilities": {k: round(v, 2) for k, v in p.get("probabilities", {}).items()},
            "camera_ok": self.camera_ok,
            "ocr_ok": self.ocr_ok,
            "fps": round(self.fps, 1),
            "frame_count": self.frame_count,
            "last_update": self.last_update,
            "settings": dict(self.settings),
        }

    def read_log(self, limit: int = 200) -> dict:
        if not LOG_FILE.exists():
            return {"columns": [], "rows": []}
        with open(LOG_FILE, newline="") as f:
            rows = list(csv.reader(f))
        if not rows:
            return {"columns": [], "rows": []}
        return {"columns": rows[0], "rows": rows[1:][-limit:][::-1]}
