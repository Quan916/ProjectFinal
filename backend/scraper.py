import hashlib
import json
import math
import re
import time
import unicodedata
from pathlib import Path
from urllib.parse import urlencode

import numpy as np
import pandas as pd

BASE_URL = "https://www.leasemap.vn/"
API_URL = "https://api.leasemap.vn"
POST_TYPE_KEY = "rental"
DEFAULT_RENTAL_TYPE_ID = "4a5d5980-4ca7-4084-8b54-23e3fafb9d92"
BBOX = (106.30, 10.30, 107.08, 11.20)
PER_PAGE = 100
MAX_SAFE_TOTAL = 5000
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"

ALIASES = {
    "listing_id": ["id", "listingid", "listid", "adid", "postid", "uid", "code", "ma", "matin"],
    "title": ["title", "subject", "name", "tieude", "ten", "heading"],
    "price": ["price", "gia", "giathue", "rent", "rentprice", "pricevnd", "pricestring"],
    "area": ["area", "dientich", "size", "acreage", "areasqm", "dientichm2"],
    "address": ["address", "diachi", "fulladdress", "maplocation", "location"],
    "street": ["street", "streetname", "duong", "sonha"],
    "ward": ["ward", "phuong", "wardname"],
    "district": ["district", "quan", "districtname", "areaname", "maplocation", "location"],
    "city": ["city", "province", "tinh", "thanhpho", "regionname"],
    "lat": ["lat", "latitude", "vido"],
    "lng": ["lng", "lon", "long", "longitude", "kinhdo"],
    "room_type": ["roomtype", "loaiphong", "loai", "category", "categoryname"],
    "amenities": ["amenities", "tienich", "utilities", "features", "noithat", "otherutility"],
    "images": ["images", "image", "photos", "photo", "hinhanh", "anh", "medias"],
    "url": ["url", "link", "href"],
    "posted_at": ["activeat", "createdat", "postedat", "listtime", "ngaydang", "date"],
    "description": ["description", "note", "body", "mota", "content", "noidung"],
}


def norm_key(k):
    k = str(k).replace("đ", "d").replace("Đ", "D")
    k = unicodedata.normalize("NFD", k)
    k = "".join(c for c in k if unicodedata.category(c) != "Mn")
    return re.sub(r"[^a-z0-9]", "", k.lower())


def flatten(d, prefix="", depth=0, out=None):
    out = {} if out is None else out
    for k, v in d.items():
        p = f"{prefix}.{k}" if prefix else str(k)
        if isinstance(v, dict) and depth < 4:
            flatten(v, p, depth + 1, out)
        else:
            out[p] = v
    return out


def build_index(flat):
    idx = {}
    for path in flat:
        segs = path.split(".")
        for nk in {norm_key(segs[-1]), norm_key("".join(segs[-2:]))}:
            if nk and (nk not in idx or len(segs) < idx[nk][0]):
                idx[nk] = (len(segs), path)
    return idx


def normalize_item(item):
    flat = flatten(item)
    idx = build_index(flat)
    rec = {}
    for canon, aliases in ALIASES.items():
        rec[canon] = None
        for alias in aliases:
            if alias in idx:
                val = flat[idx[alias][1]]
                if val not in (None, "", [], {}, "null"):
                    rec[canon] = val
                    break
    if rec["lat"] is None or rec["lng"] is None:
        for path, v in flat.items():
            nk = norm_key(path.split(".")[-1])
            if isinstance(v, (list, tuple)) and len(v) >= 2 and all(isinstance(x, (int, float)) for x in v[:2]):
                if nk in ("coordinates", "coordinate", "coords"):
                    rec["lng"], rec["lat"] = v[0], v[1]
                    break
                if nk in ("latlng", "latlon", "position", "loc"):
                    rec["lat"], rec["lng"] = v[0], v[1]
                    break
    if not rec["url"] and isinstance(item, dict) and item.get("slug"):
        rec["url"] = f"{BASE_URL}?muc-dich=thue-tro&bai-dang={item['slug']}"
    if isinstance(rec["images"], (list, tuple)):
        rec["images"] = "|".join(str(x) for x in rec["images"] if x)
    return rec


