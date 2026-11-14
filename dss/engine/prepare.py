"""Chuẩn hóa miền trị của thuộc tính (Chương 3, mục 3.3B).

- Thuộc tính lợi ích: giữ nguyên.
- Thuộc tính giá: x' = 1/x, sau đó coi như thuộc tính lợi ích.
- Thuộc tính không đơn điệu: r = exp(-z²/2), z = (x - x0) / σ,
  σ = sqrt(Σ(x - x0)² / (m - 1)), đúng công thức trên slide.
  Lưu ý: ví dụ trên slide ({3,4,5,6,7}, x0 = 4, σ = 1,581) lại khớp với độ lệch
  chuẩn quanh trung bình (5), không khớp công thức (ra 1,936). Code theo công thức.
- Thuộc tính ngôn ngữ: được lưu sẵn dạng điểm số 1..k (lợi ích) nên không cần xử lý ở đây.

Chuẩn hóa tuyến tính: r = x / max(x). Chuẩn hóa vectơ: r = x / sqrt(Σx²).
"""
from math import exp, sqrt

from .matrix import BENEFIT, COST, TARGET, Matrix

LINEAR = "linear"
VECTOR = "vector"
NORMALIZATIONS = (LINEAR, VECTOR)


def target_scores(col: list[float], x0: float) -> list[float]:
    m = len(col)
    if m < 2:
        return [1.0] * m
    sigma = sqrt(sum((x - x0) ** 2 for x in col) / (m - 1))
    if sigma == 0:  # mọi giá trị đều đúng bằng x0
        return [1.0] * m
    return [exp(-(((x - x0) / sigma) ** 2) / 2) for x in col]


def _columns(values):
    return [list(c) for c in zip(*values)]


def _rows(cols):
    return [list(r) for r in zip(*cols)]


def orient_for_topsis(mx: Matrix) -> tuple[list[list[float]], list[bool]]:
    """TOPSIS xử lý cột giá bằng cách lấy min làm A*, nên chỉ đổi cột không đơn điệu."""
    cols, benefit = [], []
    for col, d, x0 in zip(_columns(mx.values), mx.directions, mx.targets):
        if d == TARGET:
            cols.append(target_scores(col, x0))
            benefit.append(True)
        else:
            cols.append(col)
            benefit.append(d == BENEFIT)
    return _rows(cols), benefit


def orient_all_benefit(mx: Matrix) -> list[list[float]]:
    """Đưa mọi cột về dạng lợi ích theo cách trên slide: giá → 1/x, không đơn điệu → exp(-z²/2)."""
    cols = []
    for col, d, x0 in zip(_columns(mx.values), mx.directions, mx.targets):
        if d == COST:
            cols.append([1 / x for x in col])
        elif d == TARGET:
            cols.append(target_scores(col, x0))
        else:
            cols.append(col)
    return _rows(cols)


def normalize(values: list[list[float]], how: str = LINEAR) -> list[list[float]]:
    if how not in NORMALIZATIONS:
        raise ValueError(f"cách chuẩn hóa không hợp lệ: {how}")
    out = []
    for col in _columns(values):
        denom = max(col) if how == LINEAR else sqrt(sum(x * x for x in col))
        out.append([x / denom if denom else 0.0 for x in col])
    return _rows(out)
