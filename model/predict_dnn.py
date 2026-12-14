# model/predict_dnn.py
import json
from pathlib import Path
import joblib
import numpy as np
import pandas as pd
import tensorflow as tf

MODEL_DIR = Path(__file__).resolve().parent

_model = None
_scaler = None
_meta = None


def load_artifacts():
    global _model, _scaler, _meta
    if _model is None:
        _model = tf.keras.models.load_model(MODEL_DIR / "dnn_price_model.keras")
        _scaler = joblib.load(MODEL_DIR / "scaler.pkl")
        with open(MODEL_DIR / "model_meta.json", "r", encoding="utf-8") as f:
            _meta = json.load(f)
    return _model, _scaler, _meta


def haversine_km(lat1, lng1, lat2, lng2):
    p1, p2 = np.radians(lat1), np.radians(lat2)
    dphi, dl = p2 - p1, np.radians(lng2 - lng1)
    h = np.sin(dphi / 2) ** 2 + np.cos(p1) * np.cos(p2) * np.sin(dl / 2) ** 2
    return 2 * 6371.0 * np.arcsin(np.sqrt(h))


def predict_price(data: dict) -> tuple[float, float]:
    model, scaler, meta = load_artifacts()

    center = (10.7725, 106.6980)  # Tọa độ trung tâm TP.HCM
    row = pd.DataFrame([data])

    X = pd.DataFrame(index=row.index)
    X["area_m2"] = pd.to_numeric(row.get("area_m2"), errors="coerce").fillna(20)
    X["log_area"] = np.log(X["area_m2"].clip(lower=1))
    X["lat"] = pd.to_numeric(row.get("lat"), errors="coerce").fillna(center[0])
    X["lng"] = pd.to_numeric(row.get("lng"), errors="coerce").fillna(center[1])
    X["dist_center_km"] = haversine_km(X["lat"], X["lng"], *center)

    for c in ["has_dieu_hoa", "has_may_giat", "has_noi_that", "has_cho_xe"]:
        X[c] = int(bool(data.get(c, False)))

    dist = str(data.get("district") or "Không rõ")
    room = str(data.get("room_type") or "khac")

    for lv in meta.get("district_levels", []):
        X["district_" + lv] = 1 if dist == lv else 0
    for lv in meta.get("room_levels", []):
        X["room_" + lv] = 1 if room == lv else 0

    X = X.reindex(columns=meta["feature_columns"], fill_value=0)

    X_s = scaler.transform(X).astype("float32")

    pred_s = model.predict(X_s, verbose=0)[0][0]
    y_mu = meta.get("y_mu", 0.0)
    y_sd = meta.get("y_sd", 1.0)
    pred_log = pred_s * y_sd + y_mu
    price_vnd = float(np.expm1(pred_log))

    return price_vnd, price_vnd / X["area_m2"].iloc[0]
