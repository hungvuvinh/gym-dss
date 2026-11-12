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
- California Fitness đã đóng nhiều cơ sở ở Hà Nội năm 2026 (markettimes.vn); cơ sở Vincom chưa xác nhận.
"""
from django.core.management.base import BaseCommand
from django.db import transaction

from dss.models import Criterion, Gym, GymScore

from .seed_demo import CRITERIA

GYMS = [
    # name, address, [price, distance*, equipment*, hours, rating]   (* = ước lượng)
    ("HPC Gym Studio", "299 P. Trung Kính, Yên Hòa, Cầu Giấy, Hà Nội", [450, 2.4, 8, 15.5, 5.0]),
    ("MVP Fitness The West", "265 Đ. Cầu Giấy, Dịch Vọng, Cầu Giấy, Hà Nội", [500, 1.5, 9, 16, 4.9]),
    ("MVP Fitness Mandarin", "3-4 Đ. Hoàng Minh Giám, Trung Hòa, Cầu Giấy, Hà Nội", [500, 3.9, 9, 16, 4.9]),
    ("California Fitness & Yoga Vincom Trần Duy Hưng", "Tầng 3, 119 Đ. Trần Duy Hưng, Cầu Giấy, Hà Nội",
     [500, 3.7, 8, 16, 4.5]),
    ("Home Fitness & Yoga", "Yên Hòa Parkview, 3 P. Vũ Phạm Hàm, Cầu Giấy, Hà Nội", [300, 2.9, 7, 15.5, 4.6]),
    ("ClubOne Pool Fitness & Yoga", "StarCity, 23 Đ. Lê Văn Lương, Nhân Chính, Hà Nội", [500, 4.7, 8, 16, 4.9]),
    ("AKC Fitness Cầu Giấy", "37 Đ. Nguyễn Văn Huyên, Quan Hoa, Cầu Giấy, Hà Nội", [300, 1.8, 3, 16, 4.8]),
    ("MD Fitness Nguyễn Chánh", "CT1 Vimeco, Tầng 2 P. Nguyễn Chánh, Trung Hòa, Cầu Giấy, Hà Nội",
     [300, 3.3, 7, 15.5, 4.4]),
    ("Gym Health Trương Công Giai", "66 P. Trương Công Giai, Dịch Vọng, Cầu Giấy, Hà Nội", [300, 0.9, 5, 13, 4.8]),
    ("Toàn Thắng Gym", "6A P. Trần Quốc Hoàn, Dịch Vọng Hậu, Cầu Giấy, Hà Nội", [300, 0.6, 5, 14.5, 4.9]),
]


class Command(BaseCommand):
    help = "Nạp 10 phòng gym thật ở Cầu Giấy (khoảng cách và thiết bị là ước lượng)"

    @transaction.atomic
    def handle(self, *args, **opts):
        crits = []
        for pos, (code, name, unit, direction) in enumerate(CRITERIA):
            c, _ = Criterion.objects.update_or_create(
                code=code,
                defaults={"name": name, "unit": unit, "direction": direction, "position": pos},
            )
            crits.append(c)
        for name, address, values in GYMS:
            gym, _ = Gym.objects.update_or_create(name=name, defaults={"address": address})
            for c, v in zip(crits, values):
                GymScore.objects.update_or_create(gym=gym, criterion=c, defaults={"value": v})
        self.stdout.write(self.style.SUCCESS(
            f"Đã nạp {len(GYMS)} phòng gym Cầu Giấy. Khoảng cách và thiết bị là ước lượng."
        ))
