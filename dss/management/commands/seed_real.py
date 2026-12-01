"""Nạp 10 phòng gym thật ở quận Cầu Giấy, kèm nguồn của từng giá trị.

    python manage.py seed_real
Chạy lại nhiều lần an toàn: cập nhật thay vì tạo trùng. Không xóa phòng mẫu của seed_demo.

Nguồn và cách lấy số (kiểm tra lại trước khi dùng cho quyết định thật):
- price, hours, rating: eaglefitness.vn/phong-gym-cau-giay (đăng 01/05/2025).
  Trang chỉ cho khoảng giá ("500.000–1.500.000 VNĐ/tháng"): lấy mức thấp nhất.
  rating là "X/5 từ N lượt", trang không ghi lấy từ đâu.
  hours = giờ/ngày của ngày thường.
- HPC Gym Studio: giá 450.000đ/tháng và giờ 5h30–21h00 theo hanoireview.vn/topAZ/phong-gym-o-cau-giay
  (16/07/2026), mới hơn và là giá thẻ tháng cụ thể.
- equipment: ƯỚC LƯỢNG, không có nguồn nào cho điểm. Công thức tự đặt từ mô tả trên eaglefitness.vn:
  3 + min(số máy, 25) / 25 * 5, +1 nếu có bể bơi, +1 nếu có vòi tắm; làm tròn 0.5.
- distance: ƯỚC LƯỢNG, km đường chim bay từ ĐHQGHN (144 Xuân Thủy), theo vị trí con đường,
  chưa geocode. Thay bằng khoảng cách thật khi có tọa độ.
- temperature, cleanliness: ƯỚC LƯỢNG minh họa, chưa có số liệu xác thực từ từng cơ sở.
- California Fitness đã đóng nhiều cơ sở ở Hà Nội năm 2026 (markettimes.vn); cơ sở Vincom chưa xác nhận.
"""
from django.core.management.base import BaseCommand
from django.db import transaction

from dss.models import Gym, GymScore

from .seed_demo import seed_contextual_records, upsert_criteria

GYMS = [
    # name, address, [price, distance*, equipment*, hours, rating, temperature*, cleanliness*]
    # (* = ước lượng; cleanliness dùng thang 1..4 như seed_demo)
    ("HPC Gym Studio", "299 P. Trung Kính, Yên Hòa, Cầu Giấy, Hà Nội", [450, 2.4, 8, 15.5, 5.0, 23, 3]),
    ("MVP Fitness The West", "265 Đ. Cầu Giấy, Dịch Vọng, Cầu Giấy, Hà Nội", [500, 1.5, 9, 16, 4.9, 22, 4]),
    ("MVP Fitness Mandarin", "3-4 Đ. Hoàng Minh Giám, Trung Hòa, Cầu Giấy, Hà Nội", [500, 3.9, 9, 16, 4.9, 23, 3]),
    ("California Fitness & Yoga Vincom Trần Duy Hưng", "Tầng 3, 119 Đ. Trần Duy Hưng, Cầu Giấy, Hà Nội",
     [500, 3.7, 8, 16, 4.5, 24, 3]),
    ("Home Fitness & Yoga", "Yên Hòa Parkview, 3 P. Vũ Phạm Hàm, Cầu Giấy, Hà Nội", [300, 2.9, 7, 15.5, 4.6, 22, 3]),
    ("ClubOne Pool Fitness & Yoga", "StarCity, 23 Đ. Lê Văn Lương, Nhân Chính, Hà Nội", [500, 4.7, 8, 16, 4.9, 24, 4]),
    ("AKC Fitness Cầu Giấy", "37 Đ. Nguyễn Văn Huyên, Quan Hoa, Cầu Giấy, Hà Nội", [300, 1.8, 3, 16, 4.8, 25, 2]),
    ("MD Fitness Nguyễn Chánh", "CT1 Vimeco, Tầng 2 P. Nguyễn Chánh, Trung Hòa, Cầu Giấy, Hà Nội",
     [300, 3.3, 7, 15.5, 4.4, 24, 3]),
    ("Gym Health Trương Công Giai", "66 P. Trương Công Giai, Dịch Vọng, Cầu Giấy, Hà Nội", [300, 0.9, 5, 13, 4.8, 23, 3]),
    ("Toàn Thắng Gym", "6A P. Trần Quốc Hoàn, Dịch Vọng Hậu, Cầu Giấy, Hà Nội", [300, 0.6, 5, 14.5, 4.9, 24, 3]),
]

# Tọa độ ước lượng theo địa chỉ; cần kiểm tra trên bản đồ trước khi dùng thực tế.
GYM_COORDINATES = {
    "HPC Gym Studio": (21.0132, 105.7986),
    "MVP Fitness The West": (21.0350, 105.7956),
    "MVP Fitness Mandarin": (21.0083, 105.8013),
    "California Fitness & Yoga Vincom Trần Duy Hưng": (21.0089, 105.7986),
    "Home Fitness & Yoga": (21.0098, 105.7996),
    "ClubOne Pool Fitness & Yoga": (21.0058, 105.8011),
    "AKC Fitness Cầu Giấy": (21.0445, 105.7904),
    "MD Fitness Nguyễn Chánh": (21.0000, 105.8020),
    "Gym Health Trương Công Giai": (21.0365, 105.7875),
    "Toàn Thắng Gym": (21.0451, 105.7900),
}


class Command(BaseCommand):
    help = "Nạp 10 phòng gym Cầu Giấy; gói tập và PT chỉ là dữ liệu tham khảo"

    @transaction.atomic
    def handle(self, *args, **opts):
        # Nhiệt độ và vệ sinh là giá trị ước lượng minh họa, không phải dữ liệu đã xác minh.
        crits = upsert_criteria()[:7]
        gyms = []
        for name, address, values in GYMS:
            latitude, longitude = GYM_COORDINATES[name]
            gym, _ = Gym.objects.update_or_create(
                name=name,
                defaults={
                    "address": address,
                    "latitude": latitude,
                    "longitude": longitude,
                },
            )
            gyms.append(gym)
            for c, v in zip(crits, values):
                GymScore.objects.update_or_create(gym=gym, criterion=c, defaults={"value": v})
        package_data = {}
        trainer_data = {}
        for name, _, values in GYMS:
            monthly_price = values[0]
            package_data[name] = [
                (f"tham khảo {months} tháng", months, round(monthly_price * months * discount))
                for months, discount in ((1, 1), (3, 0.94), (6, 0.88), (12, 0.8))
            ]
            trainer_data[name] = [("PT tham khảo 1", 3, 4.5, 250)]
        seed_contextual_records(gyms, package_data, trainer_data)
        self.stdout.write(self.style.SUCCESS(
            f"Đã nạp {len(GYMS)} phòng gym Cầu Giấy. Khoảng cách, thiết bị, gói tập và PT là dữ liệu tham khảo."
        ))
