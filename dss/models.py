from django.conf import settings
from django.db import models
from django.db.models import Q


class Gym(models.Model):
    """Một phòng gym = một phương án (một dòng của ma trận quyết định)."""

    name = models.CharField(max_length=120, unique=True)
    address = models.CharField(max_length=255, blank=True)
    latitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    longitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "gym"
        ordering = ["id"]
        constraints = [
            models.CheckConstraint(
                condition=(
                    Q(latitude__isnull=True, longitude__isnull=True)
                    | Q(latitude__isnull=False, longitude__isnull=False)
                ),
                name="gym_coordinates_pair",
            ),
            models.CheckConstraint(
                condition=Q(latitude__isnull=True) | Q(latitude__gte=-90, latitude__lte=90),
                name="gym_latitude_valid",
            ),
            models.CheckConstraint(
                condition=Q(longitude__isnull=True) | Q(longitude__gte=-180, longitude__lte=180),
                name="gym_longitude_valid",
            ),
        ]

    def __str__(self):
        return self.name


class Criterion(models.Model):
    """Một tiêu chí = một cột của ma trận quyết định."""

    class Direction(models.TextChoices):
        BENEFIT = "benefit", "Càng lớn càng tốt"
        COST = "cost", "Càng nhỏ càng tốt"
        TARGET = "target", "Càng gần giá trị lý tưởng càng tốt"

    code = models.SlugField(max_length=32, unique=True)
    name = models.CharField(max_length=100)
    unit = models.CharField(max_length=32)
    direction = models.CharField(max_length=8, choices=Direction.choices)
    # x0 của thuộc tính không đơn điệu (direction = target), ví dụ nhiệt độ lý tưởng 22 °C.
    target_value = models.DecimalField(max_digits=12, decimal_places=4, null=True, blank=True)
    # Thuộc tính ngôn ngữ: danh sách nhãn từ tệ đến tốt, ví dụ ["kém", "trung bình", "tốt"].
    # Điểm lưu trong gym_score là vị trí 1..k của nhãn. Rỗng = thuộc tính số.
    scale = models.JSONField(default=list, blank=True)
    position = models.PositiveSmallIntegerField(default=0)

    class Meta:
        db_table = "criterion"
        ordering = ["position", "id"]
        constraints = [
            models.CheckConstraint(
                condition=Q(direction__in=["benefit", "cost", "target"]),
                name="criterion_direction_valid",
            ),
            models.CheckConstraint(
                condition=~Q(direction="target") | Q(target_value__isnull=False),
                name="criterion_target_needs_value",
            ),
        ]

    def __str__(self):
        return self.code


class GymScore(models.Model):
    """Một ô của ma trận: giá trị của một phòng theo một tiêu chí."""

    gym = models.ForeignKey(Gym, on_delete=models.CASCADE, related_name="scores")
    criterion = models.ForeignKey(Criterion, on_delete=models.PROTECT, related_name="scores")
    value = models.DecimalField(max_digits=12, decimal_places=4)

    class Meta:
        db_table = "gym_score"
        constraints = [
            models.UniqueConstraint(fields=["gym", "criterion"], name="gym_score_unique_cell"),
            # value > 0: một cột toàn số 0 làm mẫu số ở bước chuẩn hóa bằng 0.
            models.CheckConstraint(condition=Q(value__gt=0), name="gym_score_value_positive"),
        ]

    def __str__(self):
        return f"{self.gym_id}/{self.criterion_id}={self.value}"


class Trainer(models.Model):
    """Người hướng dẫn / huấn luyện viên cá nhân (PT) của phòng gym."""

    gym = models.ForeignKey(Gym, on_delete=models.CASCADE, related_name="trainers")
    name = models.CharField(max_length=100)
    years_experience = models.DecimalField(max_digits=4, decimal_places=1)
    rating = models.DecimalField(max_digits=3, decimal_places=2)
    specialty = models.CharField(max_length=150, blank=True)
    hourly_rate = models.DecimalField(max_digits=10, decimal_places=2)

    class Meta:
        db_table = "trainer"
        ordering = ["-rating", "id"]
        constraints = [
            models.CheckConstraint(
                condition=Q(years_experience__gte=0),
                name="trainer_experience_non_negative",
            ),
            models.CheckConstraint(
                condition=Q(rating__gte=1.0) & Q(rating__lte=5.0),
                name="trainer_rating_valid",
            ),
            models.CheckConstraint(
                condition=Q(hourly_rate__gt=0),
                name="trainer_hourly_rate_positive",
            ),
        ]


class Package(models.Model):
    """Gói tập / thẻ thành viên của phòng gym."""

    gym = models.ForeignKey(Gym, on_delete=models.CASCADE, related_name="packages")
    name = models.CharField(max_length=100)
    duration_months = models.PositiveSmallIntegerField()
    price = models.DecimalField(max_digits=12, decimal_places=2)
    benefits = models.JSONField(default=list, blank=True)

    class Meta:
        db_table = "package"
        ordering = ["duration_months", "price"]
        constraints = [
            models.CheckConstraint(
                condition=Q(duration_months__gt=0),
                name="package_duration_positive",
            ),
            models.CheckConstraint(
                condition=Q(price__gt=0),
                name="package_price_positive",
            ),
        ]

    @property
    def monthly_price(self) -> float:
        return float(self.price) / self.duration_months


class DecisionRun(models.Model):
    """Một lần người dùng bấm "xếp hạng"."""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL
    )
    method = models.CharField(max_length=16, default="topsis")
    weights = models.JSONField()
    # Tham số phương pháp (normalization, ngưỡng ELECTRE) và cấu hình lọc.
    params = models.JSONField(default=dict, blank=True)
    # Bản chép ma trận thô tại lúc chạy (mọi phòng ứng viên, trước khi lọc).
    # Giá phòng đổi sau đó không làm sai kết quả cũ.
    input_snapshot = models.JSONField()
    # Nhật ký lọc: phòng nào bị loại ở bước nào, vì sao.
    screening_log = models.JSONField(default=list, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "decision_run"
        ordering = ["-id"]


class DecisionResult(models.Model):
    """Kết quả của một phòng trong một lần chạy."""

    run = models.ForeignKey(DecisionRun, on_delete=models.CASCADE, related_name="results")
    # Xóa phòng gym không xóa lịch sử: gym thành NULL, tên vẫn còn trong gym_name.
    gym = models.ForeignKey(Gym, null=True, on_delete=models.SET_NULL)
    gym_name = models.CharField(max_length=120)
    # Điểm của phương pháp: C* (TOPSIS), d (Tích hợp), φ (PROMETHEE), 1/0 trong lõi (ELECTRE)...
    # NULL khi lọc xong chỉ còn một phòng.
    score = models.FloatField(null=True)
    s_plus = models.FloatField(null=True)   # chỉ TOPSIS
    s_minus = models.FloatField(null=True)  # chỉ TOPSIS
    details = models.JSONField(default=dict, blank=True)
    rank = models.PositiveSmallIntegerField()

    class Meta:
        db_table = "decision_result"
        ordering = ["rank", "id"]
        constraints = [
            models.UniqueConstraint(fields=["run", "gym"], name="decision_result_unique_gym"),
        ]
