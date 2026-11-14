"""Nạp 7 tiêu chí và 4 phòng gym mẫu (dữ liệu giả lập, giống ví dụ trong tài liệu thiết kế).

    python manage.py seed_demo
Chạy lại nhiều lần an toàn: cập nhật thay vì tạo trùng.

Bảy tiêu chí phủ đủ bốn loại thuộc tính ở Chương 3:
- lợi ích: equipment, hours, rating
- giá: price, distance
- không đơn điệu: temperature (lý tưởng 22 °C, nóng hay lạnh hơn đều kém)
- ngôn ngữ: cleanliness (kém < trung bình < tốt < rất tốt, lưu là 1..4)
"""
from django.core.management.base import BaseCommand
from django.db import transaction

from dss.models import Criterion, Gym, GymScore

CLEAN_SCALE = ["kém", "trung bình", "tốt", "rất tốt"]

CRITERIA = [
    # code, name, unit, direction, target_value, scale
    ("price", "Giá", "nghìn đ/tháng", "cost", None, []),
    ("distance", "Khoảng cách", "km", "cost", None, []),
    ("equipment", "Thiết bị", "điểm 1-10", "benefit", None, []),
    ("hours", "Giờ mở cửa", "giờ/ngày", "benefit", None, []),
    ("rating", "Đánh giá", "sao 1-5", "benefit", None, []),
    ("temperature", "Nhiệt độ phòng tập", "°C", "target", 22, []),
    ("cleanliness", "Vệ sinh", "thang chữ", "benefit", None, CLEAN_SCALE),
]

GYMS = [
    # price, distance, equipment, hours, rating, temperature, cleanliness
    ("FitZone Cầu Giấy", "Cầu Giấy, Hà Nội", [450, 1.2, 7, 16, 4.2, 24, 3]),
    ("Iron House", "Đống Đa, Hà Nội", [300, 3.5, 6, 14, 3.9, 27, 2]),
    ("Lotus Fitness", "Ba Đình, Hà Nội", [800, 0.8, 9, 18, 4.7, 21, 4]),
    ("City Gym 24h", "Thanh Xuân, Hà Nội", [600, 2.0, 8, 24, 4.4, 22, 3]),
]


def upsert_criteria() -> list[Criterion]:
    """Ghi 7 tiêu chí (theo đúng thứ tự CRITERIA). Dùng chung cho seed_demo và seed_real."""
    crits = []
    for pos, (code, name, unit, direction, target, scale) in enumerate(CRITERIA):
        c, _ = Criterion.objects.update_or_create(
            code=code,
            defaults={"name": name, "unit": unit, "direction": direction, "position": pos,
                      "target_value": target, "scale": scale},
        )
        crits.append(c)
    return crits


class Command(BaseCommand):
    help = "Nạp dữ liệu mẫu: 7 tiêu chí, 4 phòng gym"

    @transaction.atomic
    def handle(self, *args, **opts):
        crits = upsert_criteria()
        for name, address, values in GYMS:
            gym, _ = Gym.objects.update_or_create(name=name, defaults={"address": address})
            for c, v in zip(crits, values):
                GymScore.objects.update_or_create(gym=gym, criterion=c, defaults={"value": v})
        self.stdout.write(self.style.SUCCESS(f"Đã nạp {len(crits)} tiêu chí, {len(GYMS)} phòng gym."))
