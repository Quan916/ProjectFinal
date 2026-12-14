# Phân tích dữ liệu thị trường phòng trọ sinh viên tại TP. Hồ Chí Minh

**Học phần:** Phân tích dữ liệu trong môi trường doanh nghiệp (`71DAEE10012`) · Học kỳ 1, Năm học 2026–2027  
**Giảng viên hướng dẫn:** PGS. TS. Đặng Trần Khánh  
**Nhóm thực hiện:** Nhóm 8 — Trường Đại học Văn Lang  
- **Phan Duy Quân** (Toàn bộ quy trình dữ liệu & mô hình trên Notebook Python: thu thập thô, làm sạch, huấn luyện DNN, phân tích/K-Means; viết Phần 3 & 5 Báo cáo kỹ thuật; cùng nhóm thực hiện các buổi GL)
- **Trần Thị Diễm Kiều** (Xây dựng Backend API FastAPI & kết nối mô hình; viết Phần 2 & 4 Báo cáo kỹ thuật; cùng nhóm thực hiện các buổi GL)
- **Phạm Tường Quyên** (Xây dựng Frontend HTML/CSS/JS + Leaflet, kiểm thử phần mềm; viết Phần 1, 6, 7 & tổng hợp Báo cáo kỹ thuật, Slide; cùng nhóm thực hiện các buổi GL)

---

## 1. Cấu trúc thư mục

```text
ProjectFinal/
├─ notebooks/
│  ├─ 01_scrape_clean.ipynb   # Thu thập dữ liệu LeaseMap.vn & làm sạch -> data/
│  ├─ 02_train_dnn.ipynb      # Huấn luyện mô hình DNN -> model/
│  └─ 03_analysis.ipynb       # Thống kê, kiểm định, hồi quy OLS, so sánh mô hình & K-Means
├─ data/
│  ├─ phongtro_raw.csv        # Dữ liệu thô thu thập từ LeaseMap.vn (3.620 dòng, 17 cột)
│  └─ phongtro_clean.csv      # Dữ liệu sạch tại TP.HCM (2.015 dòng, 25 cột; 487 dòng hợp lệ)
├─ model/
│  ├─ dnn_price_model.keras   # Trọng số & kiến trúc mạng DNN đã huấn luyện
│  ├─ scaler.pkl              # Bộ chuẩn hóa StandardScaler khớp trên tập huấn luyện
│  ├─ model_meta.json         # Danh sách 22 đặc trưng, cấp quận/huyện, y_mu, y_sd, n_train
│  ├─ metrics.json            # Chỉ số đánh giá DNN trên tập kiểm tra
│  └─ predict_dnn.py          # Module nạp mô hình và dự đoán giá thuê
├─ backend/
│  ├─ app.py                  # Máy chủ FastAPI (6 API endpoints) & phục vụ frontend
│  └─ requirements.txt        # Danh sách thư viện chạy backend & dự đoán
├─ frontend/
│  ├─ index.html              # Giao diện tìm kiếm, bộ lọc & bản đồ phòng trọ
│  ├─ style.css               # Định dạng giao diện
│  └─ app.js                  # Logic gọi API & hiển thị bản đồ Leaflet/OpenStreetMap
├─ BaoCaoKyThuat_Nhom8.docx   # Báo cáo kỹ thuật bài tập lớn
├─ BaoCaoCuoiKy_Nhom8.pptx    # Slide trình bày cuối kỳ (GFP)
└─ README.md                  # Tài liệu hướng dẫn cài đặt, chạy lại & đối chiếu kết quả
```

---

## 2. Môi trường và thư viện sử dụng

- **Ngôn ngữ & Runtime:** Python `3.12` (khuyến nghị Python `>= 3.10`)
- **Trình duyệt / Bản đồ web:** Giao diện dùng Leaflet `1.9.4` + OpenStreetMap qua CDN (cần kết nối Internet để tải bản đồ).

### Thư viện Python chính (`backend/requirements.txt` & notebooks)
| Nhóm chức năng | Thư viện | Phiên bản tham chiếu |
|---|---|---|
| Máy chủ API | `fastapi`, `uvicorn[standard]`, `pydantic` | `fastapi>=0.110` (`0.162.2`), `uvicorn>=0.29` |
| Xử lý dữ liệu | `pandas`, `numpy`, `joblib` | `pandas>=2.0` (`3.1.1`), `numpy` (`2.5.4`) |
| Thống kê & Trực quan | `scipy`, `statsmodels`, `matplotlib` | `scipy` (`1.18.1`), `matplotlib` (`3.11.2`) |
| Học máy & Học sâu | `scikit-learn`, `tensorflow` | `scikit-learn` (`1.9.1`), `tensorflow>=2.15` |
| Thu thập dữ liệu | `playwright`, `requests`, `tqdm` | Chromium qua `playwright install chromium` |

---

