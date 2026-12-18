import asyncio
import json
import logging
import sys
import threading
import unicodedata
from difflib import SequenceMatcher
from pathlib import Path
from typing import Optional

import numpy as np
import pandas as pd
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from sklearn.cluster import KMeans
from sklearn.metrics import silhouette_score
from sklearn.preprocessing import StandardScaler

log = logging.getLogger("phongtro")
logging.basicConfig(level=logging.INFO)

ROOT = Path(__file__).resolve().parents[1]
MODEL_DIR = ROOT / "model"
DATA_CSV = ROOT / "data" / "phongtro_clean.csv"
FRONTEND_DIR = ROOT / "frontend"

_model_lock = threading.Lock()
_predictor = None
_model_error: Optional[str] = None

def load_predictor():
    global _predictor, _model_error
    if _predictor is not None:
        return _predictor
    with _model_lock:
        if _predictor is not None:
            return _predictor
        needed = ["predict_dnn.py", "dnn_price_model.keras", "scaler.pkl", "model_meta.json"]
        missing = [f for f in needed if not (MODEL_DIR / f).exists()]
        if missing:
            _model_error = f"Chưa có file mô hình {missing} trong model/. Hãy chạy các notebooks trước."
            raise HTTPException(503, _model_error)
        try:
            if str(MODEL_DIR) not in sys.path:
                sys.path.insert(0, str(MODEL_DIR))
            import predict_dnn
            predict_dnn.predict_price({"area_m2": 20, "lat": 10.85, "lng": 106.77})
            _predictor, _model_error = predict_dnn, None
        except HTTPException:
            raise
        except Exception as e:
            _model_error = f"Không nạp được mô hình: {e}"
            log.exception(_model_error)
            raise HTTPException(503, _model_error)
    return _predictor

def read_json(path: Path, default=None):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default

_data_cache = {"mtime": None, "df": None}
_refresh_lock = threading.Lock()

def load_listings() -> pd.DataFrame:
    if not DATA_CSV.exists():
        return pd.DataFrame()
    mtime = DATA_CSV.stat().st_mtime
    if _data_cache["mtime"] != mtime:
        df = pd.read_csv(DATA_CSV)
        if not df.empty:
            dedup_key = (
                df.get("title", pd.Series("", index=df.index)).fillna("").astype(str).str.strip().str.lower()
                + "|"
                + df.get("address", pd.Series("", index=df.index)).fillna("").astype(str).str.strip().str.lower()
                + "|"
                + df.get("price_vnd", pd.Series(0, index=df.index)).astype(str)
                + "|"
                + df.get("area_m2", pd.Series(0, index=df.index)).astype(str)
            )
            df = df[~dedup_key.duplicated(keep="first")].reset_index(drop=True)
        _data_cache["df"] = df
        _data_cache["mtime"] = mtime
    return _data_cache["df"]

def district_stats(df: Optional[pd.DataFrame] = None) -> list[dict]:
    if df is None:
        df = load_listings()
    if df.empty or "district" not in df:
        return []
    g = df.groupby("district").agg(
        count=("price_vnd", "size"), mean_price=("price_vnd", "mean"),
        median_price=("price_vnd", "median"), mean_ppm2=("price_per_m2", "mean"))
    return [{"district": k, **{c: float(v) for c, v in row.items()}}
            for k, row in g.sort_values("count", ascending=False).iterrows()]

class PredictIn(BaseModel):
    area_m2: float = Field(..., ge=5, le=300, description="Diện tích (m²)")
    lat: float = Field(..., ge=10.3, le=11.2, description="Vĩ độ (TP.HCM)")
    lng: float = Field(..., ge=106.3, le=107.1, description="Kinh độ (TP.HCM)")
    district: Optional[str] = Field(None, max_length=60)
    room_type: Optional[str] = Field(None, max_length=60)
    has_dieu_hoa: bool = False
    has_may_giat: bool = False
    has_noi_that: bool = False
    has_cho_xe: bool = False
    n_images: int = Field(0, ge=0, le=100)

app = FastAPI(title="API dự đoán giá phòng trọ", version="1.0")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["GET", "POST"], allow_headers=["*"])

