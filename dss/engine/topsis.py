"""TOPSIS: hàm thuần, không đọc database, không biết gì về HTTP.

Năm bước theo tài liệu môn Hệ trợ giúp quyết định (Trần Đình Khang):
1. Chuẩn hóa      r_ij = x_ij / sqrt(tổng bình phương cột j)
2. Nhân trọng số  v_ij = w_j * r_ij
3. Lý tưởng       A* = giá trị tốt nhất mỗi cột, A- = giá trị xấu nhất mỗi cột
4. Khoảng cách    S* tới A*, S- tới A-
5. Độ gần         C* = S- / (S* + S-)

Khác tài liệu ở một điểm: mỗi cột có hướng. Cột "benefit" tốt nhất là max,
cột "cost" (giá, khoảng cách) tốt nhất là min.
"""
from dataclasses import dataclass
from math import isfinite, sqrt


@dataclass(frozen=True)
class TopsisResult:
    normalized: list[list[float]]
    weighted: list[list[float]]
    best: list[float]
    worst: list[float]
    s_plus: list[float]
    s_minus: list[float]
    closeness: list[float]


def check_matrix(values: list[list[float]], weights: list[float], benefit: list[bool]) -> None:
    """Kiểm tra đầu vào chung cho mọi phương pháp xếp hạng trong engine."""
    if len(values) < 2:
        raise ValueError("cần ít nhất 2 phương án")
    n = len(weights)
    if n == 0 or len(benefit) != n:
        raise ValueError("weights và benefit phải cùng độ dài, khác 0")
    for row in values:
        if len(row) != n:
            raise ValueError("mỗi dòng phải có đủ giá trị cho mọi tiêu chí")
        if any(not isfinite(x) or x <= 0 for x in row):
            raise ValueError("mọi giá trị phải là số hữu hạn lớn hơn 0")


def topsis(
    values: list[list[float]],
    weights: list[float],
    benefit: list[bool],
) -> TopsisResult:
    """values: m dòng (phương án) x n cột (tiêu chí). Mọi giá trị phải > 0."""
    check_matrix(values, weights, benefit)

    # Bước 1 + 2
    cols = list(zip(*values))
    norms = [sqrt(sum(x * x for x in col)) for col in cols]
    normalized = [[x / nrm for x, nrm in zip(row, norms)] for row in values]
    weighted = [[w * r for r, w in zip(row, weights)] for row in normalized]

    # Bước 3
    w_cols = list(zip(*weighted))
    best = [max(c) if b else min(c) for c, b in zip(w_cols, benefit)]
    worst = [min(c) if b else max(c) for c, b in zip(w_cols, benefit)]

    # Bước 4 + 5
    s_plus, s_minus, closeness = [], [], []
    for row in weighted:
        sp = sqrt(sum((x - a) ** 2 for x, a in zip(row, best)))
        sm = sqrt(sum((x - a) ** 2 for x, a in zip(row, worst)))
        total = sp + sm
        s_plus.append(sp)
        s_minus.append(sm)
        # total == 0 khi mọi phương án giống hệt nhau: coi như hòa.
        closeness.append(sm / total if total else 0.5)

    return TopsisResult(normalized, weighted, best, worst, s_plus, s_minus, closeness)