## 3. Nguồn dữ liệu và quy ước bảo vệ thông tin

- **Nguồn dữ liệu:** Nền tảng bản đồ tin cho thuê công khai **LeaseMap.vn** (`https://www.leasemap.vn/`, API `https://api.leasemap.vn`).
- **Thời điểm thu thập:** Tháng 12/2026 (`trained_at: 2026-12-13 05:51`).
- **Cách thu thập:** Trình duyệt tự động Playwright (Chromium) mở trang LeaseMap, gọi API công khai với loại hình `POST_TYPE_KEY = "rental"` trong khung tọa độ bao phủ toàn TP.HCM `BBOX = (106.30, 10.30, 107.08, 11.20)`, `100` tin/trang, độ trễ `0,05` giây/trang, tự động chia lưới `2×2` nếu một khung vượt quá `5.000` tin.
- **Quyền riêng tư:** Chỉ lấy thông tin tin đăng công khai phục vụ phân tích; **không** thu thập số điện thoại hay tên chủ trọ.
- **Quy mô qua các bước:**
  - `data/phongtro_raw.csv`: **3.620** tin thô duy nhất.
  - `data/phongtro_clean.csv`: **2.015** tin thuộc phạm vi TP.HCM (**487** tin có `is_valid_data = True` đạt ngưỡng giá `300.000 – 100.000.000 VNĐ/tháng`, diện tích `5 – 300 m²`, có đủ tọa độ).
  - Giao diện bản đồ web (`load_listings()`): **1.741** tin duy nhất sau khử trùng theo tiêu đề, địa chỉ, giá và diện tích.

---

## 4. Hướng dẫn cài đặt và thứ tự chạy lại

### Bước 1: Cài đặt thư viện
```bash
pip install -r backend/requirements.txt
```
*(Nếu chạy lại bước thu thập và phân tích trong notebooks, cài thêm: `pip install playwright requests tqdm scipy statsmodels matplotlib` và chạy `playwright install chromium`).*

### Bước 2: Chạy lại quy trình phân tích (theo thứ tự)
Mở Jupyter Notebook / JupyterLab trong thư mục `notebooks/` và chạy tuần tự:
1. **`notebooks/01_scrape_clean.ipynb`**: Thu thập dữ liệu từ LeaseMap.vn, chuẩn hóa số/tọa độ, trích xuất tiện ích và xuất `data/phongtro_raw.csv`, `data/phongtro_clean.csv`. *(Có thể bỏ qua bước này nếu dùng trực tiếp dữ liệu sạch có sẵn trong `data/`).*
2. **`notebooks/02_train_dnn.ipynb`**: Huấn luyện mô hình DNN trên `487` tin hợp lệ.
   - **Tham số & Seed:** `SEED = 42`, chia `85%` train (`413` tin) / `15%` test (`74` tin), `batch_size = 32`, `epochs = 300`, `Adam(1e-3)`, `Huber` loss, `EarlyStopping(patience=30)`, `ReduceLROnPlateau(factor=0.5, patience=10)`.
   - **Đầu ra:** Lưu `dnn_price_model.keras`, `scaler.pkl`, `model_meta.json`, `metrics.json` vào `model/`.
3. **`notebooks/03_analysis.ipynb`**: Chạy từ đầu đến cuối (không cần TensorFlow) để tái tạo toàn bộ thống kê mô tả, biểu đồ EDA, kiểm định Spearman, Mann–Whitney U, hồi quy OLS (HC3), đối chứng mô hình (Linear, Ridge $\alpha=1.0$, KNN $k=5$, Median Baseline, 5-Fold CV) và phân cụm K-Means (`n_init=10, random_state=42`).

### Bước 3: Khởi động ứng dụng Web (FastAPI + Leaflet)
Di chuyển vào thư mục `backend/` và chạy:
```bash
cd backend
uvicorn app:app --reload --port 8000
```
Sau khi khởi động thành công, truy cập:
- **Giao diện người dùng:** http://localhost:8000
- **Tài liệu API tương tác (Swagger UI):** http://localhost:8000/docs

---

## 5. Tài liệu API (`backend/app.py`)

| Method | Đường dẫn | Mô tả |
|---|---|---|
| `GET` | `/api/health` | Kiểm tra trạng thái server, mô hình đã nạp chưa và số lượng tin đã nạp |
| `GET` | `/api/meta` | Danh sách quận/huyện, loại phòng và chỉ số đánh giá mô hình từ `metrics.json` |
| `POST` | `/api/predict` | Dự đoán giá thuê DNN theo `area_m2` (5–300), `lat` (10.3–11.2), `lng` (106.3–107.1), `district`, `room_type` và 4 tiện ích |
| `GET` | `/api/stats` | Thống kê giá thuê trung bình, trung vị theo 26 quận/huyện từ `phongtro_clean.csv` |
| `GET` | `/api/listings` | Trả tối đa `limit` tin đăng (`1–3000`) cho bản đồ Leaflet |
| `GET` | `/api/search` | Tìm kiếm theo từ khóa không dấu, quận, khoảng giá, diện tích, tiện ích, bán kính km kèm giá tham chiếu DNN |