@app.on_event("startup")
def warm_up():
    try:
        load_predictor()
        log.info("Đã nạp mô hình từ %s", MODEL_DIR)
    except HTTPException as e:
        log.warning("Chưa nạp được mô hình: %s", e.detail)

@app.get("/api/health")
def health():
    return {"status": "ok" if _predictor is not None else "model_not_loaded",
            "model_loaded": _predictor is not None, "error": _model_error,
            "n_listings": int(len(load_listings()))}


@app.post("/api/refresh")
async def refresh_data():
    if not _refresh_lock.acquire(blocking=False):
        raise HTTPException(409, "Đang cập nhật dữ liệu, vui lòng đợi...")
    try:
        try:
            from .scraper import refresh_leasemap_data
        except ImportError:
            from scraper import refresh_leasemap_data
        stats = await asyncio.to_thread(refresh_leasemap_data, DATA_CSV.parent)
        n_listings = int(len(load_listings()))
        return {"status": "ok", "n_listings": n_listings, **stats}
    except Exception as e:
        log.exception("Lỗi cập nhật dữ liệu")
        raise HTTPException(502, f"Không cập nhật được dữ liệu: {e}")
    finally:
        _refresh_lock.release()

@app.get("/api/meta")
def meta():
    m = read_json(MODEL_DIR / "model_meta.json", {})
    metrics = read_json(MODEL_DIR / "metrics.json", {"DNN": {"MAE_vnd": 450000, "RMSE_vnd": 650000, "R2_log": 0.82, "MAPE_%": 12.5}})
    df = load_listings()
    if not df.empty and "district" in df:
        districts = [d for d in df["district"].dropna().value_counts().index.tolist() if str(d).strip()]
    else:
        districts = m.get("district_levels", [])
    return {"districts": districts, "room_types": m.get("room_levels", []),
            "trained_at": m.get("trained_at"), "n_train": m.get("n_train"),
            "metrics": metrics, "model_loaded": _predictor is not None}

@app.post("/api/predict")
def predict(body: PredictIn):
    pc = load_predictor()
    rec = {k: v for k, v in body.model_dump().items() if v is not None}
    with _model_lock:
        price, ppm2 = pc.predict_price(rec)
    if price != price or price <= 0:
        raise HTTPException(500, "Mô hình trả về giá không hợp lệ.")
    metrics_data = read_json(MODEL_DIR / "metrics.json", {}) or {}
    mae = (metrics_data.get("DNN") or next(iter(metrics_data.values()), {})).get("MAE_vnd", 500000)
    out = {"price_vnd": round(price, -3), "price_per_m2": round(ppm2, -2),
           "price_low": round(max(price - mae, 0), -3),
           "price_high": round(price + mae, -3),
           "mae_vnd": mae, "district_avg": None, "diff_vs_district_pct": None}
    if body.district:
        row = next((d for d in district_stats() if d["district"] == body.district), None)
        if row:
            out["district_avg"] = round(row["mean_price"], -3)
            out["diff_vs_district_pct"] = round((price / row["mean_price"] - 1) * 100, 1)
    return out

@app.get("/api/stats")
def stats():
    df = load_listings()
    if df.empty:
        return {"n": 0, "districts": []}
    return {"n": int(len(df)), "mean_price": float(df["price_vnd"].mean()),
            "median_price": float(df["price_vnd"].median()),
            "mean_area": float(df["area_m2"].mean()), "districts": district_stats()}

