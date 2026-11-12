# Gym DSS — Hệ hỗ trợ quyết định chọn phòng gym (TOPSIS)

Xếp hạng phòng gym theo tiêu chí và trọng số của người dùng, bằng phương pháp TOPSIS
(tài liệu môn Hệ trợ giúp quyết định, Trần Đình Khang, ĐHBKHN).

Stack: Django 5/6 · Django Ninja · Pydantic v2 · PostgreSQL 16.

## Chạy nhanh

### Cách 1: Docker (Postgres kèm sẵn)

```bash
docker compose up --build
```

Mở http://localhost:8000. Container tự chạy `migrate` và `seed_demo`.

### Cách 2: Chạy tay

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

# Có Postgres: đặt biến môi trường. Không đặt POSTGRES_HOST thì dùng SQLite.
export POSTGRES_HOST=localhost POSTGRES_DB=gymdss POSTGRES_USER=gymdss POSTGRES_PASSWORD=gymdss

python manage.py migrate
python manage.py seed_demo          # 5 tiêu chí, 4 phòng gym mẫu
python manage.py seed_real          # 10 phòng gym thật ở Cầu Giấy (khoảng cách, thiết bị là ước lượng)
python manage.py createsuperuser    # tùy chọn, để vào /admin
python manage.py runserver
```

| Đường dẫn | Nội dung |
| --- | --- |
| `/` | Giao diện: chọn phòng, kéo trọng số, xem hạng và 5 bước tính |
| `/api/docs` | Swagger của API |
| `/admin/` | Quản lý phòng gym, tiêu chí, lịch sử |

## Test

```bash
python manage.py test
```

48 test. Quan trọng nhất là `test_engine.TopsisMatchesCourseExample`: đưa 6 sinh viên A–F của
ví dụ học bổng trong tài liệu vào `topsis()` và so từng bước (chuẩn hóa, A*, A-, S*, S-, C*)
với số trong tài liệu, sai số 1e-4. `test_engine.ElectreMatchesCourseExample` làm tương tự với
ví dụ cắt giảm ngân sách (ngưỡng C = 0.5, D = 0.5, lõi {A1}).

## Luồng dữ liệu

```
POST /api/decisions
{"gym_ids": [1,2,3,4],
 "weights": {"price":0.30,"distance":0.25,"equipment":0.20,"hours":0.10,"rating":0.15}}
        │
        ▼  schemas.DecisionIn      kiểm tra: ≥2 phòng, không trùng, trọng số > 0, tổng = 1
        ▼  services.build_matrix   1 SELECT (gym_score JOIN gym JOIN criterion) → DecisionMatrix
        ▼  engine.topsis           hàm thuần, 5 bước, không chạm DB
        ▼  services.run_decision   INSERT decision_run + bulk INSERT decision_result (1 transaction)
        ▼
201 {"id": 1, "ranking": [
      {"rank":1,"gym":{"id":1,"name":"FitZone Cầu Giấy"},"s_plus":0.0579,"s_minus":0.1637,"closeness":0.7386},
      {"rank":2,"gym":{"id":3,"name":"Lotus Fitness"},   "s_plus":0.1329,"s_minus":0.1635,"closeness":0.5515},
      {"rank":3,"gym":{"id":4,"name":"City Gym 24h"},    "s_plus":0.1067,"s_minus":0.1094,"closeness":0.5063},
      {"rank":4,"gym":{"id":2,"name":"Iron House"},      "s_plus":0.1654,"s_minus":0.1319,"closeness":0.4437}]}
```

## API

| Method | Đường dẫn | Việc làm |
| --- | --- | --- |
| GET | `/api/criteria` | Danh sách tiêu chí, kèm `direction` (`benefit` / `cost`) |
| GET, POST | `/api/gyms` | Liệt kê, thêm phòng (kèm điểm) |
| GET, DELETE | `/api/gyms/{id}` | Xem, xóa phòng (lịch sử vẫn giữ tên) |
| PUT | `/api/gyms/{id}/scores` | Ghi điểm theo tiêu chí |
| POST | `/api/decisions` | Chạy TOPSIS, lưu kết quả |
| GET | `/api/decisions` | Lịch sử các lần chạy |
| GET | `/api/decisions/{id}` | Một lần chạy + ma trận từng bước |

Lỗi: 404 phòng không tồn tại · 409 trùng tên · 422 dữ liệu sai (trọng số, thiếu điểm, tiêu chí lạ).

## Cấu trúc

```
config/                settings (Postgres qua biến môi trường), urls
dss/engine/topsis.py   TOPSIS thuần
dss/engine/electre.py  ELECTRE thuần (kiểm tra chéo)
dss/services.py        đọc ma trận, xếp hạng, lưu, dựng lại các bước từ snapshot
dss/api.py             endpoint Django Ninja
dss/schemas.py         schema Pydantic v2
dss/models.py          gym, criterion, gym_score, decision_run, decision_result
dss/templates/         giao diện một trang (HTML + JS thuần, gọi API)
dss/management/        lệnh seed_demo
dss/tests/             test engine + API
```

## Ghi chú thiết kế

- Mỗi tiêu chí có `direction`. Cột `cost` (giá, khoảng cách) lấy min làm A*, max làm A-.
  Tài liệu chỉ có tiêu chí benefit nên luôn lấy max.
- `decision_run.input_snapshot` chép ma trận thô lúc chạy: sửa giá sau đó không làm sai kết quả cũ.
- Thứ hạng chỉ đúng trong tập phòng đã chọn. Thêm một phòng có thể đổi C* của các phòng khác,
  vì chuẩn hóa và A*, A- phụ thuộc cả tập.
- ELECTRE làm bước kiểm tra chéo (tài liệu thiết kế, mục 8): mỗi kết quả trả về có `electre`
  với lõi (ngưỡng C = 0.5, D = 0.5). Nếu hạng 1 và hạng 2 của TOPSIS cùng nằm trong lõi, `note`
  báo hai phòng khá sát nhau. ELECTRE đảo cột cost thành 1/x như tài liệu, nên có thể chọn khác
  TOPSIS (với 4 phòng mẫu, lõi là {Lotus Fitness}).