Ví dụ kiểm tra nhanh endpoint dự đoán:
```bash
curl -X POST http://localhost:8000/api/predict \
  -H "Content-Type: application/json" \
  -d '{"area_m2":28,"lat":10.85,"lng":106.77,"district":"Quận Thủ Đức","has_dieu_hoa":true}'
```

---

## 6. Kết quả chính và đầu ra kiểm thử để đối chiếu

### 6.1. Thống kê mô tả & Kiểm định (`n = 487` tin hợp lệ)
- **Giá thuê:** Trung vị **5,50 triệu VNĐ/tháng** | Trung bình **9,81 triệu VNĐ/tháng** (Min `1,70 triệu`, Max `85,00 triệu`).
- **Diện tích:** Trung vị **40 m²** | Trung bình **51,43 m²** (Min `15 m²`, Max `270 m²`).
- **Tương quan Diện tích – Giá:** Spearman $\rho = 0,70$ ($p = 6,5 \times 10^{-74} < 0,001$).
- **Hồi quy đa biến OLS (HC3):** $R^2 = 0,703$ ($R^2_{\text{adj}} = 0,685$); yếu tố **Nội thất** (`has_noi_that`) làm tăng giá có ý nghĩa thống kê **+13,64%** ($p = 0,007$).

### 6.2. So sánh mô hình dự đoán giá (tập kiểm tra `n = 74`, `SEED = 42`)
| Mô hình | MAE (triệu VNĐ) | RMSE (triệu VNĐ) | $R^2$ (log giá) | MAPE (%) |
|---|---:|---:|---:|---:|
| **DNN (Mô hình chính)** | **2,271** | 3,683 | **0,787** | **26,41%** |
| Ridge Regression ($\alpha = 1,0$) | 2,382 | 3,540 | 0,767 | 29,86% |
| Hồi quy tuyến tính (Linear) | 2,380 | **3,536** | 0,765 | 29,95% |
| KNN ($k = 5$) | 2,845 | 4,694 | 0,641 | 35,13% |
| Giá trung vị (Baseline) | 4,498 | — | — | — |

### 6.3. Phân cụm thị trường K-Means ($k = 3$, Silhouette = `0,372`)
| Cụm | Đặc trưng phân khúc | Số lượng | Giá trung vị | Diện tích trung vị | Đơn giá/m² trung vị |
|---|---|---:|---:|---:|---:|
| Cụm 1 | Phòng nhỏ, giá rẻ | 241 | 3,5 triệu | 25,0 m² | 145,8 nghìn/m² |
| Cụm 0 | Phân khúc giá cao | 197 | 14,0 triệu | 60,0 m² | 243,2 nghìn/m² |
| Cụm 2 | Diện tích lớn, đơn giá/m² thấp | 49 | 5,0 triệu | 112,0 m² | 56,2 nghìn/m² |

### 6.4. Đầu ra kiểm thử phần mềm (`8/8 ĐẠT`)
| Mã TC | Nội dung kiểm thử | Kết quả mong đợi | Kết quả thực tế quan sát | Trạng thái |
|---|---|---|---|---|
| `TC01` | `haversine_km` cùng tọa độ `(10.7725, 106.6980)` | `0.0 km` | `0.000000 km` | ĐẠT |
| `TC02` | `haversine_km` Chợ Bến Thành → Thủ Đức | `10 – 13 km` | `11.67 km` | ĐẠT |
| `TC03` | `load_listings()` nạp & khử trùng dữ liệu sạch | `> 0` và `<= 2.015` dòng | `1.741` dòng duy nhất | ĐẠT |
| `TC04` | `predict()` với `area_m2=28`, Quận Thủ Đức, có điều hòa | `price_vnd > 0` | `3.060.000 đ` (`109.300 đ/m²`) | ĐẠT |
| `TC05` | `PredictIn(area_m2=-5)` (diện tích âm) | Raise `ValidationError` (422) | Raise `ValidationError` | ĐẠT |
| `TC06` | `PredictIn(lat=21.0, lng=105.8)` (ngoài TP.HCM) | Raise `ValidationError` (422) | Raise `ValidationError` | ĐẠT |
| `TC07` | `predict_price({"area_m2": None, "lat": None, "lng": None})` | Fallback `20 m²`, giá dương | `4.320.434 đ` (`216.022 đ/m²`) | ĐẠT |
| `TC08` | `district_stats()` tổng hợp theo quận/huyện | `> 0` quận, thống kê dương | `26` quận/huyện (top 1: Thủ Đức `317`) | ĐẠT |
