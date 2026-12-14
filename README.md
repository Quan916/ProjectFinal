# Dự đoán giá phòng trọ – Nhóm 8 (71DAEE10012)

```
ProjectFinal/
├─ notebooks/  01_scrape_clean.ipynb  → data/      (thu thập + làm sạch)
│              02_train_dnn.ipynb     → model/     (huấn luyện DNN)
├─ data/       phongtro_raw.csv, phongtro_clean.csv, ...
├─ model/      dnn_price_model.keras, scaler.pkl, model_meta.json, metrics.json, predict_dnn.py
├─ backend/    app.py (FastAPI) + requirements.txt
└─ frontend/   index.html, style.css, app.js
```

## Chạy
1. Chạy `notebooks/01_scrape_clean.ipynb`, rồi `notebooks/02_train_dnn.ipynb`.
2. Cài thư viện và bật server (trong thư mục `backend/`):
   ```bash
   pip install -r requirements.txt
   uvicorn app:app --reload --port 8000
   ```
3. Mở http://localhost:8000 (giao diện) hoặc http://localhost:8000/docs (tài liệu API).

## API
| Method | Đường dẫn | Mô tả |
|---|---|---|
| GET | `/api/health` | Trạng thái server, mô hình đã nạp chưa |
| GET | `/api/meta` | Danh sách quận/loại phòng, số liệu đánh giá mô hình |
| POST | `/api/predict` | Dự đoán giá. Body: `area_m2`, `lat`, `lng`, `district?`, `room_type?`, `has_dieu_hoa`, `has_may_giat`, `has_noi_that`, `has_cho_xe` |
| GET | `/api/stats` | Thống kê giá theo quận (từ `data/phongtro_clean.csv`) |
| GET | `/api/listings?limit=500&district=` | Danh sách phòng cho bản đồ |
| GET | `/api/search?q=&district=&min_price=&max_price=&min_area=&lat=&lng=&radius_km=&sort=` | Tìm kiếm & lọc phòng trọ theo yêu cầu (kèm giá tham chiếu DNN) |

Ví dụ:
```bash
curl -X POST localhost:8000/api/predict -H "Content-Type: application/json" \
  -d '{"area_m2":28,"lat":10.85,"lng":106.77,"district":"Thủ Đức","has_dieu_hoa":true}'
```
Sau khi huấn luyện lại (notebook 02) hoặc crawl lại (notebook 01): khởi động lại server để nạp mô hình mới; dữ liệu CSV tự nạp lại khi file đổi.
Bản đồ dùng Leaflet/OpenStreetMap qua CDN nên cần Internet.