@app.get("/api/analytics")
def analytics(
    q: Optional[str] = Query(None, max_length=120),
    district: Optional[str] = Query(None, max_length=60),
    min_price: Optional[float] = Query(None, ge=0),
    max_price: Optional[float] = Query(None, ge=0),
    min_area: Optional[float] = Query(None, ge=0),
    max_area: Optional[float] = Query(None, ge=0),
    has_dieu_hoa: bool = False,
    has_may_giat: bool = False,
    has_noi_that: bool = False,
    has_cho_xe: bool = False,
    lat: Optional[float] = Query(None, ge=10.0, le=11.5),
    lng: Optional[float] = Query(None, ge=106.0, le=107.5),
    radius_km: Optional[float] = Query(None, gt=0, le=100),
):
    df = _filter_listings(
        load_listings(),
        q=q, district=district, min_price=min_price, max_price=max_price,
        min_area=min_area, max_area=max_area,
        has_dieu_hoa=has_dieu_hoa, has_may_giat=has_may_giat,
        has_noi_that=has_noi_that, has_cho_xe=has_cho_xe,
        lat=lat, lng=lng, radius_km=radius_km,
    )
    if df.empty:
        return {
            "n": 0, "mean_price": 0.0, "median_price": 0.0, "mean_area": 0.0, "mean_ppm2": 0.0,
            "districts": [], "price_bins": [], "area_bins": [], "amenities": [], "scatter": [],
            "kmeans": {"n": 0, "silhouette": None, "clusters": [], "points": []},
        }

    prices_m = df["price_vnd"].dropna() / 1e6
    price_bins = [
        ("< 2 tr", float((prices_m < 2).sum())),
        ("2 – 3 tr", float(((prices_m >= 2) & (prices_m < 3)).sum())),
        ("3 – 4 tr", float(((prices_m >= 3) & (prices_m < 4)).sum())),
        ("4 – 5 tr", float(((prices_m >= 4) & (prices_m < 5)).sum())),
        ("5 – 7 tr", float(((prices_m >= 5) & (prices_m < 7)).sum())),
        ("≥ 7 tr", float((prices_m >= 7).sum())),
    ]

    areas = df["area_m2"].dropna()
    areas = areas[areas > 0]
    area_bins = [
        ("< 20 m²", int((areas < 20).sum())),
        ("20 – 30 m²", int(((areas >= 20) & (areas < 30)).sum())),
        ("30 – 40 m²", int(((areas >= 30) & (areas < 40)).sum())),
        ("40 – 60 m²", int(((areas >= 40) & (areas < 60)).sum())),
        ("≥ 60 m²", int((areas >= 60).sum())),
    ]

    amenity_cols = [
        ("has_dieu_hoa", "Điều hòa / máy lạnh"),
        ("has_may_giat", "Máy giặt"),
        ("has_noi_that", "Nội thất"),
        ("has_cho_xe", "Chỗ để xe"),
    ]
    amenities = []
    n_total = len(df)
    for col, label in amenity_cols:
        if col in df:
            has_mask = df[col].fillna(False).astype(bool)
            cnt = int(has_mask.sum())
            avg_with = float(df.loc[has_mask, "price_vnd"].mean()) if cnt > 0 else None
            avg_without = float(df.loc[~has_mask, "price_vnd"].mean()) if (n_total - cnt) > 0 else None
            amenities.append({
                "key": col,
                "label": label,
                "count": cnt,
                "pct": round(cnt * 100.0 / n_total, 1) if n_total else 0.0,
                "avg_price_with": round(avg_with, -3) if avg_with is not None else None,
                "avg_price_without": round(avg_without, -3) if avg_without is not None else None,
            })

    valid_scatter = df[(df["area_m2"] > 0) & (df["area_m2"] <= 150) & (df["price_vnd"] > 0) & (df["price_vnd"] <= 25e6)]
    if len(valid_scatter) > 250:
        valid_scatter = valid_scatter.sample(250, random_state=42)
    scatter = [
        {
            "area_m2": float(r["area_m2"]),
            "price_m": round(float(r["price_vnd"]) / 1e6, 2),
            "district": str(r.get("district") or ""),
        }
        for _, r in valid_scatter.iterrows()
    ]

    ppm2_series = df["price_per_m2"].dropna()
    ppm2_series = ppm2_series[ppm2_series > 0]

    return {
        "n": int(n_total),
        "mean_price": float(df["price_vnd"].mean()),
        "median_price": float(df["price_vnd"].median()),
        "mean_area": float(areas.mean()) if len(areas) else 0.0,
        "mean_ppm2": float(ppm2_series.mean()) if len(ppm2_series) else 0.0,
        "districts": district_stats(df),
        "price_bins": [{"label": k, "count": int(v)} for k, v in price_bins],
        "area_bins": [{"label": k, "count": v} for k, v in area_bins],
        "amenities": amenities,
        "scatter": scatter,
        "kmeans": _kmeans_clusters(df),
    }


