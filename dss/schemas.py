from datetime import datetime
from typing import Annotated

from ninja import Schema
from pydantic import Field, model_validator

# Giá trị một ô: > 0, hữu hạn, vừa với numeric(12, 4).
ScoreValue = Annotated[float, Field(gt=0, lt=1e8, allow_inf_nan=False)]
Weight = Annotated[float, Field(gt=0, le=1, allow_inf_nan=False)]


class CriterionOut(Schema):
    id: int
    code: str
    name: str
    unit: str
    direction: str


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


class DecisionIn(Schema):
    gym_ids: list[int] = Field(min_length=2, max_length=200)
    weights: dict[str, Weight] = Field(min_length=1)

    @model_validator(mode="after")
    def check(self):
        if len(set(self.gym_ids)) != len(self.gym_ids):
            raise ValueError("gym_ids không được trùng nhau")
        if abs(sum(self.weights.values()) - 1) > 1e-6:
            raise ValueError("tổng trọng số phải bằng 1")
        return self


class GymRef(Schema):
    id: int | None
    name: str


class RankRow(Schema):
    rank: int
    gym: GymRef
    s_plus: float
    s_minus: float
    closeness: float


class ElectreOut(Schema):
    """Kiểm tra chéo bằng ELECTRE. kernel xếp theo thứ hạng TOPSIS."""

    c_threshold: float
    d_threshold: float
    kernel: list[str]
    note: str | None


class DecisionOut(Schema):
    id: int
    method: str
    created_at: datetime
    weights: dict[str, float]
    ranking: list[RankRow]
    electre: ElectreOut


class StepsOut(Schema):
    """Ma trận từng bước, để giải thích vì sao ra thứ hạng này."""

    gyms: list[str]
    codes: list[str]
    benefit: list[bool]
    raw: list[list[float]]
    normalized: list[list[float]]
    weighted: list[list[float]]
    best: list[float]
    worst: list[float]


class DecisionDetailOut(DecisionOut):
    steps: StepsOut


class DecisionListItem(Schema):
    id: int
    created_at: datetime
    winner: str
    n_gyms: int


class ErrorOut(Schema):
    detail: str
