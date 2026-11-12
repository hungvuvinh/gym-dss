"""Nạp 5 tiêu chí và 4 phòng gym mẫu (dữ liệu giả lập, giống ví dụ trong tài liệu thiết kế).

    python manage.py seed_demo
Chạy lại nhiều lần an toàn: cập nhật thay vì tạo trùng.
"""
from django.core.management.base import BaseCommand
from django.db import transaction

from dss.models import Criterion, Gym, GymScore

CRITERIA = [
    # code, name, unit, direction
    ("price", "Giá", "nghìn đ/tháng", "cost"),
    ("distance", "Khoảng cách", "km", "cost"),
    ("equipment", "Thiết bị", "điểm 1-10", "benefit"),
    ("hours", "Giờ mở cửa", "giờ/ngày", "benefit"),
    ("rating", "Đánh giá", "sao 1-5", "benefit"),
]

GYMS = [
    ("FitZone Cầu Giấy", "Cầu Giấy, Hà Nội", [450, 1.2, 7, 16, 4.2]),
    ("Iron House", "Đống Đa, Hà Nội", [300, 3.5, 6, 14, 3.9]),
    ("Lotus Fitness", "Ba Đình, Hà Nội", [800, 0.8, 9, 18, 4.7]),
    ("City Gym 24h", "Thanh Xuân, Hà Nội", [600, 2.0, 8, 24, 4.4]),
]


class Command(BaseCommand):
    help = "Nạp dữ liệu mẫu: 5 tiêu chí, 4 phòng gym"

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
        self.stdout.write(self.style.SUCCESS(f"Đã nạp {len(crits)} tiêu chí, {len(GYMS)} phòng gym."))