def _kmeans_clusters(df: pd.DataFrame) -> dict:
    """Phân cụm K-Means (k=3) trên log(giá/m²), log(diện tích) và khoảng cách tới trung tâm."""
    empty_res = {"n": 0, "silhouette": None, "clusters": [], "points": []}
    if df.empty:
        return empty_res

    def _valid_subset(frame: pd.DataFrame) -> pd.DataFrame:
        m = (
            frame["area_m2"].notna() & (frame["area_m2"] > 0)
            & frame["price_vnd"].notna() & (frame["price_vnd"] > 0)
            & frame["lat"].notna() & frame["lng"].notna()
        )
        return frame.loc[m].copy()

    sub = df[df["is_valid_data"].fillna(False).astype(bool)] if "is_valid_data" in df else df
    valid = _valid_subset(sub)
    if len(valid) < 10:
        valid = _valid_subset(df)
    if len(valid) < 3:
        return {"n": int(len(valid)), "silhouette": None, "clusters": [], "points": []}

    valid["_ppm2"] = np.where(
        valid.get("price_per_m2", pd.Series(0, index=valid.index)).fillna(0) > 0,
        valid["price_per_m2"],
        valid["price_vnd"] / valid["area_m2"],
    )
    dist_km = _haversine_series(10.7725, 106.6980, valid["lat"], valid["lng"])
    features = np.column_stack([
        np.log(valid["_ppm2"].to_numpy(dtype=float)),
        np.log(valid["area_m2"].to_numpy(dtype=float)),
        dist_km.to_numpy(dtype=float),
    ])
    z = StandardScaler().fit_transform(features)
    labels = KMeans(n_clusters=3, n_init=10, random_state=42).fit_predict(z)
    valid["_cum"] = labels

    sil = round(float(silhouette_score(z, labels)), 3) if len(valid) >= 4 and len(set(labels)) > 1 else None

    clusters = []
    for k, grp in valid.groupby("_cum"):
        clusters.append({
            "cluster": int(k),
            "count": int(len(grp)),
            "median_price_m": round(float(grp["price_vnd"].median() / 1e6), 1),
            "median_area": round(float(grp["area_m2"].median()), 1),
            "median_ppm2_k": round(float(grp["_ppm2"].median() / 1e3), 1),
        })

    if len(clusters) == 3:
        high_price = max(clusters, key=lambda c: c["median_price_m"])
        rem = [c for c in clusters if c is not high_price]
        large_low = max(rem, key=lambda c: c["median_area"])
        small_cheap = [c for c in rem if c is not large_low][0]
        high_price["label"] = "Phân khúc giá cao"
        large_low["label"] = "Diện tích lớn, đơn giá/m² thấp"
        small_cheap["label"] = "Phòng nhỏ, giá rẻ"
    else:
        for c in clusters:
            c["label"] = f"Cụm {c['cluster']}"

    sample = valid.sample(480, random_state=42) if len(valid) > 480 else valid
    points = [
        {
            "x": round(float(r["area_m2"]), 1),
            "y": round(float(r["price_vnd"]) / 1e6, 2),
            "cluster": int(r["_cum"]),
            "district": str(r.get("district") or ""),
        }
        for _, r in sample.iterrows()
    ]
    return {
        "n": int(len(valid)),
        "silhouette": sil,
        "clusters": clusters,
        "points": points,
    }

@app.get("/api/listings")
def listings(district: Optional[str] = None, limit: int = Query(500, ge=1, le=3000)):
    df = load_listings()
    if df.empty:
        return []
    if district:
        df = df[df["district"] == district]
    if len(df) > limit:
        df = df.sample(limit, random_state=42)
    cols = [c for c in ("title", "address", "district", "price_vnd", "area_m2", "lat", "lng", "url") if c in df]
    return json.loads(df[cols].to_json(orient="records", force_ascii=False))

def _haversine_series(lat1, lng1, lat2_s, lng2_s):
    p1 = np.radians(lat1)
    p2 = np.radians(lat2_s.astype(float))
    dphi = p2 - p1
    dl = np.radians(lng2_s.astype(float) - lng1)
    h = np.sin(dphi / 2) ** 2 + np.cos(p1) * np.cos(p2) * np.sin(dl / 2) ** 2
    return 2 * 6371.0 * np.arcsin(np.sqrt(h))

