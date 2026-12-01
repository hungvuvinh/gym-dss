# Gym DSS — Hệ hỗ trợ quyết định chọn phòng gym

Lọc, xếp hạng và so sánh phòng gym theo tiêu chí và trọng số của người dùng, theo nội dung môn
Hệ trợ giúp quyết định (Trần Đình Khang, ĐHBKHN), Chương 1–3.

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
python manage.py seed_demo          # 9 tiêu chí, gói tập, PT và 4 phòng gym mẫu
python manage.py seed_real          # 10 phòng gym Cầu Giấy; nhiệt độ, vệ sinh, gói tập và PT là minh họa
python manage.py createsuperuser    # tùy chọn, để vào /admin
python manage.py runserver
```

| Đường dẫn | Nội dung |
| --- | --- |
| `/` | Giao diện: lọc, đặt trọng số (4 cách), chọn phương pháp, so sánh, phân tích độ nhạy |
| `/api/docs` | Swagger của API |
| `/admin/` | Quản lý phòng gym, tiêu chí, gói tập, huấn luyện viên và lịch sử |

## Phạm vi so với bài giảng

| Nội dung | Ở đâu trong code |
| --- | --- |
| Ch.1 Kiến trúc: quản trị dữ liệu / mô hình / hội thoại | Postgres + `services.py` / `engine/` (danh mục `METHODS`) / giao diện + API |
| Ch.2 Loại phương án không chấp nhận được; phân tích độ nhạy ở giai đoạn lựa chọn | `engine/screening.py`; `engine/pipeline.stability` |
| Ch.3 Thuộc tính lợi ích, giá, không đơn điệu, ngôn ngữ | `Criterion.direction` (`benefit`/`cost`/`target`), `Criterion.scale` |
| Ch.3 Chuẩn hóa tuyến tính, vectơ; giá → 1/x; không đơn điệu → exp(−z²/2) | `engine/prepare.py` |
| Ch.3 Trọng số: cho trước, theo thứ tự, theo bảng so sánh, AHP (kèm CR) | `engine/weights.py`, `/api/weights/*` |
| Ch.3 TRỘI, HỘI, TUYỂN, LOẠI BỎ DẦN | `engine/screening.py` |
| Ch.3 TÍCH HỢP, MAXIMAX, MAXIMIN, TOPSIS, ELECTRE, PROMETHEE I/II | `engine/methods.py`, `engine/topsis.py` |

Chưa làm vì không hợp với bài toán chọn phòng: quy hoạch tuyến tính, bài toán vận tải, bảng quyết định
khi không chắc chắn, cây quyết định, OWA, quan hệ mờ, dự báo, mô phỏng, lập lịch.

## Test

```bash
python manage.py test
```

124 test. `test_course_ch3.py` và `test_engine.py` đối chiếu engine với các ví dụ trong slide:
chuẩn hóa (slide 47), trọng số (48), trội (53), hội/loại bỏ dần (54), TOPSIS (57–59),
ELECTRE (62–63, từng ma trận Cpq, Dpq và lõi {A1}), AHP (69–73). Slide cắt bớt chữ số ở bước
trung gian, nên so với slide dùng sai số 5e-4. PROMETHEE không có ví dụ số trên slide: test dùng số tính tay.

## Luồng dữ liệu

```
POST /api/decisions
{"gym_ids": [1,2,3,4],
 "weights": {"price":0.30,"distance":0.25,"equipment":0.20,"hours":0.10,"rating":0.15},
 "method": "topsis",
 "screening": {"thresholds": {"price": 700, "distance": 3}, "mode": "conjunctive"}}
        │
        ▼  schemas.DecisionIn        kiểm tra: ≥2 phòng, không trùng, trọng số > 0, tổng = 1
        ▼  services.build_matrix     đọc GymScore → engine.Matrix; có gói/PT thì tiền lọc và tổng hợp contextual trước
        ▼  engine.pipeline.evaluate  lọc (ngưỡng → trội) → phương pháp đã chọn; hàm thuần
        ▼  services.run_decision     INSERT decision_run + bulk INSERT decision_result (1 transaction)
        ▼
201 {"id": 16, "method": "topsis",
     "screening_log": [{"step": "Hội: đạt mọi ngưỡng", "removed": [
        {"gym_id": 2, "name": "Iron House",    "reason": "distance = 3.5, cần distance ≤ 3"},
        {"gym_id": 3, "name": "Lotus Fitness", "reason": "price = 800, cần price ≤ 700"}]}],
     "ranking": [
        {"rank": 1, "gym": {"id": 1, "name": "FitZone Cầu Giấy"}, "score": 0.7555, ...},
        {"rank": 2, "gym": {"id": 4, "name": "City Gym 24h"},     "score": 0.2445, ...}]}
```

## API

| Method | Đường dẫn | Việc làm |
| --- | --- | --- |
| GET | `/api/criteria` | Tiêu chí, kèm `direction`, `target_value`, `scale` |
| GET | `/api/methods` | Các phương pháp xếp hạng |
| GET, POST | `/api/gyms` | Liệt kê, thêm phòng (kèm điểm) |
| GET, DELETE | `/api/gyms/{id}` | Xem, xóa phòng (lịch sử vẫn giữ tên) |
| PUT | `/api/gyms/{id}/scores` | Ghi điểm theo tiêu chí |
| GET, POST | `/api/gyms/{id}/packages` | Liệt kê, thêm gói tập |
| DELETE | `/api/packages/{id}` | Xóa gói tập |
| GET, POST | `/api/gyms/{id}/trainers` | Liệt kê, thêm huấn luyện viên |
| DELETE | `/api/trainers/{id}` | Xóa huấn luyện viên |
| PUT | `/api/gyms/{id}/coordinates` | Cập nhật tọa độ phòng gym |
| POST | `/api/weights/rank` | Trọng số từ thứ tự quan trọng |
| POST | `/api/weights/pairwise` | Trọng số từ bảng so sánh hơn / không hơn |
| POST | `/api/weights/ahp` | Trọng số AHP + λmax, CI, CR |
| POST | `/api/decisions` | Lọc + xếp hạng, lưu kết quả |
| POST | `/api/decisions/compare` | Chạy mọi phương pháp, không lưu |
| GET | `/api/decisions` | Lịch sử các lần chạy |
| GET | `/api/decisions/{id}` | Một lần chạy + ma trận từng bước |
| GET | `/api/decisions/{id}/sensitivity` | Khoảng trọng số giữ nguyên hạng 1, cho từng tiêu chí |

Lỗi: 404 phòng không tồn tại · 409 trùng tên · 422 dữ liệu sai (trọng số, thiếu điểm, tiêu chí lạ,
lọc hết phòng, ma trận AHP không nghịch đảo, điểm ngoài thang ngôn ngữ).

`POST /api/decisions` và `/api/decisions/compare` nhận thêm `package_pref` (thời hạn và/hoặc ngân
sách tối đa theo tháng) và `trainer_pref` (điều kiện kinh nghiệm, đánh giá, phí; `required` bật lọc
bắt buộc). Giá gói được chọn tổng hợp thành tiêu chí `price`; `trainer_quality` và `trainer_fee` lấy
điểm trung bình từ các PT phù hợp. Tiền lọc dưới hai phòng trả lỗi 422. Ma trận và thông tin gói/PT
được chọn được lưu trong snapshot để kết quả lịch sử không đổi khi dữ liệu gốc thay đổi.

Nếu yêu cầu vị trí, giao diện chỉ gọi Geolocation API sau khi người dùng bấm **Dùng vị trí của tôi**.
Trình duyệt cần hỗ trợ định vị và trang cần HTTPS (hoặc chạy trên `localhost`). Từ chối quyền, lỗi
định vị hay không hỗ trợ đều giữ cách dùng điểm `distance` mặc định. Khi thành công, tọa độ người dùng
được gửi trong request để tính khoảng cách đường chim bay; tọa độ thô không lưu vào lịch sử, chỉ ma trận
đã tính được lưu. Gym cần có cả vĩ độ và kinh độ; có thể nhập khi tạo gym hoặc cập nhật bằng endpoint
`PUT /api/gyms/{id}/coordinates`. Tọa độ trong `seed_demo`/`seed_real` chỉ để minh họa và cần kiểm tra
trên bản đồ trước khi dùng thực tế.

## Cấu trúc

```
config/                    settings (Postgres qua biến môi trường), urls
dss/engine/matrix.py       ma trận quyết định dùng chung
dss/engine/prepare.py      đổi hướng thuộc tính, chuẩn hóa
dss/engine/screening.py    trội, hội, tuyển, loại bỏ dần
dss/engine/topsis.py       TOPSIS
dss/engine/electre.py      ELECTRE (dùng chung cho phương pháp ELECTRE và bước kiểm tra chéo)
dss/engine/methods.py      Tích hợp, Maximax, Maximin, ELECTRE, PROMETHEE + danh mục METHODS
dss/engine/weights.py      trọng số theo thứ tự, bảng so sánh, AHP
dss/engine/pipeline.py     lọc → xếp hạng; phân tích độ nhạy
dss/services.py            đọc ma trận, gọi engine, lưu, dựng lại các bước từ snapshot
dss/api.py, schemas.py     endpoint Django Ninja, schema Pydantic v2
dss/models.py              gym, criterion, gym_score, decision_run, decision_result
dss/templates/             giao diện một trang (HTML + JS thuần, gọi API)
dss/tests/                 test engine (đối chiếu slide) + API
```

## Ghi chú thiết kế

- TOPSIS giữ cách cũ cho cột giá (A* lấy min). Các phương pháp khác dùng cách trên slide:
  giá → 1/x rồi coi như lợi ích.
- Thuộc tính không đơn điệu dùng σ = sqrt(Σ(x − x0)² / (m − 1)) như công thức trên slide.
  Ví dụ trên slide ({3..7}, x0 = 4, σ = 1,581) lại khớp với độ lệch chuẩn quanh trung bình;
  muốn theo ví dụ thì đổi một dòng trong `prepare.target_scores`.
- Lọc theo ngưỡng chạy trước, loại bị trội chạy sau: nếu ngược lại, một phòng có thể bị loại
  vì thua một phòng mà chính phòng đó sau đó trượt ngưỡng.
- ELECTRE không cho điểm: hạng 1 là các phòng trong lõi, các phòng khác cùng hạng 2.
  Phương pháp ELECTRE lấy ngưỡng C, D = trung bình các chỉ số như slide.
- Mỗi kết quả TOPSIS có thêm `electre` (kiểm tra chéo, ngưỡng cố định C = D = 0,5 như ví dụ cắt giảm
  ngân sách). Nếu hạng 1 và hạng 2 của TOPSIS cùng nằm trong lõi, `note` báo hai phòng khá sát nhau.
- `seed_real` có đủ bảy tiêu chí tĩnh; nhiệt độ và vệ sinh là ước lượng minh họa, chưa được xác minh.
  `trainer_quality` và `trainer_fee` được tổng hợp động từ dữ liệu PT.
- `decision_run.input_snapshot` chép ma trận thô lúc chạy: sửa giá sau đó không làm sai kết quả cũ.
- Thứ hạng chỉ đúng trong tập phòng đã chọn: chuẩn hóa và A*, A− phụ thuộc cả tập.