def to_number(v):
    if v is None or isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return float(v) if not math.isnan(v) else None
    s = str(v).strip().lower()
    mult = 1
    if re.search(r"tỷ|tỉ|\bty\b", s):
        mult = 1e9
    elif re.search(r"triệu|trieu|\btr\b|\d\s*tr\b", s):
        mult = 1e6
    elif re.search(r"nghìn|ngàn|nghin|\bk\b|\dk\b", s):
        mult = 1e3
    m = re.search(r"\d[\d.,]*", s)
    if not m:
        return None
    num = m.group(0).rstrip(".,")
    num = re.sub(r"[.,]", "", num) if re.fullmatch(r"\d{1,3}([.,]\d{3})+", num) else num.replace(",", ".")
    try:
        return float(num) * mult
    except ValueError:
        return None


def split_bbox(bb, nx=2):
    x0, y0, x1, y1 = bb
    dx, dy = (x1 - x0) / nx, (y1 - y0) / nx
    return [(x0 + i * dx, y0 + j * dy, x0 + (i + 1) * dx, y0 + (j + 1) * dy) for j in range(nx) for i in range(nx)]


def api_fetch_json(page, url):
    return page.evaluate(
        """async (u) => {
            const r = await fetch(u);
            if (!r.ok) return { _error: r.status };
            return await r.json();
        }""",
        url,
    )


def fetch_bbox_all(page, post_type_id, bb, depth=0):
    bb_str = ",".join(f"{x:.6f}" for x in bb)
    first_qs = urlencode({"currentPage": 1, "perPage": PER_PAGE, "postTypeId": post_type_id, "bbox": bb_str})
    first = api_fetch_json(page, f"{API_URL}/posts?{first_qs}")
    if not isinstance(first, dict) or first.get("_error"):
        return []

    total = int(first.get("total") or 0)
    if total > MAX_SAFE_TOTAL and depth < 3:
        sub_items = []
        for sub_bb in split_bbox(bb, 2):
            sub_items.extend(fetch_bbox_all(page, post_type_id, sub_bb, depth + 1))
        return sub_items

    items = list(first.get("items") or [])
    total_pages = max(1, math.ceil(total / PER_PAGE))
    for pg in range(2, total_pages + 1):
        qs = urlencode({"currentPage": pg, "perPage": PER_PAGE, "postTypeId": post_type_id, "bbox": bb_str})
        data = api_fetch_json(page, f"{API_URL}/posts?{qs}")
        batch = data.get("items") if isinstance(data, dict) else None
        if not batch:
            break
        items.extend(batch)
        time.sleep(0.05)
    return items


def crawl_leasemap_sync():
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as exc:
        raise RuntimeError("Chưa cài playwright trong môi trường Python.") from exc

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        try:
            ctx = browser.new_context(locale="vi-VN", user_agent=UA)
            page = ctx.new_page()
            page.goto(f"{BASE_URL}?muc-dich=thue-tro", wait_until="domcontentloaded", timeout=60000)

            post_type_id = DEFAULT_RENTAL_TYPE_ID
            try:
                pt_list = api_fetch_json(page, f"{API_URL}/post-types")
                if isinstance(pt_list, list):
                    for pt in pt_list:
                        if isinstance(pt, dict) and pt.get("key") == POST_TYPE_KEY and pt.get("id"):
                            post_type_id = pt["id"]
                            break
            except Exception:
                pass

            raw_list = fetch_bbox_all(page, post_type_id, BBOX)
        finally:
            browser.close()

    seen = set()
    dedup = []
    for it in raw_list:
        pid = it.get("id") if isinstance(it, dict) else None
        key = pid or json.dumps(it, sort_keys=True, ensure_ascii=False)
        if key not in seen:
            seen.add(key)
            dedup.append(it)
    return dedup