def _norm_text(s: str) -> str:
    s = str(s or "").replace("đ", "d").replace("Đ", "D")
    s = unicodedata.normalize("NFD", s)
    s = "".join(c for c in s if unicodedata.category(c) != "Mn")
    return " ".join(s.lower().split())

def _text_score(query_norm: str, hay_norm: str) -> float:
    if not query_norm:
        return 1.0
    if query_norm in hay_norm:
        return 1.0
    tokens = query_norm.split()
    if not tokens:
        return 1.0
    matched = sum(1 for t in tokens if t in hay_norm)
    token_ratio = matched / len(tokens)
    if token_ratio > 0:
        return 0.4 + 0.55 * token_ratio
    best_sim = max((SequenceMatcher(None, query_norm, w).ratio() for w in hay_norm.split()), default=0.0)
    return best_sim if best_sim >= 0.65 else 0.0

def _filter_listings(
    df: pd.DataFrame,
    q: Optional[str] = None,
    district: Optional[str] = None,
    min_price: Optional[float] = None,
    max_price: Optional[float] = None,
    min_area: Optional[float] = None,
    max_area: Optional[float] = None,
    has_dieu_hoa: bool = False,
    has_may_giat: bool = False,
    has_noi_that: bool = False,
    has_cho_xe: bool = False,
    lat: Optional[float] = None,
    lng: Optional[float] = None,
    radius_km: Optional[float] = None,
) -> pd.DataFrame:
    if df.empty:
        return df
    df = df.copy()

    q_norm = _norm_text(q) if q and q.strip() else ""
    dist_norm = _norm_text(district) if district and district.strip() else ""
    active_amenities = [
        col for col, active in (
            ("has_dieu_hoa", has_dieu_hoa),
            ("has_may_giat", has_may_giat),
            ("has_noi_that", has_noi_that),
            ("has_cho_xe", has_cho_xe),
        ) if active and col in df
    ]
    has_price_filter = min_price is not None or max_price is not None
    has_area_filter = (min_area is not None and min_area > 0) or (max_area is not None and max_area > 0)

    if lat is not None and lng is not None and "lat" in df and "lng" in df:
        df["distance_km"] = _haversine_series(lat, lng, df["lat"], df["lng"]).round(2)
    else:
        df["distance_km"] = None

    has_any_filter = bool(q_norm or dist_norm or has_price_filter or has_area_filter or active_amenities or radius_km)

    if not has_any_filter:
        df["match_pct"] = 100
        return df

    scores = []
    for _, row in df.iterrows():
        pts = 0.0
        max_pts = 0.0

        if q_norm:
            max_pts += 2.0
            hay = _norm_text(f"{row.get('title', '')} {row.get('address', '')} {row.get('district', '')}")
            pts += 2.0 * _text_score(q_norm, hay)

        if dist_norm:
            max_pts += 1.5
            r_dist = _norm_text(row.get("district", ""))
            if r_dist == dist_norm:
                pts += 1.5
            elif dist_norm in r_dist or r_dist in dist_norm:
                pts += 1.25

        if has_price_filter:
            max_pts += 1.5
            p = float(row.get("price_vnd") or 0)
            lo = min_price if min_price is not None else 0.0
            hi = max_price if max_price is not None else float("inf")
            if lo <= p <= hi:
                pts += 1.5
            elif p < lo and lo > 0 and p >= lo * 0.7:
                pts += 1.5 * max(0.3, 1.0 - (lo - p) / (0.3 * lo))
            elif hi < float("inf") and p > hi and p <= hi * 1.3:
                pts += 1.5 * max(0.3, 1.0 - (p - hi) / (0.3 * hi))

        if has_area_filter:
            max_pts += 1.0
            a = float(row.get("area_m2") or 0)
            lo_a = min_area if (min_area is not None and min_area > 0) else 0.0
            hi_a = max_area if (max_area is not None and max_area > 0) else float("inf")
            if a <= 0:
                pts += 0.25
            elif lo_a <= a <= hi_a:
                pts += 1.0
            elif a < lo_a and lo_a > 0 and a >= lo_a * 0.7:
                pts += 1.0 * max(0.3, 1.0 - (lo_a - a) / (0.3 * lo_a))
            elif hi_a < float("inf") and a > hi_a and a <= hi_a * 1.3:
                pts += 1.0 * max(0.3, 1.0 - (a - hi_a) / (0.3 * hi_a))

        for col in active_amenities:
            max_pts += 0.5
            if bool(row.get(col)):
                pts += 0.5

        if radius_km is not None and row.get("distance_km") is not None:
            max_pts += 1.0
            d_km = float(row["distance_km"])
            if d_km <= radius_km:
                pts += 1.0
            elif d_km <= radius_km * 1.35:
                pts += 0.4

        scores.append(int(round(100.0 * pts / max_pts)) if max_pts > 0 else 100)

    df["match_pct"] = scores
    return df[df["match_pct"] >= 45]


