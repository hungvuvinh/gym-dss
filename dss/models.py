from django.conf import settings
from django.db import models
from django.db.models import Q


class Gym(models.Model):
    """Một phòng gym = một phương án (một dòng của ma trận quyết định)."""

    name = models.CharField(max_length=120, unique=True)
    address = models.CharField(max_length=255, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "gym"
        ordering = ["id"]

    def __str__(self):
        return self.name


class Criterion(models.Model):
    """Một tiêu chí = một cột của ma trận quyết định."""

    class Direction(models.TextChoices):
        BENEFIT = "benefit", "Càng lớn càng tốt"
        COST = "cost", "Càng nhỏ càng tốt"

    code = models.SlugField(max_length=32, unique=True)
    name = models.CharField(max_length=100)
    unit = models.CharField(max_length=32)
    direction = models.CharField(max_length=8, choices=Direction.choices)
    position = models.PositiveSmallIntegerField(default=0)

    class Meta:
        db_table = "criterion"
        ordering = ["position", "id"]
        constraints = [
            models.CheckConstraint(
                condition=Q(direction__in=["benefit", "cost"]),
                name="criterion_direction_valid",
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


class DecisionRun(models.Model):
    """Một lần người dùng bấm "xếp hạng"."""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL
    )
    method = models.CharField(max_length=16, default="topsis")
    weights = models.JSONField()
    # Bản chép ma trận thô tại lúc chạy. Giá phòng đổi sau đó không làm sai kết quả cũ.
    input_snapshot = models.JSONField()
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
    s_plus = models.FloatField()
    s_minus = models.FloatField()
    closeness = models.FloatField()
    rank = models.PositiveSmallIntegerField()

    class Meta:
        db_table = "decision_result"
        ordering = ["rank", "id"]
        constraints = [
            models.UniqueConstraint(fields=["run", "gym"], name="decision_result_unique_gym"),
        ]