def extract_district(val):
    if not isinstance(val, str) or not val.strip():
        return "Không rõ"
    s = re.sub(r"\s+", " ", val).strip()
    m = re.search(r"(Quận\s+[^,]+|Huyện\s+[^,]+|Thị\s*xã\s+[^,]+|Thành\s*phố\s+[^,]+|TP\.?\s*[^,]+)", s, re.IGNORECASE)
    if m:
        d = re.sub(r"\s+", " ", m.group(1)).strip()
        nk = norm_key(d)
        if nk in ("quan", "quannull", "quan0", "quantphcm", "quanhochiminh", "thanhphohochiminh", "tphochiminh", "tphcm"):
            return "Không rõ"
        mapping = {
            "quancuchi": "Huyện Củ Chi", "huyencuchi": "Huyện Củ Chi",
            "quannhabe": "Huyện Nhà Bè", "huyennhabe": "Huyện Nhà Bè",
            "quanhocmon": "Huyện Hóc Môn", "huyenhocmon": "Huyện Hóc Môn",
            "quanbinhchanh": "Huyện Bình Chánh", "huyenbinhchanh": "Huyện Bình Chánh",
            "quancangio": "Huyện Cần Giờ", "huyencangio": "Huyện Cần Giờ",
        }
        return mapping.get(nk, d)
    parts = [p.strip() for p in s.split(",") if p.strip()]
    if len(parts) >= 2:
        cand = parts[-2] if re.search(r"việt nam|hồ chí minh|tp\.?\s*hcm", parts[-1], re.IGNORECASE) else parts[-1]
        nk = norm_key(cand)
        mapping = {
            "nhabe": "Huyện Nhà Bè", "huyennhabe": "Huyện Nhà Bè",
            "cuchi": "Huyện Củ Chi", "huyencuchi": "Huyện Củ Chi",
            "hocmon": "Huyện Hóc Môn", "huyenhocmon": "Huyện Hóc Môn",
            "binhchanh": "Huyện Bình Chánh", "huyenbinhchanh": "Huyện Bình Chánh",
            "cangio": "Huyện Cần Giờ", "huyencangio": "Huyện Cần Giờ",
        }
        if nk in mapping:
            return mapping[nk]
        if nk in ("quan", "huyen", "hochiminh", "tphcm", "thanhphohochiminh", "tphochiminh"):
            return "Không rõ"
        if not re.search(r"^(phường|xã|thị trấn|null|việt nam)", cand, re.IGNORECASE):
            return cand
    return "Không rõ"


def to_text(val):
    if val is None or (isinstance(val, float) and math.isnan(val)):
        return ""
    if isinstance(val, (list, tuple)):
        return " ".join(str(x) for x in val)
    if isinstance(val, dict):
        return " ".join(f"{k} {v}" for k, v in val.items())
    return str(val)


def extract_area_from_text(text):
    if not isinstance(text, str) or not text.strip():
        return None
    m = re.search(r"\b(\d{1,3}(?:[.,]\d)?)\s*(?:m2|m²|mét vuông|met vuong)\b", text, re.IGNORECASE)
    if m:
        try:
            return float(m.group(1).replace(",", "."))
        except ValueError:
            return None
    return None


