from datetime import datetime
from typing import Annotated, Any, Literal

from ninja import Schema
from pydantic import Field, model_validator

# Giá trị một ô: > 0, hữu hạn, vừa với numeric(12, 4).
ScoreValue = Annotated[float, Field(gt=0, lt=1e8, allow_inf_nan=False)]
Weight = Annotated[float, Field(gt=0, le=1, allow_inf_nan=False)]
Threshold = Annotated[float, Field(ge=0, lt=1e8, allow_inf_nan=False)]

MethodName = Literal["topsis", "saw", "electre", "promethee", "maximax", "maximin"]


class CriterionOut(Schema):
    id: int
    code: str
    name: str
    unit: str
    direction: str
    target_value: float | None
    scale: list[str]


class MethodOut(Schema):
    code: str
    label: str
    description: str
    uses_weights: bool


class GymIn(Schema):
    name: str = Field(min_length=1, max_length=120)
    address: str = Field(default="", max_length=255)
    scores: dict[str, ScoreValue] = {}


class ScoresIn(Schema):
    scores: dict[str, ScoreValue] = Field(min_length=1)


class GymOut(Schema):
    id: int
    name: str
    address: str
    scores: dict[str, float]


class ScreeningIn(Schema):
    """Lọc trước khi xếp hạng. Ngưỡng: lợi ích x ≥ t, giá x ≤ t, không đơn điệu |x − x0| ≤ t."""

    thresholds: dict[str, Threshold] = {}
    mode: Literal["conjunctive", "disjunctive", "sequential"] = "conjunctive"
    order: list[str] | None = None
    remove_dominated: bool = False

    @model_validator(mode="after")
    def check(self):
        if self.order is not None:
            if set(self.order) != set(self.thresholds) or len(self.order) != len(self.thresholds):
                raise ValueError("order phải liệt kê đúng một lần mỗi tiêu chí có ngưỡng")
        return self


class DecisionIn(Schema):
    gym_ids: list[int] = Field(min_length=2, max_length=200)
    weights: dict[str, Weight] = Field(min_length=1)
    method: MethodName = "topsis"
    normalization: Literal["linear", "vector"] = "linear"  # cho Tích hợp, Maximax, Maximin
    electre_c: float | None = Field(default=None, ge=0, le=1)  # None = trung bình các Cpq
    electre_d: float | None = Field(default=None, ge=0, le=1)  # None = trung bình các Dpq
    screening: ScreeningIn | None = None

    @model_validator(mode="after")
    def check(self):
        if len(set(self.gym_ids)) != len(self.gym_ids):
            raise ValueError("gym_ids không được trùng nhau")
        if abs(sum(self.weights.values()) - 1) > 1e-6:
            raise ValueError("tổng trọng số phải bằng 1")
        return self

    def params(self) -> dict:
        p = {"normalization": self.normalization}
        if self.electre_c is not None:
            p["electre_c"] = self.electre_c
        if self.electre_d is not None:
            p["electre_d"] = self.electre_d
        return p

    def screening_dict(self) -> dict | None:
        return self.screening.model_dump() if self.screening else None


class GymRef(Schema):
    id: int | None
    name: str


class RankRow(Schema):
    rank: int
    gym: GymRef
    score: float | None
    s_plus: float | None = None
    s_minus: float | None = None
    closeness: float | None = None  # = score khi phương pháp là TOPSIS (giữ cho client cũ)
    details: dict[str, Any] = {}


class RemovedGym(Schema):
    gym_id: int | None
    name: str
    reason: str


class ScreeningStep(Schema):
    step: str
    removed: list[RemovedGym]
    note: str | None = None


class ElectreOut(Schema):
    """Kiểm tra chéo bằng ELECTRE cho lần chạy TOPSIS. kernel xếp theo thứ hạng TOPSIS."""

    c_threshold: float
    d_threshold: float
    kernel: list[str]
    note: str | None


class DecisionOut(Schema):
    id: int
    method: str
    created_at: datetime
    weights: dict[str, float]
    params: dict[str, Any]
    screening_log: list[ScreeningStep]
    ranking: list[RankRow]
    electre: ElectreOut | None = None  # chỉ có khi method = topsis


class DecisionDetailOut(DecisionOut):
    steps: dict[str, Any]


class DecisionListItem(Schema):
    id: int
    method: str
    created_at: datetime
    winner: str
    n_gyms: int


class CompareRow(Schema):
    gym: GymRef
    rank: int
    score: float | None


class CompareMethod(Schema):
    method: str
    label: str
    winners: list[str]
    ranking: list[CompareRow]


class CompareOut(Schema):
    methods: list[CompareMethod]
    screening_log: list[ScreeningStep]


class Flip(Schema):
    weight: float
    winners: list[str]


class CriterionStability(Schema):
    code: str
    weight: float
    stable_from: float
    stable_to: float
    below: Flip | None
    above: Flip | None


class SensitivityOut(Schema):
    winners: list[str]
    step: float
    criteria: list[CriterionStability]


# ---------- trọng số ----------

class RankWeightsIn(Schema):
    order: list[str] = Field(min_length=1)  # quan trọng nhất trước


class PairwiseWeightsIn(Schema):
    codes: list[str] = Field(min_length=2)
    # prefer[i][j] = True nếu codes[i] quan trọng hơn codes[j]
    prefer: list[list[bool]]


class AhpWeightsIn(Schema):
    codes: list[str] = Field(min_length=2, max_length=10)
    matrix: list[list[Annotated[float, Field(gt=0, le=9)]]]


class WeightsOut(Schema):
    weights: dict[str, float]
    lambda_max: float | None = None
    ci: float | None = None
    cr: float | None = None
    consistent: bool | None = None


class ErrorOut(Schema):
    detail: str