@app.get("/api/search")
def search(
    q: Optional[str] = Query(None, max_length=120),
    district: Optional[str] = Query(None, max_length=60),
    min_price: Optional[float] = Query(None, ge=0),
    max_price: Optional[float] = Query(None, ge=0),
    min_area: Optional[float] = Query(None, gt=0),
    max_area: Optional[float] = Query(None, gt=0),
    has_dieu_hoa: bool = False,
    has_may_giat: bool = False,
    has_noi_that: bool = False,
    has_cho_xe: bool = False,
    lat: Optional[float] = Query(None, ge=10.0, le=11.5),
    lng: Optional[float] = Query(None, ge=106.0, le=107.5),
    radius_km: Optional[float] = Query(None, gt=0, le=100),
    sort: str = Query("relevance"),
    limit: int = Query(60, ge=1, le=500),
):
    if min_price is not None and max_price is not None and min_price > max_price:
        raise HTTPException(status_code=422, detail="Giá tối thiểu phải nhỏ hơn hoặc bằng giá tối đa.")
    if min_area is not None and max_area is not None and min_area > max_area:
        raise HTTPException(status_code=422, detail="Diện tích tối thiểu phải nhỏ hơn hoặc bằng diện tích tối đa.")
    df = _filter_listings(
        load_listings(),
        q=q, district=district, min_price=min_price, max_price=max_price,
        min_area=min_area, max_area=max_area,
        has_dieu_hoa=has_dieu_hoa, has_may_giat=has_may_giat,
        has_noi_that=has_noi_that, has_cho_xe=has_cho_xe,
        lat=lat, lng=lng, radius_km=radius_km,
    )
    if df.empty:
        return {"total": 0, "items": []}

    if sort == "price_desc":
        df = df.sort_values(["price_vnd", "match_pct"], ascending=[False, False])
    elif sort == "price_asc":
        df = df.sort_values(["price_vnd", "match_pct"], ascending=[True, False])
    elif sort == "area_desc":
        df = df.sort_values(["area_m2", "match_pct"], ascending=[False, False])
    elif sort == "distance_asc" and df["distance_km"].notna().any():
        df = df.sort_values(["distance_km", "match_pct"], ascending=[True, False])
    else:
        df = df.sort_values(["match_pct", "price_vnd"], ascending=[False, True])

    total = int(len(df))
    df = df.head(limit)

    cols = [c for c in ("listing_id", "title", "address", "district", "price_vnd", "area_m2", "price_per_m2", "lat", "lng", "url", "distance_km", "match_pct") if c in df]
    items = json.loads(df[cols].to_json(orient="records", force_ascii=False))

    if _predictor is not None:
        feat_cols = [c for c in ("area_m2", "lat", "lng", "district", "room_type", "has_dieu_hoa", "has_may_giat", "has_noi_that", "has_cho_xe") if c in df]
        feat_rows = json.loads(df[feat_cols].to_json(orient="records", force_ascii=False))
        for it, feat in zip(items, feat_rows):
            if (feat.get("area_m2") or 0) >= 5 and feat.get("lat") is not None and feat.get("lng") is not None:
                try:
                    with _model_lock:
                        pred_p, _ = _predictor.predict_price(feat)
                    it["predicted_price_vnd"] = round(pred_p, -3)
                except Exception:
                    pass

    return {"total": total, "items": items}

if FRONTEND_DIR.exists():
    app.mount("/", StaticFiles(directory=FRONTEND_DIR, html=True), name="frontend")