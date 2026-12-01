"""Nạp tiêu chí và 4 phòng gym mẫu (dữ liệu giả lập, giống ví dụ trong tài liệu thiết kế).

    python manage.py seed_demo
Chạy lại nhiều lần an toàn: cập nhật thay vì tạo trùng.

Bảy tiêu chí đầu phủ đủ bốn loại thuộc tính ở Chương 3:
- lợi ích: equipment, hours, rating
- giá: price, distance
- không đơn điệu: temperature (lý tưởng 22 °C, nóng hay lạnh hơn đều kém)
- ngôn ngữ: cleanliness (kém < trung bình < tốt < rất tốt, lưu là 1..4)
Hai tiêu chí huấn luyện viên được tổng hợp động từ dữ liệu PT.
"""
from django.core.management.base import BaseCommand
from django.db import transaction

from dss.models import Criterion, Gym, GymScore, Package, Trainer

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
    ("trainer_quality", "Chất lượng huấn luyện viên", "sao", "benefit", None, []),
    ("trainer_fee", "Phí thuê huấn luyện viên", "nghìn đ/buổi", "cost", None, []),
]

GYMS = [
    # price, distance, equipment, hours, rating, temperature, cleanliness
    ("FitZone Cầu Giấy", "Cầu Giấy, Hà Nội", [450, 1.2, 7, 16, 4.2, 24, 3]),
    ("Iron House", "Đống Đa, Hà Nội", [300, 3.5, 6, 14, 3.9, 27, 2]),
    ("Lotus Fitness", "Ba Đình, Hà Nội", [800, 0.8, 9, 18, 4.7, 21, 4]),
    ("City Gym 24h", "Thanh Xuân, Hà Nội", [600, 2.0, 8, 24, 4.4, 22, 3]),
]

# Tọa độ minh họa theo khu vực; thay bằng tọa độ cơ sở đã xác minh khi dùng thật.
GYM_COORDINATES = {
    "FitZone Cầu Giấy": (21.0367, 105.7909),
    "Iron House": (21.0190, 105.8290),
    "Lotus Fitness": (21.0330, 105.8230),
    "City Gym 24h": (21.0010, 105.8170),
}

DEMO_PACKAGES = {
    "FitZone Cầu Giấy": [("1 tháng", 1, 520), ("3 tháng", 3, 1350), ("6 tháng", 6, 2400), ("12 tháng", 12, 4200)],
    "Iron House": [("1 tháng", 1, 380), ("3 tháng", 3, 990), ("6 tháng", 6, 1800), ("12 tháng", 12, 3300)],
    "Lotus Fitness": [("1 tháng", 1, 850), ("3 tháng", 3, 2250), ("6 tháng", 6, 4200), ("12 tháng", 12, 7800)],
    "City Gym 24h": [("1 tháng", 1, 680), ("3 tháng", 3, 1770), ("6 tháng", 6, 3300), ("12 tháng", 12, 6000)],
}

DEMO_TRAINERS = {
    "FitZone Cầu Giấy": [("PT mẫu 1", 5, 4.7, 250), ("PT mẫu 2", 3, 4.4, 200)],
    "Iron House": [("PT mẫu 1", 6, 4.6, 220), ("PT mẫu 2", 2, 4.1, 170)],
    "Lotus Fitness": [("PT mẫu 1", 8, 4.9, 350), ("PT mẫu 2", 4, 4.6, 280)],
    "City Gym 24h": [("PT mẫu 1", 7, 4.8, 300), ("PT mẫu 2", 3, 4.5, 230)],
}


def upsert_criteria() -> list[Criterion]:
    """Ghi các tiêu chí theo đúng thứ tự CRITERIA, dùng chung cho các seed command."""
    crits = []
    for pos, (code, name, unit, direction, target, scale) in enumerate(CRITERIA):
        c, _ = Criterion.objects.update_or_create(
            code=code,
            defaults={"name": name, "unit": unit, "direction": direction, "position": pos,
                      "target_value": target, "scale": scale},
        )
        crits.append(c)
    return crits


def seed_contextual_records(gyms, package_data, trainer_data) -> None:
    by_name = {gym.name: gym for gym in gyms}
    for gym_name, records in package_data.items():
        gym = by_name[gym_name]
        for label, months, price in records:
            Package.objects.update_or_create(
                gym=gym, name=f"Gói {label}",
                defaults={"duration_months": months, "price": price, "benefits": []},
            )
    for gym_name, records in trainer_data.items():
        gym = by_name[gym_name]
        for name, experience, rating, hourly_rate in records:
            Trainer.objects.update_or_create(
                gym=gym, name=name,
                defaults={"years_experience": experience, "rating": rating, "hourly_rate": hourly_rate},
            )


class Command(BaseCommand):
    help = "Nạp 9 tiêu chí, gói tập, huấn luyện viên và 4 phòng gym mẫu"

    @transaction.atomic
    def handle(self, *args, **opts):
        crits = upsert_criteria()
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
        seed_contextual_records(gyms, DEMO_PACKAGES, DEMO_TRAINERS)
        self.stdout.write(self.style.SUCCESS(
            f"Đã nạp {len(crits)} tiêu chí, {len(GYMS)} phòng gym, gói tập và huấn luyện viên mẫu."
        ))