def clean_and_impute(df_raw):
    df = df_raw.copy()
    for col in ALIASES:
        if col not in df.columns:
            df[col] = None

    df["price_vnd"] = df["price"].apply(to_number)
    df["area_m2"] = df["area"].apply(to_number)
    missing_area = df["area_m2"].isna() | (df["area_m2"] <= 0)
    if missing_area.any():
        fallback_text = (
            df.loc[missing_area, "title"].apply(to_text)
            + " " + df.loc[missing_area, "description"].apply(to_text)
            + " " + df.loc[missing_area, "address"].apply(to_text)
        )
        df.loc[missing_area, "area_m2"] = fallback_text.apply(extract_area_from_text)

    df["lat"] = df["lat"].apply(to_number)
    df["lng"] = df["lng"].apply(to_number)

    def fix_coord(row):
        lat, lng = row["lat"], row["lng"]
        if pd.notna(lat) and pd.notna(lng):
            if 100 <= lat <= 115 and 5 <= lng <= 25:
                lat, lng = lng, lat
            if not (-90 <= lat <= 90):
                lat = None
            if not (-180 <= lng <= 180):
                lng = None
        return pd.Series([lat, lng])

    df[["lat", "lng"]] = df.apply(fix_coord, axis=1)

    non_hcm = (
        "longan", "binhduong", "dongnai", "tayninh", "tiengiang", "bariavungtau", "vungtau", "baria", "binhphuoc",
        "tanan", "benluc", "duchoa", "cangiuoc", "canduoc",
        "dian", "thuanan", "thudaumot", "bencat", "tanuyen", "phumy", "tanthanh", "bienhoa", "nhontrach", "longkhanh",
        "nhatrang", "hoian", "camau", "tamky", "haichau", "quynhon", "hue", "bactuliem", "namtuliem",
        "tayho", "hadong", "caugiay", "mytho", "dongxoai", "dongphu", "godau", "chauthanh", "rachdua",
    )
    hcm_kw = (
        "hochiminh", "tphcm", "saigon", "thuduc",
        "quan1", "quan2", "quan3", "quan4", "quan5", "quan6",
        "quan7", "quan8", "quan9", "quan10", "quan11", "quan12",
        "binhthanh", "govap", "phunhuan", "tanbinh", "tanphu",
        "binhtan", "binhchanh", "cangio", "cuchi", "hocmon", "nhabe",
    )

    def is_hcm(row):
        text = norm_key(" ".join(str(row.get(c) or "") for c in ("city", "district", "address")))
        if any(k in text for k in non_hcm):
            return False
        if any(k in text for k in hcm_kw):
            return True
        addr_raw = str(row.get("address") or "").strip().lower()
        lat, lng = row.get("lat"), row.get("lng")
        if addr_raw and addr_raw not in ("null", "none", "nan") and pd.notna(lat) and pd.notna(lng):
            return 10.70 <= lat <= 10.88 and 106.58 <= lng <= 106.80
        return False

    df = df[df.apply(is_hcm, axis=1)].reset_index(drop=True)

    df["is_valid_data"] = (
        df["price_vnd"].between(300_000, 100_000_000)
        & df["area_m2"].between(5, 300)
        & df["lat"].notna()
        & df["lng"].notna()
    )

    valid_mask = df["is_valid_data"]
    median_price = df.loc[valid_mask, "price_vnd"].median() if valid_mask.any() else df["price_vnd"].median()
    median_area = df.loc[valid_mask, "area_m2"].median() if valid_mask.any() else df["area_m2"].median()
    median_lat = df["lat"].median()
    median_lng = df["lng"].median()

    df["price_vnd"] = df["price_vnd"].fillna(median_price if pd.notna(median_price) else 0)
    df["area_m2"] = df["area_m2"].fillna(median_area if pd.notna(median_area) else 0)
    df["lat"] = df["lat"].fillna(median_lat if pd.notna(median_lat) else 0)
    df["lng"] = df["lng"].fillna(median_lng if pd.notna(median_lng) else 0)
    df["price_per_m2"] = np.where(df["area_m2"] > 0, df["price_vnd"] / df["area_m2"], 0.0)

    d1 = df["district"].apply(to_text).apply(extract_district)
    d2 = df["address"].apply(to_text).apply(extract_district)
    df["district"] = np.where(d1 != "Không rõ", d1, d2)
    room_raw = df["room_type"].fillna("").astype(str).str.strip()
    df["room_type"] = np.where(room_raw != "", room_raw, "khac")

    def has_kw(text, kw):
        if not isinstance(text, str):
            return False
        t = unicodedata.normalize("NFD", text.lower().replace("đ", "d"))
        t = "".join(c for c in t if unicodedata.category(c) != "Mn")
        return bool(re.search(kw, t))

    text_concat = (
        df["title"].apply(to_text) + " "
        + df["amenities"].apply(to_text) + " "
        + df["description"].apply(to_text)
    )
    df["has_dieu_hoa"] = text_concat.apply(lambda x: has_kw(x, r"dieu hoa|may lanh"))
    df["has_may_giat"] = text_concat.apply(lambda x: has_kw(x, r"may giat"))
    df["has_noi_that"] = text_concat.apply(lambda x: has_kw(x, r"noi that|full nt|giuong|tu quan ao"))
    df["has_cho_xe"] = text_concat.apply(lambda x: has_kw(x, r"giu xe|bai xe|cho de xe|ham xe"))

    fallback = df["lat"].astype(str) + "|" + df["lng"].astype(str) + "|" + df["price_vnd"].astype(str)
    df["listing_id"] = df["listing_id"].fillna(fallback.apply(lambda s: "h_" + hashlib.md5(s.encode()).hexdigest()[:10]))
    return df.drop_duplicates(subset=["listing_id"], keep="first").reset_index(drop=True)


def refresh_leasemap_data(data_dir: Path) -> dict:
    """Thu thập dữ liệu mới từ LeaseMap.vn, làm sạch và lưu ra CSV."""
    data_dir.mkdir(parents=True, exist_ok=True)
    raw_items = crawl_leasemap_sync()
    if not raw_items:
        raise RuntimeError("Không thu được dữ liệu mới từ LeaseMap.vn (kiểm tra mạng hoặc cấu trúc API).")

    df_raw = pd.DataFrame([normalize_item(it) for it in raw_items])
    df_raw.to_csv(data_dir / "phongtro_raw.csv", index=False, encoding="utf-8-sig")

    df_clean = clean_and_impute(df_raw)
    df_clean.to_csv(data_dir / "phongtro_clean.csv", index=False, encoding="utf-8-sig")

    return {
        "raw": int(len(df_raw)),
        "total": int(len(df_clean)),
        "valid": int(df_clean["is_valid_data"].sum()),
    }
